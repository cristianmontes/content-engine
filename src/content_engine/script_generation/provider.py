"""Typed boundary for future adapters. No runtime provider is configured."""

from typing import Protocol

from pydantic import NonNegativeInt

from ..domain import GenerationProvenance, ScriptDocument
from ..domain.common import Record
from .prompt import ScriptRequest


class ProviderFailure(Exception):
    """A future adapter must supply a sanitized, actionable failure message."""


class ProviderResult(Record):
    """Structured response with optional measured usage and attribution."""

    script: ScriptDocument
    provenance: GenerationProvenance | None = None
    input_tokens: NonNegativeInt | None = None
    output_tokens: NonNegativeInt | None = None


class ScriptProvider(Protocol):
    """An adapter returns a structured response or raises ProviderFailure."""

    def generate(self, request: ScriptRequest) -> ProviderResult:
        """Submit a prepared request to the selected runtime."""
        ...
