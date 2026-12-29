"""Decode once to a private sample clock, measure both sides of constant gain."""

import json
import re
import subprocess
import wave
from pathlib import Path

from ..narration_intake import _FORMATS
from .models import Measurements, Silence


def run(
    *args: str,
    timeout: int = 120,
    env: dict[str, str] | None = None,
    cwd: Path | None = None,
) -> subprocess.CompletedProcess[bytes]:
    """Never expose provider output or external command diagnostics to the CLI."""
    result = subprocess.run(
        args,
        timeout=timeout,
        capture_output=True,
        stdin=subprocess.DEVNULL,
        env=env,
        cwd=cwd,
    )
    if result.returncode:
        raise ValueError("External process failed")
    return result


def version(tool: str) -> str:
    lines = run(tool, "-version").stdout.splitlines()
    if not lines:
        raise ValueError("Missing tool version")
    return lines[0].decode()


def _input(path: Path) -> list[str]:
    return [
        "-protocol_whitelist",
        "file",
        "-f",
        _FORMATS[path.suffix[1:]],
        "-i",
        str(path),
    ]


def _probe(path: Path) -> tuple[str, int, int, float]:
    raw = run(
        "ffprobe",
        "-v",
        "error",
        "-select_streams",
        "a",
        "-show_entries",
        "stream=codec_name,codec_type,sample_rate,channels:format=duration",
        "-of",
        "json",
        *_input(path),
    )
    try:
        data = json.loads(raw.stdout)
        (stream,) = data["streams"]
        rate, channels = int(stream["sample_rate"]), int(stream["channels"])
        duration = float(data["format"]["duration"])
        if (
            stream["codec_type"] != "audio"
            or channels not in (1, 2)
            or rate <= 0
            or not 0 < duration <= 3600
        ):
            raise ValueError("Unsupported stream")
        return stream["codec_name"], rate, channels, duration
    except (TypeError, KeyError, OverflowError) as exc:
        raise ValueError("Malformed probe") from exc


def _ffmpeg(*args: str) -> str:
    return run(
        "ffmpeg",
        "-hide_banner",
        "-nostdin",
        "-nostats",
        "-n",
        "-xerror",
        "-err_detect",
        "explode",
        *args,
    ).stderr.decode(errors="replace")


def _measure(
    inputs: list[str], meta: tuple[str, int, int, float], duration: float
) -> Measurements:
    log = _ffmpeg(
        *inputs,
        "-af",
        "silencedetect=noise=-50dB:d=0.25,loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json",
        "-f",
        "null",
        "-",
    )
    stats = json.loads(log[log.rfind("{") :])

    def value(key: str) -> float | None:
        if (
            not isinstance(stats, dict)
            or key not in stats
            or not isinstance(stats[key], str)
        ):
            raise ValueError("Missing loudness diagnostic")
        return None if stats[key] == "-inf" else float(stats[key])

    starts = re.findall(r"silence_start: (\S+)", log)
    ends = re.findall(r"silence_end: (\S+)", log)
    return Measurements(
        codec=meta[0],
        sample_rate=meta[1],
        channels=meta[2],
        duration=duration,
        integrated_lufs=value("input_i"),
        true_peak_dbtp=value("input_tp"),
        silence=tuple(
            Silence(start=float(a), end=float(b))
            for a, b in zip(starts, ends, strict=True)
        ),
    )


def prepare(
    path: Path, wav: Path, target: float | None
) -> tuple[Measurements, Measurements, int, float]:
    """Fully decode; retain mono/stereo and every resampled frame, including pauses."""
    meta = _probe(path)
    channels = meta[2]
    raw = wav.with_suffix(".raw")
    _ffmpeg(
        *_input(path),
        "-map",
        "0:a:0",
        "-ar",
        "48000",
        "-c:a",
        "pcm_f32le",
        "-f",
        "f32le",
        str(raw),
    )
    samples, remainder = divmod(raw.stat().st_size, 4 * channels)
    duration = samples / 48000
    tolerance = 0.25 if path.suffix in (".mp3", ".m4a") else 0.001
    if remainder or not samples or abs(duration - meta[3]) > tolerance:
        raise ValueError("Incomplete decode")
    inputs = ["-f", "f32le", "-ar", "48000", "-ac", str(channels), "-i", str(raw)]
    before = _measure(inputs, meta, duration)
    gain = 0.0
    if target is not None:
        if before.integrated_lufs is None or before.true_peak_dbtp is None:
            raise ValueError("Unmeasurable input")
        gain = min(target - before.integrated_lufs, -1.5 - before.true_peak_dbtp)
    _ffmpeg(
        *inputs,
        "-af",
        f"volume={gain}dB",
        "-map_metadata",
        "-1",
        "-c:a",
        "pcm_s16le",
        str(wav),
    )
    with wave.open(str(wav), "rb") as stream:
        if (
            stream.getframerate(),
            stream.getnchannels(),
            stream.getsampwidth(),
            stream.getnframes(),
        ) != (48000, channels, 2, samples):
            raise ValueError("Invalid PCM derivative")
    probe = _probe(wav)
    if probe[:3] != ("pcm_s16le", 48000, channels) or abs(probe[3] - duration) > 1e-6:
        raise ValueError("Output probe mismatch")
    after = _measure(_input(wav), probe, duration)
    if target is not None and (
        after.integrated_lufs is None
        or after.true_peak_dbtp is None
        or after.true_peak_dbtp > -1.4
    ):
        raise ValueError("Cannot verify normalized output")
    return before, after, samples, gain
