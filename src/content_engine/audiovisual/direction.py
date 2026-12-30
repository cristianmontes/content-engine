"""Versioned authoring documents and integer-clock execution evidence."""

from fractions import Fraction
from typing import Annotated, Literal, Self

from pydantic import Field, NonNegativeInt, PositiveFloat, PositiveInt, model_validator

from ..domain.common import Contract, Identifier, Record, Sha256, Text

Unit = Annotated[float, Field(ge=0, le=1)]
Byte = Annotated[int, Field(ge=0, le=255)]
Pair = tuple[NonNegativeInt, NonNegativeInt]
Span = tuple[NonNegativeInt, PositiveInt]
Bus = Literal["music", "fx"]


class Anchor(Record):
    edge: Literal[
        "episode-start",
        "episode-end",
        "presentation-end",
        "scene-start",
        "scene-end",
        "progress",
        "word-start",
        "word-end",
    ]
    scene_id: Identifier | None = None
    progress: Unit | None = None
    word_index: NonNegativeInt | None = None
    expected: Text | None = None
    segment_id: Identifier | None = None
    offset_samples: int = 0

    @model_validator(mode="after")
    def unambiguous(self) -> Self:
        scene = self.edge.startswith("scene-") or self.edge == "progress"
        word = self.edge.startswith("word-")
        if (
            scene != (self.scene_id is not None)
            or (self.edge == "progress") != (self.progress is not None)
            or any(
                word != (x is not None)
                for x in (self.word_index, self.expected, self.segment_id)
            )
        ):
            raise ValueError("Anchor fields must identify exactly one boundary")
        return self


class Title(Record):
    category: Text
    heading: Text
    tagline: Text
    start: Anchor
    end: Anchor


class CaptionStyle(Record):
    font: Text
    size_ass: PositiveInt
    gold: Annotated[str, Field(pattern="^#[A-Fa-f0-9]{6}$")]
    position: Pair
    canvas: tuple[PositiveInt, PositiveInt]
    outline: NonNegativeInt
    shadow: NonNegativeInt
    fade_samples: Pair
    max_lines: Literal[2] = 2


class CinematicProfile(Contract):
    profile_id: Identifier
    heading_font: Text
    tagline_font: Text
    category_font: Text
    category_weight: PositiveInt
    title_fade_samples: Pair
    caption_style: CaptionStyle
    opening_fade_frames: NonNegativeInt
    closing_fade_frames: NonNegativeInt
    tail_frames: NonNegativeInt
    continue_camera: bool
    light_strength: Unit
    light_rgb: tuple[Byte, Byte, Byte]


class Phrase(Record):
    words: Span
    gold_words: Span | None = None
    crossing: bool = False

    @model_validator(mode="after")
    def within(self) -> Self:
        a, b = self.words
        if (
            a >= b
            or self.gold_words
            and not a <= self.gold_words[0] < self.gold_words[1] <= b
        ):
            raise ValueError("Invalid caption or emphasis range")
        return self


class Caption(Phrase):
    start: Anchor


class Camera(Record):
    scene_id: Identifier
    motion: Literal["static", "focus", "parallax", "inherit"]
    focus: tuple[Unit, Unit] | None = None
    zoom: tuple[PositiveFloat, PositiveFloat] | None = None
    easing: Literal["linear", "smoothstep"] = "smoothstep"
    fallback: Literal["focus", "static", "inherit"] = "inherit"


class Transition(Record):
    before_scene: Identifier
    kind: Literal["dissolve", "light"]
    frames: PositiveInt


class CreativeDirection(Contract):
    episode_id: Identifier
    export_sha256: Sha256
    profile_id: Identifier
    sound_id: Identifier | None = None
    title: Title | None = None
    captions: tuple[Caption, ...] = ()
    caption_end: Anchor | None = None
    cameras: tuple[Camera, ...] = ()
    transitions: tuple[Transition, ...] = ()

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if bool(self.captions) != (self.caption_end is not None):
            raise ValueError("Caption groups require a final endpoint")
        cursor = 0
        for c in self.captions:
            if c.words[0] != cursor:
                raise ValueError("Phrase ranges must be consecutive")
            cursor = c.words[1]
        if len({c.scene_id for c in self.cameras}) != len(self.cameras):
            raise ValueError("Duplicate camera")
        return self


class Asset(Record):
    source_id: Identifier
    asset_id: Identifier
    sha256: Sha256
    samples: PositiveInt
    sample_rate: Literal[48000]
    tempo: PositiveFloat = 1.0
    lowpass_hz: Annotated[int, Field(gt=0, lt=24000)] | None = None


class Mix(Record):
    cue_id: Identifier
    bus: Bus
    asset_id: Identifier
    source_offset_samples: NonNegativeInt
    fade_samples: Pair
    target_db_proxy: float
    balance: Annotated[float, Field(ge=-1, le=1)]
    reverse: bool = False
    gain_curve: tuple[tuple[NonNegativeInt, float], ...] = ()

    @model_validator(mode="after")
    def ordered(self) -> Self:
        times = [p[0] for p in self.gain_curve]
        if times != sorted(set(times)):
            raise ValueError("Gain points must be ordered by source sample")
        return self


class Cue(Mix):
    start: Anchor
    end: Anchor | None = None
    duration_samples: PositiveInt | None = None
    approved_music_samples: PositiveInt | None = None

    @model_validator(mode="after")
    def endpoint(self) -> Self:
        if (self.end is None) == (self.duration_samples is None):
            raise ValueError("Choose end or durationSamples")
        if self.approved_music_samples and self.bus != "music":
            raise ValueError("Music approval applies only to music")
        return self


class SoundDirection(Contract):
    sound_id: Identifier
    episode_id: Identifier
    export_sha256: Sha256
    assets: tuple[Asset, ...] = Field(min_length=1)
    cues: tuple[Cue, ...] = Field(min_length=1)
    music_break: tuple[Anchor, Anchor] | None = None

    @model_validator(mode="after")
    def identities(self) -> Self:
        ids = {a.asset_id for a in self.assets}
        if (
            len(ids) != len(self.assets)
            or len({c.cue_id for c in self.cues}) != len(self.cues)
            or any(c.asset_id not in ids for c in self.cues)
        ):
            raise ValueError("Duplicate or unknown sound identity")
        return self


class Overlay(Record):
    category: Text
    heading: Text
    tagline: Text
    fade_in: Pair
    fade_out: Pair


class CaptionPlan(Phrase):
    text: Text
    samples: Span
    frames: Span


class Window(Transition):
    cut: PositiveInt
    window: Span


class Event(Mix):
    samples: Span
    source_end_samples: PositiveInt


class Shot(Record):
    scene_id: Identifier
    frames: Span
    camera: Camera | None


class SharedInterval(Record):
    words: Span
    samples: Span


class ExecutionPlan(Contract):
    episode_id: Identifier
    direction_sha256: Sha256
    sound_sha256: Sha256 | None
    export_sha256: Sha256
    alignment_sha256: Sha256
    timeline_sha256: Sha256
    wav_sha256: Sha256
    fps: PositiveInt
    sample_rate: Literal[48000]
    base_frames: PositiveInt
    presentation_frames: PositiveInt
    samples_per_channel: PositiveInt
    profile: CinematicProfile
    shots: tuple[Shot, ...] = Field(min_length=1)
    title: Overlay | None
    shared_intervals: tuple[SharedInterval, ...]
    captions: tuple[CaptionPlan, ...]
    transitions: tuple[Window, ...]
    assets: tuple[Asset, ...]
    events: tuple[Event, ...]
    music_break: Span | None
    status: Literal["RESOLVED", "REVIEW"]
    findings: tuple[Text, ...]

    @model_validator(mode="after")
    def clocks(self) -> Self:
        n = self.presentation_frames
        if (
            (self.status == "REVIEW") != bool(self.findings)
            or n != self.base_frames + self.profile.tail_frames
            or self.samples_per_channel
            != (2 * n * self.sample_rate + self.fps) // (2 * self.fps)
        ):
            raise ValueError("Invalid presentation clock or status")
        last = 0
        for shot in self.shots:
            start, end = shot.frames
            if (
                start != last
                or end <= start
                or shot.camera
                and shot.camera.scene_id != shot.scene_id
            ):
                raise ValueError("Invalid shot")
            last = end
        if (
            last != n
            or self.shots[-1].frames[0] >= self.base_frames
            or len({s.scene_id for s in self.shots}) != len(self.shots)
        ):
            raise ValueError("Incomplete presentation")
        for x, y in [c.frames for c in self.captions] + [
            t.window for t in self.transitions
        ]:
            if not x < y <= n:
                raise ValueError("Invalid frame interval")
        for x, y in [c.samples for c in self.captions] + [
            e.samples for e in self.events
        ]:
            if not x < y <= self.samples_per_channel:
                raise ValueError("Invalid sample interval")
        if self.title:
            a, b = self.title.fade_in
            c, e = self.title.fade_out
            if (
                not a <= b <= c <= e <= self.samples_per_channel
                or (b - a, e - c) != self.profile.title_fade_samples
            ):
                raise ValueError("Invalid title fades")
        end_frame = 0
        end_word = 0
        end_sample = 0
        for caption in self.captions:
            if (
                caption.words[0] != end_word
                or caption.frames[0] < end_frame
                or caption.samples[0] < end_sample
                or sum(self.profile.caption_style.fade_samples)
                > caption.samples[1] - caption.samples[0]
            ):
                raise ValueError("Overlapping or inconsistent captions")
            end_frame, end_word, end_sample = (
                caption.frames[1],
                caption.words[1],
                caption.samples[1],
            )
        for shared in self.shared_intervals:
            if (
                shared.words[1] - shared.words[0] < 2
                or not shared.samples[0] < shared.samples[1] <= self.samples_per_channel
                or any(
                    shared.words[0] < c.words[1] < shared.words[1]
                    for c in self.captions
                )
            ):
                raise ValueError("Invalid shared interval")
        cuts = {s.scene_id: s.frames[0] for s in self.shots[1:]}
        previous = 0
        for w in self.transitions:
            start = w.cut - w.frames // 2
            if (
                cuts.get(w.before_scene) != w.cut
                or w.window != (start, start + w.frames)
                or start < previous
            ):
                raise ValueError("Transition detached from cut")
            previous = w.window[1]
        if (
            self.music_break
            and not self.music_break[0]
            < self.music_break[1]
            <= self.samples_per_channel
        ):
            raise ValueError("Invalid musical interruption")
        assets = {asset.asset_id: asset for asset in self.assets}
        if (
            len(assets) != len(self.assets)
            or len({ev.cue_id for ev in self.events}) != len(self.events)
            or bool(self.events) != bool(self.sound_sha256)
            or bool(self.assets) != bool(self.events)
        ):
            raise ValueError("Inconsistent sound identities")
        for event in self.events:
            i, j = event.samples
            asset = assets.get(event.asset_id)
            if (
                not asset
                or event.source_end_samples - event.source_offset_samples != j - i
                or event.source_end_samples * Fraction(str(asset.tempo)) > asset.samples
                or sum(event.fade_samples) > j - i
                or event.bus == "music"
                and self.music_break
                and i < self.music_break[1]
                and j > self.music_break[0]
            ):
                raise ValueError("Invalid source, fade or musical interruption")
        return self
