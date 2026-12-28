"""One fresh full plan, one private workspace and at most one publication."""

import errno
import os
import stat
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import ValidationError

from ..domain import ContentProfile, EditorialPolicy
from ..domain.common import Contract
from ..storage import linux as fs
from ..storage.paths import StorageError, checked
from ..storage.workspace import initialize
from . import receipt
from .archive import Reject
from .import_models import (
    DestinationState,
    ImportEvidence,
    ImportRequest,
    ImportResult,
    ImportStatus,
    PublicationState,
    RecoveryAction,
)
from .mapping import MappingError
from .parsing import _object
from .plan_models import ImportPlan
from .planning import _plan
from .report import Finding, Limits
from .transaction import (
    Allocation,
    InputError,
    Owner,
    Pending,
    Stamp,
    capture,
    check_owner,
    cleanup,
    probe,
    read_record,
    source,
    start,
    tree,
    write_record,
)


@dataclass
class _Attempt:
    """Keep observed publication facts across every expected error path."""

    publication: PublicationState = "NOT_PUBLISHED"
    destination: DestinationState = "UNCHECKED"
    plan: ImportPlan | None = None
    prior: ImportEvidence | None = None
    findings: list[Finding] = field(default_factory=list)
    preserve: bool = False
    stage_inode: int | None = None
    reconciling: bool = False
    allocation: Allocation = field(default_factory=Allocation)
    phase: str = "ROOT_UNSAFE"

    def warn(self, code: str, message: str) -> None:
        self.findings.append(Finding(code=code, severity="WARNING", message=message))

    def result(
        self, status: ImportStatus, action: RecoveryAction, code: str | None = None
    ) -> ImportResult:
        if code:
            self.findings.append(
                Finding(
                    code=code,
                    severity="ERROR",
                    message={
                        "RECONCILE": "Preserve destination and reconcile.",
                        "HUMAN_REVIEW": "Check inputs and destination.",
                        "RETRY": "Retry with a fresh plan.",
                    }[action],
                )
            )
        p = self.plan
        incoming = receipt.evidence(p) if p and p.status == "READY" else None
        findings = list(self.findings)
        if status == "ALREADY_IMPORTED":
            assert self.prior and incoming
            findings.extend(_reuse_warnings(self.prior, incoming))
        return ImportResult(
            schema_version="1.0",
            status=status,
            episode_id=p.episode_id if p else None,
            normalized_fingerprint=p.normalized_fingerprint if p else None,
            publication_state=self.publication,
            destination_state=self.destination,
            recovery_action=action,
            retryable=action == "RETRY",
            stored_provenance=self.prior,
            incoming_provenance=incoming,
            findings=tuple(findings),
        )

    def failed(self, exc: Exception) -> ImportResult:
        code = self.phase
        if isinstance(exc, OSError) and code != "LOCK_RELEASE_FAILED":
            code = {
                errno.ENOSPC: "STORAGE_FULL",
                errno.EDQUOT: "STORAGE_FULL",
                errno.EACCES: "DESTINATION_ACCESS",
                errno.EPERM: "DESTINATION_ACCESS",
                errno.EXDEV: "CROSS_DEVICE",
            }.get(exc.errno or 0, code)
        if self.publication == "UNKNOWN":
            return self.result("FAILED", "RECONCILE", "COMMIT_UNCERTAIN")
        if (
            self.publication == "PUBLISHED"
            or self.preserve
            or self.reconciling
            or self.destination in ("PRESENT", "VERIFIED", "INVALID")
        ):
            return self.result("FAILED", "RECONCILE", code)
        if isinstance(exc, fs.PendingBusy):
            return self.result("FAILED", "RECONCILE", "IMPORT_BUSY")
        if isinstance(exc, fs.Busy):
            return self.result("FAILED", "RETRY", "IMPORT_BUSY")
        if isinstance(exc, fs.Unsupported) or (
            self.phase == "CAPABILITY_CHECK"
            and isinstance(exc, OSError)
            and exc.errno
            in (errno.EINVAL, errno.ENOSYS, errno.EOPNOTSUPP, errno.EEXIST)
        ):
            self.destination = "UNCHECKED"
            return self.result("BLOCKED", "HUMAN_REVIEW", "STORAGE_UNSUPPORTED")
        return self.result("FAILED", "HUMAN_REVIEW", code)


def _load[T: Contract](path: Path, model: type[T], code: str) -> T:
    limits = Limits()
    try:
        with source(path) as f:
            raw = f.read(limits.json_bytes + 1)
        if len(raw) > limits.json_bytes:
            raise InputError(code)
        _object(raw, limits)
        return model.model_validate_json(raw)
    except (ValueError, OSError, StorageError) as exc:
        raise InputError(code) from exc


def _reuse_warnings(prior: ImportEvidence, incoming: ImportEvidence) -> list[Finding]:
    """Keep success-only differences out of any later operational failure."""
    warnings: list[Finding] = []

    def warn(code: str, message: str) -> None:
        warnings.append(Finding(code=code, severity="WARNING", message=message))

    if prior.archive_sha256 != incoming.archive_sha256:
        warn("ARCHIVE_REPACKAGED", "Verified members match a different ZIP.")
    if prior.editorial != incoming.editorial:
        warn(
            "EDITORIAL_PROVENANCE_CHANGED",
            "Equivalent editorial values have different origins.",
        )
    return warnings


def _compare(a: _Attempt, verified: receipt.Verified, plan: ImportPlan) -> ImportResult:
    a.destination = "VERIFIED"
    a.prior = verified.receipt.evidence()
    if not verified.equivalent(plan):
        return a.result("CONFLICT", "HUMAN_REVIEW", "DESTINATION_CONFLICT")
    return a.result("ALREADY_IMPORTED", "NONE")


def _occupied(
    a: _Attempt, root: Path, dst: int, name: str, plan: ImportPlan
) -> ImportResult:
    a.phase = "DESTINATION_UNVERIFIABLE"
    a.destination = "PRESENT"
    info = os.stat(name, dir_fd=dst, follow_symlinks=False)
    try:
        if not stat.S_ISDIR(info.st_mode):
            raise receipt.Corrupt("Unsafe destination")
        with fs.directory(root / name) as folder:
            receipt.require(
                fs.mount_id(folder) == fs.mount_id(dst)
                and fs.identity(os.fstat(folder)) == fs.identity(info)
            )
            verified = receipt.verify_import(root / name)
            fs.bound(root, dst)
            fs.bound(root / name, folder)
    except (
        StorageError,
        ValidationError,
        MappingError,
        FileNotFoundError,
        NotADirectoryError,
    ):
        a.destination = "INVALID"
        return a.result("CONFLICT", "HUMAN_REVIEW", "DESTINATION_INVALID")
    return _compare(a, verified, plan)


def _clear(locks: int, marker: Pending) -> None:
    name = marker.episode_id + ".pending"
    receipt.require(read_record(locks, name, Pending) == marker)
    os.unlink(name, dir_fd=locks)
    os.fsync(locks)


def _match(marker: Pending, folder: Path) -> receipt.Verified:
    with fs.directory(folder) as fd:
        receipt.require(
            fs.identity(os.fstat(fd)) == (marker.owner.device, marker.stage_inode)
        )
        verified = receipt.verify_import(folder)
        fs.bound(folder, fd)
    r = verified.receipt
    receipt.require(
        verified.receipt_hash == marker.receipt_sha256
        and r.normalized_fingerprint == marker.normalized_fingerprint
        and r.archive_sha256 == marker.archive_sha256
        and r.episode_id == marker.episode_id
    )
    return verified


def _reconcile(
    a: _Attempt, root: Path, dst: int, locks: int, name: str, plan: ImportPlan
) -> ImportResult:
    """Resolve only a proven previous outcome. Never promote an abandoned stage."""
    a.reconciling = True
    a.phase = "PENDING_UNRESOLVED"
    marker = read_record(locks, name + ".pending", Pending)
    receipt.require(marker.episode_id == name)
    previous = root / ".transactions" / marker.owner.token
    with fs.directory(previous) as old:
        receipt.require(fs.mount_id(old) == fs.mount_id(dst))
        fs.acquire(old)
        check_owner(old, marker.owner)
        exists = fs.present(dst, name)
        a.destination = "PRESENT" if exists else "ABSENT"
        receipt.require(exists != fs.present(old, name))
        folder = (root if exists else previous) / name
        verified = _match(marker, folder)
        fs.bound(root, dst)
        fs.bound(previous, old)
        os.fsync(old)
        os.fsync(dst)
        fs.bound(root / ".locks", locks)
        receipt.require(
            exists == fs.present(dst, name) and exists != fs.present(old, name)
        )
        _clear(locks, marker)
        a.reconciling = False
        a.warn(
            "PUBLICATION_RECONCILED",
            "Previous transaction verified. Inspect retained private evidence.",
        )
        if not exists:
            return a.result("FAILED", "RETRY", "PREVIOUS_NOT_PUBLISHED")
        return _compare(a, verified, plan)


def _sync_parents(src: int, dst: int) -> None:
    os.fsync(src)
    os.fsync(dst)


def _publish(
    a: _Attempt,
    root: Path,
    dst: int,
    locks: int,
    src: int,
    marker: Pending,
    stamps: dict[str, Stamp],
    plan: ImportPlan,
) -> ImportResult:
    name = marker.episode_id
    a.phase = "MARKER_WRITE_FAILED"
    a.preserve = True
    write_record(locks, name + ".pending", marker)
    a.phase = "STAGE_CHANGED"
    private = root / ".transactions" / marker.owner.token
    fs.bound(private, src)
    check_owner(src, marker.owner)
    with fs.directory(private / name) as stage:
        receipt.require(
            os.fstat(stage).st_ino == marker.stage_inode and tree(stage) == stamps
        )
    fs.bound(root, dst)
    fs.bound(root / ".locks", locks)
    receipt.require(read_record(locks, name + ".pending", Pending) == marker)
    a.phase = "PUBLISH_FAILED"
    a.publication = "UNKNOWN"
    try:
        fs.rename_exclusive(src, name, dst, name)
    except (OSError, fs.Unsupported) as exc:
        # Only classify a definite refusal while the very same stage remains.
        if isinstance(exc, OSError) and exc.errno not in (
            errno.EEXIST,
            errno.ENOTEMPTY,
            errno.EACCES,
            errno.EPERM,
            errno.EXDEV,
            errno.ENOSPC,
            errno.EDQUOT,
            errno.EROFS,
        ):
            raise
        if (
            os.stat(name, dir_fd=src, follow_symlinks=False).st_ino
            != marker.stage_inode
        ):
            raise
        a.publication = "NOT_PUBLISHED"
        _clear(locks, marker)
        a.preserve = False
        if isinstance(exc, OSError) and exc.errno in (errno.EEXIST, errno.ENOTEMPTY):
            return _occupied(a, root, dst, name, plan)
        raise
    a.publication = "PUBLISHED"
    a.destination = "PRESENT"
    a.phase = "POST_COMMIT_SYNC_FAILED"
    _sync_parents(src, dst)
    a.phase = "POST_COMMIT_CHECK_FAILED"
    fs.bound(root, dst)
    try:
        verified = _match(marker, root / name)
        receipt.require(verified.equivalent(plan))
    except (StorageError, ValidationError, MappingError):
        a.destination = "INVALID"
        raise
    a.destination = "VERIFIED"
    a.phase = "MARKER_RESOLUTION_FAILED"
    fs.bound(root, dst)
    fs.bound(root / ".locks", locks)
    receipt.require(
        os.stat(name, dir_fd=dst, follow_symlinks=False).st_ino == marker.stage_inode
    )
    _clear(locks, marker)
    a.preserve = False
    return a.result("IMPORTED", "NONE")


def _existing(
    a: _Attempt, root: Path, dst: int, locks: int, name: str, plan: ImportPlan
) -> ImportResult | None:
    """Make the same authoritative decision at both locked boundaries."""
    fs.bound(root, dst)
    a.phase = "PENDING_UNRESOLVED"
    a.reconciling = True
    if fs.present(locks, name + ".pending"):
        return _reconcile(a, root, dst, locks, name, plan)
    a.phase = "DESTINATION_UNVERIFIABLE"
    occupied = fs.present(dst, name)
    a.reconciling = False
    if occupied:
        return _occupied(a, root, dst, name, plan)
    return None


def _prepare(
    a: _Attempt,
    req: ImportRequest,
    root: Path,
    dst: int,
    private: Path,
    src: int,
    owner: Owner,
    allowed: set[str],
    profile: ContentProfile,
    policy: EditorialPolicy | None,
) -> ImportResult:
    a.phase = "CAPABILITY_CHECK"
    probe(src)
    a.phase = "SNAPSHOT_CAPTURE_FAILED"
    original = capture(req.archive, src)
    os.fsync(src)
    a.phase = "PLAN_FAILED"
    plan = a.plan = _plan(
        private / "source.zip",
        profile=profile,
        policy=policy,
        audience=req.audience,
        objective=req.objective,
        format_name=req.format_name,
    )
    a.findings.extend(plan.findings)
    if any(f.code == "DECODER_FAILURE" for f in plan.findings):
        return a.result("FAILED", "HUMAN_REVIEW")
    if plan.status != "READY":
        return a.result(plan.status, "HUMAN_REVIEW")
    if original != (plan.archive_sha256, plan.archive_bytes):
        return a.result("FAILED", "HUMAN_REVIEW", "SNAPSHOT_MISMATCH")
    name = plan.episode_id
    assert name and plan.normalized_fingerprint and plan.archive_sha256
    allowed.update(receipt.preflight(plan, policy))
    a.phase = "LOCK_UNAVAILABLE"
    with fs.writer(root, name, reconcile=True) as locks:
        decision = _existing(a, root, dst, locks, name, plan)
        a.phase = "LOCK_RELEASE_FAILED"
        if decision is not None:
            return decision
    # Absence is no longer authoritative after releasing the lock.
    a.phase = "STORAGE_FULL"
    space = os.fstatvfs(src)
    if (
        space.f_files and space.f_favail < len(allowed) + 4
    ) or space.f_bavail * space.f_frsize < sum(
        x.reference.size_bytes for x in plan.artifacts
    ) + 262144:
        raise OSError(errno.ENOSPC, "Insufficient space")
    fs.bound(private, src)
    assert plan.normalized and plan.normalized.brief
    a.phase = "NORMALIZED_WRITE_FAILED"
    initialize(private, plan.normalized.brief, plan.normalized.profile)
    a.stage_inode = os.stat(name, dir_fd=src, follow_symlinks=False).st_ino
    a.phase = "ARTIFACT_WRITE_FAILED"
    ref = receipt.materialize(private, plan, policy)
    a.phase = "STAGE_VERIFY_FAILED"
    with fs.directory(private / name) as stage:
        receipt.require(a.stage_inode == os.fstat(stage).st_ino)
        a.phase = "STAGE_SYNC_FAILED"
        stamps = tree(stage, sync=True)
        a.phase = "STAGE_VERIFY_FAILED"
        receipt.require(fs.mount_id(stage) == fs.mount_id(dst))
        checked_stage = receipt.verify_import(private / name)
        receipt.require(
            checked_stage.equivalent(plan) and checked_stage.receipt_hash == ref.sha256
        )
        marker = Pending(
            schema_version="1.0",
            episode_id=name,
            owner=owner,
            stage_inode=os.fstat(stage).st_ino,
            archive_sha256=plan.archive_sha256,
            normalized_fingerprint=plan.normalized_fingerprint,
            receipt_sha256=ref.sha256,
            state="prepared",
        )
    os.fsync(src)
    a.phase = "LOCK_UNAVAILABLE"
    fs.bound(private, src)
    with fs.writer(root, name, reconcile=True) as locks:
        decision = _existing(a, root, dst, locks, name, plan)
        if decision is None:
            a.destination = "ABSENT"
            decision = _publish(a, root, dst, locks, src, marker, stamps, plan)
        a.phase = "LOCK_RELEASE_FAILED"
        return decision


def _protect_transport(req: ImportRequest, root: Path) -> None:
    """Exclude both containment directions, including existing inode aliases."""
    try:
        inbox = checked(req.archive.parent)
        if not inbox.is_dir():
            raise InputError("ARCHIVE_UNREADABLE")
    except (StorageError, OSError) as exc:
        raise InputError("ARCHIVE_UNREADABLE") from exc
    protected = inbox
    if req.transport_root is not None:
        protected = checked(req.transport_root)
        if not inbox.is_relative_to(protected) or not protected.is_dir():
            raise InputError("TRANSPORT_ROOT_INVALID")
    if root.is_relative_to(protected) or protected.is_relative_to(root):
        raise InputError("ROOT_OVERLAP")
    for base, other in ((inbox, root), (protected, root), (root, inbox)):
        if base.exists() and any(
            base.samefile(p) for p in (other, *other.parents) if p.exists()
        ):
            raise InputError("ROOT_OVERLAP")
    for parent in root.parents:
        info = parent.stat()
        if info.st_uid not in (0, os.geteuid()) or (
            info.st_mode & 0o022 and not info.st_mode & stat.S_ISVTX
        ):
            raise StorageError("Untrusted workspace ancestor")


def _run(a: _Attempt, req: ImportRequest) -> ImportResult:
    profile = _load(req.profile, ContentProfile, "PROFILE_INVALID")
    policy = (
        _load(req.policy, EditorialPolicy, "POLICY_INVALID") if req.policy else None
    )
    root = checked(req.workspace_root)
    _protect_transport(req, root)
    for path in (req.profile, req.policy, req.archive):
        if path and path.absolute().is_relative_to(root):
            raise InputError("ROOT_OVERLAP")
    if not root.exists():
        with fs.directory(root.parent) as parent:
            try:
                os.mkdir(root.name, mode=0o700, dir_fd=parent)
            except FileExistsError:
                pass
            os.fsync(parent)
    with fs.directory(root) as dst:
        fs.trusted(os.fstat(dst), folder=True)
        fs.require_local(dst)
        fs.bound(root, dst)
        base = fs.control(root, ".transactions")
        with fs.directory(base) as parent:
            a.phase = "OWNER_SETUP_FAILED"
            owner = start(parent, a.allocation)
            private = base / owner.token
            with fs.directory(private) as src:
                fs.acquire(src)
                receipt.require(fs.mount_id(src) == fs.mount_id(dst))
                write_record(src, "owner.json", owner)
                os.fsync(parent)
                fs.bound(root, dst)
                fs.bound(base, parent)
                fs.bound(private, src)
                check_owner(src, owner)
                a.allocation.pending = False
                allowed = {"owner.json", "source.zip", "probe", "PROBE", "moved"}
                cleanup_failed = False
                try:
                    result = _prepare(
                        a, req, root, dst, private, src, owner, allowed, profile, policy
                    )
                finally:
                    if not a.preserve:
                        try:
                            fs.bound(base, parent)
                            fs.bound(private, src)
                            episode = a.plan.episode_id if a.plan else None
                            if episode and fs.present(src, episode):
                                actual = os.stat(
                                    episode, dir_fd=src, follow_symlinks=False
                                )
                                receipt.require(actual.st_ino == a.stage_inode)
                            cleanup(parent, src, owner, allowed)
                        except (OSError, StorageError, ValidationError):
                            cleanup_failed = True
                            a.warn(
                                "CLEANUP_PENDING",
                                "Inspect private transaction remnants.",
                            )
                a.phase = "TRANSACTION_CLOSE_FAILED"
                if cleanup_failed:
                    return a.result(result.status, result.recovery_action)
                return result


def import_package(request: ImportRequest) -> ImportResult:
    """Validate and publish a single workspace, or verify semantic reuse."""
    a = _Attempt()
    try:
        return _run(a, request)
    except InputError as exc:
        return a.result("BLOCKED", "HUMAN_REVIEW", str(exc))
    except (OSError, StorageError, ValidationError, MappingError, Reject) as exc:
        if a.allocation.pending:
            a.warn(
                "CLEANUP_PENDING", "Inspect transaction allocation and owner record."
            )
        return a.failed(exc)


def invalid_request() -> ImportResult:
    """Describe rejected command values without exposing raw input."""
    return _Attempt().result("BLOCKED", "HUMAN_REVIEW", "IMPORT_REQUEST_INVALID")
