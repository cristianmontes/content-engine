"""Private, bounded transaction capture and descriptor-relative filesystem checks."""

import errno
import fcntl
import os
import secrets
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, BinaryIO, Literal

from pydantic import Field

from ..domain.common import Contract, Identifier, Sha256
from ..storage import linux as fs
from ..storage.artifacts import measure
from ..storage.paths import MAX_TREE_DEPTH, StorageError, canonical_json
from .report import Limits

Token = Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]
type Stamp = tuple[int, int, int, int, int]


class Owner(Contract):
    """Private lease evidence, never a caller-provided path."""

    token: Token
    device: int
    inode: int


class Pending(Contract):
    """Exclusive intent bound to a specific stage and its registered receipt."""

    episode_id: Identifier
    owner: Owner
    stage_inode: int
    archive_sha256: Sha256
    normalized_fingerprint: Sha256
    receipt_sha256: Sha256
    state: Literal["prepared"]


class InputError(Exception):
    """Sanitized input error code."""


def stamp(info: os.stat_result) -> Stamp:
    """Detect observable substitution and in-place edits."""
    return (*fs.identity(info), info.st_size, info.st_mtime_ns, info.st_ctime_ns)


@contextmanager
def source(path: Path) -> Iterator[BinaryIO]:
    """Open a stable regular input once through protected ancestors."""
    with fs.directory(path.parent) as parent:

        def observed() -> Stamp:
            info = os.stat(path.name, dir_fd=parent, follow_symlinks=False)
            if not stat.S_ISREG(info.st_mode):
                raise StorageError("Expected regular input")
            return stamp(info)

        before = observed()
        with os.fdopen(os.open(path.name, fs.READ, dir_fd=parent), "rb") as stream:
            if stamp(os.fstat(stream.fileno())) != before:
                raise InputError("INPUT_CHANGED")
            yield stream
            fs.bound(path.parent, parent)
            if stamp(os.fstat(stream.fileno())) != before or observed() != before:
                raise InputError("INPUT_CHANGED")


class _ArchiveReader:
    def __init__(self, stream: BinaryIO) -> None:
        self.stream = stream

    def read(self, size: int) -> bytes:
        try:
            return self.stream.read(size)
        except OSError as exc:
            raise InputError("ARCHIVE_UNREADABLE") from exc


def capture(path: Path, fd: int) -> tuple[str, int]:
    """Copy within the configured byte bound. Never link to the inbox."""
    writing = False
    try:
        with source(path) as stream:
            size = os.fstat(stream.fileno()).st_size
            if size > Limits().source_bytes:
                raise InputError("ARCHIVE_LIMIT_EXCEEDED")
            writing = True
            with os.fdopen(
                os.open("source.zip", fs.CREATE, 0o600, dir_fd=fd), "wb"
            ) as out:
                digest, n = measure(_ArchiveReader(stream), out, limit=size)
                out.flush()
                os.fsync(out.fileno())
            writing = False
            if n != size:
                raise InputError("ARCHIVE_CHANGED")
            return digest, n
    except StorageError as exc:
        raise InputError("ARCHIVE_UNREADABLE") from exc
    except OSError as exc:
        if writing:
            raise
        raise InputError("ARCHIVE_UNREADABLE") from exc


def write_record(fd: int, name: str, item: Contract) -> None:
    """Create and sync a private control document without replacement."""
    raw = canonical_json(item)
    with os.fdopen(os.open(name, fs.CREATE, 0o600, dir_fd=fd), "wb") as f:
        if f.write(raw) != len(raw):
            raise OSError(errno.EIO, "Short control write")
        f.flush()
        os.fsync(f.fileno())
    os.fsync(fd)


def read_at(fd: int, name: str, limit: int) -> bytes:
    """Bound a single-component regular file read and check its binding."""
    info = os.stat(name, dir_fd=fd, follow_symlinks=False)
    fs.trusted(info, folder=False)
    if info.st_size > limit:
        raise StorageError("Oversized document")
    with os.fdopen(os.open(name, fs.READ, dir_fd=fd), "rb") as f:
        if fs.mount_id(fd) != fs.mount_id(f.fileno()):
            raise StorageError("Unexpected file mount")
        data = f.read(limit + 1)
        if (
            len(data) != info.st_size
            or stamp(os.fstat(f.fileno())) != stamp(info)
            or stamp(os.stat(name, dir_fd=fd, follow_symlinks=False)) != stamp(info)
        ):
            raise StorageError("File changed during read")
        return data


def read_record[T: Contract](fd: int, name: str, model: type[T]) -> T:
    """Reject ambiguous or noncanonical control records."""
    raw = read_at(fd, name, 4096)
    item = model.model_validate_json(raw)
    if raw != canonical_json(item):
        raise StorageError("Noncanonical control record")
    return item


def tree(fd: int, *, sync: bool = False) -> dict[str, Stamp]:
    """Walk a single mount without following links. Sync bottom up if requested."""
    mount = fs.mount_id(fd)
    result = {}

    def visit(parent: int, prefix: str) -> None:
        if prefix.count("/") > MAX_TREE_DEPTH:
            raise StorageError("Excessive directory depth")
        for name in os.listdir(parent):
            info = os.stat(name, dir_fd=parent, follow_symlinks=False)
            folder = stat.S_ISDIR(info.st_mode)
            fs.trusted(info, folder=folder)
            child = os.open(name, fs.DIRECTORY if folder else fs.READ, dir_fd=parent)
            try:
                if stamp(os.fstat(child)) != stamp(info) or fs.mount_id(child) != mount:
                    raise StorageError("Unexpected component change")
                result[prefix + name] = stamp(info)
                if folder:
                    visit(child, prefix + name + "/")
                if sync:
                    os.fsync(child)
            finally:
                os.close(child)

    fs.trusted(os.fstat(fd), folder=True)
    visit(fd, "")
    if sync:
        os.fsync(fd)
    return result


def probe(fd: int) -> None:
    """Exercise capabilities on disposable names inside this private operation."""
    # An independent open description must observe the held operation lease.
    other = os.open(".", fs.DIRECTORY, dir_fd=fd)
    try:
        try:
            fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            pass
        else:
            raise fs.Unsupported("Advisory locks unavailable")
    finally:
        os.close(other)
    os.mkdir("probe", dir_fd=fd, mode=0o700)
    os.mkdir("PROBE", dir_fd=fd, mode=0o700)
    try:
        fs.rename_exclusive(fd, "probe", fd, "PROBE")
    except FileExistsError:
        pass
    else:
        raise fs.Unsupported("Unsafe rename")
    fs.rename_exclusive(fd, "probe", fd, "moved")
    os.rmdir("moved", dir_fd=fd)
    os.rmdir("PROBE", dir_fd=fd)
    os.link("owner.json", "link", src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
    os.unlink("link", dir_fd=fd)
    os.fsync(fd)


@dataclass
class Allocation:
    """A directory may exist but its ownership has not yet been verified."""

    pending: bool = False


def start(parent: int, allocation: Allocation | None = None) -> Owner:
    """Allocate a private inode under a non-user-controlled name."""
    token = secrets.token_hex(16)
    try:
        os.mkdir(token, 0o700, dir_fd=parent)
    except OSError as exc:
        # A definite local refusal leaves no new resource, even on collision.
        if allocation is not None:
            allocation.pending = exc.errno not in (
                errno.EEXIST,
                errno.ENOSPC,
                errno.EDQUOT,
                errno.EACCES,
                errno.EPERM,
                errno.EROFS,
                errno.EMLINK,
                errno.ENOENT,
                errno.ENOTDIR,
                errno.ENAMETOOLONG,
                errno.EBADF,
            )
        raise
    if allocation is not None:
        allocation.pending = True
    info = os.stat(token, dir_fd=parent, follow_symlinks=False)
    return Owner(
        schema_version="1.0", token=token, device=info.st_dev, inode=info.st_ino
    )


def check_owner(fd: int, owner: Owner) -> None:
    """Bind control evidence to the private directory itself."""
    info = os.fstat(fd)
    fs.trusted(info, folder=True)
    if (
        info.st_mode & 0o077
        or fs.identity(info) != (owner.device, owner.inode)
        or read_record(fd, "owner.json", Owner) != owner
    ):
        raise StorageError("Unverified operation owner")


def cleanup(parent: int, fd: int, owner: Owner, allowed: set[str]) -> None:
    """Remove only known entries under the live lease, never a recovered tree."""
    check_owner(fd, owner)
    if fs.identity(
        os.stat(owner.token, dir_fd=parent, follow_symlinks=False)
    ) != fs.identity(os.fstat(fd)):
        raise StorageError("Transaction substituted")
    files = tree(fd)
    if files.keys() - allowed:
        raise StorageError("Unexpected private entry")

    def remove(base: int, prefix: str) -> None:
        for name in sorted(os.listdir(base), key=lambda x: x == "owner.json"):
            info = os.stat(name, dir_fd=base, follow_symlinks=False)
            if files.get(prefix + name) != stamp(info):
                raise StorageError("Cleanup entry changed")
            if stat.S_ISDIR(info.st_mode):
                child = os.open(name, fs.DIRECTORY, dir_fd=base)
                try:
                    if fs.identity(os.fstat(child)) != fs.identity(info):
                        raise StorageError("Cleanup directory changed")
                    remove(child, prefix + name + "/")
                finally:
                    os.close(child)
                os.rmdir(name, dir_fd=base)
            else:
                os.unlink(name, dir_fd=base)

    remove(fd, "")
    os.rmdir(owner.token, dir_fd=parent)
