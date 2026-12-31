"""Cinematic bridge regressions without rendering or installed media tools."""

import json
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import pytest

from content_engine.audiovisual import cinematic as c
from content_engine.audiovisual.direction import ExecutionPlan
from content_engine.audiovisual.direction_inputs import load
from content_engine.audiovisual.production import Progress, produce
from content_engine.audiovisual.resolver import Review
from content_engine.audiovisual.transcription import checksum
from content_engine.creative_packages.receipt import Corrupt, digest
from content_engine.storage.paths import canonical_json
from tests.test_batch_service import _inventory
from tests.test_direction import EXAMPLES, evidence
from tests.test_narration_intake import prepared as prepared
from tests.test_produce import job


def config(tmp: Path) -> c.Config:
    plan = load(EXAMPLES / "av-execution-plan.json", ExecutionPlan)
    guide = tmp / "guide.json"
    guide.write_text(json.dumps({"planSha256": digest(plan)}))

    def pin(path: Path) -> c.Pin:
        return c.Pin(path=path, sha256=checksum(path))

    return c.Config(
        schema_version="1.0",
        profile=pin(EXAMPLES / "cinematic-profile.json"),
        direction=pin(EXAMPLES / "creative-direction.json"),
        sound=pin(EXAMPLES / "sound-direction.json"),
        camera=pin(guide),
        breaks=pin(guide),
        assets=tmp,
        motion=tmp,
        dsp=tmp,
    )


def test_plan_pins_and_replay(tmp_path: Path) -> None:
    cfg = config(tmp_path)
    review, clock = evidence()
    progress = Progress("sample")
    plan, _ = c.select(tmp_path, cfg, review, clock, progress)
    other = plan.model_copy(
        update={"timeline_sha256": "f" * 64, "alignment_sha256": "e" * 64}
    )
    c.compatible(other, plan)
    for change in ({"events": ()}, {"wav_sha256": "d" * 64}, {"status": "REVIEW"}):
        with pytest.raises(Review):
            c.compatible(other.model_copy(update=change), plan)
    cfg.camera.path.write_text("{}")
    with pytest.raises(Corrupt):
        cfg.camera.check()
    cfg = config(tmp_path)
    other_cfg = cfg.model_copy(update={"camera": cfg.direction})
    with pytest.raises(Review, match="guides"):
        c.select(tmp_path, other_cfg, review, clock, progress)


def test_immutable_plan(tmp_path: Path) -> None:
    path = c.publish(tmp_path, "plan", b"original")
    assert c.publish(tmp_path, "plan", b"original") == path
    with pytest.raises(Corrupt):
        c.publish(tmp_path, "plan", b"changed")
    assert path.read_bytes() == b"original"


def test_cinematic_review_stops_before_runtime(prepared: Path) -> None:
    j = job(prepared)
    cfg = config(j.runs)
    state = Progress(j.episode, j.runs)
    plan = load(EXAMPLES / "av-execution-plan.json", ExecutionPlan)
    blocked = plan.model_copy(
        update={"status": "REVIEW", "findings": ("pending music",)}
    )
    with (
        patch.object(c, "resolve", return_value=blocked),
        patch.object(c, "invoke") as renderer,
    ):
        result = c.render(j, state, cfg, *evidence())
        assert result["status"] == "REVIEW"
        renderer.assert_not_called()


def test_dry_run_invalid_pin(prepared: Path) -> None:
    j = job(prepared)
    cfg = config(j.runs)
    path = j.runs / "config.json"
    path.write_bytes(canonical_json(cfg))
    cfg.camera.path.write_text("{}")
    before = _inventory(j.runs.parent)
    assert produce(replace(j, cinematic=path, dry_run=True))["status"] == "FAILED"
    assert before == _inventory(j.runs.parent)


def test_eb_entry_point_and_mandatory_hashes(tmp_path: Path) -> None:
    cfg = config(tmp_path)
    plan = load(EXAMPLES / "av-execution-plan.json", ExecutionPlan)
    path = c.publish(tmp_path, "plan.json", canonical_json(plan))
    with patch("content_engine.audiovisual.cinematic.subprocess.run") as run:
        run.return_value.stdout = b"{}"
        c.invoke(tmp_path, tmp_path, cfg, plan, path)
        args = run.call_args.args[0]
        assert args[args.index("--variant") + 1] == "E-B"
        assert "--reference-voice" not in args
        assert args[args.index("--plan-sha256") + 1] == digest(plan)
        assert args[args.index("--camera-sha256") + 1] == cfg.camera.sha256
        assert args[args.index("--breaks-sha256") + 1] == cfg.breaks.sha256
        assert run.call_args.kwargs["check"]


def test_cached_movie_must_match_manifest(tmp_path: Path) -> None:
    cfg = config(tmp_path)
    plan = load(EXAMPLES / "av-execution-plan.json", ExecutionPlan)
    directory = tmp_path / "cinematic" / plan.episode_id / "key"
    directory.mkdir(parents=True)
    movie = directory / "media.mp4"
    manifest = directory / "manifest.json"
    movie.write_bytes(b"test")
    pins = dict(
        id=plan.episode_id,
        variant="E-B",
        plan=digest(plan),
        camera=cfg.camera.sha256,
        breaks=cfg.breaks.sha256,
        voice=plan.wav_sha256,
        snapshot="fixture",
    )
    width, height = plan.profile.caption_style.canvas
    expected = dict(
        width=width,
        height=height,
        fps=plan.fps,
        durationInFrames=plan.presentation_frames,
    )
    evidence = dict(
        expected=expected,
        pins=pins,
        samples=plan.samples_per_channel,
        experimental=True,
        picture=dict(encodedMatch=True),
        sound=dict(encodedMatch=True),
    )
    proof = dict(version=1, key="key", sha256=checksum(movie), evidence=evidence)
    manifest.write_text(json.dumps(proof))
    result = dict(
        pins=pins,
        final=dict(file=str(movie), manifest=str(manifest), **proof),
        mix=dict(samples=plan.samples_per_channel),
    )
    meta = dict(fingerprint="fixture")
    assert c.verify(tmp_path, result, cfg, plan, meta) == movie
    movie.write_bytes(b"modified")
    with pytest.raises(Corrupt):
        c.verify(tmp_path, result, cfg, plan, meta)
