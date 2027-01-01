"""Opt-in sound proposals. No decoding, mixing or production writes."""

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from .adapter import snapshot
from .direction import Anchor, CinematicProfile
from .identities import key
from .resolver import Clock, Review
from .service import _original
from .sound_intent import (
    Beat,
    Candidate,
    Pin,
    Priority,
    Request,
    SoundHistory,
    SoundOverrides,
    SoundPolicy,
    SoundProposal,
    Stage,
    Trigger,
    Window,
    Wish,
)
from .sound_library import Category, ClassName, Operation, SoundLibrary, assess
from .visual import Policy, compile_visual, inventory


@dataclass(frozen=True)
class Context:
    scene_id: str
    text: str
    environment: str
    tone: str
    purpose: str
    visual: str
    motion: str
    transition: str
    frames: int
    offset: int


def normalize(text: str) -> str:
    lower = unicodedata.normalize("NFC", text.casefold())
    folded = lower.translate(str.maketrans("áéíóúü", "aeiouu"))
    return " ".join(re.findall(r"[a-z0-9ñ]+", folded))


def matches(text: str, term: str) -> bool:
    return bool(normalize(term)) and f" {normalize(term)} " in f" {normalize(text)} "


def score_families(scenes: list[Context], policy: SoundPolicy) -> dict[str, int]:
    """Favor repeated narrative evidence and closing tone over incidental mentions."""
    return {
        f.name: sum(
            3 * matches(s.text, t)
            + (4 if s is scenes[-1] else 2) * matches(s.tone, t)
            + matches(s.purpose, t)
            for s in scenes
            for t in f.terms
        )
        for f in policy.families
    }


def stage(scene: Context, index: int, count: int, p: SoundPolicy) -> Stage:
    curve = {s.phase: s for s in p.curve}
    if index == 0:
        return curve["opening"]
    if index == count - 1:
        return curve["closing"]
    return next(
        (s for s in p.curve if any(matches(scene.tone, k) for k in s.terms)),
        curve["development"],
    )


def window(start: Anchor, end: Anchor, clock: Clock | None) -> Window:
    return Window(
        start=start,
        end=end,
        samples=clock.interval(start, end, "Sound intent") if clock else None,
    )


def scene_window(s: Context, clock: Clock | None, relative: bool = False) -> Window:
    if relative:
        return window(
            Anchor(edge="progress", scene_id=s.scene_id, progress=0.35),
            Anchor(edge="progress", scene_id=s.scene_id, progress=0.65),
            clock,
        )
    return window(
        Anchor(edge="scene-start", scene_id=s.scene_id),
        Anchor(edge="scene-end", scene_id=s.scene_id),
        clock,
    )


def word_window(s: Context, start: int, end: int, clock: Clock) -> Window:
    """Expand to full shared intervals using the original segment and token."""

    def anchor(i: int, first: bool) -> Anchor:
        group = clock.groups[i + s.offset]
        canonical = [e for e in group.edits if e.canonical_index is not None]
        e = canonical[0 if first else -1]
        if e.scene_id != s.scene_id:
            raise Review("Shared interval crosses scene")
        return Anchor(
            edge="word-start" if first else "word-end",
            word_index=e.canonical_index,
            expected=e.canonical_word,
            segment_id=e.segment_id,
        )

    return window(anchor(start, True), anchor(end - 1, False), clock)


def interpret(
    s: Context, rule: Trigger, p: SoundPolicy, clock: Clock | None, notes: list[str]
) -> tuple[str, Window] | None:
    context = {
        "environment": s.environment,
        "tone": s.tone,
        "visual": s.visual,
        "transition": s.transition,
        "motion": s.motion,
    }
    if any(matches(context.get(rule.field, s.text), x) for x in rule.exclude):
        notes.append(f"{rule.resource}: excluded context")
        return None
    if rule.field != "action":
        value = context[rule.field]
        for term in rule.terms:
            if matches(value, term):
                if rule.field in ("visual", "environment") and any(
                    matches(value, f"{neg} {term}") for neg in p.blockers
                ):
                    notes.append(f"{rule.resource}: negative context")
                    continue
                return f"{rule.field}: {term}", scene_window(
                    s, clock, rule.anchor == "progress"
                )
        return None
    words = s.text.split()
    clause = 0
    for i in range(len(words)):
        if i and re.search(r"[.!?;…]", words[i - 1]):
            clause = i
        for term in rule.terms:
            j = i + len(term.split())
            if j > len(words) or normalize(" ".join(words[i:j])) != normalize(term):
                continue
            if any(
                matches(" ".join(words[clause:i]), v) for v in p.blockers
            ) or matches(s.tone, "advertencia"):
                notes.append(
                    f"{rule.resource}: warning, negation or figurative context"
                )
                continue
            if rule.anchor == "emphasis" and not any("!" in x for x in words[i:j]):
                continue
            reason = f"{rule.anchor}: {term} [{s.offset + i},{s.offset + j})"
            if rule.anchor == "phrase":
                i = clause
                while j < len(words) and not re.search(r"[.!?;…]", words[j - 1]):
                    j += 1
            if clock and rule.anchor in ("word", "phrase", "emphasis"):
                return reason, word_window(s, i, j, clock)
            return reason, scene_window(s, clock, rule.anchor == "progress")
    return None


@dataclass(frozen=True)
class Supply:
    library: SoundLibrary
    root: Path
    episode: str
    policy: SoundPolicy
    history: SoundHistory | None = None

    def rank(
        self,
        category: Category,
        resource: ClassName,
        length: int,
        context: str,
        intensity: float,
    ) -> tuple[Candidate, ...]:
        candidates = []
        for asset in self.library.assets:
            if asset.category != category or resource not in asset.classes:
                continue
            ref = Pin(asset_id=asset.asset_id, sha256=asset.sha256)
            ops: list[Operation] = []
            if asset.samples > length:
                ops.append("trim")
            if asset.samples < length:
                ops.append("loop")
                if length % asset.samples:
                    ops.append("trim")
            check = assess(self.root, asset, self.episode, tuple(ops))
            repeats = self.history.recent.count(ref) if self.history else 0
            hits = sorted(
                {
                    t
                    for t in (*(asset.emotions or ()), *(asset.narrative or ()))
                    if matches(context, t)
                }
            )
            score = (
                50
                + len(hits) * 4
                - len(ops) * 4
                - repeats * self.policy.history_penalty
            )
            reasons = [
                f"class {resource}",
                f"tags {hits}",
                f"history {repeats}",
                f"source samples {asset.samples}",
            ]
            if asset.intensity is not None:
                score += round(10 * (1 - abs(asset.intensity - intensity)))
                reasons.append(f"intensity {asset.intensity}")
            else:
                reasons.append("unknown intensity")
            if asset.usage.episodes == (self.episode,):
                score += 5
                reasons.append("episode-specific")
            if not check.in_scope:
                reasons.append("outside usage scope")
            if not check.usage_verified or not check.provenance_verified:
                reasons.append("unverified evidence")
            if asset.usage.experimental != "APPROVED":
                reasons.append("no experimental authorization")
            if not check.operations_allowed:
                reasons.append("edit or loop not authorized/capable")
            if not check.editorial:
                reasons.append("editorial review")
            candidates.append(
                Candidate(
                    asset=ref,
                    score=score,
                    technical=check.technical,
                    operations=tuple(ops),
                    eligible=check.technical == "VALID" and check.experimental,
                    editorial=check.editorial,
                    reasons=tuple(reasons),
                    audio_identity=check.audio_identity,
                    eligibility_identity=check.eligibility_identity,
                )
            )
        return tuple(
            sorted(
                candidates, key=lambda c: (not c.eligible, -c.score, c.asset.asset_id)
            )
        )

    def event(
        self,
        s: Context | None,
        category: Category,
        resource: str,
        priority: Priority,
        reason: str,
        confidence: float,
        w: Window,
        frames: int,
        context: str,
        intensity: float,
        pin: Pin | None,
    ) -> Wish:
        length = w.samples[1] - w.samples[0] if w.samples else frames * 1600
        if (
            not w.samples
            and w.start.progress is not None
            and w.end.progress is not None
        ):
            length = round(length * (w.end.progress - w.start.progress))
        ranked = self.rank(category, resource, length, context, intensity)
        allowed = [c for c in ranked if c.eligible and (not pin or pin == c.asset)]
        status: Literal[
            "MISSING",
            "RESTRICTED",
            "UNAVAILABLE",
            "SELECTABLE",
            "PIN_REJECTED",
            "AMBIGUOUS",
        ]
        selected = None
        if len(allowed) > 1 and allowed[0].score == allowed[1].score:
            status = "AMBIGUOUS"
        elif allowed:
            status = "SELECTABLE"
            selected = allowed[0].asset
        elif pin:
            status = "PIN_REJECTED"
        elif not ranked:
            status = "MISSING"
        elif any(c.technical == "VALID" for c in ranked):
            status = "RESTRICTED"
        else:
            status = "UNAVAILABLE"
        return Wish(
            scene_id=s.scene_id if s else None,
            category=category,
            resource=resource,
            priority=priority,
            reason=reason,
            confidence=confidence,
            window=w,
            sizing_samples=length,
            candidates=ranked,
            selected=selected,
            status=status,
        )


def plan(
    scenes: list[Context],
    supply: Supply,
    export: str,
    tail: int,
    visual: str,
    overrides: SoundOverrides | None = None,
    clock: Clock | None = None,
    pin: str | None = None,
) -> SoundProposal:
    """Compile creative intent, never an execution or authorization record."""
    p = supply.policy
    o = overrides or SoundOverrides(
        schema_version="1.0", episode_id=supply.episode, export_sha256=export
    )
    choices = {x.scene_id: x for x in o.scenes}
    if (
        not scenes
        or (o.episode_id, o.export_sha256) != (supply.episode, export)
        or choices.keys() - {s.scene_id for s in scenes}
    ):
        raise Review("Check episode, active export and scene overrides")
    scores = score_families(scenes, p)
    leaders = [k for k, v in scores.items() if v == max(scores.values()) and v > 0]
    if o.family and o.family not in scores:
        raise Review("Unknown override family")
    mute = o.mute_music or all(
        s.scene_id in choices and choices[s.scene_id].silent for s in scenes
    )
    family = None if mute else o.family or (leaders[0] if len(leaders) == 1 else None)
    explanation = (
        "intentional silence"
        if mute
        else "editorial override"
        if o.family
        else "script, purpose and tone"
        if family
        else "missing or tied family evidence"
    )
    events: list[Wish] = []
    pauses: list[Window] = []
    beats = []
    review = []
    blocked = False
    if not clock:
        review.append("Provisional scene durations; verify narration before use")
    stages = [stage(s, i, len(scenes), p) for i, s in enumerate(scenes)]
    if o.music and not family:
        raise Review("Pin a musical family for the requested track")
    if family:
        music = window(
            Anchor(edge="episode-start"), Anchor(edge="presentation-end"), clock
        )
        events.append(
            supply.event(
                None,
                "music",
                family,
                "ESSENTIAL",
                explanation,
                1.0 if o.family else 0.75,
                music,
                sum(s.frames for s in scenes) + tail,
                " ".join(s.text + " " + s.tone for s in scenes),
                max(x.intensity for x in stages),
                o.music,
            )
        )
        if sum(p.fade_ms) * 48 > events[0].sizing_samples:
            blocked = True
            review.append("Music fades exceed presentation")
        review.append(
            "Review music phrasing, fades and ending against presentation duration"
        )
    elif not mute:
        review.append(explanation)
        blocked = True
    last: dict[str, int] = {}
    priorities = {"ESSENTIAL": 0, "RECOMMENDED": 1, "OPTIONAL": 2}
    for i, s in enumerate(scenes):
        choice = choices.get(s.scene_id)
        phase = stages[i]
        silent = bool(choice and choice.silent)
        notes: list[str] = []
        pause = silent or (
            o.auto_pauses and any(matches(s.tone, x) for x in p.pause_tones)
        )
        if family and pause:
            segment = scene_window(s, clock)
            if i == len(scenes) - 1:
                segment = window(segment.start, Anchor(edge="presentation-end"), clock)
            pauses.append(segment)
        limit = min(
            p.max_events_per_scene, p.max_layers - int(bool(family) and not pause)
        )
        proposed: list[tuple[Request, str, float, Window, int]] = []
        if choice:
            if len(choice.events) > limit:
                raise Review(f"{s.scene_id}: override exceeds layer or density budget")
            proposed = [
                (req, "explicit scene override", 1.0, scene_window(s, clock), 0)
                for req in choice.events
            ]
        else:
            for rule in p.triggers:
                match = interpret(s, rule, p, clock, notes)
                if not match:
                    continue
                if rule.confidence < p.min_confidence:
                    notes.append(f"{rule.resource}: low confidence")
                    if rule.priority == "ESSENTIAL":
                        blocked = True
                        review.append(f"{s.scene_id}: confirm {rule.resource}")
                    continue
                proposed.append(
                    (
                        Request(
                            category=rule.category,
                            resource=rule.resource,
                            priority=rule.priority,
                        ),
                        match[0],
                        rule.confidence,
                        match[1],
                        rule.cooldown,
                    )
                )
        used: set[str] = set()
        for req, why, confidence, span, cooldown in sorted(
            proposed, key=lambda x: (priorities[x[0].priority], -x[2], x[0].resource)
        ):
            res = req.resource
            if res in used:
                continue
            if len(used) >= limit or (
                not choice and res in last and i - last[res] <= cooldown
            ):
                notes.append(f"{res}: cooldown or layer budget")
                if req.priority == "ESSENTIAL":
                    blocked = True
                    review.append(f"{s.scene_id}: essential {res} suppressed")
                continue
            events.append(
                supply.event(
                    s,
                    req.category,
                    res,
                    req.priority,
                    why,
                    confidence,
                    span,
                    s.frames,
                    s.text + " " + s.environment + " " + s.tone,
                    phase.intensity,
                    req.asset,
                )
            )
            used.add(res)
            last[res] = i
        beats.append(
            Beat(
                scene_id=s.scene_id,
                phase=phase.phase,
                intensity=phase.intensity,
                tone=s.tone,
                reason=f"{phase.phase}: {s.purpose}",
                motion=s.motion,
                transition=s.transition,
                silent=silent or (not used and (pause or mute)),
                omissions=tuple(notes),
            )
        )
    for e in events:
        label = f"{e.scene_id or 'music'} {e.resource}"
        if e.status != "SELECTABLE":
            if e.priority == "ESSENTIAL" or e.status == "PIN_REJECTED":
                blocked = True
            if e.priority != "OPTIONAL" or e.status in ("PIN_REJECTED", "AMBIGUOUS"):
                review.append(f"{label}: {e.status}")
        elif not any(c.editorial and c.asset == e.selected for c in e.candidates):
            review.append(f"{label}: editorial approval pending")
    identities = {
        bus: key(
            "sound-intent-" + bus,
            [
                (
                    e.resource,
                    e.window.model_dump(),
                    e.sizing_samples,
                    e.selected.model_dump() if e.selected else None,
                )
                for e in events
                if (e.category == "music") == (bus == "music")
            ],
            (
                [w.model_dump() for w in pauses],
                p.fade_ms,
                p.ending,
                [s.intensity for s in beats],
            )
            if bus == "music"
            else None,
        )
        for bus in ("music", "effects")
    }
    identities["timing"] = key(
        "sound-clock",
        export,
        pin,
        [s.frames for s in scenes],
        tail,
        clock.samples if clock else None,
    )
    identities["eligibility"] = key(
        "sound-permissions",
        [[c.eligibility_identity for c in e.candidates] for e in events],
    )
    return SoundProposal(
        schema_version="1.0",
        kind="DIAGNOSTIC",
        executable=False,
        episode_id=supply.episode,
        export_sha256=export,
        review_sha256=pin,
        timing="RESOLVED" if clock else "PROVISIONAL",
        visual_identity=visual,
        policy_identity=key("sound-rules-v1", p.model_dump()),
        history_identity=key("history", supply.history.model_dump())
        if supply.history
        else None,
        override_identity=key("sound-override", o.model_dump()) if overrides else None,
        family_scores=scores,
        music_family=family,
        music_reason=explanation,
        fade_ms=p.fade_ms,
        ending=p.ending,
        music_pauses=tuple(pauses),
        scenes=tuple(beats),
        events=tuple(events),
        review=tuple(review),
        blocked=blocked,
        identities=identities,
    )


def inspect(
    folder: Path,
    supply: Supply,
    profile: CinematicProfile,
    overrides: SoundOverrides | None,
    pin: str | None,
) -> SoundProposal:
    """Rebuild H.2 context and verify any resolved clock without writing."""
    export, items = inventory(folder, pin)
    visual = compile_visual(
        supply.episode, export, items, profile, Policy(schema_version="1.0"), pin
    )
    if visual["status"] == "REVIEW":
        raise Review("Resolve visual proposal first")
    clock = None
    if pin:
        report, _ = _original(folder, pin)
        timeline, _ = snapshot(folder, report)
        clock = Clock(report, timeline, profile.tail_frames)
        if (
            timeline.fps != 30
            or timeline.sample_rate != 48000
            or [w for row in report.scenes for w in row.text.split()]
            != [w for item in items for w in item.text.split()]
        ):
            raise Review("Check narration, canonical text and 30 fps / 48 kHz clock")
    scenes = []
    offset = 0
    for item, row in zip(items, visual["scenes"], strict=True):
        s = item.scene
        scenes.append(
            Context(
                s.links.scene_id,
                item.text,
                s.environment,
                s.emotional_tone,
                s.narrative_purpose,
                s.visual_description,
                row["selected"],
                row["transition"],
                item.frames,
                offset,
            )
        )
        offset += len(item.text.split())
    return plan(
        scenes,
        supply,
        export,
        profile.tail_frames,
        visual["creativeFingerprint"],
        overrides,
        clock,
        pin,
    )
