"""Workspace and artifact CLI presentation."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated

import typer
from pydantic import ValidationError

from .domain import ContentProfile, EpisodeBrief
from .storage.artifacts import register
from .storage.paths import StorageError, regular
from .storage.verify import verify
from .storage.workspace import initialize, inspect_workspace

workspace_app = typer.Typer(help="Create and check local episode workspaces.")
artifact_app = typer.Typer(help="Register existing files.")
Root = Annotated[Path, typer.Option("--root")]
JsonOutput = Annotated[bool, typer.Option("--json")]


@contextmanager
def _errors() -> Iterator[None]:
    try:
        yield
    except StorageError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from error
    except ValidationError as error:
        issue = error.errors(include_input=False)[0]
        typer.echo(f"Invalid document or argument: {issue['msg']}", err=True)
        raise typer.Exit(1) from error
    except OSError as error:
        typer.echo(
            f"Storage failure: {error.strerror or 'check file access'}", err=True
        )
        raise typer.Exit(1) from error


@workspace_app.command("init")
def init_command(
    root: Root,
    brief: Annotated[Path, typer.Option()],
    profile: Annotated[Path, typer.Option()],
    workspace: Annotated[str | None, typer.Option()] = None,
) -> None:
    """Initialize a fresh workspace, defaulting to the episode ID."""
    with _errors():
        meta = initialize(
            root,
            EpisodeBrief.model_validate_json(regular(brief).read_bytes()),
            ContentProfile.model_validate_json(regular(profile).read_bytes()),
            workspace,
        )
        typer.echo(f"Initialized {meta.workspace_id}")


@workspace_app.command("inspect")
def inspect_command(
    root: Root, workspace: str, json_output: JsonOutput = False
) -> None:
    """Show recorded metadata and registered references."""
    with _errors():
        report = inspect_workspace(root, workspace)
        typer.echo(
            report.model_dump_json(by_alias=True, indent=None if json_output else 2)
        )


@workspace_app.command("verify")
def verify_command(root: Root, workspace: str, json_output: JsonOutput = False) -> None:
    """Check registered files and report unexpected files."""
    report = verify(root, workspace)
    if json_output:
        typer.echo(report.model_dump_json(by_alias=True))
    else:
        for finding in report.findings:
            typer.echo(f"{finding.status}: {finding.path}")
        typer.echo("OK" if report.ok else "FAILED")
    if not report.ok:
        raise typer.Exit(1)


@artifact_app.command("register")
def register_command(
    root: Root,
    workspace: Annotated[str, typer.Option()],
    artifact_id: Annotated[str, typer.Option("--id")],
    kind: Annotated[str, typer.Option()],
    source: Annotated[Path, typer.Option()],
    destination: Annotated[str, typer.Option()],
    media_type: Annotated[str, typer.Option()],
) -> None:
    """Copy a regular file into a fresh artifact destination."""
    with _errors():
        ref = register(
            root,
            workspace,
            source,
            artifact_id=artifact_id,
            kind=kind,
            destination=destination,
            media_type=media_type,
        )
        typer.echo(ref.model_dump_json(by_alias=True))
