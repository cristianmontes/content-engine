"""Synthetic compatibility evidence, independent of any real operator."""

import json
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import pytest
from pydantic import ValidationError

from content_engine.audiovisual import identities as ids
from content_engine.audiovisual.cinematic import Pin, derive_guides
from content_engine.audiovisual.direction import ExecutionPlan
from content_engine.audiovisual.direction_inputs import load
from content_engine.audiovisual.production import Progress
from content_engine.audiovisual.resolver import Review
from content_engine.audiovisual.transcription import checksum
from content_engine.creative_packages.receipt import digest
from content_engine.storage.paths import canonical_json
from tests.test_cinematic_production import config
from tests.test_direction import EXAMPLES

H = "a" * 64
ALT = "f" * 64
P = load(EXAMPLES / "av-execution-plan.json", ExecutionPlan)
R = ids.Runtime(motion=H, text=H, dsp=H, mux=H)


def project(
    p: ExecutionPlan = P,
    runtime: ids.Runtime = R,
    width: int = 941,
    breaks: tuple[int, ...] = (),
) -> ids.Dependencies:
    pics = {
        s.scene_id: ids.Image(width=width if i == 0 else 941, height=1672, sha256=H)
        for i, s in enumerate(p.shots)
    }
    tracks = tuple(
        ids.Track(
            scene_id=s.scene_id,
            start=(1.0, 0.0, 0.0),
            end=(1.1, 0.01, -0.01),
            easing="smoothstep",
        )
        for s in p.shots
    )
    return ids.project(
        p,
        pics,
        ids.CameraGuide(version=1, plan_sha256=digest(p), tracks=tracks),
        ids.BreakGuide(version=1, plan_sha256=digest(p), before_words=breaks),
        H,
        H,
        runtime,
    )


def approval() -> ids.Approval:
    return ids.Approval(
        schema_version="1.0",
        rule="guide-reuse-v1",
        operator="fixture",
        approved_at=datetime.now(UTC),
        scope="visual-only",
        episode_id=P.episode_id,
        source_plan=digest(P),
        camera=H,
        breaks=H,
        dependencies=project(),
    )


def test_independent_projections() -> None:
    a = approval()
    original = a.dependencies
    p = P.model_copy(update={"timeline_sha256": ALT, "alignment_sha256": ALT})
    assert digest(P) != digest(p) and original == project(p)
    a.authorize(p, project(p), H, H)
    changed = project(width=942)
    assert (
        changed.camera["s1"] == original.camera["s1"]
        and changed.camera["s0"] != original.camera["s0"]
    )
    assert changed.mix == original.mix and changed.export != original.export
    with pytest.raises(Review, match="geometry"):
        a.authorize(P, changed, H, H)
    with pytest.raises(Review, match="hash"):
        a.authorize(P, original, ALT, H)
    with pytest.raises(Review, match="sources"):
        a.authorize(P, original.model_copy(update={"sources": ALT}), H, H)
    new = project(breaks=(1,))
    assert (
        new.layout != original.layout
        and new.camera == original.camera
        and new.mix == original.mix
    )
    with pytest.raises(Review, match="layout"):
        a.authorize(P, new, H, H)
    with pytest.raises(Review):
        project(breaks=(2,))


def test_audio_change_scope() -> None:
    event = P.events[0].model_copy(update={"target_db_proxy": -30.123})
    changed = P.model_copy(update={"events": (event, *P.events[1:])})
    x = project(changed)
    a = approval()
    assert x.effects != a.dependencies.effects and x.music == a.dependencies.music
    assert x.mix != a.dependencies.mix and x.camera == a.dependencies.camera
    a.authorize(changed, x, H, H)
    with pytest.raises(Review, match="effects"):
        a.model_copy(update={"scope": "equivalent"}).authorize(changed, x, H, H)


def test_runtime_and_unknowns() -> None:
    base = project()
    x = project(runtime=R.model_copy(update={"motion": ALT}))
    assert base.camera != x.camera and base.mix == x.mix
    y = project(runtime=R.model_copy(update={"dsp": ALT}))
    assert base.mix != y.mix and base.camera == y.camera
    with pytest.raises(ValidationError):
        ids.Runtime.model_validate({**R.model_dump(), "unknown": ALT})
    with pytest.raises(ValueError):
        ids.key("bad", float("inf"))
    assert ids.key("x", None) != ids.key("x")
    assert ids.key("x", dict(a=1, b=2)) == ids.key("x", dict(b=2, a=1))


def test_immutable_projection_receipt(tmp_path: Path) -> None:
    cfg = config(tmp_path)
    a = approval().model_copy(
        update={"camera": cfg.camera.sha256, "breaks": cfg.breaks.sha256}
    )
    path = tmp_path / "approval.json"
    path.write_bytes(canonical_json(a))
    cfg = cfg.model_copy(update={"approval": Pin(path=path, sha256=checksum(path))})
    state = Progress(P.episode_id, tmp_path)
    with patch(
        "content_engine.audiovisual.cinematic.guide_inputs",
        return_value=(a.dependencies, b"camera", b"breaks"),
    ):
        result = derive_guides(tmp_path, cfg, P, state)
        result.camera.check()
        result.breaks.check()
        assert path.read_bytes() == canonical_json(a)
        record = json.loads((tmp_path / state.steps[-1]["derivation"]).read_bytes())
        assert record["approval"]["operator"] == "fixture" and record[
            "destinationPlan"
        ] == digest(P)
        path.write_text("{}")
        with pytest.raises(Review, match="digest"):
            derive_guides(tmp_path, cfg, P, state)


def test_changed_camera_invalidates_neighbor_only() -> None:
    from content_engine.audiovisual.direction import Window

    window = Window(
        before_scene="s1", kind="dissolve", frames=4, cut=25, window=(23, 27)
    )
    source = P.model_copy(update={"transitions": (window,)})
    changed = source.model_copy(
        update={
            "shots": (
                source.shots[0].model_copy(update={"camera": None}),
                source.shots[1],
            )
        }
    )
    before = project(source)
    after = project(changed)
    assert before.camera["s0"] != after.camera["s0"]
    assert before.camera["s1"] == after.camera["s1"]
    assert before.transitions != after.transitions
    assert before.mix == after.mix and before.narration == after.narration


def test_new_source_requires_rights_and_new_voice_requires_review() -> None:
    a = approval()
    new = P.model_copy(
        update={
            "assets": (P.assets[0].model_copy(update={"sha256": ALT}), *P.assets[1:])
        }
    )
    with pytest.raises(Review, match="rights"):
        a.authorize(new, project(new), H, H)
    voice = P.model_copy(update={"wav_sha256": ALT})
    x = project(voice)
    assert x.geometry == a.dependencies.geometry and x.mix != a.dependencies.mix
    with pytest.raises(Review, match="narration"):
        a.authorize(voice, x, H, H)


def test_approval_cli_requires_opt_in(tmp_path: Path) -> None:
    from typer.testing import CliRunner

    from content_engine.cli import app

    result = CliRunner().invoke(
        app,
        [
            "approve-guides",
            "--config",
            "test",
            "--root",
            str(tmp_path),
            "--operator",
            "fixture",
            "--scope",
            "equivalent",
            "--plan",
            "test",
        ],
    )
    assert result.exit_code == 2 and not list(tmp_path.iterdir())
