"""Preflight an editorial batch, then publish independent episode selections."""

import os
from contextlib import nullcontext
from pathlib import Path
from typing import Literal

from pydantic import TypeAdapter

from .creative_packages import receipt
from .creative_packages.boundaries import WorkspaceBoundary, workspace_boundary
from .creative_packages.contracts import Script
from .creative_packages.transaction import read_at
from .domain import ArtifactReference, ScriptDocument
from .domain.common import Contract, Identifier, Record
from .editorial_history import (
    Base,
    EditorialBatch,
    Evidence,
    Revision,
    Selection,
    active,
    load_batch,
    require,
)
from .narration_export import (
    _aliases,
    _check_directory,
    _registered,
    describe,
    publish_export,
    qualify_studio,
)
from .readiness import NarrationScriptExport
from .storage import linux as fs
from .storage.artifacts import _register
from .storage.paths import canonical_json
from .storage.workspace import read_manifest


class EditorialResult(Record):
    """Summarize the requested target separately from the current choice."""

    episode_id: str
    active_revision: str
    selection_id: str | None
    target_revision: str
    history: tuple[str, ...]
    seconds: int | float
    export: NarrationScriptExport
    changed: bool


def _artifact(
    folder: Path,
    key: str,
    kind: str,
    doc: Contract,
    inputs: tuple[str, ...],
    write: bool,
) -> ArtifactReference:
    path = f"artifacts/editorial/{key}.json"
    expected = ArtifactReference(
        schema_version="1.0",
        artifact_id=key,
        kind=kind,
        relative_path=path,
        media_type="application/json",
        sha256=receipt.digest(doc),
        size_bytes=len(canonical_json(doc)),
    )
    for entry in read_manifest(folder).entries:
        if (
            entry.reference.artifact_id == key
            or entry.reference.relative_path.casefold() == path
        ):
            require(entry.reference == expected and entry.input_ids == inputs)
            return expected
    if write:
        actual = _register(
            folder.parent,
            folder.name,
            doc,
            artifact_id=key,
            kind=kind,
            destination=path,
            media_type="application/json",
            input_ids=inputs,
        )
        require(actual == expected)
    return expected


def _transport(
    studio: Path, export: NarrationScriptExport, data: bytes, *, optional: bool = False
) -> None:
    path = studio / export.relative_path
    with fs.directory(path.parent.parent) as base, fs.directory(path.parent) as fd:
        _check_directory(base, fd)
        _aliases(base, export.episode_id)
        _aliases(fd, path.name)
        if optional and not fs.present(fd, path.name):
            return
        require(
            os.stat(path.name, dir_fd=fd, follow_symlinks=False).st_size == len(data)
            and read_at(fd, path.name, len(data)) == data
        )
        fs.bound(path.parent, fd)


def _episode(
    studio: Path,
    boundary: WorkspaceBoundary,
    episode: str,
    *,
    write: bool = False,
    row: Base | None = None,
    batch: EditorialBatch | None = None,
    digest: str | None = None,
    select: str | None = None,
    expected: EditorialResult | None = None,
) -> EditorialResult:
    root = boundary.root
    folder = root / episode
    boundary.check_anchor()
    with (
        fs.writer(root, episode) if write else nullcontext(),
        fs.directory(folder) as fd,
    ):
        require(fs.mount_id(fd) == fs.mount_id(boundary.fd))
        with fs.directory(root / ".locks") as locks:
            require(not fs.present(locks, episode + ".pending"))
        verified = receipt.verify_import(folder)
        manifest = read_manifest(folder)
        current = active(folder, verified, manifest)
        chosen = current.revision_id if current else "original"
        selection_id = current.key if current else None
        if expected:
            require(
                expected.selection_id == selection_id
                and expected.export.receipt_sha256 == verified.receipt_hash
            )
        revisions: dict[str, Evidence] = {}
        for entry in manifest.entries:
            ref = entry.reference
            if ref.kind == "editorial-revision":
                stored = receipt._document(folder, ref.relative_path, Evidence)
                require(
                    stored.key == ref.artifact_id
                    and stored.batch_id not in revisions
                    and stored.receipt_sha256 == verified.receipt_hash
                )
                revisions[stored.batch_id] = stored
        original, raw = _registered(folder, verified, verified.receipt.script_id)
        original_key = "narration-v1-" + receipt.digest(original)
        require(
            any(
                e.reference.artifact_id == original_key
                and e.reference.kind == "narration-export"
                and e.reference.sha256 == receipt.digest(original)
                and e.input_ids == ("import-receipt", original.script.artifact_id)
                for e in manifest.entries
            )
        )
        _transport(studio, original, raw)
        evidence = None
        if row:
            assert batch and digest
            require(
                original.export_sha256 == row.base_export_sha256
                and batch.language == original.language
            )
            if isinstance(row, Revision):
                evidence = Evidence(
                    schema_version="1.0",
                    batch_id=batch.batch_id,
                    input_sha256=digest,
                    language=batch.language,
                    receipt_sha256=verified.receipt_hash,
                    revision=row,
                )
        if current:
            _transport(studio, *_registered(folder, verified, current.script_id))
        target = select or (evidence.batch_id if evidence else chosen)
        if evidence:
            require(target not in revisions or revisions[target] == evidence)
        elif target != "original":
            require(target in revisions)
            evidence = revisions[target]
        changed = False
        if evidence:
            script = evidence.derive(
                folder, receipt._document(folder, receipt.SCRIPT, ScriptDocument)
            )
            inputs = (verified.receipt.script_id, evidence.key)
            ref = _artifact(folder, script.script_id, "script", script, inputs, False)
            export, data = describe(verified, ref, script)
            seconds = evidence.revision.target_duration_seconds
            require(export.export_sha256 == evidence.revision.export_sha256)
            _transport(studio, export, data, optional=True)
            fs.bound(folder, fd)
            _artifact(
                folder,
                evidence.key,
                "editorial-revision",
                evidence,
                (original_key,),
                write,
            )
            if write:
                _artifact(folder, script.script_id, "script", script, inputs, True)
                revisions[target] = evidence
        else:
            export, data = original, raw
            seconds = Script.model_validate_json(
                (folder / "artifacts/source/script.json").read_bytes()
            ).target_duration_seconds
        if write:
            fs.bound(folder, fd)
            publish_export(studio, folder, fd, export, data)
            if chosen != target:
                event = Selection(
                    schema_version="1.0",
                    revision_id=target,
                    script_id=export.script.artifact_id,
                    export_id="narration-v1-" + receipt.digest(export),
                    previous=current.key if current else None,
                )
                fs.bound(folder, fd)
                _artifact(
                    folder, event.key, "editorial-selection", event, event.inputs, True
                )
                selection_id = event.key
                changed = True
                chosen = target
        fs.bound(folder, fd)
        return EditorialResult(
            episode_id=episode,
            active_revision=chosen,
            selection_id=selection_id,
            target_revision=target,
            history=("original", *revisions),
            seconds=seconds,
            export=export,
            changed=changed,
        )


def run_editorial(
    studio: Path,
    root: Path,
    action: Literal["preview", "apply", "select", "status"],
    *,
    document: Path | None = None,
    episode: str | None = None,
    revision: str | None = None,
) -> list[EditorialResult]:
    """No preview authorizes a write. Validate the entire batch before changing it."""
    qualify_studio(studio)
    with workspace_boundary(
        root,
        inbox=studio / "inbox",
        transport_root=studio,
        profile=document,
        policy=None,
    ) as boundary:
        require(boundary.anchor == boundary.root)
        if action in ("select", "status"):
            ep = TypeAdapter(Identifier).validate_python(episode)
            if action == "select":
                TypeAdapter(Identifier).validate_python(revision)
            return [
                _episode(
                    studio, boundary, ep, write=action == "select", select=revision
                )
            ]
        if not document:
            raise ValueError("Missing document")
        batch, digest = load_batch(document)

        def evaluate(
            row: Base, expected: EditorialResult | None = None
        ) -> EditorialResult:
            return _episode(
                studio,
                boundary,
                row.episode_id,
                write=expected is not None,
                expected=expected,
                row=row,
                batch=batch,
                digest=digest,
            )

        rows = sorted((*batch.revisions, *batch.unchanged), key=lambda r: r.episode_id)
        if episode is not None:
            selected = TypeAdapter(Identifier).validate_python(episode)
            rows = [r for r in rows if r.episode_id == selected]
            require(len(rows) == 1)
        results = [evaluate(row) for row in rows]
        if action == "apply":
            require(load_batch(document)[1] == digest)
            for i, row in enumerate(rows):
                if isinstance(row, Revision):
                    results[i] = evaluate(row, results[i])
        return results
