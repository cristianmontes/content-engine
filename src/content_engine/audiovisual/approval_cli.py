"""Explicit one-time registration of a reviewed pair of visual guides."""

import subprocess
import wave
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import typer
from pydantic import TypeAdapter

from ..creative_packages.mapping import MappingError
from ..creative_packages.receipt import digest
from ..creative_packages.transaction import InputError
from ..domain.common import Identifier
from ..storage.paths import StorageError, canonical_json
from .adapter import snapshot
from .cinematic import Config, guide_inputs
from .direction import (
    CinematicProfile,
    CreativeDirection,
    ExecutionPlan,
    SoundDirection,
)
from .direction_inputs import load, verify_assets
from .identities import Approval
from .resolver import Review, resolve
from .service import _original


def command(
    root: Annotated[Path, typer.Option()],
    config: Annotated[Path, typer.Option()],
    plan: Annotated[Path, typer.Option()],
    operator: Annotated[str, typer.Option()],
    scope: Annotated[str, typer.Option()],
    approve: bool = False,
) -> None:
    """Explicitly approve reviewed visual guides. Use a new trusted output file."""
    if not approve or scope not in {"equivalent", "visual-only"}:
        raise typer.BadParameter(
            "Confirm --approve with --scope equivalent or visual-only"
        )
    try:
        TypeAdapter(Identifier).validate_python(operator)
        cfg = load(config, Config)
        if cfg.origin or cfg.approval:
            raise Review("Use direct source guides without origin or approval")
        p = load(plan, ExecutionPlan)
        if canonical_json(p) != plan.read_bytes():
            raise Review("Require canonical source plan")
        folder = root / p.episode_id
        report, _ = _original(folder, p.alignment_sha256)
        base, _ = snapshot(folder, report)
        sound = load(cfg.sound.path, SoundDirection)
        verify_assets(cfg.assets, sound)
        if p != resolve(
            report,
            base,
            load(cfg.direction.path, CreativeDirection),
            load(cfg.profile.path, CinematicProfile),
            sound,
        ):
            raise Review("Source plan differs from registered evidence")
        deps, _, _ = guide_inputs(folder, cfg, p, digest(p))
        approval = Approval.model_validate(
            dict(
                schema_version="1.0",
                rule="guide-reuse-v1",
                episode_id=p.episode_id,
                source_plan=digest(p),
                camera=cfg.camera.sha256,
                breaks=cfg.breaks.sha256,
                dependencies=deps,
                operator=operator,
                approved_at=datetime.now(UTC),
                scope=scope,
            )
        )
    except (
        ValueError,
        OSError,
        StorageError,
        InputError,
        MappingError,
        KeyError,
        wave.Error,
        EOFError,
        subprocess.SubprocessError,
    ):
        typer.echo(
            "REVIEW: verify plan, reviewed guides, operator and registered evidence",
            err=True,
        )
        raise typer.Exit(3) from None
    typer.echo(canonical_json(approval), nl=False)
