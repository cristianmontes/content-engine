"""Synthetic clocks and mocked process boundaries, no installed media dependencies."""

import subprocess
import wave
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from content_engine.audiovisual import audio, service, transcription
from content_engine.audiovisual.alignment import align, timeline
from content_engine.audiovisual.models import (
    Binding,
    Measurements,
    Phrase,
    PreparedAudio,
    SceneText,
    Transcript,
    WhisperOutput,
    Word,
)
from content_engine.cli import app
from content_engine.domain import ArtifactReference
from content_engine.storage.workspace import read_manifest
from tests.test_batch_service import cli
from tests.test_narration_intake import association
from tests.test_narration_intake import prepared as prepared

HASH = "a" * 64
BASE = Binding(
    schema_version="1.0",
    episode_id="sample",
    association_id="association-a",
    source_sha256=HASH,
    script_sha256=HASH,
    cache_key=HASH,
)


def scene(i: int, text: str) -> SceneText:
    return SceneText(
        segment_id=f"part{i}",
        scene_id=f"s{i}",
        text=text,
        provisional_seconds=3 + i % 4,
    )


def heard(text: str, step: float = 0.41, confidence: float = 0.9) -> Transcript:
    words = tuple(
        Word(
            start=0.1 + i * step,
            end=0.1 + (i + 0.5) * step,
            word=w,
            probability=confidence,
        )
        for i, w in enumerate(text.split())
    )
    phrases = (
        (Phrase(start=words[0].start, end=words[-1].end, text=text, words=words),)
        if words
        else ()
    )
    return Transcript(
        **BASE.model_dump(),
        wav_sha256=HASH,
        model="small",
        device="cpu",
        compute_type="int8",
        model_sha256=HASH,
        tool_sha256=HASH,
        runtime_sha256=HASH,
        result=WhisperOutput(language="es", duration=30, segments=phrases),
    )


@pytest.mark.parametrize("n", [10, 12, 15, 18])
@pytest.mark.parametrize("step", [0.41, 0.773])
def test_clock(n: int, step: float) -> None:
    scenes = tuple(scene(i, "—¡Ícaro!") for i in range(n))
    aligned = align(BASE, scenes, heard("ICARO " * n, step))
    assert aligned.status == "MATCHED" and aligned.scenes == scenes
    samples = int((n * step + 0.45) * 48000) + 1
    clock = timeline(BASE, aligned, HASH, samples)
    assert clock.status == "RESOLVED" and clock.scenes[0].start_frame == 0
    assert clock.scenes[-1].end_frame == clock.total_frames
    assert 0 <= clock.total_frames * 1600 - samples < 1600
    for i, s in enumerate(clock.scenes):
        assert s.scene_id == scenes[i].scene_id
        assert s.provisional_seconds == scenes[i].provisional_seconds
        if i:
            assert s.start_frame == clock.scenes[i - 1].end_frame
            assert abs(s.start_frame - (0.1 + (i - 0.25) * step) * 30) <= 0.500001


@pytest.mark.parametrize(
    ("text", "edit"),
    [
        ("sí sí", "delete"),
        ("sí sí aquí niño", "insert"),
        ("si si nino", "substitute"),
        ("", "delete"),
    ],
)
def test_unresolved(text: str, edit: str) -> None:
    scenes = scene(0, "Sí, sí."), scene(1, "niño")
    value = align(BASE, scenes, heard(text))
    assert value == align(BASE, scenes, heard(text))
    assert value.status == "REVIEW" and value.wer > 0
    assert any(e.operation == edit and e.uncertain for e in value.edits)
    assert not timeline(BASE, value, HASH, 48000).scenes


def test_uncertainty_and_rounding() -> None:
    scenes = tuple(scene(i, "sí") for i in range(3))
    assert align(BASE, scenes, heard("si si si", confidence=0.5)).status == "REVIEW"
    match = align(BASE, scenes, heard("si si si", step=0.001))
    assert timeline(BASE, match, HASH, 48000).reason == "COLLAPSED_FRAME_RANGE"
    assert timeline(BASE, match, HASH, 1).status == "REVIEW"


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"corrupt",
        b'{"language":"en","segments":[],"duration":1}',
        b'{"duration":2,"language":"es","segments":[]}',
        b'{"language":"es","duration":1,"duration":1,"segments":[]}',
    ],
)
def test_invalid_output(tmp_path: Path, content: bytes) -> None:
    with patch.object(transcription, "run") as process, pytest.raises(ValueError):
        (tmp_path / "words.json").write_bytes(content)
        transcription.transcribe(
            tmp_path, tmp_path, 1, 12, tmp_path, tmp_path, tmp_path
        )
    assert process.call_args.kwargs["env"]["HF_HUB_OFFLINE"] == "1"


def test_process_failure(tmp_path: Path) -> None:
    with (
        patch.object(
            subprocess, "run", side_effect=subprocess.TimeoutExpired("tool", 1)
        ) as process,
        pytest.raises(subprocess.TimeoutExpired),
    ):
        transcription.transcribe(
            tmp_path, tmp_path, 1, 12, tmp_path, tmp_path, tmp_path
        )
    assert process.call_args.kwargs["timeout"] == 12
    with (
        patch.object(
            subprocess, "run", return_value=subprocess.CompletedProcess([], 1)
        ),
        pytest.raises(ValueError),
    ):
        transcription.transcribe(
            tmp_path, tmp_path, 1, 12, tmp_path, tmp_path, tmp_path
        )


@pytest.mark.parametrize("payload", [b"", b"bad"])
def test_incomplete_audio(tmp_path: Path, payload: bytes) -> None:
    path = tmp_path / "signal.wav"
    path.write_bytes(payload)
    wav = tmp_path / "out.wav"
    wav.with_suffix(".raw").write_bytes(payload)
    with (
        patch.object(audio, "_probe", return_value=("pcm_s16le", 48000, 1, 1.0)),
        patch.object(audio, "_ffmpeg"),
        pytest.raises(ValueError),
    ):
        audio.prepare(path, wav, None)
    assert path.read_bytes() == payload and not wav.exists()


@pytest.mark.parametrize(("target", "gain"), [(None, 0.0), (-16.0, 2.5)])
def test_pcm_gain(tmp_path: Path, target: float | None, gain: float) -> None:
    wav = tmp_path / "managed.wav"

    def ffmpeg(*args: str) -> str:
        if args[-1].endswith(".raw"):
            Path(args[-1]).write_bytes(bytes(48000 * 4))
        if args[-1].endswith(".wav"):
            assert f"volume={gain}dB" in args
            with wave.open(str(wav), "wb") as w:
                w.setparams((1, 2, 48000, 48000, "NONE", ""))
                w.writeframes(bytes(96000))
        return 'silence_start: 0\nsilence_end: 0.5 |\n{"input_i":"-23","input_tp":"-4"}'

    with (
        patch.object(audio, "_probe", return_value=("pcm_s16le", 48000, 1, 1.0)),
        patch.object(audio, "_ffmpeg", side_effect=ffmpeg),
    ):
        before, after, samples, actual = audio.prepare(
            tmp_path / "signal.wav", wav, target
        )
    assert (
        actual == gain
        and samples == 48000
        and before == after
        and after.silence[0].end == 0.5
    )


def fake_prepare(
    path: Path, wav: Path, target: float | None
) -> tuple[Measurements, Measurements, int, float]:
    wav.write_bytes(bytes(96044))
    m = Measurements(
        codec="pcm_s16le",
        sample_rate=48000,
        channels=1,
        duration=1,
        integrated_lufs=-16,
        true_peak_dbtp=-7,
        silence=(),
    )
    return m, m, 48000, 0.0


def test_chain(prepared: Path) -> None:
    drop = prepared
    path = drop / "sample.wav"
    path.write_bytes(b"audio")
    request = association(drop)
    ready = cli(request, 0).results[0].readiness
    assert ready and ready.association
    prior = ready.association.association_id
    root = drop.parents[1] / "root"
    args = ["--studio", str(drop.parent), "--root", str(root), "--episode", "sample"]
    runner = CliRunner()
    assert runner.invoke(app, ["av", "prepare", *args]).exit_code == 2
    args.extend(["--authorized", "--json"])

    def invoke(stage: str, code: int = 0, *extra: str) -> str:
        result = runner.invoke(app, ["av", stage, *args, *extra])
        assert result.exit_code == code, (result.output, result.exception)
        return result.output

    deps = (root, root, root, HASH, HASH, HASH)
    transcript = WhisperOutput(language="es", duration=1, segments=())
    with (
        patch.object(audio, "version", return_value="test"),
        patch.object(audio, "prepare", side_effect=fake_prepare),
        patch.object(transcription, "dependencies", return_value=deps) as env,
        patch.object(transcription, "transcribe", return_value=transcript) as asr,
    ):
        binary = service._binary

        def interrupted(
            folder: Path, path: Path, kind: str, key: str, parent: str
        ) -> ArtifactReference:
            if kind == "pcm":
                raise OSError
            return binary(folder, path, kind, key, parent)

        with patch.object(service, "_binary", side_effect=interrupted):
            invoke("prepare", 1)
        first = PreparedAudio.model_validate_json(invoke("prepare"))
        assert first == PreparedAudio.model_validate_json(invoke("prepare"))
        original = root / "sample" / first.source.relative_path
        assert original.read_bytes() == path.read_bytes()
        invoke("transcribe", 4, "--lufs", "-16")
        invoke("transcribe")
        invoke("transcribe")
        assert asr.call_count == 1
        invoke("align", 3)
        invoke("timeline", 3)
        invoke("timeline", 3, "--fps", "25")
        env.return_value = (*deps[:-1], "b" * 64)
        invoke("align", 4)
        path.write_bytes(b"replacement")
        invoke("prepare", 4)
        request[request.index("--audio-sha256") + 1] = sha256(
            path.read_bytes()
        ).hexdigest()
        cli(request, 4)
        cli([*request, "--supersede", "wrong"], 4)
        for _ in range(2):
            cli([*request, "--supersede", prior], 0)
        invoke("transcribe", 4)
        second = PreparedAudio.model_validate_json(invoke("prepare"))
        assert second.association_id != prior and second.cache_key != first.cache_key
        assert original.read_bytes() == b"audio"
        entries = read_manifest(root / "sample").entries
        assert sum(e.reference.kind == "narration-association" for e in entries) == 2
        assert sum(e.reference.kind == "timeline" for e in entries) == 2
