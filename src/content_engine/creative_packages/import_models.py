"""Transactional import evidence. See ADR 0007 for the state matrix."""

from pathlib import Path
from typing import Literal, Self

from pydantic import Field, PositiveInt, model_validator

from ..domain import ContentProfile, EditorialPolicy
from ..domain.common import Contract, Identifier, Record, Sha256, Text
from .contracts import Id
from .plan_models import EditorialProvenance
from .report import Finding

type ImportStatus = Literal[
    "IMPORTED", "ALREADY_IMPORTED", "REVIEW", "BLOCKED", "CONFLICT", "FAILED"
]
type PublicationState = Literal["NOT_PUBLISHED", "PUBLISHED", "UNKNOWN"]
type DestinationState = Literal["UNCHECKED", "ABSENT", "PRESENT", "VERIFIED", "INVALID"]
type RecoveryAction = Literal["NONE", "RETRY", "RECONCILE", "HUMAN_REVIEW"]


class ImportSelection(Record):
    """Freeze discovery inputs for comparison with a private transaction."""

    episode_id: Identifier
    archive_sha256: Sha256
    profile: ContentProfile
    policy: EditorialPolicy | None


class ImportRequest(Record):
    """Internal caller input. No prior report is accepted."""

    selection: ImportSelection | None = None
    archive: Path
    profile: Path
    workspace_root: Path
    transport_root: Path | None = None
    policy: Path | None = None
    audience: Text | None = None
    objective: Text | None = None
    format_name: Text | None = Field(default=None, alias="format")


class ImportEvidence(Record):
    """Public provenance independent of effective semantic identity."""

    archive_sha256: Sha256
    archive_bytes: PositiveInt
    editorial: EditorialProvenance

    @model_validator(mode="after")
    def complete(self) -> Self:
        """Only resolved editorial evidence can accompany a READY projection."""
        e = self.editorial
        allowed = ("explicit",) if e.policy_id is None else ("policy", "both")
        if (
            (e.policy_id is None) != (e.policy_fingerprint is None)
            or e.conflicts
            or any(
                origin not in allowed for origin in (e.audience, e.objective, e.format)
            )
        ):
            raise ValueError("Incomplete editorial provenance")
        return self


class ImportManifest(Contract, ImportEvidence):
    """Immutable receipt registered after the complete import prefix."""

    episode_id: Identifier
    external_episode_id: Id
    package_type: Literal["creative-package", "creative-package-v1"]
    content_fingerprint: Sha256
    profile_fingerprint: Sha256
    normalized_fingerprint: Sha256
    normalization_version: Literal["1.0"]
    mapping_policy_version: Literal["1.0"]
    source_ids: tuple[Identifier, ...] = Field(min_length=8)
    script_id: Literal["import-script"]
    policy_artifact_id: Literal["import-policy"] | None
    registration_prefix_sha256: Sha256
    workspace_metadata_sha256: Sha256
    importer_version: Text

    @model_validator(mode="after")
    def inventory(self) -> Self:
        """Enforce distinct artifact namespaces and policy presence."""
        if (self.policy_artifact_id is None) != (self.editorial.policy_id is None):
            raise ValueError("Policy snapshot mismatch")
        ids = set(self.source_ids)
        if len(ids) != len(self.source_ids) or ids.intersection(
            {self.script_id, self.policy_artifact_id, "import-receipt"}
        ):
            raise ValueError("Conflicting import registrations")
        return self

    def evidence(self) -> ImportEvidence:
        """Return only the comparison projection."""
        return ImportEvidence(
            archive_sha256=self.archive_sha256,
            archive_bytes=self.archive_bytes,
            editorial=self.editorial,
        )


class ImportResult(Contract):
    """Outcome of this call, independent of any previous publication."""

    status: ImportStatus
    episode_id: Identifier | None
    normalized_fingerprint: Sha256 | None
    publication_state: PublicationState
    destination_state: DestinationState
    recovery_action: RecoveryAction
    retryable: bool
    stored_provenance: ImportEvidence | None
    incoming_provenance: ImportEvidence | None
    findings: tuple[Finding, ...]

    @model_validator(mode="after")
    def consistent(self) -> Self:
        """Reject contradictory publication, evidence and recovery claims."""
        pub, dest, action = (
            self.publication_state,
            self.destination_state,
            self.recovery_action,
        )
        if self.retryable != (action == "RETRY"):
            raise ValueError("Retryability must follow recovery action")
        if (self.incoming_provenance is None) != (self.normalized_fingerprint is None):
            raise ValueError("Incomplete incoming evidence")
        if self.normalized_fingerprint and not self.episode_id:
            raise ValueError("Missing episode identity")
        if self.stored_provenance and (dest != "VERIFIED" or pub != "NOT_PUBLISHED"):
            raise ValueError("Unverified prior evidence")
        stored, incoming = self.stored_provenance, self.incoming_provenance
        differences = {"ARCHIVE_REPACKAGED", "EDITORIAL_PROVENANCE_CHANGED"}
        warnings = [f for f in self.findings if f.code in differences]
        expected: set[str] = set()
        if self.status == "ALREADY_IMPORTED" and stored and incoming:
            if stored.archive_sha256 != incoming.archive_sha256:
                expected.add("ARCHIVE_REPACKAGED")
            elif stored.archive_bytes != incoming.archive_bytes:
                raise ValueError("Inconsistent archive size")
            if stored.editorial != incoming.editorial:
                expected.add("EDITORIAL_PROVENANCE_CHANGED")
        if (
            len(warnings) != len(expected)
            or {f.code for f in warnings} != expected
            or any(f.severity != "WARNING" for f in warnings)
        ):
            raise ValueError("Inconsistent provenance warnings")
        if self.status in ("IMPORTED", "ALREADY_IMPORTED"):
            first = self.status == "IMPORTED"
            valid = (
                dest == "VERIFIED"
                and action == "NONE"
                and pub == ("PUBLISHED" if first else "NOT_PUBLISHED")
                and (self.stored_provenance is None) == first
                and self.incoming_provenance is not None
                and all(f.severity not in ("REVIEW", "ERROR") for f in self.findings)
            )
        elif self.status == "CONFLICT":
            valid = (
                pub == "NOT_PUBLISHED"
                and dest in ("INVALID", "VERIFIED")
                and action == "HUMAN_REVIEW"
                and self.incoming_provenance is not None
            )
        elif self.status in ("BLOCKED", "REVIEW"):
            valid = (
                pub == "NOT_PUBLISHED"
                and dest == "UNCHECKED"
                and action == "HUMAN_REVIEW"
            )
        else:
            valid = action == "RECONCILE" or (
                pub == "NOT_PUBLISHED"
                and dest in ("UNCHECKED", "ABSENT")
                and action in ("RETRY", "HUMAN_REVIEW")
            )
        if not valid or (pub != "NOT_PUBLISHED" and not self.incoming_provenance):
            raise ValueError("Inconsistent import outcome")
        return self
