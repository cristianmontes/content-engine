"""Read-only inspection of visual proposals."""

import json
import subprocess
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
from .visual import Intent, Override, Policy, compile_visual, inventory


def command(
    root: Annotated[Path, typer.Option()],
    episode: Annotated[str, typer.Option()],
    profile: Annotated[Path, typer.Option()],
    policy: Path | None = None,
    intent: Path | None = None,
    override: Path | None = None,
    override_sha256: str | None = None,
    review_sha256: str | None = None,
    as_json: bool = typer.Option(False, "--json"),
) -> None:
    """Inspect a proposal without creating any artifacts."""
    try:
        TypeAdapter(Identifier).validate_python(episode)
        if review_sha256 is not None:
            TypeAdapter(Sha256).validate_python(review_sha256)
        if (override is None) != (override_sha256 is None):
            raise Review("Pin the reviewed override file")
        approved = None
        if override:
            raw = read_json(override)
            if sha256(raw).hexdigest() != override_sha256:
                raise Review("Override hash mismatch")
            approved = Override.model_validate_json(raw)
        export, items = inventory(root / episode, review_sha256)
        result = compile_visual(
            episode,
            export,
            items,
            load(profile, CinematicProfile),
            load(policy, Policy) if policy else Policy(schema_version="1.0"),
            review_sha256,
            load(intent, Intent) if intent else None,
            approved,
        )
    except Review as exc:
        result = dict(status="REVIEW", message=str(exc))
    except (
        OSError,
        StorageError,
        InputError,
        MappingError,
        ValueError,
        KeyError,
        subprocess.SubprocessError,
    ):
        result = dict(
            status="REVIEW",
            message="Verify imported workspace, visual inputs and timeline pin",
        )
    if as_json:
        typer.echo(
            json.dumps(result, sort_keys=True, ensure_ascii=False, allow_nan=False)
        )
    else:
        typer.echo(f"{episode} {result['status']} {result.get('message', '')}")
        for x in result.get("scenes", []):
            typer.echo(
                f"{x['sceneId']} {x['selected']} {x['transition']}"
                f" {x['status']} {x['intervention'] or x['fallback'] or x['reason']}"
            )
    if result["status"] == "REVIEW":
        raise typer.Exit(3)
