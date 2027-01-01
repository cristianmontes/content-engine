"""Read-only inspection of external sound manifests."""

import json
from pathlib import Path
from typing import Annotated

import typer
from pydantic import TypeAdapter, ValidationError

from ..domain.common import Identifier
from ..storage.paths import StorageError
from .direction_inputs import load
from .sound_library import Operation, SoundLibrary, inventory

sound_app = typer.Typer(
    no_args_is_help=True, help="Read-only cinematic sound inventory."
)


@sound_app.command(
    "inspect", help="Inspect metadata, file integrity and permission evidence."
)
@sound_app.command(
    "list", help="List sources and identities without editorial selection."
)
@sound_app.command(
    "coverage", help="Count available resources by declared category and class."
)
@sound_app.command(
    "validate", help="Require valid originals and experimental authorization."
)
def command(
    ctx: typer.Context,
    manifest: Path,
    root: Path | None = None,
    episode: str | None = None,
    asset: Annotated[list[str] | None, typer.Option("--asset")] = None,
    operation: Annotated[list[str] | None, typer.Option("--operation")] = None,
    as_json: bool = typer.Option(False, "--json"),
) -> None:
    """Use the manifest directory as the default library root."""
    try:
        if episode is not None:
            TypeAdapter(Identifier).validate_python(episode)
        operations = TypeAdapter(tuple[Operation, ...]).validate_python(operation or [])
        library = load(manifest, SoundLibrary)
        rows, counts = inventory(
            library, root or manifest.parent, episode, tuple(asset or []), operations
        )
    except (OSError, StorageError, ValueError) as exc:
        message = "Check manifest path, JSON and requested asset IDs"
        if isinstance(exc, ValidationError):
            err = exc.errors(include_input=False)[0]
            message = ".".join(map(str, err["loc"])) + " " + err["msg"]
        typer.echo(
            json.dumps(dict(status="INVALID", message=message), sort_keys=True)
            if as_json
            else "INVALID " + message
        )
        raise typer.Exit(2) from exc
    invalid = any(r.technical != "VALID" or not r.provenance_verified for r in rows)
    status = (
        "INVALID"
        if invalid
        else "REVIEW"
        if any(not r.experimental for r in rows)
        else "VALID"
    )
    assets = {a.asset_id: a for a in library.assets}
    result: dict[str, object] = dict(
        libraryId=library.library_id,
        schemaVersion=library.schema_version,
        status=status,
        episode=episode,
        operations=sorted(set(operations)),
    )
    if ctx.info_name == "coverage":
        result["coverage"] = counts
    else:
        result["assets"] = [
            dict(
                **r.model_dump(by_alias=True),
                seconds=assets[r.asset_id].samples / 48000,
                sha256=assets[r.asset_id].sha256,
                **(
                    dict(metadata=assets[r.asset_id].model_dump(by_alias=True))
                    if ctx.info_name == "inspect"
                    else {}
                ),
            )
            for r in rows
        ]
    if as_json:
        typer.echo(json.dumps(result, sort_keys=True, ensure_ascii=False))
    else:
        typer.echo(f"{library.library_id} {status} ({len(rows)})")
        if ctx.info_name == "coverage":
            for tag, values in sorted(counts.items()):
                typer.echo(f"{tag} {values}")
        else:
            for r in rows:
                a = assets[r.asset_id]
                typer.echo(
                    f"{a.asset_id} {a.category} {a.samples / 48000:g}s {r.technical} "
                    f"scope={r.in_scope} "
                    f"evidence={r.provenance_verified}/{r.usage_verified} "
                    f"operations={r.operations_allowed} "
                    f"experimental={r.experimental} "
                    f"commercial={r.commercial} "
                    f"editorial={r.editorial} "
                    f"publication={r.publication}"
                )
                if ctx.info_name == "inspect":
                    typer.echo(a.model_dump_json(by_alias=True, indent=2))
    if invalid or ctx.info_name == "validate" and status == "REVIEW":
        raise typer.Exit(2 if invalid else 3)
