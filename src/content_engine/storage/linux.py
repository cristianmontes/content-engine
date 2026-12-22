"""Linux local filesystem boundary for cooperating workspace writers."""

import ctypes
import errno
import fcntl
import os
import stat
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from pydantic import TypeAdapter

from ..domain.common import Identifier
from .paths import StorageError, checked

DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
READ = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
CREATE = os.O_WRONLY | os.O_NOFOLLOW | os.O_CREAT | os.O_EXCL
LOCK_TIMEOUT = 5.0


class Unsupported(StorageError):
    """The target cannot provide the required filesystem semantics."""


class Busy(StorageError):
    """Another cooperating process holds the lock."""


class PendingBusy(Busy):
    """An active writer might still be resolving a publication."""


def identity(info: os.stat_result) -> tuple[int, int]:
    """Identify one inode on its device."""
    return info.st_dev, info.st_ino


def mount_id(fd: int) -> int:
    """Distinguish bind mounts even when device numbers match."""
    for line in Path(f"/proc/self/fdinfo/{fd}").read_text().splitlines():
        if line.startswith("mnt_id:"):
            return int(line.split()[1])
    raise Unsupported("Mount identity unavailable")


@contextmanager
def directory(path: Path) -> Iterator[int]:
    """Walk components without following links or accepting traversal."""
    if ".." in path.parts:
        raise StorageError("Parent components are unsupported")
    fd = os.open("/" if path.is_absolute() else ".", DIRECTORY)
    try:
        for name in path.parts[int(path.is_absolute()) :]:
            child = os.open(name, DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def bound(path: Path, fd: int) -> None:
    """Check that a pinned directory still has the selected name."""
    with directory(path) as current:
        if identity(os.fstat(fd)) != identity(os.fstat(current)) or mount_id(
            fd
        ) != mount_id(current):
            raise StorageError("Directory identity changed")


def require_local(fd: int) -> None:
    """Fail closed on remote, translated or unidentified mounts."""
    number = str(mount_id(fd))
    for line in Path("/proc/self/mountinfo").read_text().splitlines():
        if line.split(" ", 1)[0] == number:
            if line.split(" - ", 1)[1].split()[0] in {
                "ext4",
                "xfs",
                "btrfs",
                "tmpfs",
                "overlay",
            }:
                return
            break
    raise Unsupported("Unsupported workspace mount")


def present(fd: int, name: str) -> bool:
    """Treat dangling links and all special entries as occupants."""
    try:
        os.stat(name, dir_fd=fd, follow_symlinks=False)
    except FileNotFoundError:
        return False
    return True


def trusted(info: os.stat_result, *, folder: bool) -> None:
    """Require an owner-controlled directory or a single-link regular file."""
    if (
        info.st_uid != os.geteuid()
        or info.st_mode & 0o022
        or (
            not stat.S_ISDIR(info.st_mode)
            if folder
            else not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
        )
    ):
        raise StorageError("Unsafe ownership, type or permissions")


def control(root: Path, name: str) -> Path:
    """Create private stable control directories on the workspace mount."""
    with directory(root) as parent:
        try:
            os.mkdir(name, 0o700, dir_fd=parent)
        except FileExistsError:
            pass
        bound(root, parent)
        with directory(root / name) as child:
            trusted(os.fstat(child), folder=True)
            if os.fstat(child).st_mode & 0o077:
                raise StorageError("Expected private control directory")
            if mount_id(parent) != mount_id(child):
                raise Unsupported("Control directory on different mount")
            os.fsync(child)
        os.fsync(parent)
    return root / name


def acquire(fd: int) -> None:
    """Wait for an exclusive lock up to the configured deadline."""
    until = time.monotonic() + LOCK_TIMEOUT
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except BlockingIOError as exc:
            if time.monotonic() >= until:
                raise Busy("Workspace busy") from exc
            time.sleep(0.025)


@contextmanager
def writer(root: Path, episode: str, *, reconcile: bool = False) -> Iterator[int]:
    """Serialize managed mutations and fence unresolved publications."""
    # Lock the logical name before classifying even a symlink occupant.
    TypeAdapter(Identifier).validate_python(episode)
    checked(root)
    name = episode + ".lock"
    locks = control(root, ".locks")
    with directory(locks) as folder:
        fd = os.open(
            name,
            os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK,
            0o600,
            dir_fd=folder,
        )
        try:
            info = os.fstat(fd)
            trusted(info, folder=False)
            if mount_id(fd) != mount_id(folder):
                raise StorageError("Unexpected lock mount")
            try:
                acquire(fd)
            except Busy as exc:
                if present(folder, episode + ".pending"):
                    raise PendingBusy("Busy with pending publication") from exc
                raise
            bound(locks, folder)
            if identity(
                os.stat(name, dir_fd=folder, follow_symlinks=False)
            ) != identity(info):
                raise StorageError("Lock changed")
            if not reconcile and present(folder, episode + ".pending"):
                raise StorageError("Pending publication requires reconciliation")
            yield folder
        finally:
            os.close(fd)


def rename_exclusive(src: int, old: str, dst: int, new: str) -> None:
    """Publish with renameat2(RENAME_NOREPLACE), without fallback."""
    try:
        rename = ctypes.CDLL(None, use_errno=True).renameat2
    except AttributeError as exc:
        raise Unsupported("renameat2 unavailable") from exc
    rename.argtypes = [
        ctypes.c_int,
        ctypes.c_char_p,
        ctypes.c_int,
        ctypes.c_char_p,
        ctypes.c_uint,
    ]
    rename.restype = ctypes.c_int
    if rename(src, os.fsencode(old), dst, os.fsencode(new), 1):
        code = ctypes.get_errno()
        if code in (errno.ENOSYS, errno.EINVAL, errno.EOPNOTSUPP):
            raise Unsupported("Exclusive rename unavailable")
        raise OSError(code, os.strerror(code))
