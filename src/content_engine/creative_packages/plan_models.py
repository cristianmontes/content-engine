"""Public planning evidence and private in-memory normalization results."""

from decimal import Decimal
from typing import Literal

from pydantic import Field

from ..domain import ArtifactReference, ContentProfile, EpisodeBrief, ScriptDocument
from ..domain.common import Contract, Identifier, Record, Sha256, Text
from .report import Checks, Finding, Mode, Status, Summary

type PlanStatus = Literal["READY", "REVIEW", "BLOCKED"]
type Scope = Literal[
    "episode", "script", "segment", "scene", "character", "artifact", "catalog"
]
type Treatment = Literal[
    "MAPPED",
    "PRESERVED_SOURCE_ONLY",
    "DERIVED_BY_POLICY",
    "REQUIRES_REVIEW",
    "UNSUPPORTED",
]


type Origin = Literal["policy", "explicit", "both", "missing", "conflict"]


class EditorialProvenance(Record):
    """Public field-level evidence without the underlying editorial text."""

    policy_id: Identifier | None
    policy_fingerprint: Sha256 | None
    audience: Origin
    objective: Origin
    format: Origin
    conflicts: tuple[str, ...]


class SourceValidation(Record):
    """Summary of the actual pass that supplied the planning inputs."""

    status: Status
    mode: Mode
    depth: Literal["headers", "full"]
    summary: Summary
    checks: Checks
    package_type: str | None
    versions: dict[str, str]


class IdMapping(Record):
    scope: Scope
    external: str | None
    internal: Identifier
    rule: Literal["reuse", "slug", "episode-script", "source-manifest"]


class Retention(Record):
    category: str
    treatment: Treatment


class PlannedArtifact(Record):
    """A proposal based on measured member bytes, without a filesystem claim."""

    member_path: str
    reference: ArtifactReference


class VisualReference(Record):
    """A catalog target or direct image path, with explicit verification."""

    source_id: str
    catalog_id: Identifier | None
    artifact_id: Identifier | None
    sha256: Sha256
    status: Literal["VERIFIED_LOCAL", "UNVERIFIED_EXTERNAL"]


class SceneLinks(Record):
    external_id: str
    scene_id: Identifier
    order: int
    segment_ids: tuple[Identifier, ...]
    image_ids: tuple[Identifier, ...]
    character_ids: tuple[Identifier, ...]
    visual_references: tuple[str, ...]
    suggested_seconds: Decimal


class CharacterLinks(Record):
    external_id: str
    character_id: Identifier
    scene_ids: tuple[Identifier, ...]
    visual_references: tuple[str, ...]


class Frame(Record):
    aspect_ratio: Text
    fit: Text
    position: Text


class PlannedScene(Record):
    """Editorial scene metadata only, with no final timeline or prompt."""

    links: SceneLinks
    camera_motion: Text
    framing: Text | Frame
    composition: Text
    narrative_purpose: Text
    narration_excerpt: Text
    shot_type: Text
    camera_angle: Text
    lighting: Text
    visual_description: Text
    environment: Text
    emotional_tone: Text
    color_palette: Text | tuple[Text, ...]


class PlannedCharacter(Record):
    links: CharacterLinks
    name: Text


class BriefDraft(Record):
    """Partial editorial proposal. Only a complete draft can form an EpisodeBrief."""

    episode_id: Identifier
    profile_id: Identifier
    topic: Text
    language: str
    target_duration_seconds: int
    tone: Text
    audience: Text | None
    objective: Text | None
    format: Text | None


class NormalizedPackage(Record):
    """Private working data. Source generation claims remain in source documents."""

    profile: ContentProfile
    draft: BriefDraft
    brief: EpisodeBrief | None
    script: ScriptDocument
    original_narrative: Text
    characters: tuple[PlannedCharacter, ...]
    scenes: tuple[PlannedScene, ...]
    source_generated_at: str


class NarrativeSummary(Record):
    script_id: Identifier
    language: str
    words: int
    original_sha256: Sha256
    internal_sha256: Sha256
    difference: Literal["IDENTICAL", "SEPARATORS_ONLY"]
    neutral_segments: tuple[Identifier, ...]
    explicit_segments: tuple[Identifier, ...]


class PlanCounts(Record):
    segments: int = 0
    scenes: int = 0
    characters: int = 0
    verified_images: int = 0
    verified_source_artifacts: int = 0
    planned_artifacts: int = 0
    external_references: int = 0
    reviews: int = 0
    errors: int = 0


class PlanReport(Contract):
    """Read-only planning projection. No source documents or narrative text."""

    normalization_version: str
    mapping_policy_version: str
    status: PlanStatus
    persisted: Literal[False] = False
    validation: SourceValidation
    archive_sha256: Sha256 | None
    archive_bytes: int | None
    content_fingerprint: Sha256 | None
    normalized_fingerprint: Sha256 | None
    episode_id: Identifier | None
    profile_id: Identifier | None
    profile_fingerprint: Sha256 | None
    target_duration_seconds: int | None
    suggested_seconds: Decimal | None
    editorial: EditorialProvenance | None = None
    missing_brief_fields: tuple[str, ...]
    proposed_documents: tuple[str, ...]
    narrative: NarrativeSummary | None
    mappings: tuple[IdMapping, ...]
    artifacts: tuple[PlannedArtifact, ...]
    scenes: tuple[SceneLinks, ...]
    characters: tuple[CharacterLinks, ...]
    references: tuple[VisualReference, ...]
    preservation: tuple[Retention, ...]
    findings: tuple[Finding, ...]
    summary: PlanCounts


class ImportPlan(PlanReport):
    """Only the Python caller receives normalized objects. Serialize the safe view."""

    normalized: NormalizedPackage | None = Field(exclude=True, repr=False)
