"""Full validation and in-memory proposals without any workspace access."""

from decimal import Decimal
from pathlib import Path

from pydantic import ValidationError

from ..domain import ContentProfile, EditorialPolicy
from ..storage.paths import StorageError, regular
from . import normalization
from .contracts import DOCUMENTS, CharacterBible, Manifest, Script, Storyboard
from .editorial import Resolution, resolve_editorial
from .mapping import Identifiers, MappingError, source_artifacts, visual_references
from .parsing import _object
from .plan_models import (
    ImportPlan,
    NarrativeSummary,
    NormalizedPackage,
    PlanCounts,
    PlannedArtifact,
    PlanStatus,
    Retention,
    SourceValidation,
    VisualReference,
)
from .report import Finding, Limits, PackageReport, VisualProfile
from .service import _run, _Snapshot


def _document_bytes(path: Path, limits: Limits) -> bytes:
    with regular(path).open("rb") as stream:
        raw = stream.read(limits.json_bytes + 1)
    if len(raw) > limits.json_bytes:
        raise ValueError("oversized input")
    _object(raw, limits)
    return raw


def _editorial_inputs(
    path: Path | EditorialPolicy | None,
    limits: Limits,
    audience: str | None,
    objective: str | None,
    format_name: str | None,
    findings: list[Finding],
) -> Resolution | None:
    try:
        policy = (
            EditorialPolicy.model_validate_json(_document_bytes(path, limits))
            if isinstance(path, Path)
            else path
        )
    except (OSError, ValueError, StorageError):
        findings.append(
            Finding(
                code="POLICY_INVALID",
                severity="ERROR",
                message="Select a readable valid EditorialPolicy.",
            )
        )
        return None
    try:
        result = resolve_editorial(
            policy, audience=audience, objective=objective, format_name=format_name
        )
    except ValidationError:
        findings.append(
            Finding(
                code="EDITORIAL_VALUE_INVALID",
                severity="ERROR",
                message="Supply nonblank editorial text.",
            )
        )
        return None
    for field in result.provenance.conflicts:
        findings.append(
            Finding(
                code="EDITORIAL_VALUE_CONFLICT",
                severity="REVIEW",
                field=field,
                message="Resolve the disagreement between policy and explicit input.",
            )
        )
    return result


def _eligible_snapshot(snapshot: _Snapshot) -> bool:
    """Require positive evidence from the single internal validator call."""
    r = snapshot.report
    c = r.checks
    return bool(
        r.mode == "validate"
        and r.depth == "full"
        and r.archive_sha256
        and r.content_fingerprint
        and snapshot.identity == (r.archive_sha256, r.content_fingerprint)
        and (
            r.status == "REVIEW" or c.external_references in ("NOT_APPLICABLE", "PASS")
        )
        and snapshot.documents.keys() == DOCUMENTS.keys()
        and c.archive == c.documents == c.manifest == c.headers == c.decoding == "PASS"
        and (
            c.semantics == "PASS"
            or (c.semantics == "UNAVAILABLE" and r.status == "REVIEW")
        )
        and r.images
        and all(i.header == i.decode == "PASS" for i in r.images)
        and len(r.images) == r.summary.decoded == r.summary.images
        and len(r.inventory) == len(DOCUMENTS) + len(r.images)
        and all(
            x.integrity == ("NOT_APPLICABLE" if x.path == "manifest.json" else "PASS")
            for x in r.inventory
        )
    )


def _retention(
    data: NormalizedPackage | None,
    narrative: NarrativeSummary | None,
    r: PackageReport,
    findings: list[Finding],
) -> tuple[Retention, ...]:
    if data is None:
        return (Retention(category="normalization", treatment="UNSUPPORTED"),)
    rows = [
        Retention(category="script.textOrderLanguage", treatment="MAPPED"),
        Retention(category="sceneCharacterImageLinks", treatment="MAPPED"),
        Retention(category="brief.topicTone", treatment="DERIVED_BY_POLICY"),
        Retention(
            category="brief.audienceObjectiveFormat",
            treatment="MAPPED" if data.brief else "REQUIRES_REVIEW",
        ),
        Retention(
            category="research.metadata.visualGuide.appearance",
            treatment="PRESERVED_SOURCE_ONLY",
        ),
        Retention(
            category="imagePrompts.quality.regenerations",
            treatment="PRESERVED_SOURCE_ONLY",
        ),
        Retention(
            category="manifest.generationMetadata", treatment="PRESERVED_SOURCE_ONLY"
        ),
        Retention(category="generationProvenance", treatment="UNSUPPORTED"),
    ]
    if narrative and narrative.neutral_segments:
        rows.append(
            Retention(category="script.neutralRoles", treatment="DERIVED_BY_POLICY")
        )
    if narrative and narrative.explicit_segments:
        rows.append(
            Retention(
                category="script.roles",
                treatment="REQUIRES_REVIEW"
                if any(f.code == "ROLE_UNRECOGNIZED" for f in findings)
                else "MAPPED",
            )
        )
    if r.external_references:
        rows.append(
            Retention(category="externalReferences", treatment="REQUIRES_REVIEW")
        )
    for f in findings:
        if f.code == "DOCUMENT_ADDITIVE_FIELDS":
            rows.append(
                Retention(
                    category=f"{f.document}.extensions",
                    treatment="PRESERVED_SOURCE_ONLY",
                )
            )
        if f.code == "SEGMENT_MAPPING_AMBIGUOUS":
            rows.append(Retention(category="segmentLinks", treatment="REQUIRES_REVIEW"))
    return tuple(rows)


def _normalize(
    snapshot: _Snapshot,
    selected: ContentProfile,
    editorial: Resolution,
    findings: list[Finding],
    ids: Identifiers,
) -> tuple[
    NormalizedPackage,
    NarrativeSummary,
    tuple[PlannedArtifact, ...],
    tuple[VisualReference, ...],
]:
    """Build a complete set of proposals or reject the mapping as a unit."""
    r = snapshot.report
    docs = snapshot.documents
    m, s, b, c = (
        docs[k]
        for k in (
            "manifest.json",
            "script.json",
            "storyboard.json",
            "character-bible.json",
        )
    )
    assert isinstance(m, Manifest) and isinstance(s, Script)
    assert isinstance(c, CharacterBible) and isinstance(b, Storyboard)
    episode = ids.assign("episode", m.episode_id)
    artifacts = source_artifacts(r, m, ids)
    images = {
        x.member_path: x.reference
        for x in artifacts
        if x.reference.kind == "approved-image"
    }
    refs = visual_references(m, r, ids, images)
    draft, brief = normalization.propose_brief(
        s, episode, selected, editorial.audience, editorial.objective, editorial.format
    )
    for field in editorial.missing:
        findings.append(
            Finding(
                code="BRIEF_FIELD_REQUIRED",
                severity="REVIEW",
                field=field,
                message="Supply an explicit editorial value.",
            )
        )
    script, narrative = normalization.normalize_script(s, episode, ids, findings)
    scenes, cast = normalization.relationships(
        b, c, s, script, {k: v.artifact_id for k, v in images.items()}, ids
    )
    data = NormalizedPackage(
        profile=selected,
        draft=draft,
        brief=brief,
        script=script,
        original_narrative=s.narrative_text,
        characters=cast,
        scenes=scenes,
        source_generated_at=m.generated_at,
    )
    return data, narrative, artifacts, refs


def plan_package(
    path: Path,
    *,
    profile: Path,
    policy: Path | None = None,
    audience: str | None = None,
    objective: str | None = None,
    format_name: str | None = None,
    limits: Limits | None = None,
    visual_profile: VisualProfile | None = None,
) -> ImportPlan:
    """Plan against the exact full-validation read. No report input or bypass."""
    return _plan(
        path,
        profile=profile,
        policy=policy,
        audience=audience,
        objective=objective,
        format_name=format_name,
        limits=limits,
        visual_profile=visual_profile,
    )


def _plan(
    path: Path,
    *,
    profile: Path | ContentProfile,
    policy: Path | EditorialPolicy | None = None,
    audience: str | None = None,
    objective: str | None = None,
    format_name: str | None = None,
    limits: Limits | None = None,
    visual_profile: VisualProfile | None = None,
) -> ImportPlan:
    """Plan against the exact full-validation read. No report input or bypass."""
    bounds = limits or Limits()
    snapshot = _run(path, "validate", bounds, visual_profile or VisualProfile())
    return _plan_snapshot(
        snapshot,
        bounds,
        profile=profile,
        policy=policy,
        audience=audience,
        objective=objective,
        format_name=format_name,
    )


def _plan_snapshot(
    snapshot: _Snapshot,
    bounds: Limits,
    *,
    profile: Path | ContentProfile,
    policy: Path | EditorialPolicy | None,
    audience: str | None,
    objective: str | None,
    format_name: str | None,
) -> ImportPlan:
    """Consume a single internal validation pass, never a serialized report."""
    r = snapshot.report
    findings = list(r.findings)
    selected = None
    profile_hash = None
    try:
        selected = (
            ContentProfile.model_validate_json(_document_bytes(profile, bounds))
            if isinstance(profile, Path)
            else profile
        )
        profile_hash = normalization.fingerprint(
            selected.model_dump(mode="json", by_alias=True)
        )
    except (OSError, ValueError, StorageError):
        findings.append(
            Finding(
                code="PROFILE_INVALID",
                severity="ERROR",
                message="Select a readable valid ContentProfile.",
            )
        )
    editorial = _editorial_inputs(
        policy, bounds, audience, objective, format_name, findings
    )
    verified = _eligible_snapshot(snapshot)
    ids = Identifiers()
    artifacts: tuple[PlannedArtifact, ...] = ()
    refs: tuple[VisualReference, ...] = ()
    narrative = None
    data = None
    episode = None

    if not verified and r.status != "INVALID":
        findings.append(
            Finding(
                code="VERIFICATION_INCOMPLETE",
                severity="REVIEW",
                message="Full verification is required before mapping.",
            )
        )
    if verified and selected and editorial and r.status != "INVALID":
        try:
            data, narrative, artifacts, refs = _normalize(
                snapshot, selected, editorial, findings, ids
            )
            episode = data.draft.episode_id
        except (MappingError, ValidationError) as exc:
            findings.append(
                Finding(
                    code=str(exc)
                    if isinstance(exc, MappingError)
                    else "DOMAIN_INVALID",
                    severity="ERROR",
                    message="Resolve incompatible or colliding mappings before import.",
                )
            )
    errors = sum(f.severity == "ERROR" for f in findings)
    reviews = sum(f.severity == "REVIEW" for f in findings)
    status: PlanStatus = "BLOCKED" if errors or r.status == "INVALID" else "REVIEW"
    normalized_hash = None
    if (
        not errors
        and not reviews
        and r.status == "VALID"
        and verified
        and data
        and data.brief
        and profile_hash
        and narrative
        and not r.external_references
    ):
        normalized_hash = normalization.semantic_identity(
            data, profile_hash, narrative, artifacts, refs
        )
        status = "READY"
    counts = PlanCounts(
        segments=len(data.script.segments) if data else 0,
        scenes=len(data.scenes) if data else 0,
        characters=len(data.characters) if data else 0,
        verified_images=sum(i.decode == "PASS" for i in r.images)
        if r.checks.manifest == "PASS"
        else 0,
        verified_source_artifacts=len(r.inventory) if r.content_fingerprint else 0,
        planned_artifacts=len(artifacts),
        external_references=len(r.external_references),
        reviews=reviews,
        errors=errors,
    )
    summary = SourceValidation(
        status=r.status,
        mode=r.mode,
        depth=r.depth,
        summary=r.summary,
        checks=r.checks,
        versions=r.versions,
        package_type=r.package_type,
    )
    documents: list[str] = []
    if data:
        documents = ["ContentProfile", "ScriptDocument"]
        if data.brief:
            documents.append("EpisodeBrief")
    return ImportPlan(
        schema_version="1.0",
        normalization_version=normalization.NORMALIZATION_VERSION,
        mapping_policy_version=normalization.POLICY_VERSION,
        status=status,
        validation=summary,
        archive_sha256=r.archive_sha256,
        archive_bytes=r.archive_bytes,
        content_fingerprint=r.content_fingerprint,
        normalized_fingerprint=normalized_hash,
        episode_id=episode,
        profile_id=selected.profile_id if selected else None,
        profile_fingerprint=profile_hash,
        target_duration_seconds=data.draft.target_duration_seconds if data else None,
        suggested_seconds=sum(
            (x.links.suggested_seconds for x in data.scenes), Decimal(0)
        )
        if data
        else None,
        editorial=editorial.provenance if editorial else None,
        missing_brief_fields=editorial.missing if editorial else (),
        proposed_documents=tuple(documents),
        narrative=narrative,
        mappings=tuple(ids.rows),
        artifacts=artifacts,
        scenes=tuple(s.links for s in data.scenes) if data else (),
        characters=tuple(x.links for x in data.characters) if data else (),
        references=refs,
        preservation=_retention(data, narrative, r, findings),
        findings=tuple(findings),
        summary=counts,
        normalized=data,
    )
