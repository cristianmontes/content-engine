"""Structural checks and non-blocking editorial guidance."""

from pydantic import ValidationError

from ..domain import ScriptDocument
from ..domain.common import Record
from .budget import Budget, count_words
from .prompt import ScriptRequest


class Assessment(Record):
    """Review findings without implying approval."""

    valid: bool
    errors: tuple[str, ...]
    warnings: tuple[str, ...] = ()
    budget: Budget
    word_count: int | None = None
    deviation_words: int | None = None


def assess(request: ScriptRequest, script: ScriptDocument) -> Assessment:
    """Check an already parsed manual or provider response against its request."""
    errors = []
    warnings = []
    if script.episode_id != request.episode_id:
        errors.append("episode_mismatch")
    if script.language != request.language:
        errors.append("language_mismatch")
    count = count_words(script.narrative_text())
    if not count:
        errors.append("empty_narrative")
    budget = request.budget
    if not budget.minimum_words <= count <= budget.maximum_words:
        warnings.append("outside_word_budget")
    if script.segments[0].role.strip().casefold() != "hook":
        warnings.append("missing_opening_hook")
    if script.segments[-1].role.strip().casefold() not in {"closing", "resolution"}:
        warnings.append("missing_closing")
    return Assessment(
        valid=not errors,
        errors=tuple(errors),
        warnings=tuple(warnings),
        budget=budget,
        word_count=count,
        deviation_words=count - budget.target_words,
    )


def parse_candidate(
    request: ScriptRequest, raw: bytes
) -> tuple[Assessment, ScriptDocument | None]:
    """Parse untrusted input without returning field values in error messages."""
    try:
        script = ScriptDocument.model_validate_json(raw)
    except ValidationError as error:
        issue = error.errors(include_input=False)[0]
        code = "invalid_json" if issue["type"] == "json_invalid" else "invalid_script"
        return Assessment(
            valid=False, errors=(code, issue["msg"]), budget=request.budget
        ), None
    report = assess(request, script)
    return report, script if report.valid else None
