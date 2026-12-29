"""Versioned, provider-neutral observations for an active audio binding."""

from typing import Annotated, Literal, Self

from pydantic import (
    Field,
    NonNegativeFloat,
    NonNegativeInt,
    PositiveFloat,
    PositiveInt,
    model_validator,
)

from ..domain import ArtifactReference
from ..domain.common import Contract, Identifier, Record, Sha256, Text

type Probability = Annotated[float, Field(ge=0, le=1)]
Target = Annotated[float, Field(ge=-40, le=-5)]


class Binding(Contract):
    episode_id: Identifier
    association_id: Identifier
    script_sha256: Sha256
    source_sha256: Sha256
    cache_key: Sha256


class Silence(Record):
    start: NonNegativeFloat
    end: PositiveFloat

    @model_validator(mode="after")
    def interval(self) -> Self:
        if self.end <= self.start:
            raise ValueError("Invalid silence interval")
        return self


class Measurements(Record):
    codec: Text
    sample_rate: PositiveInt
    channels: Annotated[int, Field(ge=1, le=2)]
    duration: PositiveFloat
    integrated_lufs: float | None
    true_peak_dbtp: float | None
    silence: tuple[Silence, ...]

    @model_validator(mode="after")
    def intervals(self) -> Self:
        end = 0.0
        for span in self.silence:
            if span.start < end or span.end > self.duration + 0.01:
                raise ValueError("Silence outside recording")
            end = span.end
        return self


class PreparedAudio(Binding):
    source: ArtifactReference
    wav: ArtifactReference
    samples: PositiveInt
    original: Measurements
    output: Measurements
    target_lufs: Target | None
    gain_db: float
    ffmpeg: Text
    ffprobe: Text

    @model_validator(mode="after")
    def pcm(self) -> Self:
        if (
            self.source.sha256 != self.source_sha256
            or not self.source.size_bytes
            or self.wav.media_type != "audio/wav"
            or self.output.codec != "pcm_s16le"
            or self.output.sample_rate != 48000
            or self.output.channels != self.original.channels
            or self.wav.size_bytes < self.samples * self.output.channels * 2 + 44
            or abs(self.output.duration - self.samples / 48000) > 1e-6
            or abs(self.original.duration - self.output.duration) > 1e-6
            or (self.target_lufs is None and self.gain_db != 0)
        ):
            raise ValueError("Inconsistent PCM or source identity")
        if self.target_lufs is not None:
            level, peak = self.original.integrated_lufs, self.original.true_peak_dbtp
            if (
                level is None
                or peak is None
                or abs(self.gain_db - min(self.target_lufs - level, -1.5 - peak)) > 1e-6
            ):
                raise ValueError("Inconsistent normalization gain")
        return self


class Word(Record):
    start: NonNegativeFloat
    end: NonNegativeFloat
    word: Text
    probability: Probability

    @model_validator(mode="after")
    def interval(self) -> Self:
        if self.end < self.start:
            raise ValueError("Reversed word")
        return self


class Phrase(Record):
    start: NonNegativeFloat
    end: NonNegativeFloat
    text: Text
    words: tuple[Word, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def valid(self) -> Self:
        if self.start > self.end or any(
            w.start < self.start - 0.02 or w.end > self.end + 0.02 for w in self.words
        ):
            raise ValueError("Invalid phrase bounds")
        if "".join(self.text.split()) != "".join(
            "".join(w.word.split()) for w in self.words
        ):
            raise ValueError("Phrase disagrees with words")
        return self


class WhisperOutput(Record):
    language: Literal["es"]
    duration: PositiveFloat
    segments: tuple[Phrase, ...]

    @model_validator(mode="after")
    def ordered(self) -> Self:
        previous = 0.0
        for segment in self.segments:
            if segment.end > self.duration + 0.05:
                raise ValueError("Phrase outside recording")
            for word in segment.words:
                if word.start < previous:
                    raise ValueError("Unordered timestamps")
                previous = word.start
        return self


class Transcript(Binding):
    wav_sha256: Sha256
    model: Literal["small"]
    device: Literal["cpu"]
    compute_type: Literal["int8"]
    model_sha256: Sha256
    tool_sha256: Sha256
    runtime_sha256: Sha256
    result: WhisperOutput


class SceneText(Record):
    segment_id: Identifier
    scene_id: Identifier
    text: Text
    provisional_seconds: PositiveFloat


class Match(Record):
    operation: Literal["equal", "insert", "delete", "substitute"]
    canonical_index: NonNegativeInt | None
    canonical_word: Text | None
    segment_id: Identifier | None
    scene_id: Identifier | None
    audio_index: NonNegativeInt | None
    heard: Word | None
    uncertain: bool

    @model_validator(mode="after")
    def sides(self) -> Self:
        if (
            any(
                (v is None) != (self.operation == "insert")
                for v in (
                    self.canonical_index,
                    self.canonical_word,
                    self.segment_id,
                    self.scene_id,
                )
            )
            or any(
                (v is None) != (self.operation == "delete")
                for v in (self.audio_index, self.heard)
            )
            or (self.operation != "equal" and not self.uncertain)
        ):
            raise ValueError("Inconsistent edit")
        return self


class Alignment(Binding):
    transcript_sha256: Sha256
    scenes: tuple[SceneText, ...] = Field(min_length=1)
    edits: tuple[Match, ...]
    wer: NonNegativeFloat
    coverage: Probability
    status: Literal["MATCHED", "REVIEW"]

    @model_validator(mode="after")
    def metrics(self) -> Self:
        refs = [e.canonical_index for e in self.edits if e.canonical_index is not None]
        audio = [e.audio_index for e in self.edits if e.audio_index is not None]
        n = len(refs)
        pairs = {(s.segment_id, s.scene_id) for s in self.scenes}
        exact = sum(e.operation == "equal" for e in self.edits)
        if (
            not n
            or refs != list(range(n))
            or audio != list(range(len(audio)))
            or len({s.scene_id for s in self.scenes}) != len(self.scenes)
            or len({s.segment_id for s in self.scenes}) != len(self.scenes)
            or any(
                (e.segment_id, e.scene_id) not in pairs
                for e in self.edits
                if e.canonical_index is not None
            )
            or self.wer != (len(self.edits) - exact) / n
            or self.coverage != exact / n
        ):
            raise ValueError("Invalid alignment metrics or mapping")
        if self.status == "MATCHED" and (
            any(
                e.uncertain
                or e.heard is None
                or e.heard.probability < 0.6
                or e.heard.start >= e.heard.end
                for e in self.edits
            )
            or {(e.segment_id, e.scene_id) for e in self.edits} != pairs
        ):
            raise ValueError("Unresolved alignment")
        return self


class FrameRange(Record):
    segment_id: Identifier
    scene_id: Identifier
    provisional_seconds: PositiveFloat
    start_frame: NonNegativeInt
    end_frame: PositiveInt


class Timeline(Binding):
    alignment_sha256: Sha256
    wav_sha256: Sha256
    fps: Annotated[int, Field(ge=1, le=240)]
    samples: PositiveInt
    sample_rate: Literal[48000]
    total_frames: PositiveInt
    status: Literal["RESOLVED", "REVIEW"]
    reason: Text | None
    scenes: tuple[FrameRange, ...]

    @model_validator(mode="after")
    def contiguous(self) -> Self:
        if self.total_frames != (self.samples * self.fps + 47999) // 48000:
            raise ValueError("Incorrect audio coverage")
        if self.status == "REVIEW":
            if self.scenes or not self.reason:
                raise ValueError("Review requires a reason and no usable ranges")
            return self
        end = 0
        for s in self.scenes:
            if s.start_frame != end or s.end_frame <= end:
                raise ValueError("Discontinuous range")
            end = s.end_frame
        if (
            end != self.total_frames
            or self.reason
            or len({s.scene_id for s in self.scenes}) != len(self.scenes)
            or len({s.segment_id for s in self.scenes}) != len(self.scenes)
        ):
            raise ValueError("Incomplete timeline")
        return self
