"""Ordered editorial text."""

from typing import Self

from pydantic import Field, model_validator

from .common import Contract, Identifier, Language, Record, Text
from .provenance import GenerationProvenance


class NarrativeSegment(Record):
    """One editorial unit with optional creative guidance."""

    segment_id: Identifier
    role: Text
    text: Text
    visual_guidance: Text | None = None
    emphasis: Text | None = None


class ScriptDocument(Contract):
    """Use array position as the sole ordering authority."""

    episode_id: Identifier
    language: Language
    script_id: Identifier
    title: Text
    segments: tuple[NarrativeSegment, ...] = Field(min_length=1)
    provenance: GenerationProvenance | None = None
    editorial_notes: Text | None = None

    @model_validator(mode="after")
    def unique_segments(self) -> Self:
        """Require unambiguous segment references."""
        if len({s.segment_id for s in self.segments}) != len(self.segments):
            raise ValueError("duplicate segment identifier")
        return self

    def narrative_text(self) -> str:
        """Join unchanged segment texts with a blank line."""
        return "\n\n".join(s.text for s in self.segments)
