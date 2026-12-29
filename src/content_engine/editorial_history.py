"""Editorial v1 interchange and immutable, manifest-ordered script choices."""

from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from typing import Self

from pydantic import Field, model_validator

from .creative_packages import receipt
from .creative_packages.contracts import Seconds, Storyboard
from .creative_packages.mapping import Identifiers
from .creative_packages.parsing import _object
from .creative_packages.report import Limits
from .creative_packages.transaction import source
from .domain import ScriptDocument
from .domain.common import Contract, Identifier, Language, Record, Sha256, Text
from .readiness import NarrationScriptExport
from .storage.manifest import ArtifactManifest
from .storage.paths import StorageError


class RevisionConflict(StorageError):
    """The requested editorial identity contradicts preserved evidence."""


def require(valid: bool) -> None:
    if not valid:
        raise RevisionConflict("Editorial evidence mismatch")


class SegmentEdit(Record):
    segment_id: Identifier
    scene_id: Identifier
    text: Text
    suggested_duration_seconds: Seconds


class Base(Record):
    episode_id: Identifier
    base_export_sha256: Sha256


class Revision(Base):
    source: Text
    export_sha256: Sha256
    target_duration_seconds: Seconds
    segments: tuple[SegmentEdit, ...] = Field(min_length=1, max_length=4096)

    @model_validator(mode="after")
    def consistent(self) -> Self:
        text = "\n\n".join(s.text for s in self.segments)
        if (
            text.startswith("\ufeff")
            or text.endswith(("\r", "\n"))
            or sha256(text.encode()).hexdigest() != self.export_sha256
            or len({s.segment_id for s in self.segments}) != len(self.segments)
            or len({s.scene_id for s in self.segments}) != len(self.segments)
            or sum(Decimal(str(s.suggested_duration_seconds)) for s in self.segments)
            != Decimal(str(self.target_duration_seconds))
        ):
            raise ValueError("Invalid canonical text, identities or timing")
        return self


class EditorialBatch(Contract):
    """Wire document. An episode belongs to exactly one group."""

    batch_id: Identifier
    language: Language
    revisions: tuple[Revision, ...]
    unchanged: tuple[Base, ...]

    @model_validator(mode="after")
    def unique(self) -> Self:
        rows = (*self.revisions, *self.unchanged)
        if (
            self.batch_id == "original"
            or not rows
            or len({r.episode_id for r in rows}) != len(rows)
        ):
            raise ValueError("Expected distinct episodes and a new revision ID")
        return self


def load_batch(path: Path) -> tuple[EditorialBatch, str]:
    """Reject duplicate keys and Python field names on the external wire."""
    limits = Limits()
    with source(path) as f:
        raw = f.read(limits.json_bytes + 1)
    if len(raw) > limits.json_bytes:
        raise ValueError("Oversize editorial document")
    payload = _object(raw, limits)
    batch = EditorialBatch.model_validate_json(raw)
    if batch.model_dump(mode="json", by_alias=True) != payload:
        raise ValueError("Use exact interchange names")
    return batch, sha256(raw).hexdigest()


class Evidence(Contract):
    """Retain exact episode edits and the digest of their enclosing input."""

    batch_id: Identifier
    input_sha256: Sha256
    receipt_sha256: Sha256
    language: Language
    revision: Revision

    @property
    def key(self) -> str:
        return "revision-" + sha256(self.batch_id.encode()).hexdigest()

    def derive(self, folder: Path, base: ScriptDocument) -> ScriptDocument:
        rev = self.revision
        require(
            rev.episode_id == base.episode_id == folder.name
            and base.language == self.language
            and sha256(base.narrative_text().encode()).hexdigest()
            == rev.base_export_sha256
        )
        board = Storyboard.model_validate_json(
            (folder / "artifacts/source/storyboard.json").read_bytes()
        )
        require(len(rev.segments) == len(base.segments) == len(board.scenes))
        ids = Identifiers()
        for old, scene, new in zip(
            base.segments, board.scenes, rev.segments, strict=True
        ):
            require(
                old.segment_id == new.segment_id
                and ids.assign("scene", scene.scene_id) == new.scene_id
                and len(scene.script_segment_ids) == 1
                and ids.assign("segment", scene.script_segment_ids[0]) == old.segment_id
            )
        return base.model_copy(
            update={
                "script_id": "script-" + receipt.digest(self),
                "segments": tuple(
                    old.model_copy(update={"text": edit.text})
                    for old, edit in zip(base.segments, rev.segments, strict=True)
                ),
            }
        )


class Selection(Contract):
    """The last verified selection in registration order controls export."""

    revision_id: Identifier
    script_id: Identifier
    export_id: Identifier
    previous: Identifier | None

    @property
    def key(self) -> str:
        return "selection-" + receipt.digest(self)

    @property
    def inputs(self) -> tuple[str, ...]:
        return (self.export_id,) + ((self.previous,) if self.previous else ())


def active(
    folder: Path, verified: receipt.Verified, manifest: ArtifactManifest
) -> Selection | None:
    """Validate the append-only selection chain, including rollback to original."""
    previous = None
    entries = {entry.reference.artifact_id: entry for entry in manifest.entries}
    for entry in manifest.entries:
        ref = entry.reference
        if ref.kind != "editorial-selection":
            continue
        event = receipt._document(folder, ref.relative_path, Selection)
        require(
            event.key == ref.artifact_id
            and entry.input_ids == event.inputs
            and event.previous == previous
        )
        binding = entries[event.export_id]
        require(
            binding.reference.kind == "narration-export"
            and binding.input_ids == ("import-receipt", event.script_id)
        )
        export = receipt._document(
            folder, binding.reference.relative_path, NarrationScriptExport
        )
        require(
            event.export_id == "narration-v1-" + receipt.digest(export)
            and export.receipt_sha256 == verified.receipt_hash
            and export.script == entries[event.script_id].reference
        )
        previous = event.key
    if not previous:
        return None
    if event.revision_id == "original":
        require(event.script_id == verified.receipt.script_id)
    else:
        script = entries[event.script_id]
        require(
            len(script.input_ids) == 2
            and script.input_ids[0] == verified.receipt.script_id
        )
        edit = entries[script.input_ids[1]].reference
        require(edit.kind == "editorial-revision")
        evidence = receipt._document(folder, edit.relative_path, Evidence)
        require(
            evidence.receipt_sha256 == verified.receipt_hash
            and evidence.batch_id == event.revision_id
            and edit.artifact_id == evidence.key
        )
        derived = evidence.derive(
            folder, receipt._document(folder, receipt.SCRIPT, ScriptDocument)
        )
        require(
            derived.script_id == event.script_id
            and receipt.digest(derived) == script.reference.sha256
            and export.export_sha256 == evidence.revision.export_sha256
        )
    return event
