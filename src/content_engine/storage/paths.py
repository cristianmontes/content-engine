"""Local filesystem boundary for trusted, single-writer workspaces."""

import json
from pathlib import Path
from unicodedata import normalize

from pydantic import TypeAdapter

from ..domain.common import Contract, Identifier

MAX_IMPORT_DOCUMENT = 32 << 20
MAX_TREE_DEPTH = 128


class StorageError(Exception):
    """A workspace operation would violate a storage invariant."""


def canonical_json(document: Contract) -> bytes:
    """Encode validated values with aliases, explicit defaults and one final LF."""
    raw = document.model_dump(mode="json", by_alias=True)
    data = (
        json.dumps(raw, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
        + "\n"
    ).encode()
    type(document).model_validate_json(data)
    return data


def checked(path: Path) -> Path:
    """Reject symbolic links including dangling links and linked ancestors."""
    if ".." in path.parts:
        raise StorageError("Parent directory components are unsupported")
    for component in (*reversed(path.parents), path):
        if component.is_symlink():
            raise StorageError("Symbolic links are unsupported")
    return path.resolve()


def contained(root: Path, relative: str) -> Path:
    """Require a strict descendant of a previously checked root."""
    path = checked(root / relative)
    if not path.is_relative_to(root) or path == root:
        raise StorageError("Path outside workspace")
    return path


def workspace_path(root: Path, workspace_id: str) -> Path:
    """Locate one validated workspace name without creating it."""
    TypeAdapter(Identifier).validate_python(workspace_id)
    return contained(checked(root), workspace_id)


def regular(path: Path) -> Path:
    """Require a readable file candidate without following links."""
    path = checked(path)
    if not path.is_file():
        raise StorageError("Expected an existing regular file")
    return path


def collision_key(value: str) -> str:
    """Compare portable names without changing the supplied spelling."""
    return normalize("NFC", value).casefold()


def private_parents(path: Path) -> None:
    """Create each missing component privately, leaving existing modes alone."""
    for parent in (*reversed(path.parents), path):
        if not parent.exists():
            parent.mkdir(mode=0o700, exist_ok=True)
