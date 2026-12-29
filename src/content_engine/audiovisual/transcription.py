"""Offline adapter for the sibling video-tools environment."""

import hashlib
import re
from pathlib import Path

from ..creative_packages.normalization import fingerprint
from ..creative_packages.parsing import _object
from ..creative_packages.report import Limits
from .audio import run
from .models import WhisperOutput


def checksum(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def dependencies() -> tuple[Path, Path, Path, str, str, str]:
    """Resolve a complete local snapshot before invoking WhisperModel."""
    tools = Path.home() / "workspace/video-tools"
    python = tools / ".venv/bin/python"
    tool = tools / "transcribe.py"
    cache = Path.home() / ".cache/huggingface/hub/models--Systran--faster-whisper-small"
    commit = (cache / "refs/main").read_text().strip()
    if not re.fullmatch("[0-9a-f]{40}", commit):
        raise ValueError("Invalid local model")
    model = cache / "snapshots" / commit
    files = ["config.json", "model.bin", "tokenizer.json", "vocabulary.txt"]
    model_hash = fingerprint({name: checksum(model / name) for name in files})
    packages = tools / ".venv/lib/python3.12/site-packages"
    runtime = {"python": checksum(python)}
    for package in ("faster_whisper", "ctranslate2", "numpy", "tokenizers"):
        (metadata,) = packages.glob(f"{package}-*.dist-info/METADATA")
        runtime[package] = checksum(metadata)
    return python, tool, model, model_hash, checksum(tool), fingerprint(runtime)


def transcribe(
    wav: Path,
    work: Path,
    duration: float,
    timeout: int,
    python: Path,
    tool: Path,
    model: Path,
) -> WhisperOutput:
    """Use a fresh output path and disallow online fallback."""
    path = work / "words.json"
    run(
        str(python),
        "-I",
        "-B",
        str(tool),
        str(wav),
        "--model",
        str(model),
        "--output",
        str(path),
        timeout=timeout,
        cwd=work,
        env={
            "PATH": "/usr/bin:/bin",
            "HF_HUB_OFFLINE": "1",
            "TRANSFORMERS_OFFLINE": "1",
            "HF_HUB_DISABLE_TELEMETRY": "1",
            "TMPDIR": str(work),
        },
    )
    limits = Limits()
    if (
        path.is_symlink()
        or not path.is_file()
        or path.stat().st_size > limits.json_bytes
    ):
        raise ValueError("Missing or excessive transcript")
    raw = path.read_bytes()
    _object(raw, limits)
    result = WhisperOutput.model_validate_json(raw)
    if abs(result.duration - duration) > 0.001:
        raise ValueError("Unexpected transcription duration")
    return result
