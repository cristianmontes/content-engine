"""Spanish cinematic typography proposals. All intervals are half open."""

import re
from dataclasses import dataclass, field
from typing import Annotated

from pydantic import Field, PositiveInt

from ..domain.common import Contract, Record, Sha256, Text
from .direction import CaptionPlan
from .identities import key
from .resolver import Review

type Pixel = Annotated[int, Field(ge=0, le=1920)]


class Policy(Contract):
    margin: Annotated[int, Field(ge=8, le=360)] = 64
    preferred_width: Annotated[int, Field(ge=1, le=1080)] = 675
    title_width: Annotated[int, Field(ge=360, le=1064)] = 952
    minimum_size: Annotated[int, Field(ge=32, le=182)] = 56
    two_lines: bool = True
    min_ms: PositiveInt = 800
    max_ms: PositiveInt = 4500
    max_cps: PositiveInt = 26
    max_words: Annotated[int, Field(ge=2, le=16)] = 9
    balance: Annotated[float, Field(ge=0, le=1)] = 0.45
    bottom: Pixel = 1630
    alternatives: tuple[Pixel, ...] = (1190,)
    pause_ms: PositiveInt = 220
    connectors: tuple[Text, ...] = tuple(
        "la el un una unos unas los las a al de del con por para "
        "hacia en hasta sin su sus y que se le lo no había iba".split()
    )
    keywords: tuple[Text, ...] = tuple(
        "alas cera laberinto tridente espada fuego rayo espuma mar "
        "destino muerte libertad belleza oro corazón sol cielo".split()
    )
    actions: tuple[Text, ...] = tuple(
        "cayó nació murió perdió rompió voló "
        "huyó venció convirtió gritó desafió lanzó".split()
    )


class Region(Record):
    frames: tuple[Annotated[int, Field(ge=0)], PositiveInt]
    box: tuple[Pixel, Pixel, Pixel, Pixel]


class Overrides(Contract):
    export_sha256: Sha256
    heading: Text | None = None
    category: Text | None = None
    secondary: Text | None = None
    alternatives: tuple[Text, ...] = ()
    layout_scope: Sha256 | None = None
    before_words: tuple[PositiveInt, ...] | None = None
    protected: tuple[Region, ...] = ()


@dataclass(frozen=True)
class Script:
    words: list[str]
    starts: list[int]
    cuts: list[int]
    locked: set[int]
    pauses: set[int]
    scene_starts: set[int] = field(default_factory=set)

    def text(self, i: int, j: int) -> str:
        return " ".join(self.words[i:j])

    def lines(self, p: Policy) -> list[str]:
        return sorted(
            {
                self.text(i, j)
                for i in range(len(self.words))
                for j in range(i + 1, min(len(self.words), i + p.max_words) + 1)
                if i not in self.locked and j not in self.locked
            }
        )


def token(word: str) -> str:
    return re.sub(r"\W", "", word).casefold()


def penalty(words: list[str], end: int, p: Policy) -> int:
    if end == len(words):
        return 0
    prev = words[end - 1]
    if prev.rstrip("»”’").endswith((".", "?", "!", ":", ";", ",", "…")):
        return 0
    if token(prev) in p.connectors:
        return 15
    if prev.istitle() and words[end].istitle():
        return 10
    return 3


def boundary(words: list[str], k: int) -> bool:
    """Strong stops and speech onsets, excluding ordinary clause commas."""
    return (
        words[k - 1].rstrip("»”’").endswith((".", "!", "?", "…"))
        or k < len(words)
        and words[k].startswith(("«", "“", "—", "¡"))
    )


def editorial_cost(s: Script, i: int, j: int) -> float:
    """Prefer intact utterances. Scene membership is independent of frame overlap."""
    cross = any(i < k < j for k in s.scene_starts)
    stops = sum(boundary(s.words, k) for k in range(i + 1, j))
    return 4 * cross + (18 if cross else 12) * stops


def span_cost(px: int, p: Policy) -> float:
    """Soft width preference, after rejecting unsafe ink in the adapter."""
    return (max(0, px - p.preferred_width) / 75) ** 2


def phrase_cost(words: list[str], k: int) -> int:
    """Keep common Spanish prepositional phrases intact where timing permits."""
    if k == len(words):
        return 0
    if (words[k - 1].casefold(), words[k].casefold()) in {
        ("antes", "de"),
        ("después", "de"),
        ("medio", "de"),
        ("través", "de"),
        ("pesar", "de"),
        ("punto", "de"),
        ("frente", "a"),
        ("junto", "a"),
    }:
        return 15
    return 0


def emphasis(
    words: list[str], i: int, j: int, p: Policy, names: set[str]
) -> tuple[tuple[int, int] | None, dict[str, object]]:
    for terms, reason, confidence in [
        (names, "entity", 0.95),
        (set(p.actions), "turn", 0.8),
        (set(p.keywords), "object", 0.75),
    ]:
        for n in range(i, j):
            term = token(words[n])
            if term and term in terms and term not in p.connectors:
                return (n, n + 1), dict(
                    expression=words[n],
                    rule="es-1",
                    reason=reason,
                    confidence=confidence,
                )
    return None, {}


def optimize(
    s: Script, p: Policy, width: dict[str, int], names: set[str], fade: int
) -> tuple[list[CaptionPlan], list[int], list[dict[str, object]]]:
    """Shortest path through legal word boundaries including line partition cost."""
    n = len(s.words)
    best = {n: 0.0}
    path: dict[int, tuple[int, int]] = {}
    for i in reversed(range(n)):
        if i in s.locked:
            continue
        for j in range(i + 1, min(n, i + p.max_words) + 1):
            if j not in best:
                continue
            duration = s.starts[j] - s.starts[i]
            text = s.text(i, j)
            if (
                not max(fade, p.min_ms * 48) <= duration <= p.max_ms * 48
                or len(text) * 48000 > duration * p.max_cps
            ):
                continue
            if sum(s.starts[i] < c < s.starts[j] for c in s.cuts) > 1:
                continue
            choices: list[tuple[float, int]] = []
            if width[text]:
                choices.append((span_cost(width[text], p), 0))
            for k in range(i + 1, j):
                if k in s.locked:
                    continue
                a, b = width[s.text(i, k)], width[s.text(k, j)]
                ratio = min(a, b) / max(a, b, 1)
                if not min(a, b) or ratio < p.balance:
                    continue
                choices.append(
                    (
                        0.55
                        + span_cost(max(a, b), p)
                        + 2 * (1 - ratio)
                        + (penalty(s.words, k, p) + phrase_cost(s.words, k)) * 0.28
                        + 3 * (min(k - i, j - k) == 1),
                        k,
                    )
                )
            if not choices:
                continue
            cost, split = min(choices)
            score = (
                best[j]
                + cost
                + 3
                + editorial_cost(s, i, j)
                + penalty(s.words, j, p)
                + phrase_cost(s.words, j)
                + abs(duration / 48000 - 2.2) * 2
                + 6 * (j == i + 1 and not boundary(s.words, j))
                - 3 * (j in s.pauses)
                - 2 * (j in s.scene_starts)
            )
            if score < best.get(i, float("inf")):
                best[i] = score
                path[i] = (j, split)
    if 0 not in path:
        raise Review("No readable partition within geometry, timing and speed limits")
    groups = []
    breaks = []
    reasons = []
    i = 0
    while i < n:
        j, k = path[i]
        if k:
            breaks.append(k)
        gold, reason = emphasis(s.words, i, j, p, names)
        reasons.append(reason)
        a, b = s.starts[i], s.starts[j]
        frames = ((a + 800) // 1600, (b + 800) // 1600)
        if frames[0] >= frames[1]:
            raise Review("Collapsed caption")
        groups.append(
            CaptionPlan(
                words=(i, j),
                text=s.text(i, j),
                gold_words=gold,
                crossing=any(frames[0] * 1600 < c < frames[1] * 1600 for c in s.cuts),
                samples=(a, b),
                frames=frames,
            )
        )
        i = j
    return groups, breaks, reasons


def layout_scope(
    export: str, groups: list[CaptionPlan], locked: set[int], style: object, margin: int
) -> str:
    return key(
        "line-input", export, [g.words for g in groups], sorted(locked), style, margin
    )


def validate_breaks(
    groups: list[CaptionPlan], points: list[int], locked: set[int]
) -> None:
    valid = [n for g in groups for n in points if g.words[0] < n < g.words[1]]
    if (
        valid != sorted(set(points))
        or locked.intersection(points)
        or any(sum(g.words[0] < k < g.words[1] for k in points) > 1 for g in groups)
    ):
        raise Review("Invalid line breaks or shared acoustic interval")
