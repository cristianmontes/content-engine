"""Exercise the production boundary using disposable packages and synthetic ASR."""

import fcntl
import json
import subprocess
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from content_engine.audiovisual import audio, production, service, transcription
from content_engine.audiovisual.production import Job, produce
from content_engine.audiovisual.review import Derived, Effective, Request
from content_engine.batch_service import Preview
from content_engine.cli import app
from content_engine.creative_packages.receipt import digest
from content_engine.storage import linux as fs
from tests.test_audiovisual import HASH, fake_prepare, heard
from tests.test_batch_service import _inventory, assert_unchanged
from tests.test_creative_packages import DECODER
from tests.test_editorial_policy import POLICY
from tests.test_narration_intake import prepared as prepared
from tests.test_package_planning import PROFILE


def job(drop: Path) -> Job:
    runs = drop.parents[1] / "runs"
    runs.mkdir()
    return Job(
        "sample",
        drop.parent,
        Preview(drop.parents[1] / "root", PROFILE, POLICY),
        runs,
        authorized=True,
    )


def test_no_writes(prepared: Path) -> None:
    j = job(prepared)
    before = _inventory(j.runs.parent)
    assert produce(replace(j, authorized=False))["status"] == "FAILED"
    with fs.directory(j.studio) as fd:
        fcntl.flock(fd, fcntl.LOCK_EX)
        assert produce(j)["status"] == "CONFLICT"
    args = [
        "produce",
        "--studio",
        str(j.studio),
        "--root",
        str(j.preview.root),
        "--profile",
        str(PROFILE),
        "--policy",
        str(POLICY),
        "--runs",
        str(j.runs),
        "--episode",
        "sample",
        "--dry-run",
        "--json",
    ]
    with patch(DECODER, return_value=subprocess.CompletedProcess([], 0)):
        result = CliRunner().invoke(app, args)
    assert result.exit_code == 0, (result.output, result.exception)
    assert json.loads(result.output)["status"] == "PLANNED"
    assert_unchanged(j.runs.parent, before)


@pytest.mark.parametrize("change", [False, True])
def test_resume_and_derived_evidence(prepared: Path, change: bool) -> None:
    j = job(prepared)
    path = prepared / "sample.wav"
    path.write_bytes(b"original")
    root = j.preview.root
    with (
        patch(DECODER, return_value=subprocess.CompletedProcess([], 0)),
        patch.object(audio, "version", return_value="fake"),
        patch.object(audio, "prepare", side_effect=fake_prepare),
        patch.object(
            transcription,
            "dependencies",
            return_value=(root, root, root, HASH, HASH, HASH),
        ),
        patch.object(
            transcription, "transcribe", return_value=heard("ola").result
        ) as recognize,
    ):
        initial = produce(j)
        assert initial["status"] == "REVIEW", initial
        info = initial["steps"][-2]
        j = replace(
            j,
            operator="tester",
            script_sha256=info["script"],
            audio_sha256=info["audio"],
        )
        first = produce(j)
        assert first["status"] == "REVIEW", first
        assert produce(j)["status"] == "REVIEW" and recognize.call_count == 1
        issue = first["steps"][-1]["issues"][0]["issue"]
        request = Request(
            issue=issue, operator="human", reason="Synthetic ASR", decision="asr-error"
        )
        report, _ = service.execute(
            "resolve", j.studio, root, j.episode, authorized=True, request=request
        )
        assert isinstance(report, Effective)
        service.execute("timeline", j.studio, root, j.episode, authorized=True)
        origin = report.groups[0].decision
        assert origin
        for data in (b"replacement", b"original"):
            path.write_bytes(data)
            previous = first["steps"][2]["association"]
            j = replace(
                j,
                supersede=previous,
                audio_sha256=sha256(data).hexdigest(),
                review_root=root,
                review_sha256=digest(report),
            )
            if data == b"original" and change:
                recognize.return_value = heard("ola", step=0.51).result
            with patch.object(production, "runtime", side_effect=OSError):
                first = produce(j)
            if change or data != b"original":
                assert first["status"] == "REVIEW", first
                continue
            assert first["steps"][-1]["stage"] == "runtime", first
            current, _ = service.execute(
                "review", j.studio, root, j.episode, authorized=True
            )
            assert isinstance(current, Effective) and current.status == "MATCHED"
            decision = current.groups[0].decision
            assert isinstance(decision, Derived) and decision.original == origin
            assert decision.recorded_at == origin.recorded_at
            assert decision.request.issue != origin.request.issue
            assert (
                len(list((root / "sample/artifacts/av").glob("derived-decision-*")))
                == 1
            )


def test_waiting_and_stale_selection(prepared: Path) -> None:
    j = job(prepared)
    with patch(DECODER, return_value=subprocess.CompletedProcess([], 0)):
        assert produce(j)["status"] == "WAITING"
        (prepared / "sample.wav").write_bytes(b"fixture")
        assert (
            produce(
                replace(j, operator="operator", audio_sha256=HASH, script_sha256=HASH)
            )["status"]
            == "CONFLICT"
        )
        assert not (j.preview.root / "sample/artifacts/av").exists()


def test_no_chaining_or_changed_context() -> None:
    from content_engine.audiovisual.equivalence import derive
    from content_engine.audiovisual.review import classify, effective, resolve
    from tests.test_alignment_review import sample
    from tests.test_audiovisual import BASE

    raw, ctx = sample("rozar", heard("arrosar"))
    groups = classify(raw, ctx)
    issue = groups[0].issue
    assert issue
    req = Request(issue=issue, operator="human", reason="Test", decision="asr-error")
    resolved, _ = resolve(ctx, groups, (), req)
    report = effective(BASE, raw, ctx, resolved)
    other = ctx.model_copy(update={"export_id": "other"})
    fresh = classify(raw, other)
    projected = derive(report, HASH, HASH, other, fresh)
    assert len(projected) == 1 and projected[0].original == resolved[0].decision
    assert not derive(report, HASH, "b" * 64, other, fresh)
    assert not derive(report, HASH, HASH, other, ())
    assert not derive(
        report, HASH, HASH, other.model_copy(update={"episode_id": "new"}), fresh
    )
    again, _ = resolve(other, fresh, projected, None)
    assert not derive(effective(BASE, raw, other, again), HASH, HASH, ctx, groups)
    spoken, _ = resolve(
        ctx, groups, (), req.model_copy(update={"decision": "spoken-error"})
    )
    assert not derive(effective(BASE, raw, ctx, spoken), HASH, HASH, other, fresh)
