"""Synthetic review and shared-span regression cases. No media or model access."""

from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from content_engine.audiovisual import audio, transcription
from content_engine.audiovisual.alignment import align, timeline
from content_engine.audiovisual.models import Alignment, Timeline, Transcript
from content_engine.audiovisual.review import (
    Conflict,
    Context,
    Effective,
    Request,
    classify,
    effective,
    resolve,
)
from content_engine.cli import app
from content_engine.creative_packages.receipt import digest
from content_engine.storage.workspace import read_manifest
from tests.test_audiovisual import BASE, HASH, fake_prepare, heard, scene
from tests.test_batch_service import cli
from tests.test_narration_intake import association
from tests.test_narration_intake import prepared as prepared


def sample(text: str, asr: Transcript) -> tuple[Alignment, Context]:
    raw = align(BASE, tuple(scene(i, s) for i, s in enumerate(text.split("|"))), asr)
    return raw, Context(
        episode_id="sample",
        export_id="export-a",
        export_sha256=HASH,
        wav_sha256=HASH,
        transcript_sha256=digest(asr),
        alignment_sha256=digest(raw),
    )


@pytest.mark.parametrize(
    ("script", "words"),
    [
        ("Al ajustar las|alas", "Al ajustarlas alas"),
        ("Al ajustarlas|alas", "Al ajustar las alas"),
        ("Al ajustar las|alas", "Al ajustar las alas"),
        ("a b c|fin", "abc fin"),
        ("sí sí|fin", "si si fin"),
    ],
)
def test_spans(script: str, words: str) -> None:
    src = heard(words)
    raw, ctx = sample(script, src)
    before = digest(raw)
    groups = classify(raw, ctx)
    report = effective(BASE, raw, ctx, groups)
    assert (
        digest(raw) == before
        and report.raw_wer == raw.wer
        and report.raw_coverage == raw.coverage
    )
    assert report.status == "MATCHED"
    assert [e.heard for g in groups for e in g.edits if e.heard] == list(
        src.result.segments[0].words
    )
    if raw.wer:
        (auto,) = [g for g in groups if g.state == "AUTOMATIC"]
        assert len(auto.edits) >= 2 and not auto.decision
    for samples in (144001, 252003):
        t = timeline(BASE, report, HASH, samples)
        assert t.status == "RESOLVED" and len(t.scenes) == 2
        assert t.scenes[1].start_frame == t.scenes[0].end_frame
        assert t.scenes[-1].end_frame == (samples + 1599) // 1600


@pytest.mark.parametrize(
    ("script", "words", "category"),
    [
        ("ajustar|las", "ajustarlas", "ambiguous"),
        ("a a a", "aa a", "ambiguous"),
        ("a bc", "ab c", "ambiguous"),
        ("a b c", "ab bc", "ambiguous"),
        ("uno dos", "uno", "missing"),
        ("uno", "uno dos", "extra"),
        ("rozar", "arrosar", "substitution"),
        ("sí sí", "si", "ambiguous"),
    ],
)
def test_blockers(script: str, words: str, category: str) -> None:
    raw, ctx = sample(script, heard(words))
    groups = classify(raw, ctx)
    group = next(g for g in groups if g.state == "BLOCKED")
    assert group.category == category
    report = effective(BASE, raw, ctx, groups)
    assert not timeline(BASE, report, HASH, 144000).scenes
    if category == "ambiguous":
        assert not group.choices and not group.issue


def test_confidence_and_invalid_times() -> None:
    src = heard("uno y dos")
    phrase = src.result.segments[0]
    for index in range(3):
        words = list(phrase.words)
        words[index] = words[index].model_copy(update={"probability": 0.4})
        result = src.result.model_copy(
            update={"segments": (phrase.model_copy(update={"words": tuple(words)}),)}
        )
        raw, ctx = sample("uno y dos", src.model_copy(update={"result": result}))
        group = classify(raw, ctx)[index]
        assert group.state == ("WARNING" if index == 1 else "BLOCKED")
    raw, ctx = sample("ajustar las", heard("ajustarlas", confidence=0.59))
    assert classify(raw, ctx)[0].category == "weak-group"
    raw, ctx = sample("Si", heard("Si", step=0))
    g = classify(raw, ctx)[0]
    assert g.category == "timing" and not g.choices


@pytest.mark.parametrize(
    "field",
    [
        "export_id",
        "export_sha256",
        "transcript_sha256",
        "alignment_sha256",
        "wav_sha256",
        "episode_id",
    ],
)
def test_stale_and_conflicting(field: str) -> None:
    raw, ctx = sample("rozar", heard("arrosar"))
    groups = classify(raw, ctx)
    issue = groups[0].issue
    assert issue
    req = Request(
        issue=issue,
        reason="Synthetic listening check",
        decision="asr-error",
        operator="tester",
    )
    checked, item = resolve(ctx, groups, (), req)
    assert item and checked[0].state == "HUMAN" and item.edits == raw.edits
    stale = ctx.model_copy(
        update={field: "other" if field.endswith("_id") else "b" * 64}
    )
    with pytest.raises(Conflict):
        resolve(stale, classify(raw, stale), (), req)
    with pytest.raises(Conflict):
        resolve(stale, classify(raw, stale), (item,), None)
    with pytest.raises(Conflict):
        resolve(ctx, groups, (item,), req.model_copy(update={"reason": "Another"}))
    with pytest.raises(Conflict):
        resolve(ctx, groups, (item.model_copy(update={"edits": ()}),), None)
    blocked, _ = resolve(
        ctx, groups, (), req.model_copy(update={"decision": "spoken-error"})
    )
    assert blocked[0].state == "BLOCKED"


def test_review_cli(prepared: Path) -> None:
    path = prepared / "sample.wav"
    path.write_bytes(b"audio")
    bind = association(prepared)
    ready = cli(bind, 0).results[0].readiness
    assert ready and ready.association
    root = prepared.parents[1] / "root"
    args = [
        "--episode",
        "sample",
        "--studio",
        str(prepared.parent),
        "--root",
        str(root),
        "--authorized",
        "--json",
    ]
    runner = CliRunner()

    def invoke(stage: str, code: int = 0, *rest: str) -> str:
        result = runner.invoke(app, ["av", stage, *args, *rest])
        assert result.exit_code == code, (result.output, result.exception)
        return result.output

    deps = (root, root, root, HASH, HASH, HASH)
    with (
        patch.object(audio, "version", return_value="fake"),
        patch.object(audio, "prepare", side_effect=fake_prepare),
        patch.object(transcription, "dependencies", return_value=deps),
        patch.object(
            transcription, "transcribe", return_value=heard("ola").result
        ) as asr,
    ):
        invoke("prepare")
        invoke("transcribe")
        raw = invoke("align", 3)
        first = invoke("timeline", 3)
        before = read_manifest(root / "sample")
        report = Effective.model_validate_json(invoke("review", 3))
        assert read_manifest(root / "sample") == before
        issue = report.groups[0].issue
        assert issue
        options = [
            "--issue",
            issue,
            "--operator",
            "tester",
            "--reason",
            "synthetic fixture",
            "--decision",
            "asr-error",
        ]
        invoke("resolve", 2)
        invoke("resolve", 4, *options[:-1], "confirmed")
        decision = invoke("resolve", 0, *options)
        assert decision == invoke("resolve", 0, *options)
        invoke("resolve", 4, *options[:-1], "spoken-error")
        clock = invoke("timeline")
        assert Timeline.model_validate_json(clock).status == "RESOLVED"
        assert clock == invoke("timeline") and first != clock
        assert raw == invoke("align", 3)
        assert asr.call_count == 1
        path.write_bytes(b"replacement")
        invoke("resolve", 4, *options)
        bind[bind.index("--audio-sha256") + 1] = sha256(path.read_bytes()).hexdigest()
        cli([*bind, "--supersede", ready.association.association_id], 0)
        invoke("prepare")
        invoke("transcribe")
        invoke("align", 3)
        invoke("resolve", 4, *options)
        entries = read_manifest(root / "sample").entries
        assert sum(e.reference.kind == "alignment-decision" for e in entries) == 1
        assert sum(e.reference.kind == "timeline" for e in entries) == 2


@pytest.mark.parametrize("text", ["Si", "La", "Dédalo"])
def test_boundary_word_needs_listening(text: str) -> None:
    raw, ctx = sample(text, heard(text, confidence=0.43))
    groups = classify(raw, ctx)
    issue = groups[0].issue
    assert issue and groups[0].state == "BLOCKED"
    req = Request(
        issue=issue, decision="confirmed", reason="Synthetic test", operator="tester"
    )
    resolved, decision = resolve(ctx, groups, (), req)
    assert decision and decision.edits == raw.edits
    assert (
        timeline(BASE, effective(BASE, raw, ctx, resolved), HASH, 48000).status
        == "RESOLVED"
    )
    with pytest.raises(Conflict):
        resolve(ctx, groups + groups, (), req)


def test_spoken_omission_has_no_word_time() -> None:
    raw, ctx = sample("uno dos", heard("uno"))
    groups = classify(raw, ctx)
    issue = groups[-1].issue
    assert issue
    req = Request(
        issue=issue,
        decision="spoken-omission",
        reason="Synthetic test",
        operator="tester",
    )
    resolved, decision = resolve(ctx, groups, (), req)
    assert decision and decision.edits[0].heard is None
    assert effective(BASE, raw, ctx, resolved).status == "REVIEW"
    with pytest.raises(Conflict):
        resolve(ctx, groups, (), req.model_copy(update={"decision": "asr-error"}))
