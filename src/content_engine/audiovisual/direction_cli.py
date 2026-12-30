"""Read a pinned historical review without invoking production."""

import json
import subprocess
import wave
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from typing import Annotated

import typer
from pydantic import TypeAdapter, ValidationError

from ..creative_packages.mapping import MappingError
from ..creative_packages.parsing import _object
from ..creative_packages.receipt import digest
from ..creative_packages.report import Limits
from ..creative_packages.transaction import InputError, read_at
from ..domain.common import Contract, Identifier, Sha256
from ..storage import linux as fs
from ..storage.paths import StorageError, canonical_json
from .adapter import snapshot
from .direction import CinematicProfile, CreativeDirection, SoundDirection
from .resolver import Review, resolve
from .service import _original


def load[T: Contract](path: Path, model: type[T]) -> T:
    """Reject duplicate keys and unsafe document paths."""
    limits = Limits()
    with fs.directory(path.parent) as fd:
        raw = read_at(fd, path.name, limits.json_bytes)
    _object(raw, limits)
    return model.model_validate_json(raw)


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


def command(
    episode: Annotated[str, typer.Option()],
    root: Annotated[Path, typer.Option()],
    review_sha256: Annotated[str, typer.Option()],
    direction: Annotated[Path, typer.Option()],
    profile: Annotated[Path, typer.Option()],
    sound: Path | None = None,
    assets: Path | None = None,
    as_json: bool = typer.Option(False, "--json"),
) -> None:
    """Plan cinematic overlays and sound against a registered 30 fps timeline."""

    def stop(message: str, code: int) -> None:
        status = "REVIEW" if code == 3 else "FAILED"
        typer.echo(
            json.dumps(dict(status=status, message=message))
            if as_json
            else f"{status} {message}"
        )
        raise typer.Exit(code)

    stage = "episode and review SHA-256"
    try:
        TypeAdapter(Identifier).validate_python(episode)
        TypeAdapter(Sha256).validate_python(review_sha256)
        stage = "direction"
        intent = load(direction, CreativeDirection)
        stage = "cinematic profile"
        style = load(profile, CinematicProfile)
        stage = "sound direction and PCM sources"
        spec = load(sound, SoundDirection) if sound else None
        if spec:
            if not assets:
                raise Review("Supply --assets pointing to original WAV files")
            verify_assets(assets, spec)
        elif assets:
            raise Review("Supply --sound with --assets")
        stage = "review/timeline (check pin, workspace and AV tools)"
        folder = root / episode
        report, _ = _original(folder, review_sha256)
        clock, _ = snapshot(folder, report)
        stage = "alignment, timeline and direction"
        plan = resolve(report, clock, intent, style, spec)
    except Review as exc:
        stop(str(exc), 3)
        return
    except ValidationError as exc:
        issue = exc.errors(include_input=False)[0]
        stop(f"Check {stage} at {'.'.join(map(str, issue['loc']))}: {issue['type']}", 1)
        return
    except (
        OSError,
        EOFError,
        wave.Error,
        StorageError,
        MappingError,
        InputError,
        ValueError,
        KeyError,
        subprocess.SubprocessError,
    ):
        stop(f"Missing or invalid {stage}", 1)
        return
    if as_json:
        typer.echo(canonical_json(plan), nl=False)
    else:
        typer.echo(
            f"{plan.status} {episode} {plan.base_frames} → "
            f"{plan.presentation_frames} frames, "
            f"{plan.samples_per_channel} samples/channel, {len(plan.events)} cues"
        )
        typer.echo(f"Plan SHA-256 {digest(plan)}")
        for finding in plan.findings:
            typer.echo(finding)
    if plan.status == "REVIEW":
        raise typer.Exit(3)
