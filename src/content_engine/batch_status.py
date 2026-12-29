"""Recompute narration readiness and record an explicit operator binding."""

import os
from contextlib import nullcontext
from datetime import UTC, datetime
from pathlib import Path
from subprocess import TimeoutExpired
from typing import Literal
from uuid import uuid4

from pydantic import TypeAdapter, ValidationError

from .batch import BatchEpisodeResult, BatchReport, Outcome, summarize
from .batch_service import _evaluate, _issue, _pending
from .creative_packages import receipt
from .creative_packages.boundaries import WorkspaceBoundary, workspace_boundary
from .creative_packages.mapping import MappingError
from .creative_packages.normalization import fingerprint
from .creative_packages.report import Finding
from .creative_packages.transaction import InputError, read_at, stamp
from .domain.common import Identifier, Record, Sha256
from .narration_export import _aliases, _check_directory, _selection, qualify_studio
from .narration_intake import inventory, observe
from .readiness import (
    EpisodeReadiness,
    NarrationAssociation,
    NarrationCandidate,
    NarrationScriptExport,
)
from .storage import linux as fs
from .storage.artifacts import _register
from .storage.paths import StorageError
from .storage.workspace import read_manifest


class Confirmation(Record):
    """Explicit operator selection, including the complete export identity."""

    episode_id: Identifier
    operator_id: Identifier
    export_id: Identifier
    audio_sha256: Sha256
    origin: Literal["HUMAN", "PROCESSED", "EXTERNAL", "OTHER", "UNKNOWN"] = "UNKNOWN"
    provider_id: Identifier | None = None
    supersede: Identifier | None = None


def export_id(export: NarrationScriptExport) -> str:
    """Return the F.4 registration key, including receipt and selected script."""
    return "narration-v1-" + receipt.digest(export)


def _evidence(
    studio: Path, folder: Path, verified: receipt.Verified
) -> tuple[NarrationScriptExport | None, NarrationAssociation | None]:
    export, data = _selection(folder, verified)
    key = export_id(export)
    link = None
    registered = False
    for entry in read_manifest(folder).entries:
        ref = entry.reference
        if ref.artifact_id == key:
            receipt.require(
                ref.kind == "narration-export"
                and ref.sha256 == receipt.digest(export)
                and ref.relative_path == f"artifacts/narration/{key}.json"
                and entry.input_ids == ("import-receipt", export.script.artifact_id)
            )
            registered = True
        if ref.kind == "narration-association":
            previous = (link.association_id,) if link else ()
            link = receipt._document(folder, ref.relative_path, NarrationAssociation)
            receipt.require(
                link.association_id == ref.artifact_id
                and link.export.episode_id == folder.name
                and ref.relative_path
                == f"artifacts/narration/{link.association_id}.json"
                and entry.input_ids == (export_id(link.export), *previous)
            )
    if not registered:
        return None, link
    path = studio / export.relative_path
    with fs.directory(path.parent.parent) as base, fs.directory(path.parent) as fd:
        _check_directory(base, fd)
        _aliases(base, folder.name)
        _aliases(fd, path.name)
        info = os.stat(path.name, dir_fd=fd, follow_symlinks=False)
        receipt.require(
            info.st_size == len(data) and read_at(fd, path.name, len(data)) == data
        )
        fs.bound(path.parent, fd)
    return export, link


def _bind(
    folder: Path,
    request: Confirmation,
    export: NarrationScriptExport,
    item: NarrationCandidate,
) -> NarrationAssociation:
    assert item.audio_sha256 and item.size_bytes
    key = "association-" + uuid4().hex
    link = NarrationAssociation(
        schema_version="1.0",
        association_id=key,
        export=export,
        audio_sha256=item.audio_sha256,
        audio_bytes=item.size_bytes,
        associated_at=datetime.now(UTC),
        method="OPERATOR",
        operator_id=request.operator_id,
        origin=request.origin,
        provider_id=request.provider_id,
    )
    # The non-reentrant episode writer is already held.
    _register(
        folder.parent,
        folder.name,
        link,
        artifact_id=key,
        kind="narration-association",
        destination=f"artifacts/narration/{key}.json",
        media_type="application/json",
        input_ids=(request.export_id, request.supersede)
        if request.supersede
        else (request.export_id,),
    )
    return link


def _assess(
    studio: Path,
    boundary: WorkspaceBoundary,
    drop: int,
    names: list[str],
    row: BatchEpisodeResult,
    content: str | None,
    request: Confirmation | None,
    findings: list[Finding],
) -> tuple[EpisodeReadiness, Outcome]:
    episode = row.episode_id
    assert episode and row.readiness
    root = boundary.root
    folder = root / episode
    observed = stamp(os.fstat(drop))
    observations = tuple(observe(drop, episode, name, len(names) > 1) for name in names)
    candidates = tuple(item for item in observations if item.episode_id == episode)
    for observation in observations:
        if not observation.episode_id:
            findings.extend(observation.findings)
            findings.append(
                _issue(
                    "AUDIO_STEM_CASE",
                    "Use the exact episode stem.",
                    "REVIEW",
                    observation.relative_path,
                )
            )
    unsafe = any(c.status == "UNSAFE" for c in observations)
    ambiguous = len(names) > 1
    discovery: Literal["FOUND", "MISSING", "CONFLICT", "UNAVAILABLE"] = (
        "UNAVAILABLE"
        if names and not candidates
        else "CONFLICT"
        if ambiguous
        else "FOUND"
        if names
        else "MISSING"
    )
    boundary.check_observation()
    missing = boundary.anchor != root or not fs.present(boundary.fd, episode)
    pending = _pending(root, episode)
    if row.outcome != "COMPLETED" or missing or pending:
        if pending:
            findings.append(
                _issue("PENDING_PUBLICATION", "Reconcile before association.")
            )
        elif row.outcome == "COMPLETED":
            findings.append(
                _issue("WORKSPACE_MISSING", "Prepare the episode first.", "REVIEW")
            )
        return EpisodeReadiness(
            schema_version="1.0",
            episode_id=episode,
            eligibility=row.readiness.eligibility,
            workspace="PENDING"
            if pending
            else "MISSING"
            if missing
            else "NOT_EVALUATED",
            script="NOT_EVALUATED",
            discovery=discovery,
            candidates=candidates,
        ), (
            "FAILED"
            if pending or unsafe
            else "CONFLICT"
            if len(names) > 1
            else "REVIEW"
        )
    with fs.directory(folder) as fd:
        receipt.require(fs.mount_id(fd) == fs.mount_id(boundary.fd))
        verified = receipt.verify_import(folder)
        receipt.require(verified.receipt.content_fingerprint == content)
        export, link = _evidence(studio, folder, verified)
        fs.bound(folder, fd)
        boundary.check_observation()
        fs.bound(studio / "narrations", drop)
        if _pending(root, episode) or stamp(os.fstat(drop)) != observed:
            raise StorageError("Unstable evidence")
        item = candidates[0] if len(candidates) == 1 else None
        # Retrying a completed replacement is safe only for the immediate
        # predecessor and the exact same recording and export.
        retry = bool(
            request
            and request.supersede
            and link
            and export == link.export
            and item
            and item.audio_sha256 == link.audio_sha256
            and item.size_bytes == link.audio_bytes
            and any(
                e.reference.artifact_id == link.association_id
                and e.input_ids == (request.export_id, request.supersede)
                for e in read_manifest(folder).entries
            )
        )
        outcome: Outcome = "REVIEW"
        if unsafe:
            outcome = "FAILED"
        elif ambiguous:
            findings.append(
                _issue("AUDIO_CONFLICT", "Keep one exact recording per episode.")
            )
            outcome = "CONFLICT"
        elif not export:
            findings.append(
                _issue("EXPORT_MISSING", "Prepare the canonical export.", "REVIEW")
            )
        elif (
            request
            and request.supersede
            and not retry
            and (not link or link.association_id != request.supersede)
        ):
            findings.append(_issue("PRIOR_MISMATCH", "Check current association ID."))
            outcome = "CONFLICT"
        elif (
            link
            and not (request and request.supersede)
            and (
                link.export != export
                or (
                    item
                    and item.audio_sha256
                    and (
                        item.audio_sha256 != link.audio_sha256
                        or item.size_bytes != link.audio_bytes
                    )
                )
            )
        ):
            findings.append(
                _issue(
                    "ASSOCIATION_STALE",
                    "Preserve prior evidence and review the revision.",
                )
            )
            outcome = "CONFLICT"
        elif names and not item:
            outcome = "REVIEW"
        elif not item:
            outcome = "WAITING" if not request else "REVIEW"
            if request:
                findings.append(
                    _issue("AUDIO_MISSING", "Supply a recording first.", "REVIEW")
                )
        elif item.status == "UNVERIFIED":
            if request and (
                request.export_id != export_id(export)
                or request.audio_sha256 != item.audio_sha256
            ):
                findings.append(
                    _issue(
                        "SELECTION_CHANGED", "Recheck recording and export identity."
                    )
                )
                outcome = "CONFLICT"
            elif request or link:
                if request and (
                    not link
                    or link.export != export
                    or link.audio_sha256 != item.audio_sha256
                    or link.audio_bytes != item.size_bytes
                ):
                    if (
                        observe(drop, episode, names[0], False) != item
                        or stamp(os.fstat(drop)) != observed
                    ):
                        raise StorageError("Recording changed")
                    if _pending(root, episode) or _evidence(
                        studio, folder, verified
                    ) != (export, link):
                        raise StorageError("Export changed")
                    boundary.check_observation()
                    fs.bound(studio / "narrations", drop)
                    fs.bound(folder, fd)
                    link = _bind(folder, request, export, item)
                candidates = (item.model_copy(update={"status": "STABLE"}),)
                findings.append(
                    _issue(
                        "ASSOCIATION_CURRENT",
                        "Recording bound. No approval inferred.",
                        "INFO",
                    )
                )
                outcome = "COMPLETED"
            else:
                findings.append(
                    _issue(
                        "AUDIO_UNBOUND",
                        "Confirm completed transfer and script selection.",
                        "REVIEW",
                    )
                )
        return EpisodeReadiness(
            schema_version="1.0",
            episode_id=episode,
            eligibility="READY",
            workspace="VERIFIED",
            script="EXPORTED" if export else "MISSING",
            export=export,
            discovery=discovery,
            candidates=candidates,
            association=link,
        ), outcome


def _status_row(
    studio: Path,
    boundary: WorkspaceBoundary,
    drop: int,
    names: list[str],
    row: BatchEpisodeResult,
    content: str | None,
    request: Confirmation | None,
) -> BatchEpisodeResult:
    episode = row.episode_id
    if not episode or row.outcome not in ("COMPLETED", "REVIEW"):
        return row.model_copy(update={"operation": "status"})
    findings = list(row.findings)
    try:
        lock = (
            fs.writer(boundary.root, episode)
            if request
            and row.outcome == "COMPLETED"
            and boundary.root == boundary.anchor
            else nullcontext()
        )
        with lock:
            ready, outcome = _assess(
                studio, boundary, drop, names, row, content, request, findings
            )
    except (
        OSError,
        StorageError,
        ValidationError,
        InputError,
        MappingError,
        TimeoutExpired,
    ) as exc:
        conflict = isinstance(exc, receipt.Corrupt)
        outcome = "CONFLICT" if conflict else "FAILED"
        findings.append(
            _issue(
                "EVIDENCE_CONFLICT" if conflict else "EVIDENCE_UNAVAILABLE",
                "Verify the workspace, export and recording before retrying.",
            )
        )
        ready = EpisodeReadiness(
            schema_version="1.0",
            episode_id=episode,
            eligibility="UNAVAILABLE",
            workspace="UNAVAILABLE",
            script="UNAVAILABLE",
            discovery="UNAVAILABLE",
        )
    return BatchEpisodeResult(
        schema_version="1.0",
        operation="status",
        source_path=row.source_path,
        archive_sha256=row.archive_sha256,
        readiness=ready,
        outcome=outcome,
        findings=tuple(findings),
    )


def status_batch(
    studio: Path,
    root: Path,
    *,
    episodes: tuple[str, ...] = (),
    confirmation: Confirmation | None = None,
) -> BatchReport:
    """Discover the full inventory and optionally bind one confirmed pair."""
    studio = studio.absolute()
    selected = {confirmation.episode_id} if confirmation else set(episodes)
    content: dict[str, str] = {}
    scan = _evaluate(studio, preview=None, episodes=(), execute=False, content=content)
    findings = list(scan.findings)
    known = {r.episode_id for r in scan.results if r.episode_id}
    for key in sorted(selected - known):
        try:
            TypeAdapter(Identifier).validate_python(key)
        except ValidationError:
            findings.append(
                _issue("INVALID_SELECTION", "Expected a mapped episode ID.")
            )
            continue
        findings.append(
            _issue("EPISODE_NOT_FOUND", "Requested episode absent.", "REVIEW", key)
        )
    rows: list[BatchEpisodeResult] = []
    try:
        qualify_studio(studio)
        with (
            workspace_boundary(
                root,
                inbox=studio / "inbox",
                transport_root=studio,
                profile=None,
                policy=None,
            ) as boundary,
            fs.directory(studio) as parent,
            fs.directory(studio / "narrations") as drop,
        ):
            _aliases(parent, "narrations")
            _check_directory(parent, drop)
            initial = stamp(os.fstat(drop))
            groups = inventory(drop, known, findings)
            if any(
                f.code in ("INVENTORY_CHANGED", "INBOX_UNAVAILABLE") for f in findings
            ):
                raise StorageError("Unsafe package scan")
            for row in scan.results:
                if (
                    selected
                    and row.episode_id
                    and row.episode_id not in selected
                    and row.outcome != "CONFLICT"
                ):
                    continue
                if stamp(os.fstat(drop)) != initial:
                    raise StorageError("Inventory changed")
                rows.append(
                    _status_row(
                        studio,
                        boundary,
                        drop,
                        groups.get(row.episode_id or "", []),
                        row,
                        content.get(row.source_path or ""),
                        confirmation if row.episode_id in selected else None,
                    )
                )
            fs.bound(studio / "narrations", drop)
            if stamp(os.fstat(drop)) != initial:
                raise StorageError("Inventory changed")
    except (InputError, StorageError, OSError):
        findings.append(
            _issue(
                "INTAKE_UNAVAILABLE",
                "Check separate roots and a stable narrations directory.",
            )
        )
    results = tuple(rows)
    diagnostics = tuple(findings)
    totals, outcome = summarize(results, diagnostics)
    key = fingerprint(
        [
            scan.operation_id,
            sorted(selected),
            [r.model_dump(mode="json") for r in results],
            [f.model_dump(mode="json") for f in findings],
        ]
    )
    return BatchReport(
        schema_version="1.0",
        operation_id="batch-" + key,
        operation="status",
        dry_run=False,
        results=results,
        findings=diagnostics,
        totals=totals,
        outcome=outcome,
    )
