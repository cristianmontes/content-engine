"""Synthetic editorial, transport and subprocess checks without rendering."""

import json
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from content_engine.audiovisual import adapter, audio, service, transcription, video
from content_engine.audiovisual.alignment import timeline
from content_engine.audiovisual.review import Effective, classify, effective
from content_engine.cli import app
from content_engine.creative_packages.normalization import fingerprint
from tests.test_alignment_review import sample
from tests.test_audiovisual import BASE, HASH, fake_prepare, heard
from tests.test_batch_service import cli
from tests.test_narration_intake import association
from tests.test_narration_intake import prepared as prepared


def approved(n: int) -> Effective:
    raw, context = sample(
        "|".join(["¡Sí, ajustar las alas!"] * n), heard("si ajustarlas alas " * n)
    )
    return effective(BASE, raw, context, classify(raw, context))


@pytest.mark.parametrize("n", [1, 10, 12, 15, 18])
def test_boundaries_and_caption_groups(n: int) -> None:
    review = approved(n)
    units = adapter.caption_units(review)
    assert len(units) == n
    assert [w["text"] for w in units[0]] == ["¡Sí,", "ajustar las", "alas!"]
    assert units[0][1]["start_ms"] == 510
    clock = timeline(BASE, review, HASH, 48000 * 30)
    assert len(clock.scenes) == n
    meta = {
        "frames": clock.total_frames,
        "ranges": [
            dict(id=s.scene_id, start=s.start_frame, end=s.end_frame)
            for s in clock.scenes
        ],
    }
    scenes = [
        dict(
            sceneId=s.scene_id,
            startFrame=s.start_frame,
            durationInFrames=s.end_frame - s.start_frame,
        )
        for s in clock.scenes
    ]
    plan = dict(
        video=dict(width=1080, height=1920, fps=30),
        totalFrames=clock.total_frames,
        scenes=scenes,
    )
    video.check_plan(plan, meta)
    scenes[0]["durationInFrames"] = 0
    with pytest.raises(ValueError):
        video.check_plan(plan, meta)


def test_cue_conversion(tmp_path: Path) -> None:
    review = approved(1)
    words = adapter.caption_units(review)[0]
    line = dict(lines=[words[:2], words[2:]], start_ms=100, end_ms=1200)

    def planned() -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess([], 0, json.dumps([{"cues": [line]}]))

    with patch.object(subprocess, "run", return_value=planned()):
        doc, hints, owners = adapter.subtitles(review, 96000, tmp_path)
    assert (
        owners == {"cue-0001": "s0"}
        and hints["breaks"][0]["afterWordId"] == "word-0001"
    )
    assert doc["cues"][0]["words"][1]["text"] == "ajustar las"
    words[0]["text"] = "ASR"
    with (
        patch.object(subprocess, "run", return_value=planned()),
        pytest.raises(ValueError),
    ):
        adapter.subtitles(review, 96000, tmp_path)
    with pytest.raises(ValueError):
        adapter.caption_units(review.model_copy(update={"status": "REVIEW"}))


@pytest.mark.parametrize(
    ("text", "preset", "fallback"),
    [
        ("Fijo", "static", False),
        ("Acercamiento leve", "zoom-in", False),
        ("Alejamiento lento", "zoom-out", False),
        ("Pan", "pan", False),
        ("Descenso al nudo", "zoom-in", True),
        ("unknown", "static", True),
    ],
)
def test_camera(text: str, preset: str, fallback: bool) -> None:
    assert adapter.camera(text, "static") == (preset, fallback)


def runtime(folder: Path) -> Path:
    (folder / ".content-engine-runtime").write_text(adapter.REV)
    dest = folder / "public/episodes/sample"
    dest.mkdir(parents=True)
    (folder / "output").mkdir()
    (dest / "episode.json").write_text("{}")
    data = dict(
        engine=adapter.REV,
        episode="sample",
        frames=30,
        ranges=[],
        files=adapter.inventory(dest),
    )
    adapter.write(dest / "provenance.json", dict(**data, fingerprint=fingerprint(data)))
    return dest


@pytest.mark.parametrize("mutation", ["missing", "changed", "symlink", "unmanaged"])
def test_invalidation(tmp_path: Path, mutation: str) -> None:
    path = runtime(tmp_path) / "episode.json"
    if mutation == "missing":
        path.unlink()
    elif mutation == "changed":
        path.write_text("changed")
    elif mutation == "symlink":
        path.with_name("alias").symlink_to(path)
    else:
        (tmp_path / "output/unmanaged").touch()
    with (
        patch.object(subprocess, "run", side_effect=AssertionError),
        pytest.raises(ValueError),
    ):
        video.run_engine(tmp_path, "sample", 2, True, False)


@pytest.mark.parametrize(
    "error",
    [
        subprocess.CalledProcessError(1, ["node"], stderr=b"private"),
        subprocess.TimeoutExpired("node", 5),
    ],
)
def test_cli_failures(tmp_path: Path, error: Exception) -> None:
    runtime(tmp_path)
    with patch.object(subprocess, "run", side_effect=error):
        result = CliRunner().invoke(
            app,
            [
                "video",
                "plan",
                "--episode",
                "sample",
                "--runtime",
                str(tmp_path),
                "--authorized",
                "--json",
            ],
        )
    assert result.exit_code == 1
    assert "error" in json.loads(result.output) and "private" not in result.output
    assert not (tmp_path / ".render-owner").exists()


def test_materialize_and_reuse(prepared: Path) -> None:
    studio = prepared.parent
    root = studio.parent / "root"
    (prepared / "sample.wav").write_bytes(b"audio")
    cli(association(prepared), 0)
    rt = studio.parent / "runtime"
    dest = rt / "public/episodes/sample"
    dest.parent.mkdir(parents=True)
    (rt / ".content-engine-runtime").write_text(adapter.REV)
    (rt / "cinematic.json").write_text("{}")
    tools = studio.parent / "planner"
    tools.mkdir()
    for filename in ("planner.py", "contract.py", "cronos.json"):
        (tools / filename).touch()
    deps = (tools, tools, tools, HASH, HASH, HASH)
    with (
        patch.object(audio, "version", return_value="test"),
        patch.object(audio, "prepare", side_effect=fake_prepare),
        patch.object(transcription, "dependencies", return_value=deps),
        patch.object(
            transcription, "transcribe", return_value=heard("Hola").result
        ) as asr,
        patch.object(adapter, "subtitles", return_value=({}, {}, {})),
    ):
        for stage in ("prepare", "transcribe", "align", "timeline"):
            service.execute(stage, studio, root, "sample", authorized=True)

        def publish() -> adapter.Data:
            return adapter.materialize(rt, studio, root, "sample", None, tools)

        first = publish()
        assert not first["reused"]
        assert publish()["fingerprint"] == first["fingerprint"]
        assert asr.call_count == 1
        episode = json.loads((dest / "episode.json").read_bytes())
        (scene,) = episode["scenes"]
        assert scene["durationSeconds"] == 1 and episode["audio"] == dict(
            narration="narration.wav", narrationVolume=1
        )
        assert (dest / scene["image"]).read_bytes() == (
            root / "sample/artifacts/source/images/scene-01.png"
        ).read_bytes()
        (dest / "episode.json").write_text("manual edit")
        with pytest.raises(ValueError, match="differs"):
            publish()
        assert (dest / "episode.json").read_text() == "manual edit"


def test_plan_and_full_are_separate(tmp_path: Path) -> None:
    runtime(tmp_path)
    plan = dict(
        inputFingerprint=HASH,
        video=dict(width=1080, height=1920, fps=30),
        totalFrames=30,
        scenes=[],
    )
    command = subprocess.CompletedProcess([], 0, json.dumps(plan).encode())
    before = adapter.inventory(tmp_path)
    with patch.object(subprocess, "run", return_value=command) as engine:
        assert video.run_engine(tmp_path, "sample", 2, False, False)["plan"] == plan
        assert engine.call_count == 1 and adapter.inventory(tmp_path) == before
    with (
        patch.object(
            subprocess,
            "run",
            side_effect=[command, subprocess.CalledProcessError(1, ["node"])],
        ),
        pytest.raises(subprocess.CalledProcessError),
    ):
        video.run_engine(tmp_path, "sample", 2, True, True)
    assert (tmp_path / ".render-owner").exists()
    final = tmp_path / "output/final/subtitled"
    final.mkdir(parents=True)
    movie = final / "sample.mp4"
    movie.write_bytes(b"manual")
    with patch.object(subprocess, "run", return_value=command) as engine:
        with pytest.raises(ValueError, match="fresh runtime"):
            video.run_engine(tmp_path, "sample", 2, True, True)
        with pytest.raises(ValueError, match="Unrecognized"):
            video.run_engine(tmp_path, "sample", 2, True, False)
        assert engine.call_count == 1
    assert movie.read_bytes() == b"manual"
