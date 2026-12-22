"""Linux fault boundaries. Only disposable synthetic inputs and child processes."""

import errno
import json
import multiprocessing
import os
import subprocess
from collections.abc import Callable
from pathlib import Path
from unittest.mock import patch

import pytest

from content_engine.creative_packages import (
    ImportPlan,
    ImportRequest,
    ImportResult,
    import_package,
    importer,
    receipt,
    transaction,
)
from content_engine.domain import ArtifactReference, EditorialPolicy
from content_engine.domain.common import Contract
from content_engine.script_generation.service import import_script
from content_engine.storage import linux as fs
from content_engine.storage.artifacts import register
from content_engine.storage.paths import StorageError, canonical_json
from content_engine.storage.workspace import initialize, read_editorial, read_manifest
from tests.test_creative_packages import DECODER, _files, _zip
from tests.test_editorial_policy import POLICY
from tests.test_package_import import codes, manual, state
from tests.test_package_planning import PROFILE


@pytest.fixture
def req(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ImportRequest:
    monkeypatch.setattr(
        DECODER, lambda *args, **kwargs: subprocess.CompletedProcess([], 0)
    )
    (tmp_path / "inbox").mkdir()
    return ImportRequest(
        archive=_zip(tmp_path / "inbox", _files()),
        profile=PROFILE,
        policy=POLICY,
        workspace_root=tmp_path / "root",
    )


def pending(req: ImportRequest) -> Path:
    return req.workspace_root / ".locks/sample.pending"


def publication_hook(
    action: Callable[[int, int], None], after: bool = False
) -> Callable[[int, str, int, str], None]:
    original = fs.rename_exclusive

    def hooked(src: int, old: str, dst: int, new: str) -> None:
        if old == "sample" and not after:
            action(src, dst)
        original(src, old, dst, new)
        if old == "sample" and after:
            action(src, dst)

    return hooked


def run_children(*tasks: Callable[[], None], expected: int = 0) -> None:
    """Use fork for inherited synthetic decoder and plain OS synchronization."""
    ctx = multiprocessing.get_context("fork")
    children = [ctx.Process(target=t) for t in tasks]
    try:
        for child in children:
            child.start()
        for child in children:
            child.join(timeout=20)
            assert child.exitcode == expected
    finally:
        for child in children:
            if child.is_alive():
                child.kill()
                child.join()


def recover(req: ImportRequest) -> ImportResult:
    output = req.workspace_root.parent / "response"

    def worker() -> None:
        output.write_text(import_package(req).model_dump_json(by_alias=True))

    run_children(worker)
    return ImportResult.model_validate_json(output.read_bytes())


@pytest.mark.parametrize("divergent", [False, True])
def test_concurrent_import(req: ImportRequest, tmp_path: Path, divergent: bool) -> None:
    ctx = multiprocessing.get_context("fork")
    barrier = ctx.Barrier(2, timeout=12)
    original = receipt.materialize

    def task(item: ImportRequest, output: Path) -> Callable[[], None]:
        def worker() -> None:
            with patch.object(receipt, "materialize", wraps=original) as mock:
                # Both attempts observed absence before entering materialization.
                def stage(
                    root: Path, plan: ImportPlan, policy: EditorialPolicy | None
                ) -> ArtifactReference:
                    ref = original(root, plan, policy)
                    barrier.wait()
                    return ref

                mock.side_effect = stage
                output.write_text(import_package(item).model_dump_json())

        return worker

    other = (
        manual(req).model_copy(update={"objective": "changed"}) if divergent else req
    )
    run_children(task(req, tmp_path / "a"), task(other, tmp_path / "b"))
    results = [
        ImportResult.model_validate_json((tmp_path / n).read_bytes())
        for n in ("a", "b")
    ]
    assert {x.status for x in results} == {
        "IMPORTED",
        "CONFLICT" if divergent else "ALREADY_IMPORTED",
    }
    assert sum(x.publication_state == "PUBLISHED" for x in results) == 1
    receipt.verify_import(req.workspace_root / "sample")
    assert not pending(req).exists() and not list(
        (req.workspace_root / ".transactions").iterdir()
    )


def test_concurrent_writers(req: ImportRequest) -> None:
    assert import_package(req).status == "IMPORTED"
    root = req.workspace_root
    script = root / "sample" / receipt.SCRIPT
    barrier = multiprocessing.get_context("fork").Barrier(2, timeout=10)

    def artifact() -> None:
        barrier.wait()
        register(
            root,
            "sample",
            script,
            artifact_id="extra",
            kind="data",
            destination="artifacts/data/extra.json",
            media_type="application/json",
        )

    def manual_script() -> None:
        barrier.wait()
        _, ref = import_script(root, "sample", script, "new-script")
        assert ref

    run_children(artifact, manual_script)
    assert {
        e.reference.artifact_id for e in read_manifest(root / "sample").entries[-2:]
    } == {"new-script", "extra"}
    assert import_package(req).status == "ALREADY_IMPORTED"


def test_lock_timeout(req: ImportRequest) -> None:
    root = req.workspace_root
    assert import_package(req).status == "IMPORTED"
    ctx = multiprocessing.get_context("fork")
    held = ctx.Event()
    release = ctx.Event()

    def holder() -> None:
        with fs.writer(root, "sample"):
            held.set()
            assert release.wait(12)

    child = ctx.Process(target=holder)
    child.start()
    try:
        assert held.wait(10)
        with patch.object(fs, "LOCK_TIMEOUT", 0.02):
            result = import_package(req)
            assert "IMPORT_BUSY" in codes(result) and result.retryable
            with pytest.raises(fs.Busy):
                import_script(root, "sample", root / "sample" / receipt.SCRIPT, "late")
            with pytest.raises(fs.Busy):
                register(
                    root,
                    "sample",
                    req.profile,
                    artifact_id="late",
                    kind="data",
                    destination="artifacts/test",
                    media_type="application/json",
                )
    finally:
        release.set()
        child.join(15)
        if child.is_alive():
            child.kill()
            child.join()
    assert child.exitcode == 0


@pytest.mark.parametrize("after", [False, True])
def test_interruption(req: ImportRequest, after: bool) -> None:
    def die(src: int, dst: int) -> None:
        os._exit(73)

    def worker() -> None:
        with patch.object(fs, "rename_exclusive", publication_hook(die, after)):
            import_package(req)

    run_children(worker, expected=73)
    root = req.workspace_root
    assert pending(req).is_file() and (root / "sample").exists() == after
    result = recover(req)
    assert "PUBLICATION_RECONCILED" in codes(result)
    assert result.publication_state == "NOT_PUBLISHED"
    assert not pending(req).exists()
    if after:
        assert result.status == "ALREADY_IMPORTED"
    else:
        assert result.status == "FAILED" and result.retryable
        assert not (root / "sample").exists()
        assert recover(req).status == "IMPORTED"
    receipt.verify_import(root / "sample")


@pytest.mark.parametrize("after", [False, True])
def test_uncertain(req: ImportRequest, after: bool) -> None:
    def fail(src: int, dst: int) -> None:
        raise OSError(errno.EIO, "unknown")

    with patch.object(fs, "rename_exclusive", publication_hook(fail, after)):
        result = import_package(req)
    assert result.status == "FAILED" and result.publication_state == "UNKNOWN"
    assert not result.retryable and result.recovery_action == "RECONCILE"
    assert pending(req).exists()
    other = manual(req).model_copy(update={"audience": "Changed"})
    result = recover(other)
    assert result.status == ("CONFLICT" if after else "FAILED")
    assert not pending(req).exists()


@pytest.mark.parametrize("point", ["_sync_parents", "_match", "_clear"])
def test_post_commit(req: ImportRequest, point: str) -> None:
    with patch.object(importer, point, side_effect=OSError(errno.EIO, "failure")):
        result = import_package(req)
    assert result.status == "FAILED" and result.publication_state == "PUBLISHED"
    assert not result.retryable and result.recovery_action == "RECONCILE"
    assert pending(req).exists()
    before = state(req.workspace_root / "sample")
    assert recover(req).status == "ALREADY_IMPORTED"
    assert before == state(req.workspace_root / "sample")


@pytest.mark.parametrize("code", [errno.ENOSPC, errno.EXDEV, errno.EACCES])
def test_precommit_failure(req: ImportRequest, code: int) -> None:
    def fail(src: int, dst: int) -> None:
        raise OSError(code, "failure")

    with patch.object(fs, "rename_exclusive", publication_hook(fail)):
        result = import_package(req)
    assert result.status == "FAILED" and result.publication_state == "NOT_PUBLISHED"
    assert not pending(req).exists() and not (req.workspace_root / "sample").exists()
    assert import_package(req).status == "IMPORTED"


@pytest.mark.parametrize("point", ["creation", "sync", "corrupt"])
def test_marker_failure(req: ImportRequest, point: str) -> None:
    original = transaction.write_record

    def fail(
        fd: int, name: str, record: transaction.Owner | transaction.Pending
    ) -> None:
        if name.endswith(".pending"):
            if point == "sync":
                with patch.object(os, "fsync", side_effect=OSError(errno.EIO, "sync")):
                    original(fd, name, record)
            if point == "corrupt":
                pending(req).write_bytes(b"{")
            raise OSError(errno.ENOSPC, "no space")
        original(fd, name, record)

    with patch.object(importer, "write_record", side_effect=fail):
        result = import_package(req)
    assert result.status == "FAILED" and result.publication_state == "NOT_PUBLISHED"
    assert result.recovery_action == "RECONCILE"
    assert not (req.workspace_root / "sample").exists()
    if point == "corrupt":
        assert recover(req).recovery_action == "RECONCILE"
        assert pending(req).read_bytes() == b"{"
    if point == "sync":
        assert recover(req).retryable


def test_malicious_marker(req: ImportRequest, tmp_path: Path) -> None:
    with patch.object(importer, "_sync_parents", side_effect=OSError()):
        assert import_package(req).publication_state == "PUBLISHED"
    foreign = tmp_path / "foreign"
    foreign.mkdir()
    (foreign / "keep").write_bytes(b"mine")
    marker = json.loads(pending(req).read_bytes())
    marker["owner"]["token"] = "../../foreign"
    pending(req).write_text(json.dumps(marker))
    before = state(req.workspace_root / "sample")
    assert recover(req).recovery_action == "RECONCILE"
    assert pending(req).exists() and (foreign / "keep").read_bytes() == b"mine"
    assert state(req.workspace_root / "sample") == before
    with pytest.raises(StorageError):
        import_script(
            req.workspace_root,
            "sample",
            req.workspace_root / "sample" / receipt.SCRIPT,
            "blocked",
        )
    _, brief, profile = read_editorial(req.workspace_root / "sample")
    (req.workspace_root / ".locks/other.pending").touch()
    with pytest.raises(StorageError):
        initialize(req.workspace_root, brief, profile, "other")


def test_destination_race(req: ImportRequest) -> None:
    def occupy(src: int, dst: int) -> None:
        os.mkdir("sample", dir_fd=dst)

    with patch.object(fs, "rename_exclusive", publication_hook(occupy)):
        result = import_package(req)
    assert result.status == "CONFLICT"
    assert not list((req.workspace_root / "sample").iterdir())
    assert import_package(req).status == "CONFLICT"


def test_capability_failure(req: ImportRequest) -> None:
    with patch.object(
        fs, "rename_exclusive", side_effect=fs.Unsupported("unsupported")
    ):
        result = import_package(req)
    assert result.status == "BLOCKED" and "STORAGE_UNSUPPORTED" in codes(result)
    assert not (req.workspace_root / "sample").exists()


def test_cleanup_warning(req: ImportRequest) -> None:
    with patch.object(importer, "cleanup", side_effect=OSError()):
        result = import_package(req)
    assert result.status == "IMPORTED" and "CLEANUP_PENDING" in codes(result)
    assert import_package(req).status == "ALREADY_IMPORTED"


def test_receipt_failure(req: ImportRequest) -> None:
    # Policy and script succeed, then receipt registration fails.
    original = register

    def fail_receipt(
        root: Path,
        workspace_id: str,
        source: Contract,
        *,
        artifact_id: str,
        kind: str,
        destination: str,
        media_type: str,
        input_ids: tuple[str, ...] = (),
    ) -> ArtifactReference:
        if artifact_id == "import-receipt":
            raise OSError(errno.ENOSPC, "no space")
        return original(
            root,
            workspace_id,
            source,
            artifact_id=artifact_id,
            kind=kind,
            destination=destination,
            media_type=media_type,
            input_ids=input_ids,
        )

    with patch.object(receipt, "register", side_effect=fail_receipt):
        result = import_package(req)
    assert result.status == "FAILED" and "STORAGE_FULL" in codes(result)
    assert not (req.workspace_root / "sample").exists()


def test_inconclusive(req: ImportRequest) -> None:
    assert import_package(req).status == "IMPORTED"
    with patch.object(receipt, "verify_import", side_effect=PermissionError()):
        result = import_package(req)
    assert result.status == "FAILED" and result.recovery_action == "RECONCILE"


def test_owner_cleanup(req: ImportRequest) -> None:
    original = transaction.cleanup

    def foreign(
        parent: int, fd: int, owner: transaction.Owner, allowed: set[str]
    ) -> None:
        extra = req.workspace_root / ".transactions" / owner.token / "foreign"
        extra.write_bytes(b"unrelated")
        original(parent, fd, owner, allowed)

    with patch.object(importer, "cleanup", side_effect=foreign):
        result = import_package(req)
    assert "CLEANUP_PENDING" in codes(result)
    assert (
        next((req.workspace_root / ".transactions").glob("*/foreign")).read_bytes()
        == b"unrelated"
    )


def test_recovery_concurrent(req: ImportRequest, tmp_path: Path) -> None:
    with patch.object(importer, "_sync_parents", side_effect=OSError()):
        assert import_package(req).publication_state == "PUBLISHED"
    origin = state(req.workspace_root / "sample")
    barrier = multiprocessing.get_context("fork").Barrier(2, timeout=10)

    def task(name: str) -> Callable[[], None]:
        def attempt() -> None:
            barrier.wait()
            (tmp_path / name).write_text(import_package(req).model_dump_json())

        return attempt

    run_children(task("one"), task("two"))
    results = [
        ImportResult.model_validate_json((tmp_path / key).read_bytes())
        for key in ("one", "two")
    ]
    assert all(r.status == "ALREADY_IMPORTED" for r in results)
    assert sum("PUBLICATION_RECONCILED" in codes(r) for r in results) == 1
    assert origin == state(req.workspace_root / "sample")


def test_substitution(req: ImportRequest, tmp_path: Path) -> None:
    original = transaction.write_record

    def swap(fd: int, name: str, item: Contract) -> None:
        original(fd, name, item)
        if name.endswith(".pending"):
            req.workspace_root.rename(tmp_path / "old")
            req.workspace_root.mkdir()

    with patch.object(importer, "write_record", side_effect=swap):
        result = import_package(req)
    assert result.status == "FAILED" and result.recovery_action == "RECONCILE"
    assert not list(req.workspace_root.iterdir())
    assert not (tmp_path / "old/sample").exists()


def test_after_commit_lost_response(req: ImportRequest) -> None:
    def worker() -> None:
        with patch.object(importer, "cleanup", side_effect=lambda *_: os._exit(71)):
            import_package(req)

    run_children(worker, expected=71)
    assert not pending(req).exists()
    assert recover(req).status == "ALREADY_IMPORTED"


def test_marker_wrong_identity(req: ImportRequest) -> None:
    with patch.object(importer, "_match", side_effect=StorageError("error")):
        r = import_package(req)
    assert r.destination_state == "INVALID" and r.publication_state == "PUBLISHED"
    path = pending(req)
    marker = transaction.Pending.model_validate_json(path.read_bytes())
    path.write_bytes(
        canonical_json(marker.model_copy(update={"receipt_sha256": "0" * 64}))
    )
    before = state(req.workspace_root / "sample")
    result = recover(req)
    assert result.status == "FAILED" and result.publication_state == "NOT_PUBLISHED"
    assert result.recovery_action == "RECONCILE" and path.exists()
    assert before == state(req.workspace_root / "sample")


def test_managed_destinations(req: ImportRequest, tmp_path: Path) -> None:
    root = req.workspace_root
    root.mkdir()
    folder = root / "sample"
    foreign = tmp_path / "outside"
    foreign.mkdir()
    folder.symlink_to(foreign, target_is_directory=True)
    assert import_package(req).status == "CONFLICT"
    assert not list(foreign.iterdir())
    folder.unlink()
    assert import_package(req).status == "IMPORTED"
    _, brief, profile = read_editorial(folder)
    other = tmp_path / "legacy"
    initialize(other, brief, profile)
    assert (
        import_package(req.model_copy(update={"workspace_root": other})).status
        == "CONFLICT"
    )
    with pytest.raises(StorageError):
        register(
            root,
            "sample",
            req.profile,
            artifact_id="illegal",
            kind="data",
            destination="artifacts/SOURCE/new",
            media_type="application/json",
        )


def test_filesystem_capabilities(tmp_path: Path) -> None:
    with fs.directory(tmp_path) as parent:
        fs.require_local(parent)
        owner = transaction.start(parent)
        with fs.directory(tmp_path / owner.token) as child:
            fs.acquire(child)
            assert fs.mount_id(child) == fs.mount_id(parent)
            transaction.write_record(child, "owner.json", owner)
            transaction.probe(child)
            os.mkdir("stage", dir_fd=child)
            os.mkdir("occupied", dir_fd=parent)
            before = os.stat("occupied", dir_fd=parent).st_ino
            with pytest.raises(FileExistsError):
                fs.rename_exclusive(child, "stage", parent, "occupied")
            assert os.stat("occupied", dir_fd=parent).st_ino == before
            fs.rename_exclusive(child, "stage", parent, "published")
            importer._sync_parents(child, parent)
            assert not fs.present(child, "stage") and fs.present(parent, "published")
