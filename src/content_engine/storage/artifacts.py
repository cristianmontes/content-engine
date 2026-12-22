"""Stream local artifacts and publish their manifest entries."""

from datetime import UTC, datetime
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import IO, BinaryIO, Protocol

from pydantic import TypeAdapter

from ..domain import ArtifactReference, GenerationProvenance
from ..domain.artifacts import PortablePath
from ..domain.common import Contract, Identifier, Text
from .linux import trusted, writer
from .manifest import ArtifactManifest, Registration
from .paths import (
    MAX_IMPORT_DOCUMENT,
    MAX_TREE_DEPTH,
    StorageError,
    canonical_json,
    collision_key,
    contained,
    private_parents,
    regular,
    workspace_path,
)
from .workspace import read_manifest, read_metadata


class Reader(Protocol):
    def read(self, size: int, /) -> bytes: ...


def measure(
    stream: Reader, output: IO[bytes] | None = None, *, limit: int | None = None
) -> tuple[str, int]:
    """Hash actual bytes in bounded chunks, optionally copying them."""
    digest = sha256()
    size = 0
    while chunk := stream.read(1024 * 1024):
        digest.update(chunk)
        size += len(chunk)
        if limit is not None and size > limit:
            raise StorageError("Stream exceeds expected size")
        if output is not None and output.write(chunk) != len(chunk):
            raise StorageError("Incomplete stream write")
    return digest.hexdigest(), size


def _publish_manifest(path: Path, data: bytes) -> None:
    with NamedTemporaryFile(dir=path.parent, delete_on_close=False) as temp:
        if temp.write(data) != len(data):
            raise StorageError("Short manifest write")
        temp.close()
        Path(temp.name).replace(path)


def register(
    root: Path,
    workspace_id: str,
    source: Path | Contract,
    *,
    artifact_id: str,
    kind: str,
    destination: str,
    media_type: str,
    provenance: GenerationProvenance | None = None,
    input_ids: tuple[str, ...] = (),
) -> ArtifactReference:
    """Copy original file bytes or encode a domain document under a fresh ID."""
    with writer(root, workspace_id):
        return _register(
            root,
            workspace_id,
            source,
            artifact_id=artifact_id,
            kind=kind,
            destination=destination,
            media_type=media_type,
            provenance=provenance,
            input_ids=input_ids,
        )


def register_stream(
    root: Path, workspace_id: str, stream: BinaryIO, expected: ArtifactReference
) -> ArtifactReference:
    """Consume and close a stream, registering only the exact expected bytes."""
    with writer(root, workspace_id):
        return _register(
            root,
            workspace_id,
            stream,
            expected=expected,
            artifact_id=expected.artifact_id,
            kind=expected.kind,
            destination=expected.relative_path,
            media_type=expected.media_type,
        )


def _check_destination(
    folder: Path, destination: str, history: ArtifactManifest
) -> None:
    """Check every prefix against disk and history before creating parents."""
    parts = destination.split("/")
    if len(parts) > MAX_TREE_DEPTH + 1 or any(len(part) > 255 for part in parts):
        raise StorageError("Artifact path exceeds workspace limits")
    known: dict[str, str] = {}
    for entry in history.entries:
        path = Path(entry.reference.relative_path)
        for component in (path, *path.parents):
            known[collision_key(str(component))] = str(component)
    current = folder
    for index, part in enumerate(parts):
        prefix = "/".join(parts[: index + 1])
        if known.get(collision_key(prefix), prefix) != prefix:
            raise StorageError("Conflicting registered component")
        if current.is_dir():
            if any(
                collision_key(p.name) == collision_key(part) and p.name != part
                for p in current.iterdir()
            ):
                raise StorageError("Conflicting physical component")
        current = current / part
        if current.exists() and index < len(parts) - 1:
            trusted(current.lstat(), folder=True)


def _register(
    root: Path,
    workspace_id: str,
    source: Path | Contract | BinaryIO,
    *,
    expected: ArtifactReference | None = None,
    artifact_id: str,
    kind: str,
    destination: str,
    media_type: str,
    provenance: GenerationProvenance | None = None,
    input_ids: tuple[str, ...] = (),
) -> ArtifactReference:
    """Copy original file bytes or encode a domain document under a fresh ID."""
    folder = workspace_path(root, workspace_id)
    read_metadata(folder)
    manifest = read_manifest(folder)
    TypeAdapter(PortablePath).validate_python(destination)
    if not destination.startswith("artifacts/"):
        raise StorageError("Destination must be under artifacts/")
    TypeAdapter(Identifier).validate_python(artifact_id)
    TypeAdapter(Identifier).validate_python(kind)
    TypeAdapter(Text).validate_python(media_type)
    imported = any(
        e.reference.artifact_id == "import-receipt" for e in manifest.entries
    )
    if imported:
        folded = collision_key(destination)
        if (
            folded.startswith(("artifacts/source/", "artifacts/import/"))
            or kind == "import-receipt"
            or any(
                e.reference.relative_path.casefold() == folded for e in manifest.entries
            )
        ):
            raise StorageError("Reserved import namespace")
    base = contained(folder, "artifacts")
    if not base.is_dir():
        raise StorageError("Missing artifacts directory")
    target = contained(folder, destination)
    _check_destination(folder, destination, manifest)
    if target.exists() or any(
        e.reference.artifact_id == artifact_id
        or e.reference.relative_path == destination
        or destination.startswith(e.reference.relative_path + "/")
        or e.reference.relative_path.startswith(destination + "/")
        for e in manifest.entries
    ):
        raise StorageError("Artifact ID or destination already in use")
    stream: BinaryIO = (
        regular(source).open("rb")
        if isinstance(source, Path)
        else BytesIO(canonical_json(source))
        if isinstance(source, Contract)
        else source
    )
    with stream:
        private_parents(target.parent)
        with NamedTemporaryFile(dir=target.parent, delete_on_close=False) as temp:
            checksum, size = measure(
                stream, temp.file, limit=expected.size_bytes if expected else None
            )
            temp.close()
            ref = ArtifactReference(
                schema_version="1.0",
                artifact_id=artifact_id,
                kind=kind,
                relative_path=destination,
                media_type=media_type,
                sha256=checksum,
                size_bytes=size,
            )
            if expected is not None and ref != expected:
                raise StorageError("Stream identity mismatch")
            entry = Registration(
                reference=ref,
                registered_at=datetime.now(UTC),
                provenance=provenance,
                input_ids=input_ids,
            )
            updated = ArtifactManifest(
                schema_version="1.0",
                workspace_id=workspace_id,
                entries=(*manifest.entries, entry),
            )
            data = canonical_json(updated)
            if imported and len(data) > MAX_IMPORT_DOCUMENT:
                raise StorageError("Import history exceeds verification limit")
            target.hardlink_to(temp.name)
    try:
        _publish_manifest(folder / "manifest.json", data)
    except OSError as error:
        raise StorageError(
            "Artifact published but unregistered. Run workspace verify."
        ) from error
    return ref
