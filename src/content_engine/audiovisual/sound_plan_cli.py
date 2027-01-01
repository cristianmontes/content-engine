"""Inspection only. SoundDirection remains explicit."""

import json
from collections import Counter
from hashlib import sha256
from pathlib import Path
from typing import Annotated

import typer
from pydantic import TypeAdapter

from ..creative_packages.mapping import MappingError
from ..creative_packages.transaction import InputError
from ..domain.common import Identifier, Sha256
from ..storage.paths import StorageError
from .direction import CinematicProfile
from .direction_inputs import load, read_json
from .resolver import Review
from .sound_intent import SoundHistory, SoundOverrides, SoundPolicy
from .sound_library import SoundLibrary
from .sound_planner import Supply, inspect


def command(
    root: Annotated[Path, typer.Option()],
    episode: Annotated[str, typer.Option()],
    catalog: Annotated[Path, typer.Option()],
    profile: Annotated[Path, typer.Option()],
    policy: Annotated[Path, typer.Option()],
    library_root: Path | None = None,
    review_sha256: str | None = None,
    override: Path | None = None,
    override_sha256: str | None = None,
    history: Path | None = None,
    coverage: bool = False,
    as_json: bool = typer.Option(False, "--json"),
) -> None:
    """Inspect a diagnostic proposal. Exit 3 means an essential decision is blocked."""
    try:
        TypeAdapter(Identifier).validate_python(episode)
        if review_sha256 is not None:
            TypeAdapter(Sha256).validate_python(review_sha256)
        if (override is None) != (override_sha256 is None):
            raise Review("Pin the override with --override-sha256")
        choice = None
        if override:
            raw = read_json(override)
            if sha256(raw).hexdigest() != override_sha256:
                raise Review("Override hash mismatch")
            choice = SoundOverrides.model_validate_json(raw)
        supply = Supply(
            load(catalog, SoundLibrary),
            library_root or catalog.parent,
            episode,
            load(policy, SoundPolicy),
            load(history, SoundHistory) if history else None,
        )
        result = inspect(
            root / episode,
            supply,
            load(profile, CinematicProfile),
            choice,
            review_sha256,
        )
    except (OSError, StorageError, InputError, MappingError, ValueError) as exc:
        message = (
            str(exc)
            if isinstance(exc, Review)
            else "Check catalog, policy, workspace and alignment pin"
        )
        typer.echo(
            json.dumps(dict(status="REVIEW", message=message))
            if as_json
            else "REVIEW " + message
        )
        raise typer.Exit(3) from exc
    counts = dict(
        episode=episode,
        timing=result.timing,
        blocked=result.blocked,
        music=result.music_family,
        events=dict(Counter(e.status for e in result.events)),
        resources=dict(Counter(e.resource for e in result.events)),
        review=result.review,
    )
    if as_json:
        typer.echo(
            json.dumps(
                counts if coverage else result.model_dump(by_alias=True),
                sort_keys=True,
                ensure_ascii=False,
            )
        )
    else:
        typer.echo(f"{episode} {result.timing} DIAGNOSTIC blocked={result.blocked}")
        if coverage:
            typer.echo(str(counts))
        else:
            for s in result.scenes:
                typer.echo(f"{s.scene_id} {s.phase} {s.intensity} silence={s.silent}")
            for e in result.events:
                typer.echo(
                    f"{e.scene_id or 'music'} {e.resource} {e.priority} {e.status} "
                    f"{e.reason}"
                )
            for issue in result.review:
                typer.echo(issue)
    if result.blocked:
        raise typer.Exit(3)
