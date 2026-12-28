"""Pure contract checks using synthetic, registered JSON examples."""

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from content_engine.batch import BatchEpisodeResult, BatchReport, summarize
from content_engine.contracts import CONTRACTS
from content_engine.creative_packages.report import Finding
from content_engine.readiness import (
    EpisodeReadiness,
    NarrationAssociation,
    NarrationCandidate,
    NarrationScriptExport,
)
from content_engine.script_generation.budget import count_words
from content_engine.storage.paths import canonical_json

EXAMPLES = Path(__file__).parents[1] / "examples"
type Data = dict[str, Any]


def example(name: str) -> Data:
    data: Data = json.loads((EXAMPLES / f"{name}.json").read_bytes())
    return data


def readiness(data: Data) -> EpisodeReadiness:
    return EpisodeReadiness.model_validate_json(json.dumps(data))


def bound() -> Data:
    row = next(
        row
        for row in example("batch-report")["results"]
        if row["outcome"] == "COMPLETED"
    )
    data: Data = row["readiness"]
    return data


@pytest.mark.parametrize(
    "name",
    [
        "episode-readiness",
        "narration-script-export",
        "narration-candidate",
        "narration-association",
        "batch-episode-result",
        "batch-report",
    ],
)
def test_canonical_and_strict(name: str) -> None:
    model = CONTRACTS[name]
    raw = (EXAMPLES / f"{name}.json").read_bytes()
    assert canonical_json(model.model_validate_json(raw)) == raw
    with pytest.raises(ValidationError):
        model.model_validate_json(json.dumps(example(name) | {"extra": True}))


@pytest.mark.parametrize(
    "change",
    [
        {"canonicalSha256": "A" * 64},
        {"canonicalSha256": "0" * 64},
        {"receiptSha256": "short"},
        {"relativePath": "../script.txt"},
        {"relativePath": "narration-scripts/sample/other.txt"},
        {"sizeBytes": 1},
        {"wordCount": "12"},
        {"formatVersion": "2.0"},
    ],
)
def test_export_identity(change: Data) -> None:
    with pytest.raises(ValidationError):
        NarrationScriptExport.model_validate_json(
            json.dumps(example("narration-script-export") | change)
        )


def test_missing_and_waiting() -> None:
    data = example("episode-readiness")
    assert readiness(data).waiting_for_audio
    with pytest.raises(ValidationError):
        readiness(data | {"workspace": "MISSING"})
    data.update(script="MISSING", export=None)
    assert not readiness(data).waiting_for_audio
    assert not readiness(data | {"workspace": "MISSING"}).ready_for_audio_validation
    assert not readiness(data | {"discovery": "UNAVAILABLE"}).waiting_for_audio


@pytest.mark.parametrize("suffix", ["WAV", "mp3", "M4a", "flac"])
def test_filename_is_not_validation(suffix: str) -> None:
    data = example("batch-episode-result")["readiness"]
    data["candidates"][0]["relativePath"] = "narrations/sample." + suffix
    r = readiness(data)
    assert r.candidates[0].extension == suffix
    assert r.association_status == "UNBOUND" and not r.ready_for_audio_validation
    assert (
        r.technical == r.semantic == r.editorial == r.authorization == "NOT_EVALUATED"
    )
    with pytest.raises(ValidationError):
        readiness(data | {"technical": decision("probe")})


@pytest.mark.parametrize(
    "change",
    [
        {"relativePath": "/narrations/sample.wav"},
        {"relativePath": "narrations/../sample.mp3"},
        {"relativePath": "narrations/other.wav"},
        {"relativePath": "narrations/sample.ogg"},
        {"observedAt": "2026-01-01T01:00:00+01:00"},
        {"status": "STABLE"},
        {"status": "EMPTY"},
        {"sizeBytes": -1},
    ],
)
def test_invalid_candidate(change: Data) -> None:
    with pytest.raises(ValidationError):
        NarrationCandidate.model_validate_json(
            json.dumps(example("narration-candidate") | change)
        )


def test_problem_observations_and_ambiguity() -> None:
    data = bound()
    candidate = data["candidates"][0]
    for status, size, ext in [
        ("EMPTY", 0, "wav"),
        ("INCOMPLETE", None, "wav"),
        ("UNSUPPORTED", 12, "ogg"),
    ]:
        entry = dict(
            candidate,
            status=status,
            sizeBytes=size,
            audioSha256=None,
            relativePath="narrations/sample." + ext,
        )
        assert not readiness(data | {"candidates": [entry]}).ready_for_audio_validation
    data["candidates"].append(dict(candidate, relativePath="narrations/sample.mp3"))
    with pytest.raises(ValidationError):
        readiness(data)
    r = readiness(data | {"discovery": "CONFLICT"})
    assert r.candidates[0].extension == "mp3" and not r.ready_for_audio_validation


def test_association_requires_intent() -> None:
    link = example("narration-association")
    assert (
        NarrationAssociation.model_validate_json(json.dumps(link)).provider_id is None
    )
    for change in (
        {"operatorId": None},
        {"method": "FILENAME"},
        {"method": "TRUSTED_HANDOFF"},
    ):
        with pytest.raises(ValidationError):
            NarrationAssociation.model_validate_json(json.dumps(link | change))
    link.update(
        operatorId=None,
        method="TRUSTED_HANDOFF",
        origin="UNKNOWN",
        handoffSha256="a" * 64,
    )
    assert (
        NarrationAssociation.model_validate_json(json.dumps(link)).origin == "UNKNOWN"
    )


@pytest.mark.parametrize("target", ["audio", "export", "receipt", "script"])
def test_stale(target: str) -> None:
    data = bound()
    original = readiness(data)
    assert original.ready_for_audio_validation
    assert not readiness(data | {"eligibility": "REVIEW"}).ready_for_audio_validation
    digest = "e" * 64
    if target == "audio":
        data["candidates"][0]["audioSha256"] = digest
    elif target == "export":
        data["export"].update(
            canonicalSha256=digest,
            exportSha256=digest,
            relativePath=f"narration-scripts/sample/{digest}.txt",
        )
    elif target == "receipt":
        data["export"]["receiptSha256"] = digest
    else:
        data["export"]["script"]["sha256"] = digest
    current = readiness(data)
    assert current.association == original.association
    assert (
        current.association_status == "STALE" and not current.ready_for_audio_validation
    )
    with pytest.raises(ValidationError):
        readiness(data | {"technical": decision("old")})


def decision(name: str) -> Data:
    return dict(
        associationId="sample-pair",
        actorId="operator",
        evidenceId=name,
        assessedAt="2026-01-02T00:00:00Z",
        verdict="PASS",
    )


def test_independent_decisions() -> None:
    data = bound()
    data.update(technical=decision("probe"))
    assert readiness(data).semantic == "NOT_EVALUATED"
    data.update(semantic=decision("listening"))
    assert readiness(data).authorization == "NOT_EVALUATED"
    data.update(authorization=decision("release"))
    with pytest.raises(ValidationError):
        readiness(data)
    data.update(editorial=decision("editor"))
    with pytest.raises(ValidationError):
        readiness(data)
    data["association"]["licenseReference"] = "rights"
    assert readiness(data).authorization != "NOT_EVALUATED"
    for change in (
        {"eligibility": "REVIEW"},
        {"editorial": decision("probe")},
        {"semantic": dict(decision("different"), associationId="other")},
    ):
        with pytest.raises(ValidationError):
            readiness(data | change)


def test_foreign_association() -> None:
    data = bound()
    data["association"]["export"] = next(
        row["readiness"]["export"]
        for row in example("batch-report")["results"]
        if row["outcome"] == "WAITING"
    )
    with pytest.raises(ValidationError):
        readiness(data)


def row(data: Data) -> BatchEpisodeResult:
    return BatchEpisodeResult.model_validate_json(json.dumps(data))


def report(
    *items: Data, dry: bool = False, errors: tuple[Finding, ...] = ()
) -> BatchReport:
    rows = tuple(row(item) for item in items)
    totals, outcome = summarize(rows, errors)
    return BatchReport(
        schema_version="1.0",
        operation_id="run",
        operation="prepare",
        dry_run=dry,
        results=rows,
        findings=errors,
        totals=totals,
        outcome=outcome,
    )


def prepare() -> Data:
    return dict(example("batch-episode-result"), operation="prepare")


def test_dry_run() -> None:
    data = prepare()
    planned = data | {"outcome": "PLANNED"}
    assert report(planned, dry=True).totals.planned == 1
    with pytest.raises(ValidationError):
        report(planned)
    for change in ({"importResult": example("import-result")}, {"exportCreated": True}):
        assert report(data | change).exit_code == 0
        with pytest.raises(ValidationError):
            report(data | change, dry=True)
        with pytest.raises(ValidationError):
            row(planned | change)
    for mismatch in (
        {"archiveSha256": "e" * 64},
        {"importResult": dict(example("import-result"), episodeId="other")},
    ):
        with pytest.raises(ValidationError):
            row(dict(data, importResult=example("import-result")) | mismatch)


def test_empty_global_and_waiting() -> None:
    assert report().exit_code == 0
    error = Finding(
        code="UNAVAILABLE", severity="ERROR", message="Inventory unavailable"
    )
    failed = report(errors=(error,))
    assert failed.exit_code == 1 and failed.totals.inputs == failed.totals.failures == 0
    error.severity = "INFO"
    assert failed.findings[0].severity == "ERROR"
    with pytest.raises(ValidationError):
        failed.findings[0].severity = "INFO"
    waiting = dict(prepare(), readiness=example("episode-readiness"), outcome="WAITING")
    batch = report(waiting)
    assert (
        batch.exit_code == 0
        and batch.totals.waiting == batch.totals.verified_workspaces == 1
    )
    with pytest.raises(ValidationError):
        row(prepare() | {"outcome": "WAITING"})


def test_mixed_order_and_duplicates() -> None:
    raw = example("batch-report")
    batch = BatchReport.model_validate_json(json.dumps(raw))
    assert batch.exit_code == 4
    totals = batch.totals
    assert (totals.inputs, totals.episodes, totals.eligible, totals.candidates) == (
        5,
        4,
        2,
        1,
    )
    assert (totals.completed, totals.waiting, totals.review, totals.conflicts) == (
        1,
        1,
        1,
        2,
    )
    raw["results"].reverse()
    assert BatchReport.model_validate_json(json.dumps(raw)) == batch
    data = prepare()
    other = dict(data, sourcePath="inbox/second.zip")
    with pytest.raises(ValidationError):
        report(data, other)
    with pytest.raises(ValidationError):
        report(data, data)
    for change in (
        {"totals": dict(raw["totals"], waiting=0)},
        {"outcome": "COMPLETED"},
    ):
        with pytest.raises(ValidationError):
            BatchReport.model_validate_json(json.dumps(raw | change))


def test_precedence_and_unidentified_inputs() -> None:
    data = prepare()
    review = dict(
        data, outcome="REVIEW", readiness=dict(data["readiness"], eligibility="REVIEW")
    )
    assert report(review).exit_code == 3
    with pytest.raises(ValidationError):
        row(review | {"outcome": "COMPLETED"})
    conflict = dict(
        schemaVersion="1.0",
        operation="prepare",
        outcome="CONFLICT",
        sourcePath="inbox/clash.zip",
    )
    assert report(review, conflict).exit_code == 4
    for outcome in ("INVALID", "BLOCKED", "FAILED"):
        bad = dict(conflict, outcome=outcome, sourcePath="inbox/broken.zip")
        mixed = report(review, conflict, bad)
        assert mixed.exit_code == 1 and mixed.totals.episodes == 1
        assert row(bad).episode_id is None


def test_failed_publication_keeps_recovery() -> None:
    transaction = dict(
        example("import-result"), status="FAILED", recoveryAction="RECONCILE"
    )
    item = dict(prepare(), outcome="FAILED", importResult=transaction)
    result = report(item)
    evidence = result.results[0].import_result
    assert evidence and evidence.publication_state == "PUBLISHED"
    assert evidence.recovery_action == "RECONCILE" and result.exit_code == 1
    with pytest.raises(ValidationError):
        report(item, dry=True)
    with pytest.raises(ValidationError):
        report(item | {"outcome": "COMPLETED"})


def test_duplicate_invalid_input_retains_precedence() -> None:
    data = dict(prepare(), outcome="CONFLICT")
    other = dict(
        data,
        sourcePath="inbox/different.zip",
        readiness=dict(data["readiness"], eligibility="INVALID"),
    )
    batch = report(data, other)
    assert batch.exit_code == 1 and batch.totals.conflicts == 2
    assert batch.totals.eligible == 0


@pytest.mark.parametrize("scope", ["row", "candidate", "import"])
def test_review_cannot_hide_error(scope: str) -> None:
    data = dict(prepare(), outcome="REVIEW")
    errors = [dict(code="STORAGE_FULL", severity="ERROR", message="Storage full")]
    if scope == "candidate":
        data["readiness"]["candidates"][0]["findings"] = errors
    elif scope == "import":
        data["importResult"] = dict(
            example("import-result"),
            status="REVIEW",
            recoveryAction="HUMAN_REVIEW",
            publicationState="NOT_PUBLISHED",
            destinationState="UNCHECKED",
            findings=errors,
        )
    else:
        data["findings"] = errors
    with pytest.raises(ValidationError, match="ERROR"):
        report(data)


def test_scoped_diagnostic_precedence() -> None:
    review = dict(
        prepare(),
        outcome="REVIEW",
        findings=[
            dict(
                code="REFERENCE_EXTERNAL_UNVERIFIED",
                severity="REVIEW",
                message="Check source",
            )
        ],
    )
    assert report(review).exit_code == 3
    errors = [dict(code="DESTINATION_CONFLICT", severity="ERROR", message="Conflict")]
    transaction = dict(
        example("import-result"),
        status="CONFLICT",
        publicationState="NOT_PUBLISHED",
        recoveryAction="HUMAN_REVIEW",
        findings=errors,
    )
    conflict = dict(
        prepare(), outcome="CONFLICT", findings=errors, importResult=transaction
    )
    review.pop("readiness")
    review["sourcePath"] = "inbox/review.zip"
    mixed = report(review, conflict)
    assert mixed.exit_code == 4 and mixed.totals.conflicts == mixed.totals.review == 1
    assert mixed.results[0].import_result
    assert mixed.results[0].import_result.recovery_action == "HUMAN_REVIEW"
    error = Finding(code="STORAGE_FULL", severity="ERROR", message="Storage full")
    assert report(review, conflict, errors=(error,)).exit_code == 1
    failed = dict(prepare(), outcome="FAILED")
    failed["readiness"]["candidates"][0]["findings"] = [error.model_dump()]
    assert report(review, failed).exit_code == 1


@pytest.mark.parametrize("change", [{}, {"sizeBytes": 999}, {"audioSha256": "e" * 64}])
def test_repeated_candidate_path(change: Data) -> None:
    data = bound()
    data["discovery"] = "CONFLICT"
    data["candidates"].append(data["candidates"][0] | change)
    with pytest.raises(ValidationError, match="candidate path"):
        report(dict(prepare(), readiness=data, outcome="CONFLICT"))


def test_distinct_paths_same_recording() -> None:
    data = bound()
    item = data["candidates"][0]
    data["discovery"] = "CONFLICT"
    data["candidates"] = [
        dict(item, relativePath="narrations/sample." + suffix)
        for suffix in ("wav", "WAV", "mp3")
    ]
    conflict = dict(prepare(), readiness=data, outcome="CONFLICT")
    batch = report(conflict)
    assert batch.totals.candidates == 3 and batch.totals.conflicts == 1
    r = batch.results[0].readiness
    assert r and [c.extension for c in r.candidates] == ["mp3", "WAV", "wav"]
    assert not r.ready_for_audio_validation
    data["candidates"].reverse()
    assert canonical_json(report(conflict)) == canonical_json(batch)


@pytest.mark.parametrize("size,words", [(25, 300), (25, 14), (50, 26)])
def test_impossible_word_count(size: int, words: int) -> None:
    data = dict(
        example("narration-script-export"),
        characterCount=25,
        sizeBytes=size,
        wordCount=words,
    )
    with pytest.raises(ValidationError, match="word count"):
        NarrationScriptExport.model_validate_json(json.dumps(data))


@pytest.mark.parametrize("text", ["...", "a b c", "क़क़", "¿Qué? 你好", "e\u0301", "🚀"])
def test_possible_counts(text: str) -> None:
    data = dict(
        example("narration-script-export"),
        characterCount=len(text),
        sizeBytes=len(text.encode()),
        wordCount=count_words(text),
    )
    NarrationScriptExport.model_validate_json(json.dumps(data))


def test_incomplete_status_preserves_history_without_authority() -> None:
    data = bound()
    original = readiness(data)
    data["candidates"][0]["status"] = "INCOMPLETE"
    item = row(dict(prepare(), operation="status", readiness=data))
    totals, outcome = summarize((item,))
    batch = BatchReport(
        schema_version="1.0",
        operation_id="inspect-transfer",
        operation="status",
        dry_run=False,
        results=(item,),
        totals=totals,
        outcome=outcome,
    )
    assert batch.exit_code == 0 and totals.completed == 1 and totals.waiting == 0
    current = (
        BatchReport.model_validate_json(canonical_json(batch)).results[0].readiness
    )
    assert current and current.candidates[0].status == "INCOMPLETE"
    assert (
        current.association == original.association
        and current.association_status == "UNKNOWN"
    )
    assert not current.ready_for_audio_validation and not current.waiting_for_audio
    for field in ("technical", "semantic", "editorial", "authorization"):
        with pytest.raises(ValidationError, match="current association"):
            readiness(data | {field: decision("attempt")})


def test_import_diagnostics_remain_a_snapshot() -> None:
    transaction = dict(
        example("import-result"),
        status="REVIEW",
        recoveryAction="HUMAN_REVIEW",
        publicationState="NOT_PUBLISHED",
        destinationState="UNCHECKED",
        findings=[dict(code="CHECK", severity="REVIEW", message="Check source")],
    )
    batch = report(dict(prepare(), outcome="REVIEW", importResult=transaction))
    evidence = batch.results[0].import_result
    assert evidence and batch.exit_code == 3
    with pytest.raises(ValidationError):
        evidence.findings[0].severity = "ERROR"
    assert (
        evidence.model_dump(mode="json", by_alias=True, exclude_unset=True)
        == transaction
    )
