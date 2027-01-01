"""Shared read-only validation of local cinematic sidecars."""

import wave
from hashlib import sha256
from io import BytesIO
from pathlib import Path

from ..creative_packages.parsing import _object
from ..creative_packages.report import Limits
from ..creative_packages.transaction import read_at
from ..domain.common import Contract
from ..storage import linux as fs
from .direction import SoundDirection
from .resolver import Review


def load[T: Contract](path: Path, model: type[T]) -> T:
    """Reject duplicate keys and unsafe document paths."""
    return model.model_validate_json(read_json(path))


def read_json(path: Path) -> bytes:
    """Read a bounded document without losing original byte identity."""
    limits = Limits()
    with fs.directory(path.parent) as fd:
        raw = read_at(fd, path.name, limits.json_bytes)
    _object(raw, limits)
    return raw


def verify_assets(folder: Path, sound: SoundDirection) -> None:
    """Check local PCM source identities and durations without processing audio."""
    with fs.directory(folder) as fd:
        for asset in sound.assets:
            raw = read_at(fd, asset.source_id + ".wav", Limits().source_bytes)
            if sha256(raw).hexdigest() != asset.sha256:
                raise Review(f"Check SHA-256 for {asset.asset_id}")
            with wave.open(BytesIO(raw), "rb") as wav:
                if (
                    wav.getnframes() != asset.samples
                    or wav.getframerate() != asset.sample_rate
                    or wav.getnchannels() != 2
                    or wav.getsampwidth() != 2
                ):
                    raise Review(f"Check duration and PCM format of {asset.asset_id}")
