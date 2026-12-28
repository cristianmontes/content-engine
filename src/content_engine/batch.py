"""Pure batch reporting contracts. No orchestration or storage access."""

from collections import Counter
from typing import Literal, Self

from pydantic import NonNegativeInt, field_validator, model_validator

from .creative_packages.import_models import ImportResult
from .creative_packages.report import Finding
from .domain.artifacts import PortablePath
from .domain.common import Contract, Identifier, Record, Sha256
from .readiness import Diagnostic, EpisodeReadiness, snapshot_finding

type Operation = Literal["inspect", "prepare", "status"]
type Outcome = Literal[
    "COMPLETED",
    "PLANNED",
    "WAITING",
    "REVIEW",
    "INVALID",
    "BLOCKED",
    "CONFLICT",
    "FAILED",
]
type Aggregate = Literal["COMPLETED", "REVIEW", "CONFLICT", "FAILED"]


class BatchEpisodeResult(Contract):
    """One input or explicitly selected episode, including unidentified errors."""

    operation: Operation
    source_path: PortablePath | None = None
    archive_sha256: Sha256 | None = None
    readiness: EpisodeReadiness | None = None
    outcome: Outcome
    import_result: ImportResult | None = None
    export_created: bool = False
    findings: tuple[Diagnostic, ...] = ()

    @field_validator("import_result")
    @classmethod
    def snapshot_import(cls, result: ImportResult | None) -> ImportResult | None:
        """Keep importer diagnostics immutable within the batch snapshot."""
        if not result or not result.findings:
            return result
        findings = tuple(snapshot_finding(f) for f in result.findings)
        return result.model_copy(update={"findings": findings})

    @property
    def episode_id(self) -> str | None:
        """Use the observed identity without manufacturing placeholder IDs."""
        return self.readiness.episode_id if self.readiness else None

    @model_validator(mode="after")
    def consistent(self) -> Self:
        """Preserve independent observations and the original transaction result."""
        r = self.readiness
        if not r and not self.source_path:
            raise ValueError("Expected a source or episode")
        if self.archive_sha256 and not self.source_path:
            raise ValueError("Archive digest requires source")
        if self.outcome == "PLANNED" and self.operation != "prepare":
            raise ValueError("Only preparation can plan changes")
        if self.export_created and (
            self.operation != "prepare"
            or self.outcome == "PLANNED"
            or not r
            or not r.export
            or r.eligibility != "READY"
        ):
            raise ValueError("New export requires verified eligible evidence")
        if not r and self.outcome not in (
            "INVALID",
            "BLOCKED",
            "FAILED",
            "REVIEW",
            "CONFLICT",
        ):
            raise ValueError("Unidentified input cannot succeed")
        if self.outcome == "WAITING" and (not r or not r.waiting_for_audio):
            raise ValueError("Waiting requires a missing recording after export")
        severities = {f.severity for f in self.findings}
        if r:
            self._check_readiness(r)
            severities.update(f.severity for c in r.candidates for f in c.findings)
        if self.import_result:
            self._check_import(self.import_result)
            severities.update(f.severity for f in self.import_result.findings)
        if self.outcome == "REVIEW" and "ERROR" in severities:
            raise ValueError("REVIEW cannot contain an ERROR diagnostic")
        if self.outcome in (
            "COMPLETED",
            "PLANNED",
            "WAITING",
        ) and severities.intersection(("ERROR", "REVIEW")):
            raise ValueError("Unresolved diagnostics cannot be successful")
        return self

    def _check_readiness(self, r: EpisodeReadiness) -> None:
        if r.eligibility in ("INVALID", "BLOCKED", "REVIEW") and self.outcome not in (
            r.eligibility,
            "FAILED",
            "CONFLICT",
        ):
            raise ValueError("Package decision cannot be bypassed")
        if self.outcome in ("INVALID", "BLOCKED") and r.eligibility != self.outcome:
            raise ValueError("Contradictory package decision")
        if self.outcome in ("COMPLETED", "PLANNED", "WAITING"):
            if (
                r.workspace in ("INVALID", "PENDING")
                or r.script == "CONFLICT"
                or r.discovery == "CONFLICT"
            ):
                raise ValueError("Unresolved workspace or candidate conflict")
            if any(
                c.status in ("EMPTY", "UNSAFE", "UNSUPPORTED") for c in r.candidates
            ):
                raise ValueError("Candidate requires review or failure")
            if self.operation == "prepare" and r.eligibility != "READY":
                raise ValueError("Preparation requires a ready plan")
            if (
                self.operation == "prepare"
                and self.outcome == "COMPLETED"
                and r.workspace != "VERIFIED"
            ):
                raise ValueError("Completed preparation requires a verified workspace")
            if self.outcome == "COMPLETED" and r.waiting_for_audio:
                raise ValueError("Report ordinary waiting explicitly")

    def _check_import(self, result: ImportResult) -> None:
        if self.operation != "prepare" or self.outcome == "PLANNED":
            raise ValueError("Only executed preparation carries a transaction")
        if result.episode_id and result.episode_id != self.episode_id:
            raise ValueError("Foreign import")
        incoming = result.incoming_provenance
        if (
            incoming
            and self.archive_sha256
            and self.archive_sha256 != incoming.archive_sha256
        ):
            raise ValueError("Different archive")
        if result.status in ("IMPORTED", "ALREADY_IMPORTED"):
            if (
                not self.readiness
                or self.readiness.eligibility != "READY"
                or self.outcome in ("COMPLETED", "WAITING")
                and self.readiness.workspace != "VERIFIED"
            ):
                raise ValueError("Successful import requires consistent readiness")
        elif self.outcome != result.status or self.export_created:
            raise ValueError("Preserve transaction failure or conflict")


class BatchTotals(Record):
    """Exclusive row counts plus independent episode and inventory measures."""

    inputs: NonNegativeInt
    episodes: NonNegativeInt
    eligible: NonNegativeInt
    verified_workspaces: NonNegativeInt
    candidates: NonNegativeInt
    completed: NonNegativeInt
    planned: NonNegativeInt
    waiting: NonNegativeInt
    review: NonNegativeInt
    invalid: NonNegativeInt
    blocked: NonNegativeInt
    conflicts: NonNegativeInt
    failures: NonNegativeInt


def summarize(
    rows: tuple[BatchEpisodeResult, ...], findings: tuple[Finding, ...] = ()
) -> tuple[BatchTotals, Aggregate]:
    """Count rows once, grouping repeated episode IDs before counting readiness."""
    counts = Counter(row.outcome for row in rows)
    ids = Counter(row.episode_id for row in rows if row.episode_id)
    unique = [
        row.readiness
        for row in rows
        if row.readiness and ids[row.readiness.episode_id] == 1
    ]
    totals = BatchTotals(
        inputs=sum(row.source_path is not None for row in rows),
        episodes=len(ids),
        eligible=sum(r.eligibility == "READY" for r in unique),
        verified_workspaces=sum(r.workspace == "VERIFIED" for r in unique),
        candidates=sum(len(r.candidates) for r in unique),
        completed=counts["COMPLETED"],
        planned=counts["PLANNED"],
        waiting=counts["WAITING"],
        review=counts["REVIEW"],
        invalid=counts["INVALID"],
        blocked=counts["BLOCKED"],
        conflicts=counts["CONFLICT"],
        failures=counts["FAILED"],
    )
    if (
        totals.failures
        or totals.invalid
        or totals.blocked
        or any(
            row.readiness and row.readiness.eligibility in ("BLOCKED", "INVALID")
            for row in rows
        )
        or any(f.severity == "ERROR" for f in findings)
    ):
        return totals, "FAILED"
    if totals.conflicts:
        return totals, "CONFLICT"
    if totals.review or any(f.severity == "REVIEW" for f in findings):
        return totals, "REVIEW"
    return totals, "COMPLETED"


class BatchReport(Contract):
    """Validate a canonical inventory, its aggregate and operation scope."""

    operation_id: Identifier
    operation: Operation
    dry_run: bool
    results: tuple[BatchEpisodeResult, ...]
    findings: tuple[Diagnostic, ...] = ()
    totals: BatchTotals
    outcome: Aggregate

    @property
    def exit_code(self) -> int:
        """Classify completed requests after argument parsing."""
        return {"FAILED": 1, "CONFLICT": 4, "REVIEW": 3, "COMPLETED": 0}[self.outcome]

    @field_validator("results")
    @classmethod
    def ordered(
        cls, rows: tuple[BatchEpisodeResult, ...]
    ) -> tuple[BatchEpisodeResult, ...]:
        """Order by mapped identity then portable path, unknown IDs last."""
        return tuple(
            sorted(
                rows,
                key=lambda row: (
                    row.episode_id is None,
                    row.episode_id or "",
                    (row.source_path or "").lower(),
                    row.source_path or "",
                ),
            )
        )

    @model_validator(mode="after")
    def consistent(self) -> Self:
        """Reject hidden duplicates, inconsistent totals and simulated writes."""
        if self.dry_run and self.operation != "prepare":
            raise ValueError("Dry-run applies to preparation only")
        ids = Counter(row.episode_id for row in self.results if row.episode_id)
        paths: set[str] = set()
        for row in self.results:
            if row.operation != self.operation:
                raise ValueError("Mixed operation scope")
            if row.source_path:
                if row.source_path in paths:
                    raise ValueError("Repeated input path")
                paths.add(row.source_path)
            if self.dry_run and (row.import_result or row.export_created):
                raise ValueError(
                    "Dry-run cannot execute a transaction or create an export"
                )
            if row.outcome == "PLANNED" and not self.dry_run:
                raise ValueError("Planned changes require dry-run")
            if (
                row.episode_id
                and ids[row.episode_id] > 1
                and (
                    not row.source_path
                    or row.outcome != "CONFLICT"
                    or row.import_result
                    or row.export_created
                )
            ):
                raise ValueError("Keep every duplicate source as an untouched conflict")
        if summarize(self.results, self.findings) != (self.totals, self.outcome):
            raise ValueError("Inconsistent batch summary")
        return self
