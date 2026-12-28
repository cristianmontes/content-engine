"""Read-only workspace configuration shared by planning and execution."""

import os
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from ..storage import linux as fs
from ..storage.paths import StorageError
from .transaction import InputError


def _absolute(path: Path) -> Path:
    """Collapse the Linux // spelling without resolving links or traversal."""
    if ".." in path.parts:
        raise StorageError("Parent components are unsupported")
    return Path("/", *path.absolute().parts[1:])


def _directories(path: Path, *, missing: bool = False) -> dict[Path, os.stat_result]:
    """Inspect components from the filesystem root, stopping at the first gap."""
    chain: dict[Path, os.stat_result] = {}
    for component in (*reversed(path.parents), path):
        try:
            info = component.lstat()
        except FileNotFoundError:
            if missing:
                break
            raise
        if not stat.S_ISDIR(info.st_mode):
            raise StorageError("Expected unlinked directory components")
        chain[component] = info
    return chain


@dataclass(frozen=True)
class WorkspaceBoundary:
    """Pin the root or its closest existing ancestor for the caller's scope."""

    root: Path
    anchor: Path
    fd: int

    def check_anchor(self) -> None:
        """Refuse directory substitution and lost trust."""
        fs.bound(self.anchor, self.fd)
        info = os.fstat(self.fd)
        if self.root == self.anchor:
            fs.trusted(info, folder=True)
        else:
            trust_ancestor(info)

    def check_observation(self) -> None:
        """A preview must not adopt new components observed after preflight."""
        self.check_anchor()
        if self.root != self.anchor:
            first_missing = self.root.relative_to(self.anchor).parts[0]
            if fs.present(self.fd, first_missing):
                raise StorageError("Destination boundary changed")


def trust_ancestor(info: os.stat_result) -> None:
    """Apply shared owner and sticky-bit rules to a writable tree ancestor."""
    if info.st_uid not in (0, os.geteuid()) or (
        info.st_mode & 0o022 and not info.st_mode & stat.S_ISVTX
    ):
        raise StorageError("Untrusted workspace ancestor")


@contextmanager
def workspace_boundary(
    workspace_root: Path,
    *,
    inbox: Path,
    transport_root: Path | None,
    profile: Path | None,
    policy: Path | None,
) -> Iterator[WorkspaceBoundary]:
    """Check static exclusions and existing storage without allocating anything."""
    root = _absolute(workspace_root)
    try:
        inbox = _absolute(inbox)
        transport = _directories(inbox)
    except (OSError, StorageError) as exc:
        raise InputError("ARCHIVE_UNREADABLE") from exc
    studio = _absolute(transport_root) if transport_root is not None else inbox
    if studio not in transport:
        raise InputError("TRANSPORT_ROOT_INVALID")
    if root.is_relative_to(studio) or studio.is_relative_to(root):
        raise InputError("ROOT_OVERLAP")

    chain = _directories(root, missing=True)
    protected = {fs.identity(transport[p]) for p in (studio, inbox)}
    if any(fs.identity(info) in protected for info in chain.values()):
        raise InputError("ROOT_OVERLAP")
    for path in (profile, policy):
        if path is None:
            continue
        document = _absolute(path)
        if document.is_relative_to(root):
            raise InputError("ROOT_OVERLAP")
        if root in chain and any(
            fs.identity(info) == fs.identity(chain[root])
            for info in _directories(document.parent).values()
        ):
            raise InputError("ROOT_OVERLAP")
    if root in chain and any(
        fs.identity(info) == fs.identity(chain[root]) for info in transport.values()
    ):
        raise InputError("ROOT_OVERLAP")
    for path, info in chain.items():
        if path != root:
            trust_ancestor(info)
    anchor = next(reversed(chain))
    with fs.directory(anchor) as fd:
        if fs.identity(os.fstat(fd)) != fs.identity(chain[anchor]):
            raise StorageError("Workspace component changed")
        fs.require_local(fd)
        boundary = WorkspaceBoundary(root, anchor, fd)
        boundary.check_anchor()
        yield boundary
