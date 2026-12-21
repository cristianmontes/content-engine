"""Read-only projection of a structurally checked Creative Studio document set."""

import json
from decimal import Decimal
from hashlib import sha256

from pydantic import TypeAdapter, ValidationError

from ..domain import ContentProfile, EpisodeBrief, ScriptDocument
from ..domain.common import Language
from ..domain.script import NarrativeSegment
from ..script_generation.budget import count_words
from .contracts import CharacterBible, Script, Storyboard
from .mapping import Identifiers, MappingError
from .plan_models import (
    BriefDraft,
    CharacterLinks,
    Frame,
    NarrativeSummary,
    NormalizedPackage,
    PlannedArtifact,
    PlannedCharacter,
    PlannedScene,
    SceneLinks,
    VisualReference,
)
from .report import Finding

NORMALIZATION_VERSION = "1.0"
POLICY_VERSION = "1.0"
KNOWN_ROLES = frozenset(
    {
        "narration",
        "hook",
        "setting",
        "development",
        "conflict",
        "climax",
        "resolution",
        "closing",
        "conclusion",
        "transition",
        "dialogue",
        "call-to-action",
    }
)


def fingerprint(value: object) -> str:
    """Canonical UTF-8 compact JSON, no implicit timestamp or trailing newline."""
    raw = json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    )
    return sha256(raw.encode()).hexdigest()


def normalize_script(
    source: Script, episode: str, ids: Identifiers, findings: list[Finding]
) -> tuple[ScriptDocument, NarrativeSummary]:
    """Preserve exact text and sequence, assigning narration only to absent roles."""
    segments = []
    neutral = []
    explicit = []
    for seg in source.segments:
        key = ids.assign("segment", seg.id)
        if seg.role is None:
            neutral.append(key)
        else:
            explicit.append(key)
            if seg.role not in KNOWN_ROLES:
                findings.append(
                    Finding(
                        code="ROLE_UNRECOGNIZED",
                        severity="REVIEW",
                        message="Review the preserved source role.",
                        document="script.json",
                        identifier=seg.id,
                    )
                )
        segments.append(
            NarrativeSegment(
                segment_id=key, role=seg.role or "narration", text=seg.text
            )
        )
    script = ScriptDocument(
        schema_version="1.0",
        episode_id=episode,
        language=source.language,
        script_id=ids.derive("script", episode),
        title=source.title,
        segments=tuple(segments),
    )
    original = source.narrative_text
    internal = script.narrative_text()
    texts = [x.text for x in source.segments]
    if (
        [x.text for x in script.segments] != texts
        or " ".join(texts) != original
        or internal != "\n\n".join(texts)
        or count_words(original) != count_words(internal)
    ):
        raise MappingError("NARRATIVE_CHANGED")
    summary = NarrativeSummary(
        script_id=script.script_id,
        language=source.language,
        words=count_words(original),
        original_sha256=sha256(original.encode()).hexdigest(),
        internal_sha256=sha256(internal.encode()).hexdigest(),
        difference="IDENTICAL" if original == internal else "SEPARATORS_ONLY",
        neutral_segments=tuple(neutral),
        explicit_segments=tuple(explicit),
    )
    return script, summary


def propose_brief(
    source: Script,
    episode: str,
    profile: ContentProfile,
    audience: str | None,
    objective: str | None,
    format_name: str | None,
    findings: list[Finding],
) -> tuple[BriefDraft, EpisodeBrief | None]:
    """No assumption about audience, communication objective or narrative format."""
    try:
        TypeAdapter(Language).validate_python(source.language)
    except ValidationError as exc:
        raise MappingError("LANGUAGE_UNSUPPORTED") from exc
    draft = BriefDraft(
        episode_id=episode,
        profile_id=profile.profile_id,
        topic=source.title,
        language=source.language,
        target_duration_seconds=source.target_duration_seconds,
        tone=profile.editorial_tone,
        audience=audience,
        objective=objective,
        format=format_name,
    )
    missing = [key for key, value in draft.model_dump().items() if value is None]
    for key in missing:
        findings.append(
            Finding(
                code="BRIEF_FIELD_REQUIRED",
                severity="REVIEW",
                field=key,
                message="Supply an explicit editorial value.",
            )
        )
    if missing:
        return draft, None
    return draft, EpisodeBrief.model_validate(
        {"schema_version": "1.0", **draft.model_dump()}
    )


def relationships(
    board: Storyboard,
    bible: CharacterBible,
    source: Script,
    script: ScriptDocument,
    images: dict[str, str],
    ids: Identifiers,
) -> tuple[tuple[PlannedScene, ...], tuple[PlannedCharacter, ...]]:
    """Map ordered segment links and retain exact editorial guidance privately."""
    segments = {
        x.id: y.segment_id
        for x, y in zip(source.segments, script.segments, strict=True)
    }
    characters = {
        x.id: ids.assign("character", x.id)
        for x in sorted(bible.characters, key=lambda x: x.id)
    }
    appearances: dict[str, list[str]] = {k: [] for k in characters}
    planned = []
    for s in board.scenes:
        scene_id = ids.assign("scene", s.scene_id)
        for key in s.characters:
            appearances[key].append(scene_id)
        links = SceneLinks(
            external_id=s.scene_id,
            scene_id=scene_id,
            order=s.order,
            segment_ids=tuple(segments[k] for k in s.script_segment_ids),
            character_ids=tuple(sorted(characters[k] for k in s.characters)),
            image_ids=(images[s.image_path],),
            visual_references=tuple(s.reference_images),
            suggested_seconds=Decimal(str(s.suggested_duration_seconds)),
        )
        framing = (
            s.framing
            if isinstance(s.framing, str)
            else Frame.model_validate(s.framing.model_dump())
        )
        planned.append(
            PlannedScene(
                links=links,
                camera_motion=s.suggested_camera_motion,
                framing=framing,
                composition=s.composition,
                narrative_purpose=s.narrative_purpose,
                narration_excerpt=s.narration_excerpt,
                shot_type=s.shot_type,
                camera_angle=s.camera_angle,
                lighting=s.lighting,
                visual_description=s.visual_description,
                environment=s.environment,
                emotional_tone=s.emotional_tone,
                color_palette=s.color_palette
                if isinstance(s.color_palette, str)
                else tuple(s.color_palette),
            )
        )
    cast = tuple(
        PlannedCharacter(
            name=c.name,
            links=CharacterLinks(
                external_id=c.id,
                character_id=characters[c.id],
                scene_ids=tuple(appearances[c.id]),
                visual_references=tuple(c.reference_images),
            ),
        )
        for c in sorted(bible.characters, key=lambda x: x.id)
    )
    return tuple(planned), cast


def semantic_identity(
    data: NormalizedPackage,
    profile_hash: str,
    narrative: NarrativeSummary,
    artifacts: tuple[PlannedArtifact, ...],
    references: tuple[VisualReference, ...],
) -> str:
    """Bind only complete semantic results, excluding source-only metadata."""
    if data.brief is None:
        raise MappingError("BRIEF_INCOMPLETE")
    scenes = []
    for scene in data.scenes:
        value = scene.model_dump(mode="json", by_alias=True)
        value["links"]["suggestedSeconds"] = format(
            scene.links.suggested_seconds.normalize(), "f"
        )
        scenes.append(value)
    return fingerprint(
        {
            "normalization": NORMALIZATION_VERSION,
            "policy": POLICY_VERSION,
            "profile": profile_hash,
            "brief": data.brief.model_dump(mode="json", by_alias=True),
            "script": data.script.model_dump(mode="json", by_alias=True),
            "roleDefaults": narrative.neutral_segments,
            "originalNarrative": narrative.original_sha256,
            "scenes": scenes,
            "characters": [
                c.model_dump(mode="json", by_alias=True) for c in data.characters
            ],
            "references": [
                ref.model_dump(mode="json", by_alias=True) for ref in references
            ],
            "images": sorted(
                (a.reference.artifact_id, a.reference.sha256)
                for a in artifacts
                if a.reference.kind == "approved-image"
            ),
        }
    )
