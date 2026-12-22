"""Read-only operations on one caller-selected archive."""

import struct
import zlib
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from .archive import Reject, members
from .contracts import (
    DOCUMENTS,
    CharacterBible,
    Document,
    Manifest,
    QualityReport,
    Storyboard,
)
from .images import examine
from .integrity import verify_manifest
from .parsing import parse
from .report import Limits, Mode, PackageReport, VisualProfile
from .semantics import validate_links


def _variants(docs: dict[str, Document]) -> list[str]:
    facts = set()
    for doc in docs.values():
        if isinstance(doc, Storyboard):
            timing = doc.timing
            facts.add(
                "timing:text"
                if isinstance(timing, str)
                else "timing:" + ",".join(sorted(timing.model_fields_set))
            )
            for s in doc.scenes:
                facts.add(
                    "framing:text" if isinstance(s.framing, str) else "framing:object"
                )
                facts.add(
                    "scenePalette:text"
                    if isinstance(s.color_palette, str)
                    else "scenePalette:list"
                )
        if isinstance(doc, Manifest):
            facts.add("type:" + doc.package_type)
            if any(x.width is not None for x in doc.files):
                facts.add("manifest:dimensions")
        if isinstance(doc, QualityReport):
            if any(x.attempts is not None for x in doc.scenes):
                facts.add("quality:attempts")
            if any(x.approved_asset is not None for x in doc.scenes):
                facts.add("quality:approvedAsset")
            for event in doc.regenerations:
                facts.add(
                    "regeneration:list"
                    if isinstance(event.original_reference, list)
                    else "regeneration:text"
                )
        if isinstance(doc, CharacterBible):
            for ch in doc.characters:
                facts.add(
                    "age:text" if isinstance(ch.apparent_age, str) else "age:integer"
                )
                facts.add(
                    "accessories:text"
                    if isinstance(ch.accessories, str)
                    else "accessories:list"
                )
    return sorted(facts)


@dataclass(frozen=True)
class _Snapshot:
    """One checked read. Keep typed documents private and discard image bytes."""

    report: PackageReport
    documents: dict[str, Document]
    identity: tuple[str | None, str | None]


def _run(path: Path, mode: Mode, limits: Limits, profile: VisualProfile) -> _Snapshot:
    r = PackageReport(mode=mode, depth="full" if mode == "validate" else "headers")
    return _check_members(r, members(path, limits, r), limits, profile)


def _check_members(
    r: PackageReport,
    items: Iterator[tuple[str, bytes]],
    limits: Limits,
    profile: VisualProfile,
) -> _Snapshot:
    """Apply the same document and relationship checks to measured members."""
    mode = r.mode
    docs: dict[str, Document] = {}
    encountered = set()
    try:
        for name, raw in items:
            if name.endswith(".png"):
                examine(raw, r, limits, profile)
            else:
                encountered.add(name)
                doc = parse(name, raw, limits, r)
                if doc:
                    docs[name] = doc
                    if doc.episode_id != r.root:
                        r.add(
                            "EPISODE_MISMATCH",
                            "Episode ID differs from archive root.",
                            name,
                            "episodeId",
                        )
    except (Reject, OSError, UnicodeError, struct.error, zlib.error) as exc:
        code = (
            str(exc)
            if isinstance(exc, Reject)
            else "ARCHIVE_UNREADABLE"
            if isinstance(exc, OSError)
            else "ARCHIVE_INVALID"
        )
        r.add(code, "Cannot safely read the archive. Check input, layout and limits.")
        r.checks.archive = "FAIL"
        r.finish()
        return _Snapshot(r, {}, (None, None))
    r.checks.archive = "PASS"
    for missing in sorted(DOCUMENTS.keys() - encountered):
        r.add("DOCUMENT_MISSING", "Required document absent.", missing)
    r.variants = _variants(docs)
    if any(
        x.severity == "ERROR" and x.document in encountered | DOCUMENTS.keys()
        for x in r.findings
    ):
        r.checks.documents = "FAIL"
    elif docs.keys() != DOCUMENTS.keys():
        r.checks.documents = "UNAVAILABLE"
    else:
        r.checks.documents = "PASS"
    if not r.images:
        r.add("ARTIFACT_MISSING", "No included PNG images.")
        r.checks.headers = "FAIL"
    else:
        r.checks.headers = (
            "PASS" if all(x.header == "PASS" for x in r.images) else "FAIL"
        )
        if mode == "validate":
            states = {x.decode for x in r.images}
            r.checks.decoding = (
                "FAIL"
                if "FAIL" in states
                else "UNAVAILABLE"
                if "UNAVAILABLE" in states
                else "PASS"
                if states == {"PASS"}
                else "NOT_RUN"
            )
    m = docs.get("manifest.json")
    if isinstance(m, Manifest):
        r.episode_id = m.episode_id
        verify_manifest(m, r)
    if r.checks.documents == "FAIL" or not r.images:
        r.content_fingerprint = None
    if docs.keys() == DOCUMENTS.keys():
        validate_links(docs, r)
    if any(x.code == "REFERENCE_HASH_MISMATCH" for x in r.findings):
        r.content_fingerprint = None
    if r.external_references:
        r.variants.append("references:external")
    r.finish()
    return _Snapshot(
        r,
        docs if r.status != "INVALID" else {},
        (r.archive_sha256, r.content_fingerprint),
    )


_LIMITS = Limits()
_PROFILE = VisualProfile()


def inspect_package(
    path: Path, *, limits: Limits = _LIMITS, profile: VisualProfile = _PROFILE
) -> PackageReport:
    """Inspect metadata, hashes, relationships and PNG headers without decoding."""
    return _run(path, "inspect", limits, profile).report


def validate_package(
    path: Path, *, limits: Limits = _LIMITS, profile: VisualProfile = _PROFILE
) -> PackageReport:
    """Require static PNG frame decoding in addition to inspection checks."""
    return _run(path, "validate", limits, profile).report
