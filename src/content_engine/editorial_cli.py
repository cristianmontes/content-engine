"""Operator commands for immutable editorial choices."""

import json
from pathlib import Path
from typing import Annotated, Literal

import typer

from .batch_cli import JsonOutput, Studio
from .creative_packages.mapping import MappingError
from .creative_packages.transaction import InputError
from .editorial import run_editorial
from .editorial_history import RevisionConflict
from .narration_export import ExportConflict
from .storage.paths import StorageError

editorial_app = typer.Typer(help="Preview, apply or select editorial revisions.")
Root = Annotated[Path, typer.Option("--root")]
Episode = Annotated[str, typer.Option("--episode")]


def _run(
    action: Literal["preview", "apply", "status", "select"],
    studio: Path,
    root: Path,
    machine: bool,
    document: Path | None = None,
    episode: str | None = None,
    revision: str | None = None,
) -> None:
    try:
        rows = run_editorial(
            studio, root, action, document=document, episode=episode, revision=revision
        )
    except (RevisionConflict, ExportConflict) as exc:
        typer.echo(
            "Editorial conflict. Verify base, identities, history and exports.",
            err=True,
        )
        raise typer.Exit(4) from exc
    except (InputError, StorageError, OSError, ValueError, MappingError) as exc:
        typer.echo("Check input contract, episode and workspace integrity.", err=True)
        raise typer.Exit(1) from exc
    if machine:
        typer.echo(
            json.dumps(
                [r.model_dump(mode="json", by_alias=True) for r in rows],
                ensure_ascii=False,
                sort_keys=True,
                indent=2,
            )
        )
    else:
        for row in rows:
            typer.echo(
                f"{row.episode_id} | active={row.active_revision} "
                f"target={row.target_revision} "
                f"seconds={row.seconds} history={','.join(row.history)} | "
                f"{row.export.relative_path}"
            )


@editorial_app.command("preview")
def preview(
    studio: Studio,
    root: Root,
    document: Annotated[Path, typer.Option("--input")],
    episode: Annotated[str | None, typer.Option("--episode")] = None,
    json_output: JsonOutput = False,
) -> None:
    """Verify original and proposed exports without writing."""
    _run("preview", studio, root, json_output, document, episode)


@editorial_app.command("apply")
def apply(
    studio: Studio,
    root: Root,
    document: Annotated[Path, typer.Option("--input")],
    episode: Annotated[str | None, typer.Option("--episode")] = None,
    json_output: JsonOutput = False,
) -> None:
    """Preflight the batch and activate each revised episode."""
    _run("apply", studio, root, json_output, document, episode)


@editorial_app.command("status")
def status(
    studio: Studio, root: Root, episode: Episode, json_output: JsonOutput = False
) -> None:
    """Verify current selection and list available revision IDs."""
    _run("status", studio, root, json_output, episode=episode)


@editorial_app.command("select")
def select(
    studio: Studio,
    root: Root,
    episode: Episode,
    revision: Annotated[str, typer.Option("--revision")],
    json_output: JsonOutput = False,
) -> None:
    """Select a preserved batch ID or original."""
    _run("select", studio, root, json_output, episode=episode, revision=revision)
