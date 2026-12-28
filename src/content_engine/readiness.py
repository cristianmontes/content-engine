"""Provider-neutral narration evidence and a point-in-time readiness projection."""

from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    NonNegativeInt,
    PositiveInt,
    field_validator,
    model_validator,
)

from .creative_packages.plan_models import PlanStatus
from .creative_packages.report import Finding
from .domain.artifacts import ArtifactReference, PortablePath
from .domain.common import Contract, Identifier, Language, Record, Sha256
from .storage.manifest import Timestamp

type Unassessed = Literal["UNKNOWN", "NOT_EVALUATED", "UNAVAILABLE"]
WorkspaceState = Literal["MISSING", "VERIFIED", "INVALID", "PENDING"] | Unassessed
type Eligibility = PlanStatus | Literal["INVALID"] | Unassessed


class _SnapshotFinding(Finding, frozen=True):
    """Freeze shared finding fields so severity cannot invalidate a snapshot."""


def snapshot_finding(finding: Finding) -> Finding:
    """Copy a diagnostic without retaining the producer's mutable instance."""
    return _SnapshotFinding.model_validate(finding.model_dump(exclude_unset=True))


Diagnostic = Annotated[Finding, AfterValidator(snapshot_finding)]


class NarrationScriptExport(Contract):
    """Identify the selected registered document and its exact neutral v1 bytes."""

    episode_id: Identifier
    receipt_sha256: Sha256
    script: ArtifactReference
    script_id: Identifier
    language: Language
    canonical_sha256: Sha256
    format_version: Literal["1.0"]
    export_sha256: Sha256
    relative_path: PortablePath
    size_bytes: PositiveInt
    character_count: PositiveInt
    word_count: NonNegativeInt

    @model_validator(mode="after")
    def consistent(self) -> Self:
        """Check only relationships available without opening the documents."""
        if (
            self.script.kind != "script"
            or self.script.media_type != "application/json"
            or not self.script.size_bytes
        ):
            raise ValueError("Expected a nonempty registered JSON script")
        expected = f"narration-scripts/{self.episode_id}/{self.export_sha256}.txt"
        if (
            self.canonical_sha256 != self.export_sha256
            or self.relative_path != expected
        ):
            raise ValueError("Inconsistent v1 export identity")
        if not self.character_count <= self.size_bytes <= 4 * self.character_count:
            raise ValueError("Impossible UTF-8 length")
        # ASCII needs a separator between runs. NFC can expand non-ASCII
        # characters into a letter followed by a separating combining mark.
        limit = self.character_count
        if self.size_bytes == self.character_count:
            limit = (self.character_count + 1) // 2
        if self.word_count > limit:
            raise ValueError("Impossible narration word count")
        return self


class NarrationCandidate(Contract):
    """Observe a transport entry without claiming media validity or ownership."""

    episode_id: Identifier | None
    relative_path: PortablePath
    observed_at: Timestamp
    size_bytes: NonNegativeInt | None
    audio_sha256: Sha256 | None = None
    status: Literal[
        "UNVERIFIED",
        "STABLE",
        "EMPTY",
        "INCOMPLETE",
        "UNSUPPORTED",
        "AMBIGUOUS",
        "UNSAFE",
        "UNMATCHED",
    ]
    findings: tuple[Diagnostic, ...] = ()

    @property
    def extension(self) -> str:
        """Return the observed suffix without normalizing the original spelling."""
        return (
            self.relative_path.rsplit(".", 1)[-1] if "." in self.relative_path else ""
        )

    @model_validator(mode="after")
    def consistent(self) -> Self:
        """Treat filename matching strictly as discovery."""
        parts = self.relative_path.split("/")
        if len(parts) != 2 or parts[0] != "narrations":
            raise ValueError("Expected an immediate narration entry")
        stem = parts[1].removesuffix("." + self.extension)
        if self.episode_id and stem != self.episode_id:
            raise ValueError("Filename does not match candidate episode")
        supported = self.extension.lower() in ("wav", "mp3", "m4a", "flac")
        if self.status in ("STABLE", "UNVERIFIED", "EMPTY") and (
            not supported or not self.episode_id
        ):
            raise ValueError("Expected a supported episode filename")
        if self.status == "UNSUPPORTED" and supported:
            raise ValueError("Supported extension")
        if self.status == "UNMATCHED" and self.episode_id:
            raise ValueError("Unmatched file has no episode")
        if self.status == "EMPTY" and self.size_bytes != 0:
            raise ValueError("Empty observation requires zero bytes")
        if self.status == "UNVERIFIED" and self.size_bytes == 0:
            raise ValueError("Report an empty file explicitly")
        if self.status == "STABLE" and (not self.size_bytes or not self.audio_sha256):
            raise ValueError("Stable selection requires measured nonempty bytes")
        return self


class NarrationAssociation(Contract):
    """Immutable intent to pair a recording with a particular export revision."""

    association_id: Identifier
    export: NarrationScriptExport
    audio_sha256: Sha256
    audio_bytes: PositiveInt
    associated_at: Timestamp
    method: Literal["OPERATOR", "TRUSTED_HANDOFF"]
    operator_id: Identifier | None = None
    handoff_sha256: Sha256 | None = None
    origin: Literal["HUMAN", "PROCESSED", "EXTERNAL", "OTHER", "UNKNOWN"]
    provider_id: Identifier | None = None
    license_reference: Identifier | None = None

    @model_validator(mode="after")
    def authority(self) -> Self:
        """Require explicit confirmation or an identified handoff record."""
        if (self.method == "OPERATOR") != (self.operator_id is not None) or (
            self.method == "TRUSTED_HANDOFF"
        ) != (self.handoff_sha256 is not None):
            raise ValueError("Association requires the stated authority")
        return self


class Assessment(Record):
    """Reference a separate scoped check or decision on an immutable association."""

    association_id: Identifier
    evidence_id: Identifier
    actor_id: Identifier
    assessed_at: Timestamp
    verdict: Literal["PASS", "FAIL"]


class EpisodeReadiness(Contract):
    """One episode's observations, with no stored lifecycle or write permission."""

    episode_id: Identifier
    eligibility: Eligibility
    workspace: WorkspaceState
    script: Literal["MISSING", "SELECTED", "EXPORTED", "CONFLICT"] | Unassessed
    export: NarrationScriptExport | None = None
    discovery: Literal["MISSING", "FOUND", "CONFLICT"] | Unassessed
    candidates: tuple[NarrationCandidate, ...] = ()
    association: NarrationAssociation | None = None
    technical: Assessment | Unassessed = "NOT_EVALUATED"
    semantic: Assessment | Unassessed = "NOT_EVALUATED"
    editorial: Assessment | Unassessed = "NOT_EVALUATED"
    authorization: Assessment | Unassessed = "NOT_EVALUATED"

    @field_validator("candidates")
    @classmethod
    def ordered(
        cls, value: tuple[NarrationCandidate, ...]
    ) -> tuple[NarrationCandidate, ...]:
        """Require one observation per exact path before ordering aliases."""
        if len({c.relative_path for c in value}) != len(value):
            raise ValueError("Repeated candidate path")
        return tuple(
            sorted(value, key=lambda c: (c.relative_path.lower(), c.relative_path))
        )

    @property
    def association_status(self) -> Literal["UNBOUND", "CURRENT", "STALE", "UNKNOWN"]:
        """Compare historical intent with present evidence without mutating either."""
        link = self.association
        if not link:
            return "UNBOUND"
        if self.export and self.export != link.export:
            return "STALE"
        if self.discovery != "FOUND" or not self.export:
            return "UNKNOWN"
        item = self.candidates[0]
        if item.status in ("UNSAFE", "INCOMPLETE", "UNSUPPORTED"):
            return "UNKNOWN"
        if item.audio_sha256 and item.audio_sha256 != link.audio_sha256:
            return "STALE"
        if item.size_bytes is not None and item.size_bytes != link.audio_bytes:
            return "STALE"
        if any(f.severity in ("ERROR", "REVIEW") for f in item.findings):
            return "UNKNOWN"
        return "CURRENT" if item.status == "STABLE" else "UNKNOWN"

    @property
    def waiting_for_audio(self) -> bool:
        """Missing audio after verified export is an ordinary wait."""
        return (
            self.eligibility == "READY"
            and self.export is not None
            and self.discovery == "MISSING"
        )

    @property
    def ready_for_audio_validation(self) -> bool:
        """Require eligibility independently of any recording match."""
        return self.eligibility == "READY" and self.association_status == "CURRENT"

    @model_validator(mode="after")
    def consistent(self) -> Self:
        """Bind observations and downstream evidence to their actual scope."""
        if (self.script == "EXPORTED") != (self.export is not None):
            raise ValueError("Export state requires matching identity")
        if self.script in ("SELECTED", "EXPORTED") and self.workspace != "VERIFIED":
            raise ValueError("Selection requires verified workspace")
        if self.export and self.export.episode_id != self.episode_id:
            raise ValueError("Foreign export")
        if any(c.episode_id != self.episode_id for c in self.candidates):
            raise ValueError("Foreign candidate")
        if self.candidates:
            conflict = (
                len(self.candidates) > 1 or self.candidates[0].status == "AMBIGUOUS"
            )
            if self.discovery != ("CONFLICT" if conflict else "FOUND"):
                raise ValueError("Discovery contradicts candidate inventory")
        elif self.discovery in ("FOUND", "CONFLICT"):
            raise ValueError("Missing candidate evidence")
        link = self.association
        if link and link.export.episode_id != self.episode_id:
            raise ValueError("Foreign association")
        checks = (self.technical, self.semantic, self.editorial, self.authorization)
        seen: set[str] = set()
        for check in checks:
            if isinstance(check, Assessment):
                if (
                    not link
                    or self.association_status != "CURRENT"
                    or check.association_id != link.association_id
                    or check.assessed_at < link.associated_at
                    or check.evidence_id in seen
                ):
                    raise ValueError("Expected distinct current association evidence")
                seen.add(check.evidence_id)
        if (
            isinstance(self.authorization, Assessment)
            and self.authorization.verdict == "PASS"
        ):
            if (
                not self.ready_for_audio_validation
                or not link
                or not link.license_reference
                or not all(
                    isinstance(c, Assessment)
                    and c.verdict == "PASS"
                    and c.assessed_at <= self.authorization.assessed_at
                    for c in checks[:3]
                )
            ):
                raise ValueError("Release requires prior checks and rights evidence")
        return self
