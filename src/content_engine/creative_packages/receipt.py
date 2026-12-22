"""Materialize and independently verify the immutable prefix of a workspace."""

import errno
import os
import re
from collections.abc import Iterator
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from .. import __version__
from ..domain import ArtifactReference, EditorialPolicy, ScriptDocument
from ..domain.artifacts import PortablePath
from ..domain.common import Contract
from ..storage import linux as fs
from ..storage.artifacts import register, register_stream
from ..storage.manifest import ArtifactManifest, Registration
from ..storage.paths import (
    MAX_IMPORT_DOCUMENT,
    StorageError,
    canonical_json,
    collision_key,
)
from ..storage.verify import Finding as StorageFinding
from ..storage.verify import Verification, verify
from ..storage.workspace import read_editorial, read_manifest, read_metadata
from .archive import members
from .editorial import resolve_editorial
from .import_models import ImportEvidence, ImportManifest
from .mapping import Identifiers, MappingError
from .normalization import fingerprint, semantic_identity
from .plan_models import ImportPlan
from .planning import _normalize
from .report import Limits, Member, PackageReport, VisualProfile
from .service import _check_members
from .transaction import InputError, read_at, tree

RECEIPT = "artifacts/import/receipt.json"
POLICY = "artifacts/import/editorial-policy.json"
SCRIPT = "artifacts/scripts/import-script.json"
ROOT_FILES = {"workspace.json", "brief.json", "profile.json", "manifest.json"}


class Corrupt(StorageError):
    """Confirmed malformed or incomplete import evidence."""


def require(condition: bool) -> None:
    if not condition:
        raise Corrupt("Invalid import evidence")


def digest(document: Contract) -> str:
    return sha256(canonical_json(document)).hexdigest()


def external(plan: ImportPlan) -> str:
    return next(
        row.external for row in plan.mappings if row.scope == "episode" and row.external
    )


def evidence(plan: ImportPlan) -> ImportEvidence:
    """Project incoming READY evidence without source documents."""
    assert plan.editorial and plan.archive_bytes and plan.archive_sha256
    return ImportEvidence(
        archive_sha256=plan.archive_sha256,
        archive_bytes=plan.archive_bytes,
        editorial=plan.editorial,
    )


def preflight(plan: ImportPlan, policy: EditorialPolicy | None) -> set[str]:
    """Check the complete namespace before creating a private workspace."""
    name = plan.episode_id
    assert name
    TypeAdapter(PortablePath).validate_python(name)
    reserved = {"import-script", "import-receipt"}
    paths = {SCRIPT, RECEIPT, *ROOT_FILES}
    if policy:
        reserved.add("import-policy")
        paths.add(POLICY)
    for item in plan.artifacts:
        ref = item.reference
        if ref.artifact_id in reserved or ref.relative_path.casefold() in paths:
            raise InputError("IMPORT_MAPPING_COLLISION")
        reserved.add(ref.artifact_id)
        paths.add(ref.relative_path.casefold())
    allowed = {name, name + "/reports", ".locks", f".locks/{name}.lock"}
    for rel in [
        SCRIPT,
        RECEIPT,
        POLICY,
        *ROOT_FILES,
        *(a.reference.relative_path for a in plan.artifacts),
    ]:
        path = Path(name) / rel
        allowed.add(str(path))
        allowed.update(str(parent) for parent in path.parents if parent != Path("."))
    return allowed


def materialize(
    root: Path, plan: ImportPlan, policy: EditorialPolicy | None
) -> ArtifactReference:
    """Register measured originals, canonical inputs and finally the receipt."""
    data = plan.normalized
    assert plan.status == "READY" and data and data.brief and plan.episode_id
    episode = plan.episode_id
    meta = read_metadata(root / episode)
    report = PackageReport(mode="inspect", depth="headers")
    source_ids = []
    script_source = None
    for index, (path, raw) in enumerate(members(root / "source.zip", Limits(), report)):
        require(index < len(plan.artifacts))
        item = plan.artifacts[index]
        require(path == item.member_path)
        ref = register_stream(root, episode, BytesIO(raw), item.reference)
        source_ids.append(ref.artifact_id)
        if path == "script.json":
            script_source = ref.artifact_id
    require(
        len(source_ids) == len(plan.artifacts)
        and report.archive_sha256 == plan.archive_sha256
        and report.archive_bytes == plan.archive_bytes
        and report.root == external(plan)
    )
    assert script_source
    if policy:
        register(
            root,
            episode,
            policy,
            artifact_id="import-policy",
            kind="editorial-policy",
            destination=POLICY,
            media_type="application/json",
        )
    register(
        root,
        episode,
        data.script,
        artifact_id="import-script",
        kind="script",
        destination=SCRIPT,
        media_type="application/json",
        input_ids=(script_source,),
    )
    prefix = read_manifest(root / episode)
    receipt = ImportManifest.model_validate(
        dict(
            schema_version="1.0",
            episode_id=episode,
            external_episode_id=external(plan),
            package_type=plan.validation.package_type,
            content_fingerprint=plan.content_fingerprint,
            profile_fingerprint=plan.profile_fingerprint,
            normalized_fingerprint=plan.normalized_fingerprint,
            normalization_version=plan.normalization_version,
            mapping_policy_version=plan.mapping_policy_version,
            source_ids=tuple(source_ids),
            script_id="import-script",
            policy_artifact_id="import-policy" if policy else None,
            registration_prefix_sha256=digest(prefix),
            workspace_metadata_sha256=digest(meta),
            importer_version=__version__,
            **evidence(plan).model_dump(),
        )
    )
    return register(
        root,
        episode,
        receipt,
        artifact_id="import-receipt",
        kind="import-receipt",
        destination=RECEIPT,
        media_type="application/json",
        input_ids=tuple(e.reference.artifact_id for e in prefix.entries),
    )


@dataclass(frozen=True)
class Verified:
    """Evidence independently checked against stored bytes and domain rules."""

    receipt: ImportManifest
    receipt_hash: str
    originals: tuple[ArtifactReference, ...]
    brief_hash: str
    script_hash: str

    def equivalent(self, plan: ImportPlan) -> bool:
        """Compare semantics, retaining original provenance across reuse."""
        r = self.receipt
        data = plan.normalized
        assert data and data.brief
        return (
            r.episode_id == plan.episode_id
            and r.external_episode_id == external(plan)
            and r.package_type == plan.validation.package_type
            and r.normalization_version == plan.normalization_version
            and r.mapping_policy_version == plan.mapping_policy_version
            and r.content_fingerprint == plan.content_fingerprint
            and r.profile_fingerprint == plan.profile_fingerprint
            and r.normalized_fingerprint == plan.normalized_fingerprint
            and self.brief_hash == digest(data.brief)
            and self.script_hash == digest(data.script)
            and self.originals == tuple(a.reference for a in plan.artifacts)
            and (
                r.archive_sha256 != plan.archive_sha256
                or r.archive_bytes == plan.archive_bytes
            )
        )


def _document[T: Contract](folder: Path, rel: str, model: type[T]) -> T:
    path = folder / rel
    with fs.directory(path.parent) as fd:
        raw = read_at(fd, path.name, MAX_IMPORT_DOCUMENT)
    value = model.model_validate_json(raw)
    require(raw == canonical_json(value))
    return value


def _source_members(
    folder: Path, originals: tuple[ArtifactReference, ...], report: PackageReport
) -> Iterator[tuple[str, bytes]]:
    limits = Limits()
    total = json_total = 0
    for ref in originals:
        path = ref.relative_path.removeprefix("artifacts/source/")
        require(
            bool(
                re.fullmatch(
                    r"(?:[A-Za-z0-9_-]+\.json|images/[A-Za-z0-9_-]+\.png)", path
                )
            )
        )
        total += ref.size_bytes
        image = path.endswith(".png")
        if not image:
            json_total += ref.size_bytes
        require(total <= limits.total_bytes and json_total <= limits.total_json_bytes)
        target = folder / ref.relative_path
        with fs.directory(target.parent) as fd:
            raw = read_at(
                fd, target.name, limits.image_bytes if image else limits.json_bytes
            )
        checksum = sha256(raw).hexdigest()
        require((len(raw), checksum) == (ref.size_bytes, ref.sha256))
        report.inventory.append(
            Member(
                path=path,
                size_bytes=len(raw),
                compressed_bytes=0,
                method=0,
                sha256=checksum,
            )
        )
        yield path, raw


def _prefix(
    history: ArtifactManifest, r: ImportManifest
) -> tuple[tuple[ArtifactReference, ...], str]:
    entries = history.entries
    n = len(r.source_ids)
    end = n + 1 + int(bool(r.policy_artifact_id))
    require(len(entries) > end and n <= Limits().entries)
    initial = entries[:end]
    originals = tuple(e.reference for e in initial[:n])
    require(tuple(x.artifact_id for x in originals) == r.source_ids)
    require(all(not e.input_ids for e in initial[:n]))
    require(all(e.provenance is None for e in entries[: end + 1]))
    require(
        r.registration_prefix_sha256
        == digest(
            ArtifactManifest(
                schema_version="1.0", workspace_id=history.workspace_id, entries=initial
            )
        )
    )

    def check(
        entry: Registration, key: str, kind: str, path: str, inputs: tuple[str, ...]
    ) -> None:
        ref = entry.reference
        require(
            (
                ref.artifact_id,
                ref.kind,
                ref.relative_path,
                ref.media_type,
                entry.input_ids,
            )
            == (key, kind, path, "application/json", inputs)
        )

    script = next(
        (x for x in originals if x.relative_path == "artifacts/source/script.json"),
        None,
    )
    if script is None:
        raise Corrupt("Missing source script")
    if r.policy_artifact_id:
        check(entries[n], "import-policy", "editorial-policy", POLICY, ())
    check(entries[end - 1], "import-script", "script", SCRIPT, (script.artifact_id,))
    check(
        entries[end],
        "import-receipt",
        "import-receipt",
        RECEIPT,
        tuple(e.reference.artifact_id for e in initial),
    )
    require(
        all(
            not e.reference.relative_path.casefold().startswith(
                ("artifacts/source/", "artifacts/import/")
            )
            and e.reference.kind != "import-receipt"
            for e in entries[end + 1 :]
        )
    )
    return originals, entries[end].reference.sha256


def verify_import(folder: Path) -> Verified:
    """Verify a workspace independently of the inbox, including later registrations."""
    with fs.directory(folder) as fd:
        before = tree(fd)
        require(set(os.listdir(fd)) == ROOT_FILES | {"artifacts", "reports"})
        require((folder / "reports").is_dir())
        require(len({collision_key(p) for p in before}) == len(before))
        for name in ROOT_FILES:
            require(name in before and before[name][2] <= MAX_IMPORT_DOCUMENT)
        result = verify(folder.parent, folder.name)
        if any(f.status == "io_error" for f in result.findings):
            raise OSError(errno.EIO, "Workspace verification incomplete")
        require(result.ok)
        meta, brief, profile = read_editorial(folder)
        history = read_manifest(folder)
        for name, document in zip(
            ("workspace.json", "brief.json", "profile.json", "manifest.json"),
            (meta, brief, profile, history),
            strict=True,
        ):
            require(read_at(fd, name, MAX_IMPORT_DOCUMENT) == canonical_json(document))
        r = _document(folder, RECEIPT, ImportManifest)
        require(
            r.episode_id == folder.name == brief.episode_id
            and digest(meta) == r.workspace_metadata_sha256
        )
        originals, receipt_hash = _prefix(history, r)
        reserved = {ref.relative_path for ref in originals} | {
            RECEIPT,
            "artifacts/source/images",
        }
        if r.policy_artifact_id:
            reserved.add(POLICY)
        require(
            {
                key
                for key in before
                if key.startswith(("artifacts/source/", "artifacts/import/"))
            }
            == reserved
        )
        require(receipt_hash == digest(r))
        script = _document(folder, SCRIPT, ScriptDocument)
        policy = (
            _document(folder, POLICY, EditorialPolicy) if r.policy_artifact_id else None
        )
        e = r.editorial
        resolution = resolve_editorial(
            policy,
            audience=None if e.audience == "policy" else brief.audience,
            objective=None if e.objective == "policy" else brief.objective,
            format_name=None if e.format == "policy" else brief.format,
        )
        require(resolution.provenance == e)
        report = PackageReport(
            mode="inspect", depth="headers", root=r.external_episode_id
        )
        snapshot = _check_members(
            report,
            _source_members(folder, originals, report),
            Limits(),
            VisualProfile(),
        )
        if any(f.code == "ARCHIVE_UNREADABLE" for f in report.findings):
            raise OSError(errno.EIO, "Source read incomplete")
        require(
            report.status == "VALID"
            and report.package_type == r.package_type
            and report.content_fingerprint == r.content_fingerprint
        )
        findings = list(report.findings)
        data, narrative, artifacts, refs = _normalize(
            snapshot, profile, resolution, findings, Identifiers()
        )
        require(
            data.brief == brief
            and data.script == script
            and tuple(a.reference for a in artifacts) == originals
        )
        require(all(f.severity not in ("REVIEW", "ERROR") for f in findings))
        profile_hash = fingerprint(profile.model_dump(mode="json", by_alias=True))
        require(
            profile_hash == r.profile_fingerprint
            and semantic_identity(data, profile_hash, narrative, artifacts, refs)
            == r.normalized_fingerprint
        )
        fs.bound(folder, fd)
        if before != tree(fd):
            raise OSError(errno.ESTALE, "Workspace changed")
        return Verified(r, receipt_hash, originals, digest(brief), digest(script))


def verify_workspace(root: Path, workspace: str) -> Verification:
    """Augment ordinary checks when a registered import receipt is present."""
    result = verify(root, workspace)
    if not result.ok or not any(f.path == RECEIPT for f in result.findings):
        return result
    try:
        verify_import(root / workspace)
    except (StorageError, MappingError, ValidationError):
        issue = StorageFinding(path=RECEIPT, status="invalid_manifest")
    except OSError:
        issue = StorageFinding(path=RECEIPT, status="io_error")
    else:
        return result
    return Verification(
        ok=False,
        findings=tuple(issue if f.path == RECEIPT else f for f in result.findings),
    )
