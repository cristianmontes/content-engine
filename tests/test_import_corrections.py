"""Regression coverage for transactional import boundaries on disposable roots."""

import errno
import io
import json
import multiprocessing
import os
import subprocess
from contextlib import ExitStack
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from time import monotonic
from unittest.mock import DEFAULT, MagicMock, patch
from zipfile import ZIP_DEFLATED

import pytest
from pydantic import ValidationError
from typer.testing import CliRunner

from content_engine.cli import app
from content_engine.creative_packages import (
    ImportRequest,
    ImportResult,
    import_package,
    importer,
    plan_package,
    receipt,
)
from content_engine.domain import ArtifactReference
from content_engine.script_generation.service import import_script
from content_engine.storage import linux as fs
from content_engine.storage.artifacts import register, register_stream
from content_engine.storage.paths import StorageError
from content_engine.storage.verify import verify
from content_engine.storage.workspace import initialize, read_editorial
from tests.test_creative_packages import DECODER, _files, _zip
from tests.test_editorial_policy import POLICY
from tests.test_import_recovery import pending, publication_hook, run_children
from tests.test_package_import import codes, manual, state
from tests.test_package_planning import PROFILE


@pytest.fixture
def req(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ImportRequest:
    monkeypatch.setattr(DECODER, lambda *args, **kw: subprocess.CompletedProcess([], 0))
    inbox = tmp_path / "transport/inbox"
    inbox.mkdir(parents=True)
    return ImportRequest(
        archive=_zip(inbox, _files()),
        profile=PROFILE,
        policy=POLICY,
        workspace_root=tmp_path / "episodes",
    )


def first(req: ImportRequest) -> Path:
    assert import_package(req).status == "IMPORTED"
    return req.workspace_root / "sample"


@pytest.mark.parametrize("error", [errno.EIO, errno.EACCES])
@pytest.mark.parametrize(
    "name",
    [
        "workspace.json",
        "brief.json",
        "profile.json",
        "manifest.json",
        receipt.RECEIPT,
        receipt.SCRIPT,
        receipt.POLICY,
        "artifacts/source/script.json",
    ],
)
def test_io(req: ImportRequest, error: int, name: str) -> None:
    folder = first(req)
    before = state(folder)
    original = io.open

    def fail(path: Path, *args: object, **kwargs: object) -> object:
        if path == folder / name:
            raise OSError(error, "private")
        return DEFAULT

    with patch.object(io, "open", side_effect=fail, wraps=original):
        result = import_package(req)
        assert (
            result.status,
            result.publication_state,
            result.destination_state,
            result.recovery_action,
            result.retryable,
        ) == ("FAILED", "NOT_PUBLISHED", "PRESENT", "RECONCILE", False)
        assert "io_error" in {
            f.status for f in verify(req.workspace_root, "sample").findings
        }
    assert state(folder) == before
    assert import_package(req).status == "ALREADY_IMPORTED"


def add(req: ImportRequest, dest: str, stream: bool, key: str = "audio") -> None:
    root = req.workspace_root
    if stream:
        ref = ArtifactReference(
            schema_version="1.0",
            artifact_id=key,
            kind=key,
            relative_path=dest,
            media_type="audio/mpeg",
            sha256=sha256(b"abc").hexdigest(),
            size_bytes=3,
        )
        register_stream(root, "sample", BytesIO(b"abc"), ref)
    else:
        register(
            root,
            "sample",
            PROFILE,
            artifact_id=key,
            kind=key,
            destination=dest,
            media_type="audio/mpeg",
        )


@pytest.mark.parametrize("stream", [True, False])
@pytest.mark.parametrize(
    "dest",
    [
        "Scripts/audio.mp3",
        "scripts/import-script.json/sub/file",
        "source/new/file",
        "scripts/import-script.json",
        "IMPORT/receipt.json",
        "Disk/file",
        "K/file",
    ],
)
def test_collision(req: ImportRequest, stream: bool, dest: str) -> None:
    folder = first(req)
    for name in ["disk", "K"]:
        (folder / "artifacts" / name).mkdir(mode=0o700)
    before = state(folder)
    with pytest.raises(StorageError):
        add(req, "artifacts/" + dest, stream)
    assert state(folder) == before
    assert verify(req.workspace_root, "sample").ok
    assert receipt.verify_workspace(req.workspace_root, "sample").ok
    assert import_package(req).status == "ALREADY_IMPORTED"


@pytest.mark.parametrize("mask", [0o022, 0o002, 0o077])
def test_mask(req: ImportRequest, mask: int) -> None:
    def worker() -> None:
        os.umask(mask)
        root = req.workspace_root

        def inspect(src: int, dst: int) -> None:
            private = Path(os.readlink(f"/proc/self/fd/{src}"))
            assert private.stat().st_mode & 0o777 == 0o700
            for path in (private / "owner.json", private / "source.zip", pending(req)):
                assert path.stat().st_mode & 0o777 == 0o600

        with patch.object(fs, "rename_exclusive", publication_hook(inspect)):
            folder = first(req)
        _, brief, profile = read_editorial(folder)
        initialize(root / "nested/ordinary", brief, profile)
        add(req, "artifacts/a/b/file", False)
        add(req, "artifacts/c/d/file", True, "stream")
        assert import_script(root, "sample", folder / receipt.SCRIPT, "second")[1]
        assert receipt.verify_workspace(root, "sample").ok
        assert import_package(req).status == "ALREADY_IMPORTED"
        assert not list((root / ".transactions").iterdir())
        for path in [root, *root.rglob("*")]:
            assert path.stat().st_mode & 0o777 == (0o700 if path.is_dir() else 0o600), (
                path
            )

    run_children(worker)


@pytest.mark.parametrize(
    "rel",
    ["transport", "transport/inbox", "transport/inbox/new", "transport/inbox/existing"],
)
def test_overlap(req: ImportRequest, tmp_path: Path, rel: str) -> None:
    (req.archive.parent / "existing").mkdir()
    before = state(tmp_path)
    result = import_package(req.model_copy(update={"workspace_root": tmp_path / rel}))
    assert result.status == "BLOCKED" and "ROOT_OVERLAP" in codes(result)
    assert state(tmp_path) == before


@pytest.mark.parametrize("change", ["size", "hash", "editorial", "spurious"])
def test_evidence(req: ImportRequest, change: str) -> None:
    first(req)
    result = import_package(req)
    data = result.model_dump(mode="json", by_alias=True)
    prior = data["storedProvenance"]
    if change == "size":
        prior["archiveBytes"] += 1
    if change == "hash":
        prior["archiveSha256"] = "0" * 64
    if change == "editorial":
        prior["editorial"]["policyId"] = "other"
    if change == "spurious":
        data["findings"].append(
            dict(code="ARCHIVE_REPACKAGED", severity="WARNING", message="wrong")
        )

    with pytest.raises(ValidationError):
        ImportResult.model_validate_json(json.dumps(data))


def cli(
    req: ImportRequest, exit_code: int = 1, extra: tuple[str, ...] = ()
) -> ImportResult:
    response = CliRunner().invoke(
        app,
        [
            "package",
            "import",
            str(req.archive),
            "--profile",
            str(req.profile),
            "--policy",
            str(req.policy),
            "--root",
            str(req.workspace_root),
            "--json",
            *extra,
        ],
    )
    assert (
        response.exit_code == exit_code
        and response.stdout
        and "private" not in response.stdout
    )
    return ImportResult.model_validate_json(response.stdout)


@pytest.mark.parametrize(
    "key,code",
    [
        ("archive", "ARCHIVE_UNREADABLE"),
        ("profile", "PROFILE_INVALID"),
        ("policy", "POLICY_INVALID"),
    ],
)
def test_access(req: ImportRequest, key: str, code: str) -> None:
    original = os.open
    path: Path = getattr(req, key)

    def fail(
        name: str, flags: int, mode: int = 0o777, *, dir_fd: int | None = None
    ) -> int:
        if name == path.name:
            raise PermissionError(errno.EACCES, "private")
        return original(name, flags, mode, dir_fd=dir_fd)

    with patch.object(os, "open", fail):
        result = cli(req)
    assert result.status == "BLOCKED" and code in codes(result)


@pytest.mark.parametrize(
    "error",
    [
        subprocess.SubprocessError("private"),
        OSError(errno.EIO, "private"),
        PermissionError(errno.EACCES, "private"),
    ],
)
def test_decoder(req: ImportRequest, error: Exception) -> None:
    with patch(DECODER, side_effect=error):
        result = cli(req)
    assert result.status == "FAILED" and "DECODER_FAILURE" in codes(result)
    assert not (req.workspace_root / "sample").exists()


def test_owner(req: ImportRequest) -> None:
    with patch.object(
        importer, "write_record", side_effect=OSError(errno.ENOSPC, "private")
    ):
        result = import_package(req)
    assert result.status == "FAILED" and {"STORAGE_FULL", "CLEANUP_PENDING"} <= codes(
        result
    )
    assert len(list((req.workspace_root / ".transactions").iterdir())) == 1


@pytest.mark.parametrize("after", [False, True])
def test_early(req: ImportRequest, after: bool) -> None:
    def fail(src: int, dst: int) -> None:
        raise OSError(errno.EIO, "unknown")

    with patch.object(fs, "rename_exclusive", publication_hook(fail, after)):
        assert import_package(req).publication_state == "UNKNOWN"
    marker = pending(req)
    before = marker.read_bytes()
    with (
        fs.writer(req.workspace_root, "sample", reconcile=True),
        patch.object(fs, "LOCK_TIMEOUT", 0.01),
    ):
        result = import_package(req)
        assert not result.retryable and result.recovery_action == "RECONCILE"
        assert marker.read_bytes() == before
    with patch.object(
        receipt, "materialize", side_effect=OSError(errno.ENOSPC, "full")
    ) as make:
        result = import_package(
            manual(req).model_copy(update={"objective": "different"})
        )
        make.assert_not_called()
    assert "PUBLICATION_RECONCILED" in codes(result) and not marker.exists()
    assert result.status == ("CONFLICT" if after else "FAILED")
    assert result.retryable != after


def test_transport_override(req: ImportRequest, tmp_path: Path) -> None:
    transport = req.archive.parent.parent
    extra = ("--transport-root", str(transport))
    for path in [transport / "archive", transport / "existing"]:
        if path.name == "existing":
            path.mkdir()
        before = state(transport)
        assert "ROOT_OVERLAP" in codes(
            cli(req.model_copy(update={"workspace_root": path}), extra=extra)
        )
        assert state(transport) == before
    assert "TRANSPORT_ROOT_INVALID" in codes(
        cli(req, extra=("--transport-root", str(PROFILE.parent)))
    )
    assert cli(req, 0, extra).status == "IMPORTED"


def test_unsafe_ancestors(req: ImportRequest, tmp_path: Path) -> None:
    unsafe = tmp_path / "shared"
    unsafe.mkdir()
    unsafe.chmod(0o777)
    alias = tmp_path / "alias"
    alias.symlink_to(req.archive.parent, target_is_directory=True)
    for parent in (unsafe, alias):
        root = parent / "child"
        assert (
            import_package(req.model_copy(update={"workspace_root": root})).status
            == "FAILED"
        )
        assert not root.exists()


@pytest.mark.parametrize(
    "name,number,code",
    [
        ("episodes", errno.EACCES, "DESTINATION_ACCESS"),
        ("source.zip", errno.ENOSPC, "STORAGE_FULL"),
        ("source.zip", errno.EACCES, "DESTINATION_ACCESS"),
        ("source.zip", errno.EIO, "SNAPSHOT_CAPTURE_FAILED"),
    ],
)
def test_destination_errors(
    req: ImportRequest, name: str, number: int, code: str
) -> None:
    original = os.open

    def fail(
        path: str, flags: int, mode: int = 0o777, *, dir_fd: int | None = None
    ) -> int:
        if path == name:
            raise OSError(number, "private")
        return original(path, flags, mode, dir_fd=dir_fd)

    with patch.object(os, "open", fail):
        result = cli(req)
    assert result.status == "FAILED" and code in codes(result)
    assert not (req.workspace_root / "sample").exists()


@pytest.mark.parametrize(
    "point",
    [
        "allocate",
        "create",
        "lease",
        "owner",
        "parent",
        "file",
        "flush",
        "close",
        "write",
        "link",
        "replace",
    ],
)
def test_private_failures(req: ImportRequest, point: str) -> None:

    root = req.workspace_root
    base = root / ".transactions"
    raw = req.archive.read_bytes()
    original_sync = os.fsync
    original_open = os.fdopen

    def sync(fd: int) -> None:
        path = Path(os.readlink(f"/proc/self/fd/{fd}"))
        if (
            (point == "owner" and path.name == "owner.json")
            or (point == "parent" and path == base and list(base.iterdir()))
            or (point == "file" and path.name == "source.zip")
        ):
            raise OSError(errno.ENOSPC, "private")
        original_sync(fd)

    def owner_file(fd: int, mode: str) -> object:
        stream = original_open(fd, mode)
        if Path(os.readlink(f"/proc/self/fd/{fd}")).name != "owner.json":
            return stream
        proxy = MagicMock(wraps=stream)
        proxy.__enter__.return_value = proxy

        def close(*args: object) -> None:
            stream.close()
            if point == "close":
                raise OSError(errno.ENOSPC, "private")

        proxy.__exit__.side_effect = close
        if point != "close":
            getattr(proxy, point).side_effect = OSError(errno.ENOSPC, "private")
        return proxy

    with ExitStack() as stack:
        if point in ("owner", "parent", "file"):
            stack.enter_context(patch.object(os, "fsync", sync))
        elif point in ("write", "flush", "close"):
            stack.enter_context(patch.object(os, "fdopen", owner_file))
        elif point in ("allocate", "create"):

            def refuse(name: str, *args: object, **kwargs: object) -> object:
                if (
                    point == "allocate" and isinstance(name, str) and len(name) == 32
                ) or (point == "create" and name == "owner.json"):
                    raise OSError(errno.ENOSPC, "private")
                return DEFAULT

            stack.enter_context(
                patch.object(os, "open", side_effect=refuse, wraps=os.open)
            )
        elif point == "lease":
            stack.enter_context(
                patch.object(
                    fs, "acquire", side_effect=PermissionError(errno.EACCES, "private")
                )
            )
        else:
            stack.enter_context(
                patch.object(
                    Path,
                    "hardlink_to" if point == "link" else "replace",
                    side_effect=OSError(errno.ENOSPC, "private"),
                )
            )
        result = import_package(req)
    assert result.status == "FAILED" and result.publication_state == "NOT_PUBLISHED"
    assert req.archive.read_bytes() == raw and not (root / "sample").exists()
    if point in ("link", "replace", "file"):
        assert not list(base.iterdir())
    else:
        assert len(list(base.iterdir())) == 1
        assert {
            "CLEANUP_PENDING",
            "DESTINATION_ACCESS" if point == "lease" else "STORAGE_FULL",
        } <= codes(result)


def test_unlink_sync(req: ImportRequest) -> None:
    marker = pending(req)
    removed = False
    original = os.unlink
    sync = os.fsync

    def unlink(name: str, *, dir_fd: int | None = None) -> None:
        nonlocal removed
        original(name, dir_fd=dir_fd)
        if name == marker.name:
            removed = True

    def fail(fd: int) -> None:
        if removed and os.path.samefile(fd, marker.parent):
            raise OSError(errno.EIO, "private")
        sync(fd)

    with patch.object(os, "unlink", unlink), patch.object(os, "fsync", fail):
        result = import_package(req)
    assert removed and not marker.exists()
    assert (
        result.status,
        result.publication_state,
        result.destination_state,
        result.recovery_action,
    ) == ("FAILED", "PUBLISHED", "VERIFIED", "RECONCILE")
    folder = req.workspace_root / "sample"
    before = state(folder)
    assert import_package(req).status == "ALREADY_IMPORTED"
    assert state(folder) == before


def test_preservation(req: ImportRequest) -> None:
    folder = first(req)
    report = folder / "reports/report.txt"
    report.write_text("saved")
    for key in ("narration", "transcription", "render"):
        add(req, "artifacts/" + key + "/out", False, key)
    before = state(folder)
    assert import_package(req).status == "ALREADY_IMPORTED"
    assert (
        import_package(manual(req).model_copy(update={"objective": "other"})).status
        == "CONFLICT"
    )
    with patch(DECODER, side_effect=subprocess.SubprocessError()):
        assert import_package(req).status == "FAILED"
    assert state(folder) == before


def test_reader(req: ImportRequest) -> None:

    ctx = multiprocessing.get_context("fork")
    ready = ctx.Event()
    absent = ctx.Event()
    visible = ctx.Event()
    folder = req.workspace_root / "sample"

    def reader() -> None:
        assert ready.wait(12)
        assert not folder.exists()
        absent.set()

        end = monotonic() + 12
        while not folder.exists():
            assert monotonic() < end
        assert receipt.verify_import(folder).receipt.episode_id == "sample"
        visible.set()

    def publish() -> None:
        def pause(src: int, dst: int) -> None:
            ready.set()
            assert absent.wait(12)

        with patch.object(fs, "rename_exclusive", publication_hook(pause)):
            assert import_package(req).status == "IMPORTED"
        assert visible.wait(12)

    run_children(reader, publish)


@pytest.mark.parametrize("ordinary_first", [True, False])
def test_initialize_race(req: ImportRequest, ordinary_first: bool) -> None:

    ctx = multiprocessing.get_context("fork")
    prepared = ctx.Event()
    done = ctx.Event()
    root = req.workspace_root
    folder = root / "sample"

    plan = plan_package(req.archive, profile=req.profile, policy=req.policy)

    original = Path.rename

    def wait(path: Path, target: Path) -> Path:
        result = original(path, target)
        prepared.set()
        assert done.wait(12)
        return result

    def ordinary() -> None:
        data = plan.normalized
        assert data and data.brief
        if ordinary_first:
            assert prepared.wait(12)
            initialize(root, data.brief, data.profile)
            done.set()
        else:
            with patch.object(Path, "rename", wait), pytest.raises(StorageError):
                initialize(root, data.brief, data.profile)

    def publish() -> None:
        if ordinary_first:
            with patch.object(Path, "rename", wait):
                assert import_package(req).status == "CONFLICT"
        else:
            assert prepared.wait(12)
            assert import_package(req).status == "IMPORTED"
            done.set()

    run_children(ordinary, publish)
    assert verify(root, "sample").ok
    assert (folder / receipt.RECEIPT).exists() != ordinary_first
    assert import_package(req).status == (
        "CONFLICT" if ordinary_first else "ALREADY_IMPORTED"
    )


@pytest.mark.parametrize("code,exit_code", [(0, 0), (1, 1), (-9, 1)])
def test_decoder_return(req: ImportRequest, code: int, exit_code: int) -> None:
    with patch(DECODER, return_value=subprocess.CompletedProcess([], code)):
        result = cli(req, exit_code)
    assert result.status == {0: "IMPORTED", 1: "BLOCKED", -9: "FAILED"}[code]


@pytest.mark.parametrize(
    "error", [FileNotFoundError(), subprocess.TimeoutExpired("ffmpeg", 1)]
)
def test_decoder_review(req: ImportRequest, error: Exception) -> None:
    with patch(DECODER, side_effect=error):
        assert cli(req, 3).status == "REVIEW"
    assert not (req.workspace_root / "sample").exists()


def test_missing_archive(req: ImportRequest) -> None:
    req.archive.unlink()
    result = cli(req)
    assert result.status == "BLOCKED" and "ARCHIVE_UNREADABLE" in codes(result)


def test_pending_timeout_process(req: ImportRequest) -> None:
    ctx = multiprocessing.get_context("fork")
    ready = ctx.Event()
    release = ctx.Event()

    def writer() -> None:
        def pause(src: int, dst: int) -> None:
            ready.set()
            assert release.wait(12)

        with patch.object(fs, "rename_exclusive", publication_hook(pause)):
            assert import_package(req).status == "IMPORTED"

    def contender() -> None:
        assert ready.wait(12)
        with patch.object(fs, "LOCK_TIMEOUT", 0.05):
            result = import_package(req)
        assert result.status == "FAILED" and result.recovery_action == "RECONCILE"
        assert not result.retryable and pending(req).exists()
        release.set()

    run_children(writer, contender)
    assert import_package(req).status == "ALREADY_IMPORTED"


@pytest.mark.parametrize(
    "name",
    [receipt.RECEIPT, receipt.SCRIPT, receipt.POLICY, "artifacts/source/script.json"],
)
def test_deep_read(req: ImportRequest, name: str) -> None:
    folder = first(req)
    before = state(folder)
    original = os.fdopen

    def fail(fd: int, mode: str) -> object:
        stream = original(fd, mode)
        if mode != "rb" or not os.path.samefile(fd, folder / name):
            return stream
        proxy = MagicMock(wraps=stream)
        proxy.__enter__.return_value = proxy
        proxy.__exit__.side_effect = stream.__exit__
        proxy.read.side_effect = OSError(errno.EIO, "private")
        return proxy

    with patch.object(os, "fdopen", fail):
        assert verify(req.workspace_root, "sample").ok
        result = import_package(req)
    assert (result.status, result.destination_state, result.recovery_action) == (
        "FAILED",
        "PRESENT",
        "RECONCILE",
    )
    assert state(folder) == before
    assert import_package(req).status == "ALREADY_IMPORTED"


def test_unchecked(req: ImportRequest) -> None:
    folder = first(req)
    original = os.stat

    def fail(name: object, *args: object, **kwargs: object) -> object:
        if name == "sample" and kwargs.get("dir_fd") is not None:
            raise OSError(errno.EIO, "private")
        return DEFAULT

    before = state(folder)
    with patch.object(os, "stat", side_effect=fail, wraps=original):
        result = import_package(req)
    assert (result.status, result.destination_state, result.recovery_action) == (
        "FAILED",
        "UNCHECKED",
        "RECONCILE",
    )
    assert state(folder) == before


@pytest.mark.parametrize("case", ["publish", "reuse", "archive", "editorial", "both"])
def test_lock_release(req: ImportRequest, case: str) -> None:
    folder = req.workspace_root / "sample"
    stored = None
    extra: tuple[str, ...] = ()
    expected: set[str] = set()
    if case != "publish":
        stored = cli(req, 0).incoming_provenance
    if case in ("archive", "both"):
        _zip(req.archive.parent, _files(), ZIP_DEFLATED)
        expected.add("ARCHIVE_REPACKAGED")
    if case in ("editorial", "both"):
        extra = ("--audience", str(manual(req).audience))
        expected.add("EDITORIAL_PROVENANCE_CHANGED")
    before = state(folder)
    raw = req.archive.read_bytes()
    close = os.close
    lock = req.workspace_root / ".locks/sample.lock"

    def fail_after_close(fd: int) -> None:
        target = folder.exists() and Path(f"/proc/self/fd/{fd}").readlink() == lock
        close(fd)
        if target:
            raise OSError(errno.EIO, "private")

    with patch.object(os, "close", fail_after_close):
        result = cli(req, 1, extra)
    assert result.status == "FAILED" and "LOCK_RELEASE_FAILED" in codes(result)
    assert result.destination_state == "VERIFIED"
    assert result.publication_state == (
        "PUBLISHED" if case == "publish" else "NOT_PUBLISHED"
    )
    assert result.recovery_action == "RECONCILE" and not result.retryable
    assert result.stored_provenance == stored and result.incoming_provenance
    assert not pending(req).exists()
    if case == "publish":
        before = state(folder)
    again = cli(req, 0, extra)
    assert again.status == "ALREADY_IMPORTED"
    assert again.incoming_provenance == result.incoming_provenance
    assert codes(result) - {"LOCK_RELEASE_FAILED"} == codes(again) - expected
    assert (
        codes(again) & {"ARCHIVE_REPACKAGED", "EDITORIAL_PROVENANCE_CHANGED"}
        == expected
    )
    assert state(folder) == before and req.archive.read_bytes() == raw
    assert not list((req.workspace_root / ".transactions").iterdir())


@pytest.mark.parametrize("point", ["token", "full", "collision", "uncertain", "stat"])
def test_private_mkdir(req: ImportRequest, point: str) -> None:
    folder = first(req)
    before = state(folder)
    raw = req.archive.read_bytes()
    base = req.workspace_root / ".transactions"
    token = "a" * 32
    foreign = base / (token if point == "collision" else "unrelated")
    foreign.mkdir()
    (foreign / "keep").write_bytes(b"untouched")
    untouched = state(foreign)
    with ExitStack() as stack:
        generate = stack.enter_context(patch("secrets.token_hex", return_value=token))
        if point == "token":
            generate.side_effect = OSError(errno.EIO, "private")
        if point in ("full", "uncertain", "stat"):
            operation = "stat" if point == "stat" else "mkdir"

            def fail(name: object, *args: object, **kwargs: object) -> object:
                if name == token:
                    raise OSError(
                        errno.EIO if point == "uncertain" else errno.ENOSPC, "private"
                    )
                return DEFAULT

            stack.enter_context(
                patch.object(
                    os, operation, side_effect=fail, wraps=getattr(os, operation)
                )
            )
        with patch.object(importer, "cleanup") as cleanup:
            result = import_package(req)
            cleanup.assert_not_called()
    assert result.status == "FAILED" and result.publication_state == "NOT_PUBLISHED"
    assert (
        "STORAGE_FULL" if point in ("full", "stat") else "OWNER_SETUP_FAILED"
    ) in codes(result)
    assert ("CLEANUP_PENDING" in codes(result)) == (point in ("uncertain", "stat"))
    assert (base / token).exists() == (point in ("stat", "collision"))
    assert state(foreign) == untouched and state(folder) == before
    assert req.archive.read_bytes() == raw


def test_reuse_cleanup_warning(req: ImportRequest) -> None:
    folder = first(req)
    before = state(folder)
    with patch.object(importer, "cleanup", side_effect=OSError(errno.EIO, "raw-error")):
        result = import_package(manual(req))
    payload = result.model_dump_json(by_alias=True)
    assert "raw-error" not in payload
    assert ImportResult.model_validate_json(payload) == result
    assert result.status == "ALREADY_IMPORTED"
    assert {"CLEANUP_PENDING", "EDITORIAL_PROVENANCE_CHANGED"} <= codes(result)
    assert state(folder) == before
    assert len(list((req.workspace_root / ".transactions").iterdir())) == 1
