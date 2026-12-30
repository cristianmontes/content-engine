"""Resolve optional editorial intent without generating or retiming media."""

from fractions import Fraction

from ..creative_packages.receipt import digest
from . import direction as d
from .adapter import caption_units
from .alignment import timeline
from .models import Binding, Timeline
from .review import Effective, Group


class Review(ValueError):
    """An editor must supply or correct a decision before execution."""


def nearest(value: Fraction) -> int:
    """Round a nonnegative absolute boundary, with half ties upward."""
    return (value + Fraction(1, 2)).__floor__()


class Clock:
    """Use rational sample positions until each destination grid is selected."""

    def __init__(self, review: Effective, base: Timeline, tail: int):
        if review.status != "MATCHED" or base.status != "RESOLVED":
            raise Review("Require MATCHED review and RESOLVED timeline")
        binding = Binding.model_validate(
            base.model_dump(include=set(Binding.model_fields))
        )
        if (
            any(
                getattr(base, k) != getattr(review, k)
                for k in Binding.model_fields
                if k != "cache_key"
            )
            or timeline(
                binding, review, review.context.wav_sha256, base.samples, base.fps
            )
            != base
        ):
            raise Review("Timeline differs from verified alignment or WAV")
        caption_units(review)
        self.base = base
        self.scenes = {s.scene_id: s for s in base.scenes}
        self.groups: dict[int, Group] = {}
        for group in review.groups:
            for edit in group.edits:
                if edit.canonical_index is not None:
                    self.groups[edit.canonical_index] = group
        self.shared = []
        for group in review.groups:
            indices = [
                e.canonical_index for e in group.edits if e.canonical_index is not None
            ]
            if len(indices) > 1:
                heard = [e.heard for e in group.edits if e.heard]
                self.shared.append(
                    d.SharedInterval(
                        words=(indices[0], indices[-1] + 1),
                        samples=(
                            nearest(Fraction(str(heard[0].start)) * base.sample_rate),
                            nearest(Fraction(str(heard[-1].end)) * base.sample_rate),
                        ),
                    )
                )
        self.scale = Fraction(base.sample_rate, base.fps)
        self.frames = base.total_frames + tail
        self.samples = nearest(self.frames * self.scale)

    def position(self, a: d.Anchor) -> Fraction:
        if a.scene_id:
            scene = self.scenes.get(a.scene_id)
            if not scene:
                raise Review(f"Unknown scene {a.scene_id}")
            p = (
                Fraction(str(a.progress))
                if a.progress is not None
                else Fraction(int(a.edge == "scene-end"))
            )
            value = (
                scene.start_frame + p * (scene.end_frame - scene.start_frame)
            ) * self.scale
        elif a.word_index is not None:
            group = self.groups.get(a.word_index)
            if not group or not any(
                e.canonical_index == a.word_index
                and e.canonical_word == a.expected
                and e.segment_id == a.segment_id
                for e in group.edits
            ):
                raise Review(f"Check word {a.word_index} in {a.segment_id}")
            heard = [e.heard for e in group.edits if e.heard]
            if not heard:
                raise Review(f"Missing interval for word {a.word_index}")
            value = (
                Fraction(
                    str(heard[0].start if a.edge == "word-start" else heard[-1].end)
                )
                * self.base.sample_rate
            )
        else:
            value = (
                self.scale
                * {
                    "episode-start": 0,
                    "episode-end": self.base.total_frames,
                    "presentation-end": self.frames,
                }[a.edge]
            )
        return value + a.offset_samples

    def interval(
        self,
        start: d.Anchor,
        end: d.Anchor | None,
        label: str,
        duration: int | None = None,
    ) -> d.Span:
        x = self.position(start)
        y = self.position(end) if end else x + (duration or 0)
        i, j = nearest(x), nearest(y)
        if not 0 <= x < y <= self.scale * self.frames or not i < j <= self.samples:
            raise Review(f"{label}: check offsets and duration against presentation")
        return i, j


def captions(
    clock: Clock, review: Effective, intent: d.CreativeDirection, style: d.CaptionStyle
) -> tuple[d.CaptionPlan, ...]:
    if not intent.captions:
        return ()
    words = [w for scene in review.scenes for w in scene.text.split()]
    if intent.captions[-1].words[1] != len(words):
        raise Review("Caption ranges must cover every canonical word")
    result = []
    for i, c in enumerate(intent.captions):
        left, right = c.words
        label = f"Caption {i + 1}"
        if left and clock.groups[left] is clock.groups[left - 1]:
            raise Review(f"{label}: cannot split a shared acoustic group")
        stop = (
            intent.captions[i + 1].start
            if i + 1 < len(intent.captions)
            else intent.caption_end
        )
        assert stop
        samples = clock.interval(c.start, stop, label)
        start, end = (nearest(clock.position(a) / clock.scale) for a in (c.start, stop))
        if start >= end or sum(style.fade_samples) > samples[1] - samples[0]:
            raise Review(f"{label}: incompatible fades or collapsed interval")
        ids = {
            e.scene_id
            for n in range(left, right)
            for e in clock.groups[n].edits
            if e.scene_id
        }
        visible = {
            s.scene_id
            for s in clock.scenes.values()
            if s.start_frame < end and start < s.end_frame
        }
        if (
            not ids <= visible
            or len(visible) > 1
            and not c.crossing
            or len(visible) > 2
        ):
            raise Review(f"{label}: check scene crossing permission and timing")
        result.append(
            d.CaptionPlan(
                words=c.words,
                gold_words=c.gold_words,
                crossing=c.crossing,
                text=" ".join(words[left:right]),
                samples=samples,
                frames=(start, end),
            )
        )
    return tuple(result)


def sound(
    clock: Clock, spec: d.SoundDirection
) -> tuple[tuple[d.Event, ...], d.Span | None, tuple[str, ...]]:
    assets = {a.asset_id: a for a in spec.assets}
    events = []
    findings = []
    pause = (
        clock.interval(*spec.music_break, "Music interruption")
        if spec.music_break
        else None
    )
    for cue in spec.cues:
        i, j = clock.interval(cue.start, cue.end, cue.cue_id, cue.duration_samples)
        asset = assets[cue.asset_id]
        stop = cue.source_offset_samples + j - i
        if (
            max([stop, *[t for t, _ in cue.gain_curve]]) * Fraction(str(asset.tempo))
            > asset.samples
        ):
            raise Review(
                f"{cue.cue_id}: insufficient source duration for {asset.asset_id}"
            )
        if sum(cue.fade_samples) > j - i:
            raise Review(f"{cue.cue_id}: fades exceed duration")
        if cue.bus == "music":
            if pause and i < pause[1] and j > pause[0]:
                raise Review(f"{cue.cue_id}: overlaps music interruption")
            if (
                cue.approved_music_samples is not None
                and j - i != cue.approved_music_samples
            ):
                findings.append(
                    f"{cue.cue_id}: review phrasing "
                    f"({j - i} vs {cue.approved_music_samples} samples)"
                )
        events.append(
            d.Event(
                **cue.model_dump(include=set(d.Mix.model_fields)),
                samples=(i, j),
                source_end_samples=stop,
            )
        )
    return tuple(events), pause, tuple(findings)


def resolve(
    review: Effective,
    base: Timeline,
    intent: d.CreativeDirection,
    profile: d.CinematicProfile,
    spec: d.SoundDirection | None = None,
) -> d.ExecutionPlan:
    """Plan one verified execution. Never change the original narration clock."""
    if (
        intent.episode_id != review.episode_id
        or intent.export_sha256 != review.context.export_sha256
        or intent.profile_id != profile.profile_id
        or intent.sound_id != (spec.sound_id if spec else None)
        or spec
        and (
            spec.episode_id != intent.episode_id
            or spec.export_sha256 != intent.export_sha256
        )
    ):
        raise Review("Check episode, active export, profile and sound identities")
    clock = Clock(review, base, profile.tail_frames)
    if profile.opening_fade_frames + profile.closing_fade_frames >= clock.frames:
        raise Review("Opening and closing fades overlap")
    cameras = {c.scene_id: c for c in intent.cameras}
    if cameras.keys() - clock.scenes.keys():
        raise Review("Unknown camera scene")
    shots = tuple(
        d.Shot(
            scene_id=s.scene_id,
            frames=(
                s.start_frame,
                s.end_frame if s.end_frame < base.total_frames else clock.frames,
            ),
            camera=cameras.get(s.scene_id),
        )
        for s in base.scenes
    )
    windows = []
    previous = 0
    for transition in intent.transitions:
        scene = clock.scenes.get(transition.before_scene)
        if not scene or not scene.start_frame:
            raise Review(f"Missing cut before {transition.before_scene}")
        cut = scene.start_frame
        start = cut - transition.frames // 2
        end = start + transition.frames
        if (
            start < previous
            or end > scene.end_frame
            or start < base.scenes[base.scenes.index(scene) - 1].start_frame
        ):
            raise Review(f"Check transition order or overlap at {scene.scene_id}")
        windows.append(
            d.Window(**transition.model_dump(), cut=cut, window=(start, end))
        )
        previous = end
    overlay = None
    title = intent.title
    if title:
        i, j = clock.interval(title.start, title.end, "Title")
        attack, release = profile.title_fade_samples
        if (
            i + attack > j - release
            or clock.position(title.end) > base.scenes[0].end_frame * clock.scale
        ):
            raise Review("Fit title and fades inside first scene")
        overlay = d.Overlay(
            category=title.category,
            heading=title.heading,
            tagline=title.tagline,
            fade_in=(i, i + attack),
            fade_out=(j - release, j),
        )
    events, pause, findings = sound(clock, spec) if spec else ((), None, ())
    return d.ExecutionPlan(
        schema_version="1.0",
        episode_id=intent.episode_id,
        direction_sha256=digest(intent),
        sound_sha256=digest(spec) if spec else None,
        export_sha256=intent.export_sha256,
        alignment_sha256=digest(review),
        timeline_sha256=digest(base),
        wav_sha256=base.wav_sha256,
        fps=base.fps,
        sample_rate=base.sample_rate,
        base_frames=base.total_frames,
        presentation_frames=clock.frames,
        samples_per_channel=clock.samples,
        profile=profile,
        shots=shots,
        title=overlay,
        shared_intervals=tuple(clock.shared),
        captions=captions(clock, review, intent, profile.caption_style),
        transitions=tuple(windows),
        assets=spec.assets if spec else (),
        events=events,
        music_break=pause,
        status="REVIEW" if findings else "RESOLVED",
        findings=findings,
    )
