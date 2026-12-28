"""Batch discovery, preparation and export on disposable studio and workspace trees."""

import os
import subprocess
from collections.abc import Iterator
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from unittest.mock import Mock, patch
from zipfile import ZipFile

import pytest
from typer.testing import CliRunner

from content_engine import batch_service, narration_export
from content_engine.batch import BatchReport
from content_engine.batch_service import Preview, evaluate_batch
from content_engine.cli import app
from content_engine.creative_packages import (
    ImportRequest,
    import_package,
    importer,
    receipt,
)
from content_engine.creative_packages.boundaries import WorkspaceBoundary
from content_engine.creative_packages.import_models import ImportResult
from content_engine.creative_packages.transaction import read_at
from content_engine.domain import ScriptDocument
from content_engine.storage import linux as fs
from content_engine.storage.paths import canonical_json
from tests.test_creative_packages import DECODER, Files, _cover, _edit, _files
from tests.test_editorial_policy import POLICY
from tests.test_package_import import state
from tests.test_package_planning import PROFILE


@pytest.fixture(autouse=True)
def decoder() -> Iterator[Mock]:
    with patch(DECODER, return_value=subprocess.CompletedProcess([], 0)) as mock:
        yield mock


@pytest.fixture
def studio(tmp_path: Path) -> Path:
    root = tmp_path / "studio"
    (root / "inbox").mkdir(parents=True)
    return root


@pytest.fixture
def preview(tmp_path: Path) -> Preview:
    return Preview(tmp_path / "missing" / "episodes", PROFILE, POLICY)


def package(
    studio: Path,
    name: str = "test.zip",
    episode: str = "sample",
    files: Files | None = None,
) -> Path:
    path = studio / "inbox" / name
    data = _files() if files is None else files
    if episode != "sample":
        for k in data:
            if k.endswith(".json"):
                _edit(data, Path(k).stem, "episodeId", episode)
        _cover(data)
    with ZipFile(path, "w") as archive:
        for key, value in data.items():
            archive.writestr(f"{episode}/{key}", value)
    return path


def args(studio: Path, preview: Preview) -> list[str]:
    return [
        "batch",
        "prepare",
        "--studio",
        str(studio),
        "--root",
        str(preview.root),
        "--profile",
        str(preview.profile),
        "--policy",
        str(preview.policy),
    ]


def cli(arguments: list[str], code: int) -> BatchReport:
    result = CliRunner().invoke(app, [*arguments, "--json"])
    assert result.exit_code == code and not result.stderr
    report = BatchReport.model_validate_json(result.stdout)
    assert result.stdout_bytes == canonical_json(report) and report.exit_code == code
    return report


def test_empty_and_missing(studio: Path, preview: Preview) -> None:
    result = cli([*args(studio, preview), "--dry-run"], 0)
    assert result.dry_run and not result.results and not preview.root.parent.exists()
    (studio / "inbox").rmdir()
    failure = cli([*args(studio, preview), "--dry-run"], 1)
    assert failure.findings[0].code == "INBOX_UNAVAILABLE"


@pytest.mark.parametrize(
    "key", ["profile", "policy", "root", "overlap", "studio", "link"]
)
def test_configuration(studio: Path, preview: Preview, key: str, decoder: Mock) -> None:
    path = studio.parent / "invalid"
    path.write_text("{}")
    if key == "studio":
        studio = path
    elif key == "link":
        link = studio.parent / "redirect"
        link.symlink_to(studio)
        studio = link
    elif key == "overlap":
        preview = replace(preview, root=studio / "nested")
    elif key == "profile":
        preview = replace(preview, profile=path)
    elif key == "policy":
        preview = replace(preview, policy=path)
    else:
        preview = replace(preview, root=path)
    report = cli([*args(studio, preview), "--dry-run"], 1)
    assert not report.results and report.findings
    decoder.assert_not_called()


def test_read_only(studio: Path, preview: Preview, decoder: Mock) -> None:
    archive = package(studio)
    (studio / "inbox" / "notes.txt").write_text("ignored")
    before = state(studio.parent)
    with (
        patch.object(importer, "import_package", side_effect=AssertionError),
        patch.object(fs, "writer", side_effect=AssertionError),
        patch.object(fs, "control", side_effect=AssertionError),
        patch.object(importer, "start", side_effect=AssertionError),
        patch.object(receipt, "materialize", side_effect=AssertionError),
        patch.object(os, "mkdir", side_effect=AssertionError),
    ):
        report = evaluate_batch(studio, preview=preview)
    decoder.assert_called_once()
    assert report == cli([*args(studio, preview), "--dry-run"], 0)
    assert report.totals.inputs == report.totals.planned == report.totals.eligible == 1
    assert report.findings[0].code == "IGNORED_FILE"
    row = report.results[0]
    assert row.archive_sha256 == sha256(archive.read_bytes()).hexdigest()
    assert not row.import_result and not row.export_created
    r = row.readiness
    assert r and r.workspace == "MISSING" and r.episode_id == "sample"
    assert not (r.export or r.candidates or r.association or r.waiting_for_audio)
    assert (
        r.script
        == r.discovery
        == r.technical
        == r.semantic
        == r.editorial
        == r.authorization
        == "NOT_EVALUATED"
    )
    assert state(studio.parent) == before


def test_cli_modes(studio: Path, preview: Preview, decoder: Mock) -> None:
    package(studio)
    with patch("content_engine.batch_cli.prepare_batch", side_effect=AssertionError):
        assert (
            CliRunner().invoke(app, [*args(studio, preview), "--dry-run"]).exit_code
            == 0
        )
    decoder.reset_mock()
    result = cli(["batch", "inspect", "--transport-root", str(studio)], 0)
    assert not result.dry_run and not result.totals.eligible
    decoder.assert_not_called()
    human = CliRunner().invoke(app, [*args(studio, preview), "--dry-run"])
    assert human.exit_code == 0
    for value in [
        "Dry-run",
        "inbox/test.zip",
        "sample",
        "PLANNED",
        "eligible=1",
        "COMPLETED",
    ]:
        assert value in human.stdout


def test_selection_and_collisions(studio: Path, preview: Preview) -> None:
    package(studio, "a.ZIP", "Zoo")
    package(studio, "b.zip", "Alpha")
    opt = [*args(studio, preview), "--dry-run"]
    all_rows = cli(opt, 0)
    assert [r.episode_id for r in all_rows.results] == ["alpha", "zoo"]
    assert cli([*opt, "--episode", "zoo"], 0).totals.inputs == 1
    assert cli([*opt, "--episode", "absent"], 3).findings[0].code == "EPISODE_NOT_FOUND"
    package(studio, "c.zip", "zoo")
    report = cli([*opt, "--episode", "alpha", "--episode", "absent"], 4)
    assert (report.totals.conflicts, report.totals.planned, report.totals.episodes) == (
        2,
        1,
        2,
    )
    assert all(r.archive_sha256 for r in report.results)
    assert [r.source_path for r in report.results[1:]] == ["inbox/a.ZIP", "inbox/c.zip"]
    (studio / "inbox" / "corrupt.zip").write_bytes(b"broken")
    mixed = cli(opt, 1)
    assert mixed.totals.invalid == 1 and mixed.totals.conflicts == 2
    assert mixed.results[-1].episode_id is None


def test_duplicate_identical_and_invalid(studio: Path, preview: Preview) -> None:
    original = package(studio)
    (original.parent / "copy.zip").write_bytes(original.read_bytes())
    assert evaluate_batch(studio, preview=preview).exit_code == 4
    files = _files()
    files["script.json"] = b"{"
    package(studio, "copy.zip", files=files)
    mixed = evaluate_batch(studio, preview=preview)
    assert mixed.exit_code == 1 and mixed.totals.conflicts == 2


@pytest.mark.parametrize("fault", ["json", "integrity", "identity"])
def test_isolation(studio: Path, preview: Preview, fault: str) -> None:
    files = _files()
    if fault == "json":
        files["manifest.json"] = b"{"
    elif fault == "integrity":
        _edit(files, "manifest", "files.0.sha256", "f" * 64)
    else:
        _edit(files, "manifest", "episodeId", "../unsafe")
    package(studio, files=files)
    package(studio, "good.zip", "good")
    report = cli([*args(studio, preview), "--dry-run"], 1)
    assert report.totals.planned == report.totals.invalid == 1
    invalid = next(row for row in report.results if row.outcome == "INVALID")
    assert invalid.archive_sha256 and invalid.findings
    if fault != "integrity":
        assert invalid.episode_id is None


def test_unsafe_entries(studio: Path, decoder: Mock) -> None:
    inbox = studio / "inbox"
    (inbox / "pointer.zip").symlink_to(PROFILE)
    (inbox / "folder.zip").mkdir()
    os.mkfifo(inbox / "pipe.zip")
    (inbox / "not portable.zip").write_bytes(b"")
    result = evaluate_batch(studio)
    assert result.exit_code == 1 and result.totals.failures == 3
    assert result.findings[0].code == "UNSAFE_INPUT_NAME"
    decoder.assert_not_called()


def test_review(studio: Path, preview: Preview) -> None:
    package(studio)
    result = cli([*args(studio, preview), "--dry-run", "--audience", "different"], 3)
    assert result.totals.review == 1 and result.totals.eligible == 0
    assert "EDITORIAL_VALUE_CONFLICT" in {f.code for f in result.results[0].findings}
    assert evaluate_batch(studio, preview=replace(preview, policy=None)).exit_code == 3


def test_change_during_validation(
    studio: Path, preview: Preview, decoder: Mock
) -> None:
    archive = package(studio)

    def change(*args: object, **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        archive.write_bytes(b"changed")
        return subprocess.CompletedProcess([], 0)

    decoder.side_effect = change
    result = evaluate_batch(studio, preview=preview)
    assert result.exit_code == 1 and not result.totals.planned
    assert not result.results[0].archive_sha256


def test_workspace(studio: Path, preview: Preview) -> None:
    archive = package(studio)
    root = preview.root
    root.parent.mkdir()
    request = ImportRequest(
        archive=archive, profile=PROFILE, policy=POLICY, workspace_root=root
    )
    assert import_package(request).status == "IMPORTED"
    before = state(root)
    with patch.object(fs, "writer", side_effect=AssertionError):
        result = cli([*args(studio, preview), "--dry-run"], 0)
    assert result.totals.verified_workspaces == result.totals.completed == 1
    assert not result.results[0].import_result and state(root) == before
    package(studio, files=_files(2))
    assert evaluate_batch(studio, preview=preview).exit_code == 4
    marker = root / ".locks/sample.pending"
    marker.write_bytes(b"pending")
    before = state(root)
    pending = evaluate_batch(studio, preview=preview)
    assert pending.exit_code == 1 and state(root) == before
    assert (
        pending.results[0].readiness
        and pending.results[0].readiness.workspace == "PENDING"
    )


def test_incomplete(studio: Path, preview: Preview) -> None:
    package(studio)
    (preview.root / "sample").mkdir(parents=True)
    before = state(preview.root)
    assert evaluate_batch(studio, preview=preview).exit_code == 4
    assert state(preview.root) == before


def test_selection_skips_unrelated_decode(
    studio: Path, preview: Preview, decoder: Mock
) -> None:
    package(studio)
    package(studio, "other.zip", "other")
    report = evaluate_batch(studio, preview=preview, episodes=("sample",))
    assert report.totals.planned == 1
    decoder.assert_called_once()


def test_late_edit(studio: Path, preview: Preview, decoder: Mock) -> None:
    first = package(studio, "first.zip")
    package(studio, "second.zip", "second")

    def change(*args: object, **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        if decoder.call_count == 2:
            first.write_bytes(b"changed")
        return subprocess.CompletedProcess([], 0)

    decoder.side_effect = change
    report = evaluate_batch(studio, preview=preview)
    assert (
        report.exit_code == 1 and report.totals.failures == report.totals.planned == 1
    )
    assert report.findings[-1].code == "INVENTORY_CHANGED"


def _inventory(base: Path) -> dict[Path, os.stat_result]:
    """Capture names, mode, identity and change times without following links."""
    return {p: p.lstat() for p in (base, *base.rglob("*"))}


def assert_unchanged(base: Path, before: dict[Path, os.stat_result]) -> None:
    after = _inventory(base)
    assert before.keys() == after.keys()
    for p, old in before.items():
        new = after[p]
        assert old[:7] == new[:7] and old.st_mtime_ns == new.st_mtime_ns
        assert old.st_ctime_ns == new.st_ctime_ns


@pytest.mark.parametrize(
    "case,expected",
    [
        ("existing", "IMPORTED"),
        ("missing", "IMPORTED"),
        ("double-valid", "IMPORTED"),
        ("sticky", "IMPORTED"),
        ("missing-parents", "FAILED"),
        ("same", "BLOCKED"),
        ("inside", "BLOCKED"),
        ("double-inside", "BLOCKED"),
        ("contains", "BLOCKED"),
        ("profile", "BLOCKED"),
        ("policy", "BLOCKED"),
        ("world", "FAILED"),
        ("group", "FAILED"),
        ("unsafe-root", "FAILED"),
        ("link", "FAILED"),
        ("ancestor-link", "FAILED"),
        ("file", "FAILED"),
        ("denied-root", "FAILED"),
        ("denied-parent", "FAILED"),
    ],
)
def test_configuration_parity(studio: Path, case: str, expected: str) -> None:
    base = studio.parent
    archive = package(studio)
    parent = base / "parent"
    parent.mkdir()
    root = parent / "episodes"
    profile, policy = PROFILE, POLICY
    if case in ("existing", "profile", "policy", "denied-root", "unsafe-root"):
        root.mkdir()
    if case == "same":
        root = studio
    elif case in ("inside", "double-inside"):
        root = studio / "destination"
    elif case == "contains":
        root = base
    elif case == "missing-parents":
        root = parent / "absent" / "nested" / "episodes"
    elif case in ("profile", "policy"):
        path = root / "input.json"
        path.write_bytes((PROFILE if case == "profile" else POLICY).read_bytes())
        if case == "profile":
            profile = Path("/" + str(path))
        else:
            policy = path
    elif case in ("world", "group", "sticky"):
        parent.chmod({"world": 0o777, "group": 0o770, "sticky": 0o1777}[case])
    elif case == "unsafe-root":
        root.chmod(0o777)
    elif case in ("link", "ancestor-link"):
        root.symlink_to(studio, target_is_directory=True)
        if case == "ancestor-link":
            root = root / "child"
    elif case == "file":
        root.touch()
        root = root / "child"
    if case.startswith("double-"):
        root = Path("/" + str(root))
    request = ImportRequest(
        archive=archive,
        transport_root=studio,
        workspace_root=root,
        profile=profile,
        policy=policy,
    )
    original = os.open

    def guarded(
        name: str, flags: int, mode: int = 0o777, *, dir_fd: int | None = None
    ) -> int:
        if (case == "denied-root" and name == "episodes") or (
            case == "denied-parent" and name == "parent"
        ):
            raise PermissionError(13, "denied")
        return original(name, flags, mode, dir_fd=dir_fd)

    before = _inventory(base)
    with patch.object(os, "open", guarded):
        preview = evaluate_batch(studio, preview=Preview(root, profile, policy))
        assert_unchanged(base, before)
        execution = import_package(request)
    assert execution.status == expected
    if expected == "IMPORTED" or case == "missing-parents":
        assert preview.exit_code == 0 and preview.totals.planned == 1
    else:
        assert preview.exit_code == 1 and not preview.results
        if expected == "BLOCKED":
            assert preview.findings[0].code == "ROOT_OVERLAP"
            assert "ROOT_OVERLAP" in {f.code for f in execution.findings}
        else:
            assert preview.findings[0].code == "WORKSPACE_ROOT_UNSAFE"
    if expected != "IMPORTED":
        assert_unchanged(base, before)


@pytest.mark.parametrize(
    "event",
    [
        "stable",
        "pending",
        "after-marker-check",
        "after-absence",
        "replace-root",
        "new-episode",
        "new-root",
        "new-parent",
    ],
)
def test_concurrent_observation(studio: Path, preview: Preview, event: str) -> None:
    package(studio)
    root = preview.root
    if event != "new-parent":
        root.parent.mkdir()
    if event not in ("new-parent", "new-root"):
        (root / ".locks").mkdir(parents=True)
    marker = root / ".locks/sample.pending"
    if event == "pending":
        marker.write_bytes(b"preserve")
    original_pending = batch_service._pending
    original_destination = batch_service._destination
    base = studio.parent
    before = _inventory(base)
    injected = False

    def inject() -> None:
        nonlocal injected, before
        if injected:
            return
        assert_unchanged(base, before)
        if event in ("after-marker-check", "after-absence"):
            marker.write_bytes(b"preserve")
        elif event == "replace-root":
            root.rename(root.with_name("previous"))
            root.mkdir()
        elif event == "new-episode":
            (root / "sample").mkdir()
        elif event == "new-root":
            root.mkdir()
        elif event == "new-parent":
            root.parent.mkdir()
        injected = True
        before = _inventory(base)

    def pending(path: Path, episode: str) -> bool:
        result = original_pending(path, episode)
        if event == "after-marker-check":
            inject()
        return result

    def destination(boundary: WorkspaceBoundary, episode: str) -> os.stat_result | None:
        info = original_destination(boundary, episode)
        if event != "after-marker-check":
            inject()
        return info

    with (
        patch.object(batch_service, "_pending", pending),
        patch.object(batch_service, "_destination", destination),
        patch.object(fs, "writer", side_effect=AssertionError),
        patch.object(importer, "_reconcile", side_effect=AssertionError),
        patch.object(importer, "cleanup", side_effect=AssertionError),
    ):
        result = evaluate_batch(studio, preview=preview)
    assert_unchanged(base, before)
    row = result.results[0]
    assert row.readiness and not row.import_result
    if event == "stable":
        assert row.outcome == "PLANNED" and row.readiness.workspace == "MISSING"
        return
    assert result.exit_code == 1 and row.outcome == "FAILED"
    if event in ("pending", "after-marker-check", "after-absence"):
        assert row.readiness.workspace == "PENDING"
        assert marker.read_bytes() == b"preserve"
        assert "PENDING_PUBLICATION" in {f.code for f in row.findings}
    else:
        assert injected and row.readiness.workspace == "UNAVAILABLE"
        assert "DESTINATION_UNVERIFIABLE" in {f.code for f in row.findings}


def test_execute(studio: Path, preview: Preview) -> None:
    preview.root.parent.mkdir()
    package(studio)
    first = cli(args(studio, preview), 0).results[0]
    assert first.import_result and first.import_result.status == "IMPORTED"
    assert first.export_created and first.readiness and first.readiness.export
    export = first.readiness.export
    path = studio / export.relative_path
    data = path.read_bytes()
    assert sha256(data).hexdigest() == export.export_sha256
    assert data == (
        ScriptDocument.model_validate_json(
            (preview.root / "sample" / export.script.relative_path).read_bytes()
        )
        .narrative_text()
        .encode()
    )
    before = _inventory(studio)
    manifest = preview.root / "sample/manifest.json"
    history = manifest.read_bytes()
    again = cli(args(studio, preview), 0).results[0]
    assert again.import_result and again.import_result.status == "ALREADY_IMPORTED"
    assert again.readiness == first.readiness and not again.export_created
    assert_unchanged(studio, before)
    assert manifest.read_bytes() == history
    path.write_bytes(b"edited")
    conflict = cli(args(studio, preview), 4).results[0]
    assert conflict.readiness and conflict.readiness.script == "CONFLICT"
    assert path.read_bytes() == b"edited" and manifest.read_bytes() == history


def test_resume_export(studio: Path, preview: Preview) -> None:
    preview.root.parent.mkdir()
    package(studio)
    package(studio, "other.zip", "other")
    with patch.object(
        narration_export, "_register", side_effect=OSError("interrupted")
    ):
        # Limit injection to one episode.
        failed = cli([*args(studio, preview), "--episode", "other"], 1).results[0]
    assert failed.import_result and failed.import_result.status == "IMPORTED"
    assert (
        failed.readiness and not failed.export_created and not failed.readiness.export
    )
    (path,) = (studio / "narration-scripts/other").glob("*.txt")
    before = path.stat()
    report = cli(args(studio, preview), 0)
    assert report.totals.completed == 2
    recovered = report.results[0]
    assert (
        recovered.import_result and recovered.import_result.status == "ALREADY_IMPORTED"
    )
    assert (
        recovered.readiness
        and recovered.readiness.export
        and not recovered.export_created
    )
    assert path.stat().st_ino == before.st_ino
    receipt.verify_import(preview.root / "other")


def test_partial_and_lock(studio: Path, preview: Preview) -> None:
    preview.root.mkdir(parents=True)
    package(studio, "locked.zip", "first")
    package(studio)
    (studio / "inbox/broken.zip").write_bytes(b"bad")
    with fs.writer(preview.root, "first"), patch.object(fs, "LOCK_TIMEOUT", 0):
        result = cli(args(studio, preview), 1)
    assert (
        result.totals.invalid == result.totals.completed == result.totals.failures == 1
    )
    locked = result.results[0]
    assert locked.import_result and locked.import_result.recovery_action == "RETRY"
    assert not (preview.root / "first").exists()
    assert result.results[1].export_created
    assert cli([*args(studio, preview), "--episode", "first"], 1).totals.completed == 1


def test_skip_review_and_duplicates(studio: Path, preview: Preview) -> None:
    package(studio)
    with patch.object(batch_service, "import_package", side_effect=AssertionError):
        assert (
            cli([*args(studio, preview), "--audience", "different"], 3).totals.review
            == 1
        )
        package(studio, "duplicate.zip")
        assert cli(args(studio, preview), 4).totals.conflicts == 2
    assert not (studio / "narration-scripts").exists()


@pytest.mark.parametrize("change", ["archive", "profile"])
def test_execution_drift(studio: Path, preview: Preview, change: str) -> None:
    preview.root.parent.mkdir()
    package(studio)
    profile = studio / "profile.json"
    profile.write_bytes(PROFILE.read_bytes())
    preview = replace(preview, profile=profile)

    def changed(req: ImportRequest) -> ImportResult:
        if change == "archive":
            package(studio, episode="different")
        else:
            profile.write_bytes(profile.read_bytes().replace(b"Mitolog", b"Alternate"))
        return import_package(req)

    with patch.object(batch_service, "import_package", changed):
        result = cli(args(studio, preview), 1).results[0]
    assert result.import_result and result.import_result.status == "FAILED"
    assert result.import_result.findings[-1].code in (
        "ARCHIVE_CHANGED",
        "CONFIGURATION_CHANGED",
    )
    assert (
        not (preview.root / "sample").exists()
        and not (preview.root / "different").exists()
    )


@pytest.mark.parametrize("kind", ["alias", "link", "directory"])
def test_export_occupant(studio: Path, preview: Preview, kind: str) -> None:
    preview.root.parent.mkdir()
    package(studio)
    result = cli(args(studio, preview), 0).results[0]
    assert result.readiness and result.readiness.export
    path = studio / result.readiness.export.relative_path
    path.unlink()
    if kind == "alias":
        path.with_suffix(".TXT").write_bytes(b"manual")
    elif kind == "link":
        path.symlink_to(PROFILE.absolute())
    else:
        path.mkdir()
    before = _inventory(studio)
    assert cli(args(studio, preview), 4).totals.conflicts == 1
    assert_unchanged(studio, before)


def test_batch_reconciles_before_export(studio: Path, preview: Preview) -> None:
    preview.root.parent.mkdir()
    package(studio)
    with patch.object(importer, "_sync_parents", side_effect=OSError()):
        row = cli(args(studio, preview), 1).results[0]
    assert row.import_result and row.import_result.recovery_action == "RECONCILE"
    assert not (studio / "narration-scripts").exists()
    marker = preview.root / ".locks/sample.pending"
    assert marker.exists()
    dry = cli([*args(studio, preview), "--dry-run"], 1).results[0]
    assert dry.readiness and dry.readiness.workspace == "PENDING" and marker.exists()
    recovered = cli(args(studio, preview), 0).results[0]
    assert (
        recovered.import_result and recovered.import_result.status == "ALREADY_IMPORTED"
    )
    assert recovered.export_created and not marker.exists()


@pytest.mark.parametrize("same", [True, False])
def test_export_competing_publisher(studio: Path, preview: Preview, same: bool) -> None:
    preview.root.parent.mkdir()
    package(studio)
    rename = fs.rename_exclusive

    def compete(src: int, old: str, dst: int, new: str) -> None:
        if new.endswith(".txt"):
            data = read_at(src, old, 1024 * 1024) if same else b"other"
            with os.fdopen(os.open(new, fs.CREATE, 0o600, dir_fd=dst), "wb") as f:
                f.write(data)
        rename(src, old, dst, new)

    with patch.object(fs, "rename_exclusive", compete):
        row = cli(args(studio, preview), 0 if same else 4).results[0]
    assert row.readiness and not row.export_created
    assert row.readiness.script == ("EXPORTED" if same else "CONFLICT")
    if not same:
        (path,) = (studio / "narration-scripts/sample").glob("*.txt")
        assert path.read_bytes() == b"other"


def test_unsafe_export_root(studio: Path, preview: Preview) -> None:
    preview.root.parent.mkdir()
    package(studio)
    (studio / "narration-scripts").symlink_to(
        studio / "inbox", target_is_directory=True
    )
    before = _inventory(studio)
    with patch.object(batch_service, "import_package", side_effect=AssertionError):
        assert cli(args(studio, preview), 1).findings[0].code == "EXPORT_ROOT_UNSAFE"
    assert not preview.root.exists()
    assert_unchanged(studio, before)


def test_human_and_changed_package(studio: Path, preview: Preview) -> None:
    preview.root.parent.mkdir()
    package(studio)
    first = CliRunner().invoke(app, args(studio, preview))
    assert first.exit_code == 0 and "Import IMPORTED" in first.stdout
    assert "Created narration-scripts/sample/" in first.stdout
    package(studio, files=_files(2))
    before = _inventory(studio.parent)
    with patch.object(batch_service, "import_package", side_effect=AssertionError):
        conflict = cli(args(studio, preview), 4).results[0]
    assert conflict.outcome == "CONFLICT" and not conflict.import_result
    assert_unchanged(studio.parent, before)
