"""Stream local artifacts and publish their manifest entries."""

from datetime import UTC, datetime
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import IO, BinaryIO

from pydantic import TypeAdapter

from ..domain import ArtifactReference, GenerationProvenance
from ..domain.artifacts import PortablePath
from ..domain.common import Contract, Identifier, Text
from .manifest import ArtifactManifest, Registration
from .paths import StorageError, canonical_json, contained, regular, workspace_path
from .workspace import read_manifest, read_metadata


def measure(stream: BinaryIO, output: IO[bytes] | None = None) -> tuple[str, int]:
    """Hash actual bytes in bounded chunks, optionally copying them."""
    digest = sha256()
    size = 0
    while chunk := stream.read(1024 * 1024):
        digest.update(chunk)
        size += len(chunk)
        if output is not None:
            output.write(chunk)
    return digest.hexdigest(), size


def _publish_manifest(path: Path, data: bytes) -> None:
    with NamedTemporaryFile(dir=path.parent, delete_on_close=False) as temp:
        temp.write(data)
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
    folder = workspace_path(root, workspace_id)
    read_metadata(folder)
    manifest = read_manifest(folder)
    TypeAdapter(PortablePath).validate_python(destination)
    if not destination.startswith("artifacts/"):
        raise StorageError("Destination must be under artifacts/")
    TypeAdapter(Identifier).validate_python(artifact_id)
    TypeAdapter(Identifier).validate_python(kind)
    TypeAdapter(Text).validate_python(media_type)
    base = contained(folder, "artifacts")
    if not base.is_dir():
        raise StorageError("Missing artifacts directory")
    target = contained(folder, destination)
    if target.exists() or any(
        e.reference.artifact_id == artifact_id
        or e.reference.relative_path == destination
        or destination.startswith(e.reference.relative_path + "/")
        or e.reference.relative_path.startswith(destination + "/")
        for e in manifest.entries
    ):
        raise StorageError("Artifact ID or destination already in use")
    stream = (
        regular(source).open("rb")
        if isinstance(source, Path)
        else BytesIO(canonical_json(source))
    )
    with stream:
        target.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=target.parent, delete_on_close=False) as temp:
            checksum, size = measure(stream, temp.file)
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
            target.hardlink_to(temp.name)
    try:
        _publish_manifest(folder / "manifest.json", data)
    except OSError as error:
        raise StorageError(
            "Artifact published but unregistered. Run workspace verify."
        ) from error
    return ref
