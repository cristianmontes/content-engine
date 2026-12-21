"""Relationships between validated external documents, without normalization."""

import re
from collections import Counter
from decimal import Decimal
from itertools import groupby

from ..script_generation.budget import count_words
from .contracts import (
    CharacterBible,
    Document,
    Manifest,
    Metadata,
    QualityReport,
    SceneLink,
    Script,
    Storyboard,
    Timing,
)
from .report import Editorial, ExternalReference, PackageReport

BOARD = "storyboard.json"
MANIFEST = "manifest.json"
QUALITY = "quality-report.json"
BIBLE = "character-bible.json"
SCRIPT = "script.json"


def _unique(values: list[str], doc: str, field: str, r: PackageReport) -> None:
    if len(set(values)) != len(values):
        r.add("IDENTIFIER_DUPLICATE", "Duplicate identifiers or links.", doc, field)


def _references(
    m: Manifest, b: Storyboard, c: CharacterBible, q: QualityReport, r: PackageReport
) -> None:
    images = {x.path: x for x in r.images}
    catalog = {x.id: x for x in m.reference_catalog}
    _unique([x.id for x in m.reference_catalog], MANIFEST, "referenceCatalog", r)
    if catalog != {x.id: x for x in b.reference_catalog} or len(
        b.reference_catalog
    ) != len(catalog):
        r.add(
            "CATALOG_MISMATCH", "Reference catalogs differ.", BOARD, "referenceCatalog"
        )
    for ref in m.reference_catalog:
        if ref.source in images:
            if images[ref.source].sha256 != ref.sha256:
                r.add(
                    "REFERENCE_HASH_MISMATCH",
                    "Catalog digest differs from image.",
                    MANIFEST,
                    "referenceCatalog",
                    ref.id,
                )
        elif re.fullmatch(
            r"[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*, referencia externa de producción",
            ref.source,
        ):
            r.external_references.append(
                ExternalReference(id=ref.id, sha256=ref.sha256)
            )
            r.checks.external_references = "UNAVAILABLE"
            r.add(
                "REFERENCE_EXTERNAL_UNVERIFIED",
                "External production reference has no local bytes.",
                MANIFEST,
                "referenceCatalog",
                ref.id,
                severity="REVIEW",
            )
        else:
            r.add(
                "REFERENCE_UNKNOWN",
                "Missing or unsupported catalog source.",
                MANIFEST,
                "referenceCatalog",
                ref.id,
            )
    used: set[str] = set()

    def check(values: list[str], doc: str, identifier: str) -> None:
        _unique(values, doc, "referenceImages", r)
        for value in values:
            if value in catalog:
                used.add(value)
            elif value not in images:
                r.add(
                    "REFERENCE_UNKNOWN",
                    "Expected a catalog ID or included image.",
                    doc,
                    "referenceImages",
                    identifier,
                )
                break

    for char in c.characters:
        check(char.reference_images, BIBLE, char.id)
    characters = {x.id for x in c.characters}
    _unique([x.id for x in c.characters], BIBLE, "characters", r)
    for scene in b.scenes:
        check(scene.reference_images, BOARD, scene.scene_id)
        if not characters.issuperset(scene.characters) or len(
            set(scene.characters)
        ) != len(scene.characters):
            r.add(
                "CHARACTER_REFERENCE_INVALID",
                "Missing or repeated character.",
                BOARD,
                "characters",
                scene.scene_id,
            )
    for event in q.regenerations:
        old, new = event.original_reference, event.new_reference
        if isinstance(old, list) and isinstance(new, list):
            check(old, QUALITY, event.scene_id)
            check(new, QUALITY, event.scene_id)
        elif isinstance(old, str) and isinstance(new, str):
            if (
                not (old in images or re.fullmatch("[0-9a-f]{64}", old))
                or new not in images
            ):
                r.add(
                    "REFERENCE_UNKNOWN",
                    "Invalid replacement references.",
                    QUALITY,
                    "regenerations",
                    event.scene_id,
                )
        else:
            r.add(
                "DOCUMENT_STRUCTURE_UNSUPPORTED",
                "Unsupported reference pair.",
                QUALITY,
                "regenerations",
                event.scene_id,
            )
    if catalog.keys() - used:
        r.add(
            "CATALOG_UNUSED",
            "Catalog includes unreferenced entries.",
            MANIFEST,
            "referenceCatalog",
            severity="INFO",
        )


def _narrative(s: Script, b: Storyboard, r: PackageReport) -> None:
    ids = [x.id for x in s.segments]
    _unique(ids, SCRIPT, "segments", r)
    if any(x.order != n for n, x in enumerate(s.segments, 1)):
        r.add(
            "SEGMENT_ORDER", "Expected consecutive orders from one.", SCRIPT, "segments"
        )
    if " ".join(x.text for x in s.segments) != s.narrative_text:
        r.add(
            "NARRATIVE_MISMATCH",
            "Segments must reconstruct narrative with single spaces.",
            SCRIPT,
            "narrativeText",
        )
    words = count_words(s.narrative_text)
    if words != s.word_count:
        r.add(
            "WORD_COUNT_MISMATCH",
            "Declared count differs from editorial counter.",
            SCRIPT,
            "wordCount",
            severity="WARNING",
        )
    links = [sid for scene in b.scenes for sid in scene.script_segment_ids]
    if set(links) != set(ids) or any(
        len(set(x.script_segment_ids)) != len(x.script_segment_ids) for x in b.scenes
    ):
        r.add(
            "SEGMENT_REFERENCE_INVALID",
            "Missing, repeated or unknown segment link.",
            BOARD,
            "scriptSegmentIds",
        )
    elif any(len(x.script_segment_ids) != 1 for x in b.scenes) or len(links) != len(
        ids
    ):
        r.add(
            "SEGMENT_MAPPING_AMBIGUOUS",
            "Review multiple segment or scene links.",
            BOARD,
            "scriptSegmentIds",
            severity="REVIEW",
        )
    elif links != ids or any(
        x.narration_excerpt != seg.text
        for x, seg in zip(b.scenes, s.segments, strict=True)
    ):
        r.add(
            "NARRATIVE_MISMATCH",
            "Scene excerpts or sequence differ from script.",
            BOARD,
            "narrationExcerpt",
        )
    times = [Decimal(str(x.suggested_duration_seconds)) for x in b.scenes]
    total = sum(times, Decimal(0))
    if abs(total - s.target_duration_seconds) > Decimal("0.01") or (
        isinstance(b.timing, Timing)
        and abs(
            Decimal(str(b.timing.target_duration_seconds)) - s.target_duration_seconds
        )
        > Decimal("0.01")
    ):
        r.add(
            "DURATION_MISMATCH",
            "Suggested timing differs by more than 0.01 seconds.",
            BOARD,
            "timing",
        )
    empty = [not x.characters for x in b.scenes]
    budget = (s.target_duration_seconds * 90 + 30) // 60
    if abs(words - budget) * 10 > budget:
        r.add(
            "EDITORIAL_WARNING",
            "Outside the 90 WPM planning range.",
            SCRIPT,
            "wordCount",
            severity="WARNING",
        )
    r.editorial = Editorial(
        language=s.language,
        declared_words=s.word_count,
        words=words,
        budget=budget,
        estimated_wpm=60 * words / s.target_duration_seconds,
        target_seconds=s.target_duration_seconds,
        suggested_seconds=float(total),
        scenes=len(times),
        shortest_seconds=float(min(times)),
        longest_seconds=float(max(times)),
        without_characters=sum(empty),
        longest_without_characters=max(
            (len(list(g)) for flag, g in groupby(empty) if flag), default=0
        ),
        first_with_character=next((n for n, v in enumerate(empty, 1) if not v), None),
    )


def _scenes(m: Manifest, b: Storyboard, q: QualityReport, r: PackageReport) -> None:
    images = {x.path: x for x in r.images}
    scenes = {x.scene_id: x for x in b.scenes}
    ids = [x.scene_id for x in b.scenes]
    _unique(ids, BOARD, "scenes", r)
    if any(x.order != n for n, x in enumerate(b.scenes, 1)):
        r.add("SCENE_ORDER", "Expected consecutive orders from one.", BOARD, "scenes")
    if ids != [x.scene_id for x in m.scenes] or ids != [x.scene_id for x in q.scenes]:
        r.add(
            "SCENE_REFERENCE_INVALID",
            "Scene identities or order differ across documents.",
            BOARD,
            "scenes",
        )
    for link in m.scenes:
        matched = scenes.get(link.scene_id)
        if not matched or any(
            getattr(matched, k) != getattr(link, k) for k in SceneLink.model_fields
        ):
            r.add(
                "SCENE_LINK_MISMATCH",
                "Manifest scene differs from storyboard.",
                MANIFEST,
                "scenes",
                link.scene_id,
            )
    paths = [x.image_path for x in b.scenes]
    if set(paths) != images.keys() or len(paths) != len(images):
        r.add(
            "IMAGE_REFERENCE_INVALID",
            "Missing, reused or orphaned scene image.",
            BOARD,
            "imagePath",
        )
    if not (
        m.requested_scenes
        == q.requested
        == len(ids)
        == m.included_images
        == len(images)
        == q.approved
        == len(q.scenes)
    ):
        r.add(
            "SCENE_COUNT_MISMATCH",
            "Scene, image or approval counts disagree.",
            MANIFEST,
            "requestedScenes",
        )
    if not (m.generated_images == q.generated == q.approved + len(q.regenerations)):
        r.add(
            "GENERATION_COUNT_MISMATCH",
            "Expected approvals plus regenerations.",
            QUALITY,
            "generated",
        )
    replacements = Counter(x.scene_id for x in q.regenerations)
    hashes = {x.sha256 for x in images.values()}
    for event in q.regenerations:
        if event.scene_id not in scenes or event.rejected_sha256 in hashes:
            r.add(
                "REGENERATION_INVALID",
                "Unknown scene or rejected image included.",
                QUALITY,
                "regenerations",
                event.scene_id,
            )
    for x in q.scenes:
        scene = scenes.get(x.scene_id)
        if not scene:
            continue
        image = images.get(scene.image_path)
        if (
            image
            and image.header == "PASS"
            and (x.width, x.height) != (image.width, image.height)
        ):
            r.add(
                "IMAGE_DIMENSION_MISMATCH",
                "Quality dimensions differ.",
                QUALITY,
                "scenes",
                x.scene_id,
            )
        ratio = (x.width / x.height) / (b.target.width / b.target.height)
        if any(
            abs(measured - expected) > 0.01
            for measured, expected in (
                (
                    x.scale_to_cover,
                    max(b.target.width / x.width, b.target.height / x.height),
                ),
                (x.aspect_deviation_percent, abs(ratio - 1) * 100),
                (x.cover_loss_percent, (1 - min(ratio, 1 / ratio)) * 100),
                (
                    x.horizontal_crop_source_pixels,
                    max(0, x.width - x.height * b.target.width / b.target.height),
                ),
            )
        ):
            r.add(
                "QUALITY_GEOMETRY_MISMATCH",
                "Recheck reported cover measurements.",
                QUALITY,
                "scenes",
                x.scene_id,
                severity="WARNING",
            )
        if (x.approved_asset and x.approved_asset != scene.image_path) or (
            x.attempts and x.attempts != 1 + replacements[x.scene_id]
        ):
            r.add(
                "QUALITY_MISMATCH",
                "Check approved asset and attempt count.",
                QUALITY,
                "scenes",
                x.scene_id,
            )


def validate_links(docs: dict[str, Document], r: PackageReport) -> None:
    """Check only supported, complete document sets."""
    m, b, s, c, q, meta = (
        docs[k] for k in (MANIFEST, BOARD, SCRIPT, BIBLE, QUALITY, "metadata.json")
    )
    assert (
        isinstance(m, Manifest) and isinstance(b, Storyboard) and isinstance(s, Script)
    )
    assert (
        isinstance(c, CharacterBible)
        and isinstance(q, QualityReport)
        and isinstance(meta, Metadata)
    )
    start = len(r.findings)
    if meta.title != s.title:
        r.add(
            "TITLE_MISMATCH",
            "Metadata and script titles differ.",
            "metadata.json",
            "title",
        )
    _scenes(m, b, q, r)
    _references(m, b, c, q, r)
    _narrative(s, b, r)
    levels = {x.severity for x in r.findings[start:]}
    r.checks.semantics = (
        "FAIL" if "ERROR" in levels else "UNAVAILABLE" if "REVIEW" in levels else "PASS"
    )
