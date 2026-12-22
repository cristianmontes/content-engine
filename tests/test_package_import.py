"""Synthetic transactional imports on the actual temporary filesystem."""

import errno
import json
import os
import subprocess
from collections.abc import Buffer, Iterator
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock, patch
from zipfile import ZIP_DEFLATED

import pytest
from pydantic import ValidationError
from typer.testing import CliRunner

from content_engine.cli import app
from content_engine.creative_packages import (
    ImportManifest,
    ImportPlan,
    ImportRequest,
    ImportResult,
    import_package,
    importer,
    plan_package,
    receipt,
    transaction,
)
from content_engine.domain import ArtifactReference, EditorialPolicy
from content_engine.storage.artifacts import measure, register, register_stream
from content_engine.storage.paths import StorageError, canonical_json
from content_engine.storage.verify import verify
from content_engine.storage.workspace import read_manifest
from tests.test_creative_packages import (
    DECODER,
    IMAGE,
    _chunk,
    _cover,
    _edit,
    _files,
    _zip,
)
from tests.test_editorial_policy import POLICY
from tests.test_package_planning import PROFILE


@pytest.fixture
def decoder() -> Iterator[Mock]:
    with patch(DECODER, return_value=subprocess.CompletedProcess([], 0)) as mock:
        yield mock


@pytest.fixture
def req(tmp_path: Path, decoder: Mock) -> ImportRequest:
    (tmp_path / "inbox").mkdir()
    return ImportRequest(
        archive=_zip(tmp_path / "inbox", _files(2)),
        profile=PROFILE,
        policy=POLICY,
        workspace_root=tmp_path / "workspaces",
    )


def manual(req: ImportRequest) -> ImportRequest:
    p = EditorialPolicy.model_validate_json(POLICY.read_bytes())
    return ImportRequest(
        archive=req.archive,
        profile=PROFILE,
        workspace_root=req.workspace_root,
        audience=p.audience,
        objective=p.objective,
        format_name=p.format,
    )


def state(path: Path) -> dict[Path, tuple[bytes, int]]:
    return {
        p: (p.read_bytes() if p.is_file() else b"", p.stat().st_mtime_ns)
        for p in path.rglob("*")
    }


def codes(result: ImportResult) -> set[str]:
    return {x.code for x in result.findings}


def test_first(req: ImportRequest, decoder: Mock) -> None:
    original = req.archive.read_bytes()
    root = req.workspace_root
    result = import_package(req)
    assert result.status == "IMPORTED" and result.publication_state == "PUBLISHED"
    assert result.destination_state == "VERIFIED" and not result.retryable
    assert result.incoming_provenance and not result.stored_provenance
    assert ImportResult.model_validate_json(canonical_json(result)) == result
    assert decoder.call_count == 2
    assert verify(root, "sample").ok
    folder = root / "sample"
    history = read_manifest(folder)
    assert len(history.entries) == 12
    assert history.entries[-1].reference.relative_path == receipt.RECEIPT
    assert not list((root / ".transactions").iterdir())
    for name, data in _files(2).items():
        assert (folder / "artifacts/source" / name).read_bytes() == data
    script = json.loads((folder / receipt.SCRIPT).read_bytes())
    assert [v["text"] for v in script["segments"]] == ["Hola", "Hola"]
    assert (folder / receipt.POLICY).read_bytes() == canonical_json(
        EditorialPolicy.model_validate_json(POLICY.read_bytes())
    )
    evidence = receipt.verify_import(folder)
    assert evidence.receipt.registration_prefix_sha256 == receipt.digest(
        history.model_copy(update={"entries": history.entries[:-1]})
    )
    assert (
        ImportManifest.model_validate_json((folder / receipt.RECEIPT).read_bytes())
        == evidence.receipt
    )
    before = state(folder)
    repeat = import_package(req)
    assert (
        repeat.status == "ALREADY_IMPORTED"
        and repeat.publication_state == "NOT_PUBLISHED"
    )
    assert (
        repeat.stored_provenance
        == repeat.incoming_provenance
        == result.incoming_provenance
    )
    assert decoder.call_count == 4
    assert state(folder) == before and req.archive.read_bytes() == original
    assert (
        result.normalized_fingerprint
        == plan_package(
            req.archive, profile=PROFILE, policy=POLICY
        ).normalized_fingerprint
    )
    with patch.object(receipt, "__version__", "99.0"):
        other = import_package(
            req.model_copy(update={"workspace_root": root.parent / "other"})
        )
    assert (
        other.status == "IMPORTED"
        and other.normalized_fingerprint == result.normalized_fingerprint
    )


@pytest.mark.parametrize(
    "change",
    [
        {"schemaVersion": "2.0"},
        {"status": "SUCCESS"},
        {"publicationState": "UNKNOWN"},
        {"publicationState": "NOT_PUBLISHED"},
        {"destinationState": "PRESENT"},
        {"retryable": True},
        {"recoveryAction": "RECONCILE"},
        {"status": "ALREADY_IMPORTED"},
        {"status": "CONFLICT", "recoveryAction": "RETRY", "retryable": True},
        {
            "status": "FAILED",
            "publicationState": "UNKNOWN",
            "recoveryAction": "RETRY",
            "retryable": True,
        },
        {"status": "FAILED", "recoveryAction": "RETRY", "retryable": True},
        {"unexpected": True},
        {"incomingProvenance": None},
    ],
)
def test_result_rejects(change: dict[str, object]) -> None:
    data = json.loads(Path("examples/import-result.json").read_bytes())
    with pytest.raises(ValidationError):
        ImportResult.model_validate_json(json.dumps(data | change))


def test_import_receipt_contract() -> None:
    data = json.loads(Path("examples/import-manifest.json").read_bytes())
    for change in (
        {"normalizationVersion": "2.0"},
        {"mappingPolicyVersion": "0.1"},
        {"sourceIds": data["sourceIds"] * 2},
        {"policyArtifactId": "import-policy"},
        {"schemaVersion": 1},
        {"editorial": data["editorial"] | {"audience": "missing"}},
    ):
        with pytest.raises(ValidationError):
            ImportManifest.model_validate_json(json.dumps(data | change))


@pytest.mark.parametrize("initial_manual", [False, True])
def test_provenance(req: ImportRequest, tmp_path: Path, initial_manual: bool) -> None:
    initial, second = (manual(req), req) if initial_manual else (req, manual(req))
    first = import_package(initial)
    folder = req.workspace_root / "sample"
    assert (folder / receipt.POLICY).exists() != initial_manual
    downstream = tmp_path / "data"
    downstream.write_bytes(b"synthetic")
    for key in ("narration", "transcription", "render"):
        register(
            req.workspace_root,
            "sample",
            downstream,
            artifact_id=key,
            kind=key,
            destination=f"artifacts/{key}/out.bin",
            media_type="application/octet-stream",
        )
    before = state(folder)
    result = import_package(second)
    assert result.status == "ALREADY_IMPORTED"
    assert (
        result.stored_provenance
        == first.incoming_provenance
        != result.incoming_provenance
    )
    assert "EDITORIAL_PROVENANCE_CHANGED" in codes(result)
    path = tmp_path / "policy.json"
    path.write_bytes(POLICY.read_bytes())
    moved = req.model_copy(update={"policy": path})
    assert (
        "EDITORIAL_PROVENANCE_CHANGED" in codes(import_package(moved))
    ) == initial_manual
    for change in ({"policyId": "new-policy"}, {"displayName": "New"}):
        path.write_text(json.dumps(json.loads(POLICY.read_bytes()) | change))
        changed = import_package(moved)
        assert (
            changed.status == "ALREADY_IMPORTED"
            and "EDITORIAL_PROVENANCE_CHANGED" in codes(changed)
        )
    _zip(req.archive.parent, dict(reversed(_files(2).items())), ZIP_DEFLATED)
    for attempt in (initial, second):
        result = import_package(attempt)
        assert result.status == "ALREADY_IMPORTED" and "ARCHIVE_REPACKAGED" in codes(
            result
        )
        assert ("EDITORIAL_PROVENANCE_CHANGED" in codes(result)) == (attempt == second)
    assert (
        import_package(manual(req).model_copy(update={"audience": "another"})).status
        == "CONFLICT"
    )
    req.archive.write_bytes(b"invalid")
    assert import_package(req).status == "BLOCKED"
    assert before == state(folder)


@pytest.mark.parametrize(
    "what", ["metadata", "quality-report", "image", "inventory", "profile"]
)
def test_source_conflict(req: ImportRequest, tmp_path: Path, what: str) -> None:
    first = import_package(req)
    files = _files(2)
    if what == "image":
        files[IMAGE] = (
            files[IMAGE][:-12] + _chunk(b"tEXt", b"x\x00y") + files[IMAGE][-12:]
        )
        for doc in ("manifest", "storyboard"):
            _edit(
                files,
                doc,
                "referenceCatalog.0.sha256",
                sha256(files[IMAGE]).hexdigest(),
            )
    elif what == "inventory":
        files = _files(1)
    elif what == "profile":
        profile = tmp_path / "profile.json"
        profile.write_text(
            json.dumps(json.loads(PROFILE.read_bytes()) | {"displayName": "new"})
        )
        req = req.model_copy(update={"profile": profile})
    else:
        _edit(
            files,
            what,
            "shortDescription" if what == "metadata" else "reviewMethod",
            "new",
        )
    _cover(files)
    _zip(req.archive.parent, files)
    result = import_package(req)
    assert result.status == "CONFLICT" and result.destination_state == "VERIFIED"
    assert (result.normalized_fingerprint == first.normalized_fingerprint) == (
        what in ("metadata", "quality-report")
    )


@pytest.mark.parametrize(
    "path",
    [
        "artifacts/source/manifest.json",
        "artifacts/source/images/scene-01.png",
        receipt.SCRIPT,
        receipt.POLICY,
        receipt.RECEIPT,
        "workspace.json",
        "manifest.json",
        "brief.json",
        "profile.json",
        "artifacts/extra",
        "reports/link",
    ],
)
@pytest.mark.parametrize("remove", [False, True])
def test_corruption(req: ImportRequest, path: str, remove: bool) -> None:
    assert import_package(req).status == "IMPORTED"
    target = req.workspace_root / "sample" / path
    if path == "reports/link":
        target.symlink_to(req.profile)
    elif path == "artifacts/extra":
        os.mkfifo(target)
    elif remove:
        target.unlink()
    else:
        target.write_bytes(b"x" * target.stat().st_size)
    result = import_package(req)
    assert result.status == "CONFLICT" and result.destination_state == "INVALID"


@pytest.mark.parametrize("fault", ["partial", "size", "digest", "extra"])
def test_stream(req: ImportRequest, fault: str) -> None:
    payload = b"ok"
    if fault == "partial":

        class Short(BytesIO):
            def write(self, data: Buffer, /) -> int:
                return 1

        with pytest.raises(StorageError):
            measure(BytesIO(payload), Short())
        return
    assert import_package(req).status == "IMPORTED"
    ref = ArtifactReference(
        schema_version="1.0",
        artifact_id="new",
        kind="data",
        relative_path="artifacts/data.bin",
        media_type="application/octet-stream",
        size_bytes=2,
        sha256=sha256(payload).hexdigest(),
    )
    with pytest.raises(StorageError):
        register_stream(
            req.workspace_root,
            "sample",
            BytesIO({"size": b"x", "digest": b"no", "extra": b"ok!"}[fault]),
            ref,
        )
    assert not (req.workspace_root / "sample" / ref.relative_path).exists()
    assert verify(req.workspace_root, "sample").ok


def test_inputs(req: ImportRequest, tmp_path: Path) -> None:
    root = req.workspace_root
    assert import_package(req.model_copy(update={"policy": None})).status == "REVIEW"
    assert (
        import_package(req.model_copy(update={"objective": "other"})).status == "REVIEW"
    )
    for path in (
        tmp_path / "fifo",
        tmp_path / "link",
        tmp_path / "none",
        tmp_path / ".." / "x",
    ):
        if path.name == "fifo":
            os.mkfifo(path)
        if path.name == "link":
            path.symlink_to(req.archive)
        for key in ("profile", "policy", "archive"):
            assert (
                import_package(req.model_copy(update={key: path})).status == "BLOCKED"
            )
    assert not (root / "sample").exists()
    files = _files()
    _edit(files, "manifest", "files.0.id", "IMPORT_SCRIPT")
    _zip(req.archive.parent, files)
    assert "IMPORT_MAPPING_COLLISION" in codes(import_package(req))


def test_source_mutated(req: ImportRequest) -> None:
    def change(stream: BytesIO, out: BytesIO, *, limit: int) -> tuple[str, int]:
        result = measure(stream, out, limit=limit)
        req.archive.write_bytes(b"replaced")
        return result

    with patch.object(transaction, "measure", side_effect=change):
        assert import_package(req).status == "BLOCKED"
    assert not (req.workspace_root / "sample").exists()


def test_snapshot_used(req: ImportRequest) -> None:
    original = receipt.materialize

    def replace(
        root: Path, plan: ImportPlan, policy: EditorialPolicy | None
    ) -> ArtifactReference:
        req.archive.write_bytes(b"replaced")
        return original(root, plan, policy)

    with patch.object(receipt, "materialize", side_effect=replace):
        assert import_package(req).status == "IMPORTED"


def test_cli(req: ImportRequest, tmp_path: Path) -> None:
    runner = CliRunner()
    base = [
        "package",
        "import",
        str(req.archive),
        "--root",
        str(req.workspace_root),
        "--profile",
        str(PROFILE),
    ]
    assert runner.invoke(app, base[:3]).exit_code == 2
    assert "--policy" in runner.invoke(app, ["package", "import", "--help"]).output

    def call(args: list[str], exit_code: int) -> ImportResult:
        response = runner.invoke(app, [*args, "--json"])
        assert response.exit_code == exit_code
        assert str(tmp_path) not in response.output and "Hola" not in response.output
        return ImportResult.model_validate_json(response.output)

    assert call(base, 3).status == "REVIEW"
    assert call(base + ["--policy", "missing"], 1).status == "BLOCKED"
    assert call(base[:-1] + ["missing"], 1).status == "BLOCKED"
    assert call(base + ["--objective", " "], 1).status == "BLOCKED"
    args = base + ["--policy", str(POLICY)]
    with patch.object(
        importer, "capture", side_effect=OSError(errno.ENOSPC, "private")
    ):
        assert call(args, 1).status == "FAILED"
    assert call(args, 0).status == "IMPORTED"
    assert call(args, 0).status == "ALREADY_IMPORTED"
    assert "ALREADY_IMPORTED" in runner.invoke(app, args).output
    assert (
        call(base + ["--audience", "a", "--objective", "o", "--format", "f"], 4).status
        == "CONFLICT"
    )


def test_receipt_self_consistency(req: ImportRequest) -> None:
    """A rehashed registration does not authorize an incompatible receipt."""
    assert import_package(req).status == "IMPORTED"
    folder = req.workspace_root / "sample"
    path = folder / receipt.RECEIPT
    manifest = folder / "manifest.json"
    data = json.loads(path.read_bytes())
    history = json.loads(manifest.read_bytes())
    for field, value in (
        ("mappingPolicyVersion", "2.0"),
        ("registrationPrefixSha256", "0" * 64),
        ("contentFingerprint", "1" * 64),
    ):
        raw = (
            json.dumps(
                data | {field: value}, sort_keys=True, indent=2, ensure_ascii=False
            )
            + "\n"
        ).encode()
        path.write_bytes(raw)
        history["entries"][-1]["reference"].update(
            sha256=sha256(raw).hexdigest(), sizeBytes=len(raw)
        )
        manifest.write_text(
            json.dumps(history, sort_keys=True, indent=2, ensure_ascii=False) + "\n"
        )
        assert verify(req.workspace_root, "sample").ok
        assert not receipt.verify_workspace(req.workspace_root, "sample").ok
        assert import_package(req).status == "CONFLICT"


def test_missing_decoder_and_rejected_zip(
    req: ImportRequest, decoder: Mock, tmp_path: Path
) -> None:
    decoder.side_effect = FileNotFoundError()
    assert import_package(req).status == "REVIEW"
    decoder.side_effect = None
    decoder.return_value.returncode = 1
    assert import_package(req).status == "BLOCKED"
    for pair in (("X.json", "x.json"), ("é.json", "e\u0301.json")):
        files = _files()
        files.update({p: b"{}" for p in pair})
        _zip(req.archive.parent, files)
        assert import_package(req).status == "BLOCKED"
    assert not (req.workspace_root / "sample").exists()
