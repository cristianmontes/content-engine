"""External Creative Studio 1.0 representations. No internal domain conversion."""

from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    NonNegativeInt,
    PositiveInt,
    ValidationInfo,
    field_validator,
    model_validator,
)
from pydantic.alias_generators import to_camel

Text = Annotated[str, Field(pattern=r"\S")]
Id = Annotated[str, Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,127}$")]
Hash = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Seconds = Annotated[int | float, Field(gt=0, le=1e9)]
Metric = Annotated[int | float, Field(ge=0, le=1e9)]
Words = Text | list[Text]
ImagePath = Annotated[
    str, Field(pattern=r"^images/[A-Za-z0-9_-]+\.png$", max_length=200)
]


class External(BaseModel):
    """Only aliases on the wire. Unknown additive data is discarded with notice."""

    model_config = ConfigDict(
        strict=True,
        extra="ignore",
        alias_generator=to_camel,
        populate_by_name=True,
        allow_inf_nan=False,
        hide_input_in_errors=True,
    )

    @model_validator(mode="before")
    @classmethod
    def check_names(cls, values: object, info: ValidationInfo) -> object:
        if isinstance(values, dict):
            allowed = {f.alias or k for k, f in cls.model_fields.items()}
            folded = {name.casefold() for name in allowed}
            for key, v in values.items():
                if len(key) > 128:
                    raise ValueError("oversized field name")
                if key in allowed:
                    if v is None:
                        raise ValueError("unexpected null")
                elif (
                    key in cls.model_fields or key.replace("_", "").casefold() in folded
                ):
                    raise ValueError("shadowed field")
                elif isinstance(info.context, set):
                    info.context.add(cls.__name__)
        return values


class Document(External):
    schema_version: Literal["1.0"]
    episode_id: Id


class Source(External):
    work: Text
    url: Annotated[str, Field(pattern=r"^https?://[^\s/]+[^\s]*$")]
    finding: Text


class Research(Document):
    mythology: Text
    selected_version: Text
    sources: list[Source]
    adaptations: list[Text]


class Metadata(Document):
    title: Text
    alternative_titles: list[Text]
    short_description: Text
    extended_description: Text
    hashtags: list[Text]
    keywords: list[Text]
    thumbnail_text: Text
    category: Text


class Segment(External):
    role: Text | None = None
    id: Id
    order: PositiveInt
    text: Text


class Script(Document):
    language: Annotated[
        str, Field(pattern=r"^[a-zA-Z]{2,3}(-[a-zA-Z0-9]{2,8})*$", max_length=48)
    ]
    title: Text
    target_duration_seconds: Annotated[int, Field(gt=0, le=1000000000)]
    word_count: PositiveInt
    narrative_text: Text
    segments: list[Segment] = Field(min_length=1, max_length=4096)


class Character(External):
    id: Id
    name: Text
    apparent_age: NonNegativeInt | Text
    appearance: Text
    facial_features: Text
    hair_and_beard: Text
    build: Text
    clothing: Text
    accessories: Words
    color_palette: Words
    invariants: Words
    reference_images: list[Text]


class Guide(External):
    aesthetic: Text
    art_direction: Text
    lighting: Text
    architecture: Text
    setting: Text
    color: Words
    scale: Text


class CharacterBible(Document):
    characters: list[Character]
    visual_guide: Guide


class CatalogEntry(External):
    id: Id
    source: Text
    description: Text
    sha256: Hash


class FileEntry(External):
    id: Id
    path: Annotated[
        str,
        Field(
            max_length=200,
            pattern=r"^([A-Za-z0-9_-]+\.json|images/[A-Za-z0-9_-]+\.png)$",
        ),
    ]
    size_bytes: NonNegativeInt
    sha256: Hash
    mime_type: Literal["application/json", "image/png"]
    width: PositiveInt | None = None
    height: PositiveInt | None = None

    @model_validator(mode="after")
    def dimensions(self) -> Self:
        if (self.width is None) != (self.height is None) or (
            self.width and self.mime_type != "image/png"
        ):
            raise ValueError("invalid dimension pair")
        return self


class SceneLink(External):
    scene_id: Id
    characters: list[Id]
    image_path: ImagePath
    reference_images: list[Text]


class Manifest(Document):
    package_type: Literal["creative-package", "creative-package-v1"]
    status: Literal["complete"]
    generated_at: Text
    requested_scenes: PositiveInt
    generated_images: PositiveInt
    included_images: PositiveInt
    reference_catalog: list[CatalogEntry]
    files: list[FileEntry]
    scenes: list[SceneLink]

    @field_validator("generated_at")
    @classmethod
    def timestamp(cls, value: str) -> str:
        if "T" not in value or datetime.fromisoformat(value).tzinfo is None:
            raise ValueError("timestamp needs an offset")
        return value


class Target(External):
    width: PositiveInt
    height: PositiveInt


class Framing(External):
    aspect_ratio: Text
    fit: Text
    position: Text


class Timing(External):
    target_duration_seconds: Seconds
    provisional: bool | None = None
    description: Text | None = None
    status: Text | None = None
    note: Text | None = None
    profile_id: Id | None = None
    words_per_minute: PositiveInt | None = None

    @model_validator(mode="after")
    def shape(self) -> Self:
        keys = self.model_fields_set - {"target_duration_seconds"}
        if keys not in (
            {"description", "provisional"},
            {"status", "note"},
            {"status", "profile_id", "words_per_minute"},
        ):
            raise ValueError("unsupported timing")
        return self


class Scene(SceneLink):
    order: PositiveInt
    script_segment_ids: list[Id] = Field(min_length=1)
    narration_excerpt: Text
    narrative_purpose: Text
    visual_description: Text
    environment: Text
    shot_type: Text
    camera_angle: Text
    composition: Text
    lighting: Text
    color_palette: Words
    emotional_tone: Text
    image_prompt: Text
    framing: Text | Framing
    suggested_camera_motion: Text
    suggested_duration_seconds: Seconds


class Storyboard(Document):
    target: Target
    timing: Text | Timing
    reference_catalog: list[CatalogEntry]
    scenes: list[Scene] = Field(min_length=1, max_length=4096)


class Regeneration(External):
    scene_id: Id
    original_reference: Text | list[Id]
    new_reference: Text | list[Id]
    original_prompt: Text
    reason: Text
    result: Text
    new_prompt: Text | None = None
    rejected_sha256: Hash | None = None


class QualityScene(External):
    scene_id: Id
    status: Literal["approved"]
    width: PositiveInt
    height: PositiveInt
    aspect_deviation_percent: Metric
    cover_loss_percent: Metric
    horizontal_crop_source_pixels: Metric
    scale_to_cover: Metric
    review: Text
    composition: Text
    motion: Text
    anatomy: Text
    narrative_match: Text
    cinematography: Text
    attempts: PositiveInt | None = None
    approved_asset: ImagePath | None = None


class QualityReport(Document):
    requested: PositiveInt
    generated: PositiveInt
    approved: PositiveInt
    review_method: Text
    regenerations: list[Regeneration]
    scenes: list[QualityScene]


DOCUMENTS: dict[str, type[Document]] = {
    "manifest.json": Manifest,
    "character-bible.json": CharacterBible,
    "metadata.json": Metadata,
    "research.json": Research,
    "script.json": Script,
    "storyboard.json": Storyboard,
    "quality-report.json": QualityReport,
}
