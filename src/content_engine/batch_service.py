"""Sequential discovery, preview and preparation for a trusted local studio."""

import os
import stat
import struct
from collections import Counter
from contextlib import ExitStack
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Literal

from pydantic import TypeAdapter, ValidationError

from .batch import BatchEpisodeResult, BatchReport, Outcome, summarize
from .creative_packages import planning, receipt
from .creative_packages.archive import Reject, _directory, _layout, stream_members
from .creative_packages.boundaries import WorkspaceBoundary, workspace_boundary
from .creative_packages.import_models import ImportRequest, ImportSelection
from .creative_packages.importer import _load, _reuse_warnings, import_package
from .creative_packages.mapping import Identifiers, MappingError
from .creative_packages.normalization import fingerprint
from .creative_packages.plan_models import ImportPlan
from .creative_packages.report import (
    Finding,
    Limits,
    PackageReport,
    Severity,
    VisualProfile,
)
from .creative_packages.service import _check_members, _Snapshot
from .creative_packages.transaction import InputError, Stamp, source, stamp
from .domain import ContentProfile, EditorialPolicy
from .domain.artifacts import PortablePath
from .domain.common import Identifier
from .narration_export import (
    ExportConflict,
    IncompatibleText,
    export_script,
    qualify_studio,
)
from .readiness import Eligibility, EpisodeReadiness, WorkspaceState
from .storage import linux as fs
from .storage.paths import StorageError, collision_key

type Mode = Literal["inspect", "prepare"]
_LIMITS = Limits()


@dataclass(frozen=True)
class Preview:
    """Configuration shared by preview and fresh execution."""

    root: Path
    profile: Path
    policy: Path | None = None
    audience: str | None = None
    objective: str | None = None
    format_name: str | None = None


@dataclass(frozen=True)
class _Config:
    preview: Preview
    boundary: WorkspaceBoundary
    profile: ContentProfile
    policy: EditorialPolicy | None


@dataclass(frozen=True)
class _Entry:
    path: str
    episode: str | None
    snapshot: _Snapshot | None
    problem: Finding | None = None


def _issue(
    code: str, message: str, severity: Severity = "ERROR", identifier: str | None = None
) -> Finding:
    return Finding(code=code, severity=severity, message=message, identifier=identifier)


def _config(studio: Path, preview: Preview, stack: ExitStack) -> _Config:
    profile = _load(preview.profile, ContentProfile, "PROFILE_INVALID")
    policy = (
        _load(preview.policy, EditorialPolicy, "POLICY_INVALID")
        if preview.policy
        else None
    )
    try:
        boundary = stack.enter_context(
            workspace_boundary(
                preview.root,
                inbox=studio / "inbox",
                transport_root=studio,
                profile=preview.profile,
                policy=preview.policy,
            )
        )
    except (OSError, StorageError) as exc:
        raise InputError("WORKSPACE_ROOT_UNSAFE") from exc
    return _Config(preview, boundary, profile, policy)


def _scan(path: Path, mode: Mode, original: Stamp, selected: set[str]) -> _Entry:
    relative = "inbox/" + path.name
    report = PackageReport(
        mode="inspect" if mode == "inspect" else "validate",
        depth="headers" if mode == "inspect" else "full",
    )
    try:
        with source(path) as stream:
            info = os.fstat(stream.fileno())
            if stamp(info) != original or info.st_nlink != 1:
                raise InputError("ARCHIVE_CHANGED")
            if selected and mode == "prepare" and info.st_size <= _LIMITS.source_bytes:
                # A layout hint may skip decoding, never supply a trusted ID.
                try:
                    items, end = _directory(stream, info.st_size, _LIMITS)
                    hint = _layout(stream, items, end)
                except (Reject, UnicodeError, struct.error):
                    pass  # The authoritative reader below diagnoses malformed ZIPs.
                else:
                    if Identifiers().assign("episode", hint) not in selected:
                        report = PackageReport(mode="inspect", depth="headers")
                stream.seek(0)
            snapshot = _check_members(
                report,
                stream_members(stream, _LIMITS, report),
                _LIMITS,
                VisualProfile(),
            )
    except (OSError, StorageError, InputError):
        return _Entry(
            relative,
            None,
            None,
            _issue("ARCHIVE_UNAVAILABLE", "Cannot read stable archive."),
        )
    episode = None
    if report.episode_id and report.episode_id == report.root:
        episode = Identifiers().assign("episode", report.episode_id)
    return _Entry(relative, episode, snapshot)


def _inventory(
    fd: int, findings: list[Finding], stamps: dict[str, Stamp]
) -> list[_Entry]:
    entries = []
    for name in sorted(
        os.listdir(fd), key=lambda n: (collision_key(n), os.fsencode(n))
    ):
        relative = "inbox/" + name
        try:
            info = os.stat(name, dir_fd=fd, follow_symlinks=False)
        except OSError:
            info = None
        if info and stat.S_ISREG(info.st_mode) and not name.lower().endswith(".zip"):
            findings.append(
                _issue("IGNORED_FILE", "Skipped unrelated regular file.", "INFO")
            )
            continue
        try:
            TypeAdapter(PortablePath).validate_python(relative)
        except ValidationError:
            findings.append(
                _issue(
                    "UNSAFE_INPUT_NAME",
                    "Cannot represent inbox entry safely.",
                    identifier=sha256(os.fsencode(name)).hexdigest(),
                )
            )
            continue
        if info is None or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            entries.append(
                _Entry(
                    relative,
                    None,
                    None,
                    _issue(
                        "UNSAFE_INPUT",
                        "Expected an accessible single-link regular ZIP.",
                    ),
                )
            )
            continue
        stamps[name] = stamp(info)
    return entries


def _pending(root: Path, episode: str) -> bool:
    try:
        with fs.directory(root / ".locks") as locks:
            return fs.present(locks, episode + ".pending")
    except FileNotFoundError:
        return False


def _destination(boundary: WorkspaceBoundary, episode: str) -> os.stat_result | None:
    if boundary.root != boundary.anchor:
        return None
    try:
        return os.stat(episode, dir_fd=boundary.fd, follow_symlinks=False)
    except FileNotFoundError:
        return None


def _workspace(
    boundary: WorkspaceBoundary, plan: ImportPlan, findings: list[Finding]
) -> tuple[WorkspaceState, Outcome]:
    episode = plan.episode_id
    assert episode
    root = boundary.root
    folder = root / episode
    try:
        boundary.check_observation()
        if _pending(root, episode):
            findings.append(
                _issue("PENDING_PUBLICATION", "Reconcile before preparing.")
            )
            return "PENDING", "FAILED"
        info = _destination(boundary, episode)
        if info is None:
            if _pending(root, episode):
                findings.append(
                    _issue("PENDING_PUBLICATION", "Reconcile before preparing.")
                )
                return "PENDING", "FAILED"
            if _destination(boundary, episode) is not None:
                raise StorageError("Destination appeared")
            boundary.check_observation()
            return "MISSING", "PLANNED"
        if not stat.S_ISDIR(info.st_mode):
            raise receipt.Corrupt("Unsafe occupant")
        with fs.directory(folder) as fd:
            if fs.mount_id(fd) != fs.mount_id(boundary.fd) or fs.identity(
                os.fstat(fd)
            ) != fs.identity(info):
                raise StorageError("Unstable destination")
            verified = receipt.verify_import(folder)
            fs.bound(folder, fd)
        boundary.check_observation()
        if _pending(root, episode) or stamp(folder.lstat()) != stamp(info):
            raise StorageError("Unstable destination")
        if not verified.equivalent(plan):
            findings.append(
                _issue(
                    "DESTINATION_CONFLICT", "Verified import differs from this plan."
                )
            )
            return "VERIFIED", "CONFLICT"
        findings.extend(
            _reuse_warnings(verified.receipt.evidence(), receipt.evidence(plan))
        )
        findings.append(
            _issue("VERIFIED_EXISTING", "Equivalent existing import observed.", "INFO")
        )
        return "VERIFIED", "COMPLETED"
    except (receipt.Corrupt, ValidationError, MappingError):
        findings.append(
            _issue("DESTINATION_INVALID", "Incomplete or incompatible workspace.")
        )
        return "INVALID", "CONFLICT"
    except (OSError, StorageError):
        findings.append(
            _issue(
                "DESTINATION_UNVERIFIABLE",
                "Cannot establish stable workspace evidence.",
            )
        )
        return "UNAVAILABLE", "FAILED"


def _project(
    entry: _Entry, config: _Config | None, duplicate: bool
) -> BatchEpisodeResult:
    snapshot = entry.snapshot
    r = snapshot.report if snapshot else None
    findings = list(r.findings) if r else []
    eligibility: Eligibility = "NOT_EVALUATED"
    workspace: WorkspaceState = "NOT_EVALUATED"
    outcome: Outcome = "COMPLETED"
    if entry.problem:
        findings.append(entry.problem)
        outcome = "FAILED"
    elif r and r.status == "INVALID":
        if any(
            f.code in ("ARCHIVE_UNREADABLE", "ARCHIVE_CHANGED", "DECODER_FAILURE")
            for f in findings
        ):
            outcome = "FAILED"
            eligibility = "UNAVAILABLE"
        else:
            outcome = "INVALID"
            eligibility = "INVALID"
    elif not entry.episode:
        findings.append(_issue("IDENTITY_UNAVAILABLE", "Cannot identify the episode."))
        outcome = "INVALID"
    elif config and snapshot and not duplicate:
        request = config.preview
        plan = planning._plan_snapshot(
            snapshot,
            _LIMITS,
            profile=config.profile,
            policy=config.policy,
            audience=request.audience,
            objective=request.objective,
            format_name=request.format_name,
        )
        findings = list(plan.findings)
        eligibility = plan.status
        if plan.status == "READY":
            try:
                receipt.preflight(plan, config.policy)
            except (InputError, ValidationError):
                findings.append(
                    _issue("IMPORT_MAPPING_COLLISION", "Unsafe workspace mapping.")
                )
                eligibility = "BLOCKED"
                outcome = "BLOCKED"
            else:
                workspace, outcome = _workspace(config.boundary, plan, findings)
        elif plan.status == "REVIEW":
            outcome = "REVIEW"
        else:
            outcome = "BLOCKED"
    elif r and r.status == "REVIEW":
        eligibility = "REVIEW"
        outcome = "REVIEW"
    if duplicate:
        findings.append(
            _issue("DUPLICATE_EPISODE", "Multiple sources map to this episode.")
        )
        outcome = "CONFLICT"
    readiness = (
        EpisodeReadiness(
            schema_version="1.0",
            episode_id=entry.episode,
            eligibility=eligibility,
            workspace=workspace,
            script="NOT_EVALUATED",
            discovery="NOT_EVALUATED",
        )
        if entry.episode
        else None
    )
    return BatchEpisodeResult(
        schema_version="1.0",
        operation="prepare" if config else "inspect",
        source_path=entry.path,
        archive_sha256=r.archive_sha256 if r else None,
        readiness=readiness,
        outcome=outcome,
        findings=tuple(findings),
    )


def _check_changes(
    fd: int,
    initial: Stamp,
    stamps: dict[str, Stamp],
    rows: list[BatchEpisodeResult],
    findings: list[Finding],
) -> None:
    """Withdraw stale projections, including edits to earlier archives."""
    changed = set()
    for name, prior in stamps.items():
        try:
            current = stamp(os.stat(name, dir_fd=fd, follow_symlinks=False))
        except OSError:
            current = None
        if current != prior:
            changed.add("inbox/" + name)
    if changed or stamp(os.fstat(fd)) != initial:
        findings.append(_issue("INVENTORY_CHANGED", "Inbox changed. Repeat discovery."))
    for index, row in enumerate(rows):
        if row.source_path in changed and row.outcome != "CONFLICT":
            rows[index] = BatchEpisodeResult(
                schema_version="1.0",
                operation=row.operation,
                source_path=row.source_path,
                outcome="FAILED",
                findings=(
                    *row.findings,
                    _issue("ARCHIVE_CHANGED", "Discard this projection."),
                ),
            )


def _execute(
    row: BatchEpisodeResult, studio: Path, config: _Config, safe: bool
) -> BatchEpisodeResult:
    ready = row.readiness
    if not ready or (
        row.outcome not in ("PLANNED", "COMPLETED") and ready.workspace != "PENDING"
    ):
        return row
    assert row.source_path and row.archive_sha256
    options = config.preview
    workspace: WorkspaceState = "NOT_EVALUATED"
    eligibility: Eligibility = "READY"
    outcome: Outcome = "FAILED"
    script: Literal["NOT_EVALUATED", "EXPORTED", "CONFLICT", "UNAVAILABLE"] = (
        "NOT_EVALUATED"
    )
    export = None
    created = False
    result = None
    findings: list[Finding] = []
    if not safe:
        findings.append(
            _issue("EXECUTION_ABORTED", "Check inventory and storage before retrying.")
        )
    else:
        try:
            request = ImportRequest(
                archive=studio / row.source_path,
                transport_root=studio,
                workspace_root=config.boundary.root,
                profile=options.profile,
                policy=options.policy,
                audience=options.audience,
                objective=options.objective,
                format_name=options.format_name,
                selection=ImportSelection(
                    episode_id=ready.episode_id,
                    archive_sha256=row.archive_sha256,
                    profile=config.profile,
                    policy=config.policy,
                ),
            )
            result = import_package(request)
        except ValidationError:
            findings.append(_issue("INVALID_REQUEST", "Check import parameters."))
    if result:
        if result.destination_state in ("VERIFIED", "INVALID"):
            workspace = result.destination_state
        elif result.destination_state == "ABSENT":
            workspace = "MISSING"
        if result.status == "IMPORTED" or result.status == "ALREADY_IMPORTED":
            try:
                export, created = export_script(studio, config.boundary.root, result)
                script = "EXPORTED"
                outcome = "COMPLETED"
            except ExportConflict:
                script = "CONFLICT"
                outcome = "CONFLICT"
                findings.append(
                    _issue("EXPORT_CONFLICT", "Inspect existing narration evidence.")
                )
            except IncompatibleText:
                outcome = "REVIEW"
                findings.append(
                    _issue(
                        "EXPORT_TEXT_REVIEW", "Check narrative boundaries.", "REVIEW"
                    )
                )
            except (StorageError, OSError, MappingError, ValidationError, InputError):
                script = "UNAVAILABLE"
                findings.append(
                    _issue(
                        "EXPORT_FAILED",
                        "Verify workspace and export storage before retrying.",
                    )
                )
        else:
            outcome = result.status
            if result.status in ("BLOCKED", "REVIEW"):
                eligibility = result.status
            elif result.status == "FAILED":
                eligibility = "UNAVAILABLE"
    return BatchEpisodeResult(
        schema_version="1.0",
        operation="prepare",
        source_path=row.source_path,
        archive_sha256=row.archive_sha256,
        outcome=outcome,
        findings=tuple(findings),
        import_result=result,
        export_created=created,
        readiness=EpisodeReadiness(
            schema_version="1.0",
            episode_id=ready.episode_id,
            workspace=workspace,
            eligibility=eligibility,
            script=script,
            export=export,
            discovery="NOT_EVALUATED",
        ),
    )


def prepare_batch(
    studio: Path, *, preview: Preview, episodes: tuple[str, ...] = ()
) -> BatchReport:
    """Discover from scratch, then execute independent transactions in ID order."""
    return _evaluate(studio, preview=preview, episodes=episodes, execute=True)


def evaluate_batch(
    studio: Path, *, preview: Preview | None = None, episodes: tuple[str, ...] = ()
) -> BatchReport:
    """Observe an inventory and optionally project preparation, never execute it."""
    return _evaluate(studio, preview=preview, episodes=episodes, execute=False)


def _evaluate(
    studio: Path,
    *,
    preview: Preview | None,
    episodes: tuple[str, ...],
    execute: bool,
    content: dict[str, str] | None = None,
) -> BatchReport:
    mode: Mode = "prepare" if preview else "inspect"
    selected = set(episodes)
    config = None
    findings: list[Finding] = []
    rows: list[BatchEpisodeResult] = []
    stamps: dict[str, Stamp] = {}
    studio = studio.absolute()
    inbox = studio / "inbox"
    try:
        for episode in sorted(selected):
            TypeAdapter(Identifier).validate_python(episode)
    except ValidationError:
        findings.append(_issue("INVALID_SELECTION", "Expected a mapped episode ID."))
    else:
        try:
            with fs.directory(inbox) as fd, ExitStack() as stack:
                initial = stamp(os.fstat(fd))
                config = _config(studio, preview, stack) if preview else None
                entries = _inventory(fd, findings, stamps)
                entries.extend(
                    _scan(inbox / name, mode, prior, selected)
                    for name, prior in stamps.items()
                )
                if content is not None:
                    for entry in entries:
                        if entry.snapshot and entry.snapshot.report.content_fingerprint:
                            content[entry.path] = (
                                entry.snapshot.report.content_fingerprint
                            )
                counts = Counter(e.episode for e in entries if e.episode)
                for episode in sorted(selected - counts.keys()):
                    findings.append(
                        _issue(
                            "EPISODE_NOT_FOUND",
                            "Requested episode absent.",
                            "REVIEW",
                            episode,
                        )
                    )
                for entry in sorted(entries, key=lambda e: (e.episode or "", e.path)):
                    duplicate = bool(entry.episode and counts[entry.episode] > 1)
                    if (
                        selected
                        and entry.episode
                        and entry.episode not in selected
                        and not duplicate
                    ):
                        continue
                    result = _project(entry, config, duplicate)
                    if (
                        duplicate
                        and result.readiness
                        and result.readiness.eligibility == "UNAVAILABLE"
                    ):
                        findings.append(
                            _issue(
                                "INPUT_FAILURE",
                                "Operational failure in duplicate group.",
                            )
                        )
                    rows.append(result)
                fs.bound(inbox, fd)
                _check_changes(fd, initial, stamps, rows, findings)
        except InputError as exc:
            findings.append(_issue(str(exc), "Check batch inputs and configuration."))
        except (OSError, StorageError):
            findings.append(
                _issue("INBOX_UNAVAILABLE", "Check studio and inbox access.")
            )
    if execute and config:
        safe = not any(
            f.code in ("INVENTORY_CHANGED", "INBOX_UNAVAILABLE") for f in findings
        )
        try:
            qualify_studio(studio)
        except (StorageError, OSError):
            findings.append(
                _issue(
                    "EXPORT_ROOT_UNSAFE", "Check Studio and narration-scripts storage."
                )
            )
            safe = False
        rows = [_execute(row, studio, config, safe) for row in rows]
    results = tuple(rows)
    diagnostics = tuple(findings)
    totals, outcome = summarize(results, diagnostics)
    key = fingerprint(
        [
            "execute" if execute else mode,
            sorted(selected),
            config.profile.model_dump(mode="json") if config else None,
            config.policy.model_dump(mode="json") if config and config.policy else None,
            [preview.audience, preview.objective, preview.format_name]
            if preview
            else None,
            [r.model_dump(mode="json") for r in results],
            [f.model_dump(mode="json") for f in findings],
        ]
    )
    return BatchReport(
        schema_version="1.0",
        operation_id="batch-" + key,
        operation=mode,
        dry_run=preview is not None and not execute,
        results=results,
        findings=diagnostics,
        totals=totals,
        outcome=outcome,
    )
