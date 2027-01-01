"""Authoring inputs and diagnostic evidence, distinct from executable cues."""

from typing import Annotated, Literal, Self

from pydantic import Field, NonNegativeInt, PositiveInt, model_validator

from ..domain.common import Contract, Identifier, Record, Sha256, Text
from .direction import Anchor, Span, Unit
from .sound_library import Category, ClassName, Operation

type Priority = Literal["ESSENTIAL", "RECOMMENDED", "OPTIONAL"]
type Phase = Literal[
    "opening", "development", "tension", "revelation", "climax", "resolution", "closing"
]
type Terms = Annotated[tuple[Text, ...], Field(min_length=1)]


class Family(Record):
    name: ClassName
    terms: Terms


class Stage(Record):
    phase: Phase
    intensity: Unit
    terms: tuple[Text, ...] = ()


class Trigger(Record):
    category: Literal["ambience", "effect", "transition"]
    resource: ClassName
    priority: Priority
    terms: Terms
    field: Literal[
        "action", "environment", "transition", "tone", "visual", "motion"
    ] = "action"
    anchor: Literal["scene", "word", "phrase", "progress", "emphasis"] = "word"
    exclude: tuple[Text, ...] = ()
    cooldown: NonNegativeInt = 1
    confidence: Unit = 0.8

    @model_validator(mode="after")
    def compatible(self) -> Self:
        if self.field != "action" and self.anchor not in ("scene", "progress"):
            raise ValueError("Word anchors require active text")
        return self


class SoundPolicy(Contract):
    families: Annotated[tuple[Family, ...], Field(min_length=1)]
    curve: tuple[Stage, ...]
    triggers: tuple[Trigger, ...]
    blockers: Terms
    pause_tones: tuple[Text, ...]
    max_events_per_scene: NonNegativeInt = 2
    max_layers: PositiveInt = 3
    history_penalty: NonNegativeInt = 8
    fade_ms: tuple[NonNegativeInt, NonNegativeInt] = (600, 1100)
    ending: Literal["fade", "resolve", "cut"] = "resolve"
    min_confidence: Unit = 0.6

    @model_validator(mode="after")
    def distinct(self) -> Self:
        if len(set(x.name for x in self.families)) != len(self.families):
            raise ValueError("Duplicate musical family")
        phases = {x.phase for x in self.curve}
        if (
            len(phases) != len(self.curve)
            or not {"opening", "development", "closing"} <= phases
        ):
            raise ValueError(
                "Require unique stages including opening, development and closing"
            )
        return self


class Pin(Record):
    asset_id: Identifier
    sha256: Sha256


class SoundHistory(Contract):
    recent: tuple[Pin, ...]


class Request(Record):
    category: Literal["ambience", "effect", "transition"]
    resource: ClassName
    priority: Priority
    asset: Pin | None = None


class SceneChoice(Record):
    scene_id: Identifier
    silent: bool = False
    events: tuple[Request, ...] = ()

    @model_validator(mode="after")
    def exclusive(self) -> Self:
        if self.silent and self.events:
            raise ValueError("Silence conflicts with events")
        if len({r.resource for r in self.events}) != len(self.events):
            raise ValueError("Conflicting scene overrides")
        return self


class SoundOverrides(Contract):
    episode_id: Identifier
    export_sha256: Sha256
    family: ClassName | None = None
    music: Pin | None = None
    mute_music: bool = False
    auto_pauses: bool = True
    scenes: tuple[SceneChoice, ...] = ()

    @model_validator(mode="after")
    def exclusive(self) -> Self:
        if self.mute_music and (self.family or self.music):
            raise ValueError("Muted music cannot be selected")
        if len({x.scene_id for x in self.scenes}) != len(self.scenes):
            raise ValueError("Duplicate scene choice")
        return self


class Window(Record):
    start: Anchor
    end: Anchor
    samples: Span | None


class Candidate(Record):
    asset: Pin
    technical: Text
    score: int
    operations: tuple[Operation, ...]
    eligible: bool
    editorial: bool
    reasons: tuple[Text, ...]
    audio_identity: Sha256
    eligibility_identity: Sha256


class Wish(Record):
    scene_id: Identifier | None
    category: Category
    resource: ClassName
    priority: Priority
    reason: Text
    confidence: Unit
    window: Window
    sizing_samples: PositiveInt
    candidates: tuple[Candidate, ...]
    selected: Pin | None
    status: Literal[
        "MISSING",
        "RESTRICTED",
        "UNAVAILABLE",
        "SELECTABLE",
        "PIN_REJECTED",
        "AMBIGUOUS",
    ]


class Beat(Record):
    scene_id: Identifier
    phase: Phase
    intensity: Unit
    tone: Text
    reason: Text
    motion: Text
    transition: Text
    silent: bool
    omissions: tuple[Text, ...]


class SoundProposal(Contract):
    kind: Literal["DIAGNOSTIC"]
    executable: Literal[False]
    episode_id: Identifier
    export_sha256: Sha256
    review_sha256: Sha256 | None
    timing: Literal["RESOLVED", "PROVISIONAL"]
    visual_identity: Sha256
    policy_identity: Sha256
    override_identity: Sha256 | None
    history_identity: Sha256 | None
    family_scores: dict[str, int]
    music_family: ClassName | None
    music_reason: Text
    fade_ms: tuple[NonNegativeInt, NonNegativeInt]
    ending: Literal["fade", "resolve", "cut"]
    music_pauses: tuple[Window, ...]
    scenes: tuple[Beat, ...]
    events: tuple[Wish, ...]
    review: tuple[Text, ...]
    blocked: bool
    identities: dict[str, Sha256]

    @model_validator(mode="after")
    def consistent(self) -> Self:
        ids = {s.scene_id for s in self.scenes}
        if not ids or len(ids) != len(self.scenes):
            raise ValueError("Missing or duplicate scene")
        for w in (*self.music_pauses, *(e.window for e in self.events)):
            if (self.timing == "RESOLVED") != (w.samples is not None) or (
                w.samples and w.samples[1] <= w.samples[0]
            ):
                raise ValueError("Timing contradicts clock")
        for e in self.events:
            if (e.scene_id is not None and e.scene_id not in ids) or (
                (e.category == "music") != (e.scene_id is None)
            ):
                raise ValueError("Unbound event")
            if (e.selected is not None) != (e.status == "SELECTABLE") or (
                e.selected
                and not any(c.eligible and c.asset == e.selected for c in e.candidates)
            ):
                raise ValueError("Unauthorized selection")
            if e.priority == "ESSENTIAL" and not e.selected and not self.blocked:
                raise ValueError("Missing essential resource")
        return self
