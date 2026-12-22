"""Read-only integrity checks for one workspace."""

from pathlib import Path
from typing import Literal

from pydantic import ValidationError

from ..domain import ArtifactReference
from ..domain.common import Record
from .artifacts import measure
from .paths import StorageError, contained, workspace_path
from .workspace import read_manifest, read_metadata

type Status = Literal[
    "valid",
    "missing",
    "size_mismatch",
    "checksum_mismatch",
    "invalid_path",
    "unregistered",
    "invalid_manifest",
    "invalid_metadata",
    "io_error",
]


class Finding(Record):
    """One file or workspace check."""

    path: str
    status: Status


class Verification(Record):
    """Successful only when every check passed."""

    ok: bool
    findings: tuple[Finding, ...]


def _status(folder: Path, ref: ArtifactReference) -> Status:
    try:
        path = contained(folder, ref.relative_path)
        if not path.exists():
            return "missing"
        if not path.is_file():
            return "invalid_path"
        with path.open("rb") as stream:
            digest, size = measure(stream)
        if size != ref.size_bytes:
            return "size_mismatch"
        return "valid" if digest == ref.sha256 else "checksum_mismatch"
    except StorageError:
        return "invalid_path"
    except OSError:
        return "io_error"


def _scan(folder: Path, known: set[str]) -> list[Finding]:
    findings: list[Finding] = []
    pending = [folder / "artifacts"]
    while pending:
        path = pending.pop()
        name = path.relative_to(folder).as_posix()
        try:
            if path.is_symlink():
                if name not in known:
                    findings.append(Finding(path=name, status="invalid_path"))
            elif name == "artifacts" and not path.is_dir():
                findings.append(Finding(path=name, status="invalid_path"))
            elif path.is_dir():
                pending.extend(sorted(path.iterdir(), reverse=True))
            elif name not in known:
                findings.append(
                    Finding(
                        path=name,
                        status="unregistered" if path.is_file() else "invalid_path",
                    )
                )
        except OSError:
            findings.append(Finding(path=name, status="io_error"))
    return findings


def verify(root: Path, workspace_id: str) -> Verification:
    """Validate snapshots and manifest before scanning without following links."""
    try:
        folder = workspace_path(root, workspace_id)
    except (StorageError, ValidationError, FileNotFoundError, NotADirectoryError):
        return Verification(
            ok=False, findings=(Finding(path=".", status="invalid_path"),)
        )
    except OSError:
        return Verification(ok=False, findings=(Finding(path=".", status="io_error"),))
    try:
        read_metadata(folder)
    except (StorageError, ValidationError, FileNotFoundError, NotADirectoryError):
        return Verification(
            ok=False,
            findings=(Finding(path="workspace.json", status="invalid_metadata"),),
        )
    except OSError:
        return Verification(
            ok=False, findings=(Finding(path="workspace.json", status="io_error"),)
        )
    try:
        manifest = read_manifest(folder)
    except (StorageError, ValidationError, FileNotFoundError, NotADirectoryError):
        return Verification(
            ok=False,
            findings=(Finding(path="manifest.json", status="invalid_manifest"),),
        )
    except OSError:
        return Verification(
            ok=False, findings=(Finding(path="manifest.json", status="io_error"),)
        )
    findings = [
        Finding(path=e.reference.relative_path, status=_status(folder, e.reference))
        for e in manifest.entries
    ]
    findings.extend(_scan(folder, {f.path for f in findings}))
    return Verification(
        ok=all(f.status == "valid" for f in findings), findings=tuple(findings)
    )
