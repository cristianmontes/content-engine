"""Global token alignment and cumulative frame boundaries, without retiming audio."""

from __future__ import annotations

import re
import unicodedata
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING

from ..creative_packages.receipt import digest
from .models import (
    Alignment,
    Binding,
    FrameRange,
    Match,
    SceneText,
    Timeline,
    Transcript,
)

if TYPE_CHECKING:
    from .review import Effective

_TOKEN = re.compile(r"[^\W_]+(?:[-'’][^\W_]+)*")


def _key(text: str) -> str:
    # Accent-insensitive comparison keeps ñ distinct from n.
    plain = unicodedata.normalize("NFD", text.casefold()).replace("\u0301", "")
    return unicodedata.normalize("NFC", plain).replace("’", "'")


def _path(ref: list[str], heard: list[str]) -> list[tuple[int | None, int | None]]:
    """Unit edit cost. Prefer diagonals, then deletion, then insertion on ties."""
    n, m = len(ref), len(heard)
    if (n + 1) * (m + 1) > 8_000_000:
        raise ValueError("Alignment exceeds short-form budget")
    trace = [bytearray([2]) * (m + 1)]
    prev = list(range(m + 1))
    for i, a in enumerate(ref, 1):
        row = [i]
        moves = bytearray([1])
        for j, b in enumerate(heard, 1):
            costs = (prev[j - 1] + (a != b), prev[j] + 1, row[-1] + 1)
            best = min(costs)
            row.append(best)
            moves.append(costs.index(best))
        trace.append(moves)
        prev = row
    result = []
    while n or m:
        move = trace[n][m]
        n -= move != 2
        m -= move != 1
        result.append((None if move == 2 else n, None if move == 1 else m))
    return result[::-1]


def align(
    binding: Binding, scenes: tuple[SceneText, ...], transcript: Transcript
) -> Alignment:
    """Keep original editorial strings and raw ASR spans on both sides of each edit."""
    canonical = [
        (s, w)
        for s in scenes
        for w in _TOKEN.findall(unicodedata.normalize("NFC", s.text))
    ]
    if not canonical:
        raise ValueError("No canonical words")
    words = [w for phrase in transcript.result.segments for w in phrase.words]
    keys = [_key(w) for _, w in canonical]
    parts = [_TOKEN.findall(unicodedata.normalize("NFC", w.word)) for w in words]
    observed = [_key(p[0]) if len(p) == 1 else "" for p in parts]
    edits = []
    for i, j in _path(keys, observed):
        scene, token = canonical[i] if i is not None else (None, None)
        word = words[j] if j is not None else None
        equal = i is not None and j is not None and keys[i] == observed[j]
        uncertain = (
            not equal
            or not word
            or word.probability < 0.6
            or word.start >= word.end
            or (j is not None and j > 0 and words[j - 1].end > word.start)
        )
        edits.append(
            Match(
                operation="insert"
                if i is None
                else "delete"
                if j is None
                else "equal"
                if equal
                else "substitute",
                canonical_index=i,
                canonical_word=token,
                segment_id=scene.segment_id if scene else None,
                scene_id=scene.scene_id if scene else None,
                audio_index=j,
                heard=word,
                uncertain=uncertain,
            )
        )
    matches = sum(e.operation == "equal" for e in edits)
    review = any(e.uncertain for e in edits) or len(
        {s.scene_id for s, _ in canonical}
    ) != len(scenes)
    return Alignment(
        **binding.model_dump(),
        transcript_sha256=digest(transcript),
        scenes=scenes,
        edits=tuple(edits),
        wer=(len(edits) - matches) / len(canonical),
        coverage=matches / len(canonical),
        status="REVIEW" if review else "MATCHED",
    )


def timeline(
    binding: Binding,
    alignment: Alignment | Effective,
    wav_sha256: str,
    samples: int,
    fps: int = 30,
) -> Timeline:
    """Split internal pauses at their midpoint. Edge scenes retain all outer silence."""
    frames = (samples * fps + 47999) // 48000

    def finish(reason: str | None, ranges: tuple[FrameRange, ...] = ()) -> Timeline:
        return Timeline(
            **binding.model_dump(),
            alignment_sha256=digest(alignment),
            wav_sha256=wav_sha256,
            samples=samples,
            sample_rate=48000,
            fps=fps,
            total_frames=frames,
            status="REVIEW" if reason else "RESOLVED",
            reason=reason,
            scenes=ranges,
        )

    if alignment.status != "MATCHED":
        return finish("ALIGNMENT_REVIEW")
    cuts = [0]
    last_end = Decimal(0)
    previous = None
    order = []
    if isinstance(alignment, Alignment):
        spans = [(e.scene_id, e.heard) for e in alignment.edits]
    else:
        spans = []
        for group in alignment.groups:
            identities = {e.scene_id for e in group.edits if e.scene_id}
            if len(identities) != 1 or group.state == "BLOCKED":
                return finish("UNRESOLVED_BOUNDARY")
            # One shared span can retain multiple observed intervals. Never
            # synthesize a timestamp for a canonical word without one.
            identity = identities.pop()
            spans.extend((identity, e.heard) for e in group.edits if e.heard)
    for scene_id, word in spans:
        if (
            word is None
            or word.end <= word.start
            or Decimal(str(word.start)) < last_end
        ):
            return finish("INVALID_WORD_BOUNDARY")
        if not scene_id:
            return finish("UNRESOLVED_BOUNDARY")
        if previous != scene_id:
            if previous:
                midpoint = (last_end + Decimal(str(word.start))) / 2
                cuts.append(
                    int((midpoint * fps).to_integral_value(rounding=ROUND_HALF_UP))
                )
            order.append(scene_id)
            previous = scene_id
        last_end = Decimal(str(word.end))
    if last_end * 48000 > samples or order != [s.scene_id for s in alignment.scenes]:
        return finish("UNRESOLVED_BOUNDARY")
    cuts.append(frames)
    if any(b <= a for a, b in zip(cuts, cuts[1:], strict=False)):
        return finish("COLLAPSED_FRAME_RANGE")
    return finish(
        None,
        tuple(
            FrameRange(
                segment_id=s.segment_id,
                scene_id=s.scene_id,
                provisional_seconds=s.provisional_seconds,
                start_frame=cuts[i],
                end_frame=cuts[i + 1],
            )
            for i, s in enumerate(alignment.scenes)
        ),
    )
