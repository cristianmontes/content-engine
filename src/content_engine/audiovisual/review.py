"""Derive timing groups without changing raw recognition or editorial words."""

import unicodedata
from datetime import UTC, datetime
from itertools import groupby
from typing import Literal

from pydantic import Field

from ..creative_packages.normalization import fingerprint
from ..creative_packages.receipt import digest
from ..domain.common import Contract, Identifier, Record, Sha256, Text
from ..storage.manifest import Timestamp
from .alignment import _TOKEN, _key
from .models import Alignment, Binding, Match, SceneText

type Verdict = Literal["asr-error", "confirmed", "spoken-error", "spoken-omission"]
type Category = Literal[
    "exact",
    "segmentation",
    "warning",
    "confidence",
    "substitution",
    "missing",
    "extra",
    "ambiguous",
    "timing",
    "weak-group",
]


class Context(Record):
    episode_id: Identifier
    export_id: Identifier
    export_sha256: Sha256
    wav_sha256: Sha256
    transcript_sha256: Sha256
    alignment_sha256: Sha256


class Request(Record):
    issue: Sha256
    operator: Identifier
    reason: Text = Field(max_length=2000)
    decision: Verdict


class Decision(Contract):
    context: Context
    request: Request
    recorded_at: Timestamp
    edits: tuple[Match, ...] = Field(min_length=1)


class Derived(Decision):
    """Projection of an existing human decision, retaining its original timestamp."""

    original: Decision
    source_review: Sha256
    evidence_sha256: Sha256


class Group(Record):
    edits: tuple[Match, ...] = Field(min_length=1)
    category: Category
    issue: Sha256 | None
    choices: tuple[Verdict, ...]
    decision: Derived | Decision | None
    state: Literal["EXACT", "AUTOMATIC", "WARNING", "HUMAN", "BLOCKED"]


class Effective(Binding):
    context: Context
    scenes: tuple[SceneText, ...]
    raw_wer: float
    raw_coverage: float
    groups: tuple[Group, ...]
    status: Literal["MATCHED", "REVIEW"]


class Conflict(ValueError):
    """An operator request does not match a current actionable discrepancy."""


def _token(text: str) -> str:
    tokens = _TOKEN.findall(unicodedata.normalize("NFC", text))
    return _key(tokens[0]) if len(tokens) == 1 else ""


def _partition(edits: tuple[Match, ...]) -> list[tuple[Match, ...]]:
    """Require complete agreement of an entire nonmatching run.

    Intersect cumulative character boundaries. Each common boundary is
    mandatory, and each interval must have exactly one word on one side.
    """
    left = [_key(e.canonical_word) for e in edits if e.canonical_word]
    right = [_token(e.heard.word) for e in edits if e.heard]
    if not all(right) or "".join(left) != "".join(right):
        return []
    parts = []
    start = 0
    a = b = 0
    for i, e in enumerate(edits):
        if e.canonical_word:
            a += len(_key(e.canonical_word))
        if e.heard:
            b += len(_token(e.heard.word))
        if a != b:
            continue
        part = edits[start : i + 1]
        pairs = {(x.segment_id, x.scene_id) for x in part if x.canonical_word}
        counts = (
            sum(x.canonical_word is not None for x in part),
            sum(x.heard is not None for x in part),
        )
        if len(pairs) != 1 or min(counts) != 1 or max(counts) < 2:
            return []
        parts.append(part)
        start = i + 1
    return parts


def classify(raw: Alignment, context: Context) -> tuple[Group, ...]:
    """Classify the raw path conservatively before applying any operator evidence."""
    groups = []
    edits = raw.edits
    previous_end = 0.0

    def add(part: tuple[Match, ...], category: Category) -> None:
        nonlocal previous_end
        for e in part:
            word = e.heard
            if word:
                if word.start < previous_end or word.end <= word.start:
                    category = "timing"
                previous_end = max(previous_end, word.end)
        choices: tuple[Verdict, ...] = ()
        if category in ("confidence", "weak-group"):
            choices = ("confirmed", "spoken-error")
        elif category == "substitution":
            choices = ("asr-error", "spoken-error")
        elif category == "missing":
            choices = ("spoken-omission",)
        elif category == "extra":
            choices = ("spoken-error",)
        issue = (
            fingerprint(
                [
                    "review-v1",
                    context.model_dump(),
                    category,
                    [x.model_dump() for x in part],
                ]
            )
            if choices
            else None
        )
        groups.append(
            Group(
                edits=part,
                category=category,
                issue=issue,
                choices=choices,
                decision=None,
                state="EXACT"
                if category == "exact"
                else "AUTOMATIC"
                if category == "segmentation"
                else "WARNING"
                if category == "warning"
                else "BLOCKED",
            )
        )

    i = 0
    for equal, items in groupby(edits, key=lambda e: e.operation == "equal"):
        run = tuple(items)
        if equal:
            for e in run:
                interior = 0 < i < len(edits) - 1 and all(
                    not neighbor.uncertain and neighbor.scene_id == e.scene_id
                    for neighbor in (edits[i - 1], edits[i + 1])
                )
                add(
                    (e,),
                    "exact"
                    if not e.uncertain
                    else "warning"
                    if interior
                    else "confidence",
                )
                i += 1
            continue
        end = i + len(run)
        parts = _partition(run)
        # A neighbouring identical token could be consumed instead.
        left = [_key(e.canonical_word) for e in run if e.canonical_word]
        right = [_token(e.heard.word) for e in run if e.heard]
        repeated = any(
            (i > 0 and _key(edits[i - 1].canonical_word or "") == side[0])
            or (end < len(edits) and _key(edits[end].canonical_word or "") == side[-1])
            for side in (left, right)
            if side
        )
        if repeated:
            add(run, "ambiguous")
        elif parts:
            for part in parts:
                weak = any(e.heard and e.heard.probability < 0.6 for e in part)
                add(part, "weak-group" if weak else "segmentation")
        elif len(run) > 1:
            add(run, "ambiguous")
        elif run[0].operation == "delete":
            add(run, "missing")
        elif run[0].operation == "insert":
            add(run, "extra")
        else:
            add(run, "substitution")
        i = end
    return tuple(groups)


def resolve(
    context: Context,
    groups: tuple[Group, ...],
    history: tuple[Decision, ...],
    request: Request | None,
) -> tuple[tuple[Group, ...], Decision | None]:
    """Check the complete decision against fresh evidence, including on replay."""
    issues = {g.issue: g for g in groups if g.issue}
    if len(issues) != sum(g.issue is not None for g in groups):
        raise Conflict("Ambiguous issue")
    active: dict[str, Decision] = {}
    for item in history:
        key = item.request.issue
        group = issues.get(key)
        if (
            not group
            or key in active
            or item.context != context
            or item.edits != group.edits
            or item.request.decision not in group.choices
        ):
            raise Conflict("Inconsistent review history")
        active[key] = item
    new = None
    if request:
        key = request.issue
        group = issues.get(key)
        if not group or request.decision not in group.choices:
            raise Conflict("Stale or inapplicable issue")
        if key in active:
            if active[key].request != request:
                raise Conflict("Conflicting decision")
        else:
            new = Decision(
                schema_version="1.0",
                context=context,
                request=request,
                recorded_at=datetime.now(UTC),
                edits=group.edits,
            )
            active[key] = new
    result = []
    for g in groups:
        if g.issue and g.issue in active:
            item = active[g.issue]
            g = g.model_copy(
                update={
                    "decision": item,
                    "state": "HUMAN"
                    if item.request.decision in ("asr-error", "confirmed")
                    else "BLOCKED",
                    "choices": (),
                }
            )
        result.append(g)
    return tuple(result), new


def effective(
    binding: Binding, raw: Alignment, context: Context, groups: tuple[Group, ...]
) -> Effective:
    """Preserve every edit and require a timing anchor for every scene."""
    if (
        context.episode_id != raw.episode_id
        or any(
            getattr(binding, k) != getattr(raw, k)
            for k in Binding.model_fields
            if k != "cache_key"
        )
        or context.alignment_sha256 != digest(raw)
        or context.transcript_sha256 != raw.transcript_sha256
        or tuple(e for g in groups for e in g.edits) != raw.edits
    ):
        raise Conflict("Unrelated raw alignment")
    blocked = any(g.state == "BLOCKED" for g in groups) or {
        s.scene_id for s in raw.scenes
    } != {e.scene_id for e in raw.edits if e.scene_id}
    return Effective(
        **binding.model_dump(),
        context=context,
        scenes=raw.scenes,
        raw_wer=raw.wer,
        raw_coverage=raw.coverage,
        groups=groups,
        status="REVIEW" if blocked else "MATCHED",
    )
