"""Publish neutral narration bytes and bind them to the verified import."""

import os
from hashlib import sha256
from pathlib import Path
from secrets import token_hex

from .creative_packages import receipt
from .creative_packages.boundaries import trust_ancestor
from .creative_packages.import_models import ImportResult
from .creative_packages.transaction import read_at
from .domain import ArtifactReference, ScriptDocument
from .editorial_history import active, require
from .readiness import NarrationScriptExport
from .script_generation.budget import count_words
from .storage import linux as fs
from .storage.artifacts import _register
from .storage.paths import StorageError, canonical_json, collision_key
from .storage.workspace import read_manifest


class ExportConflict(StorageError):
    """Preserve conflicting transport or registration evidence."""


class IncompatibleText(StorageError):
    """A neutral export would require changing narrative content."""


def qualify_studio(studio: Path) -> None:
    """Require a trusted local transport tree before starting any imports."""
    with fs.directory(studio) as fd:
        fs.require_local(fd)
        fs.trusted(os.fstat(fd), folder=True)
        for parent in studio.absolute().parents:
            trust_ancestor(parent.lstat())
        _aliases(fd, "narration-scripts")
        if fs.present(fd, "narration-scripts"):
            with fs.directory(studio / "narration-scripts") as scripts:
                _check_directory(fd, scripts)


def _aliases(fd: int, name: str) -> None:
    key = collision_key(name)
    if any(other != name and collision_key(other) == key for other in os.listdir(fd)):
        raise ExportConflict("Ambiguous transport name")


def _check_directory(parent: int, child: int) -> None:
    fs.trusted(os.fstat(child), folder=True)
    if fs.mount_id(parent) != fs.mount_id(child):
        raise StorageError("Unexpected export mount")


def _directory(parent: Path, name: str) -> Path:
    with fs.directory(parent) as fd:
        _aliases(fd, name)
        try:
            os.mkdir(name, 0o700, dir_fd=fd)
        except FileExistsError:
            pass
        path = parent / name
        try:
            with fs.directory(path) as child:
                _check_directory(fd, child)
                os.fsync(child)
        except NotADirectoryError as exc:
            raise ExportConflict("Occupied export directory") from exc
        fs.bound(parent, fd)
        os.fsync(fd)
        return path


def _publish(folder: Path, name: str, data: bytes) -> bool:
    with fs.directory(folder) as fd:
        fs.trusted(os.fstat(fd), folder=True)
        _aliases(fd, name)
        created = False
        if not fs.present(fd, name):
            temp = ".pending-" + token_hex(16)
            with os.fdopen(
                os.open(
                    temp,
                    os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                    0o600,
                    dir_fd=fd,
                ),
                "wb",
            ) as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            if read_at(fd, temp, len(data)) != data:
                raise StorageError("Temporary export changed")
            fs.bound(folder, fd)
            try:
                fs.rename_exclusive(fd, temp, fd, name)
                created = True
            except FileExistsError:
                os.unlink(temp, dir_fd=fd)
        _aliases(fd, name)
        try:
            if read_at(fd, name, len(data)) != data:
                raise ExportConflict("Different export bytes")
        except StorageError as exc:
            raise ExportConflict("Unsafe or modified export") from exc
        os.fsync(fd)
        fs.bound(folder, fd)
        return created


def _selection(
    folder: Path, verified: receipt.Verified
) -> tuple[NarrationScriptExport, bytes]:
    manifest = read_manifest(folder)
    choice = active(folder, verified, manifest)
    selected = choice.script_id if choice else verified.receipt.script_id
    result = _registered(folder, verified, selected)
    if choice:
        require(choice.export_id == "narration-v1-" + receipt.digest(result[0]))
    return result


def _registered(
    folder: Path, verified: receipt.Verified, selected: str
) -> tuple[NarrationScriptExport, bytes]:
    entries = read_manifest(folder).entries
    ref = next(
        (e.reference for e in entries if e.reference.artifact_id == selected), None
    )
    if not ref:
        raise ExportConflict("Unknown registered script")
    script = receipt._document(folder, ref.relative_path, ScriptDocument)
    require(receipt.digest(script) == ref.sha256 and script.episode_id == folder.name)
    if selected == verified.receipt.script_id:
        require(ref.sha256 == verified.script_hash)
    return describe(verified, ref, script)


def describe(
    verified: receipt.Verified, ref: ArtifactReference, script: ScriptDocument
) -> tuple[NarrationScriptExport, bytes]:
    """Derive the exact F.4 identity for a verified or proposed script."""
    text = script.narrative_text()
    if text.startswith("\ufeff") or text.endswith(("\n", "\r")):
        raise IncompatibleText("Cannot alter narrative boundaries")
    data = text.encode("utf-8")
    digest = sha256(data).hexdigest()
    return NarrationScriptExport(
        schema_version="1.0",
        episode_id=script.episode_id,
        receipt_sha256=verified.receipt_hash,
        script=ref,
        script_id=script.script_id,
        language=script.language,
        canonical_sha256=digest,
        format_version="1.0",
        export_sha256=digest,
        relative_path=f"narration-scripts/{script.episode_id}/{digest}.txt",
        size_bytes=len(data),
        character_count=len(text),
        word_count=count_words(text),
    ), data


def export_script(
    studio: Path, root: Path, result: ImportResult
) -> tuple[NarrationScriptExport, bool]:
    """Reverify under a fresh writer lease and resume across the two roots."""
    episode = result.episode_id
    if not episode or result.status not in ("IMPORTED", "ALREADY_IMPORTED"):
        raise StorageError("No successful import")
    folder = root / episode
    with fs.writer(root, episode), fs.directory(folder) as fd:
        verified = receipt.verify_import(folder)
        receipt.require(
            verified.receipt.normalized_fingerprint == result.normalized_fingerprint
            and verified.receipt.evidence()
            == (result.stored_provenance or result.incoming_provenance)
        )
        export, data = _selection(folder, verified)
        return publish_export(studio, folder, fd, export, data)


def publish_export(
    studio: Path, folder: Path, fd: int, export: NarrationScriptExport, data: bytes
) -> tuple[NarrationScriptExport, bool]:
    """Publish and register under the caller's existing episode lease."""
    root, episode = folder.parent, folder.name
    key = "narration-v1-" + receipt.digest(export)
    path = f"artifacts/narration/{key}.json"
    inputs = ("import-receipt", export.script.artifact_id)
    registered = False
    for entry in read_manifest(folder).entries:
        ref = entry.reference
        if ref.artifact_id == key or collision_key(ref.relative_path) == collision_key(
            path
        ):
            if (
                ref.artifact_id != key
                or ref.relative_path != path
                or ref.kind != "narration-export"
                or ref.media_type != "application/json"
                or entry.input_ids != inputs
                or (folder / path).read_bytes() != canonical_json(export)
            ):
                raise ExportConflict("Conflicting export evidence")
            registered = True
    fs.bound(folder, fd)
    qualify_studio(studio)
    destination = _directory(_directory(studio, "narration-scripts"), episode)
    created = _publish(destination, Path(export.relative_path).name, data)
    fs.bound(folder, fd)
    if not registered:
        # The caller already holds the same non-reentrant episode lock.
        _register(
            root,
            episode,
            export,
            artifact_id=key,
            kind="narration-export",
            destination=path,
            media_type="application/json",
            input_ids=inputs,
        )
    return export, created
