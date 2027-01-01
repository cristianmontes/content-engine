"""Thin Typer presentation layer for the diagnostics and contracts."""

from pathlib import Path
from typing import Annotated

import typer
from pydantic import ValidationError

from content_engine import __version__
from content_engine.contracts import CONTRACTS, export_schema
from content_engine.diagnostics import collect_diagnostics

from .audiovisual.approval_cli import command as approval_command
from .audiovisual.cli import av_app
from .audiovisual.direction_cli import command as direction_command
from .audiovisual.produce_cli import command as produce_command
from .audiovisual.sound_cli import sound_app
from .audiovisual.sound_plan_cli import command as sound_plan_command
from .audiovisual.typography_cli import command as typography_command
from .audiovisual.video import video_app
from .audiovisual.visual_cli import command as visual_command
from .batch_cli import batch_app
from .editorial_cli import editorial_app
from .package_cli import package_app
from .script_cli import script_app
from .storage_cli import artifact_app, workspace_app

app = typer.Typer(
    help="Content Engine: prepare creative content for episode packages.",
    no_args_is_help=True,
    add_completion=False,
    pretty_exceptions_enable=False,
)


@app.command()
def version() -> None:
    """Print the installed Content Engine version."""
    typer.echo(__version__)


@app.command()
def doctor(
    json_output: Annotated[
        bool, typer.Option("--json", help="Emit machine-readable JSON.")
    ] = False,
) -> None:
    """Check Python compatibility and required local executables."""
    report = collect_diagnostics()
    if json_output:
        typer.echo(report.model_dump_json(indent=2))
    else:
        typer.echo(f"Content Engine: {report.content_engine_version}")
        compatibility = "compatible" if report.python_compatible else "unsupported"
        typer.echo(f"Python: {report.python_version} ({compatibility}; requires 3.12)")
        typer.echo(f"Python executable: {report.python_executable}")
        environment = "active" if report.virtual_environment else "inactive"
        typer.echo(f"Virtual environment: {environment}")
        for executable in (report.ffmpeg, report.ffprobe):
            typer.echo(f"{executable.name}: {executable.version or executable.error}")
        typer.echo(f"Overall: {'OK' if report.ok else 'FAIL'}")
    raise typer.Exit(code=0 if report.ok else 1)


schema_app = typer.Typer(help="Inspect contract schemas.")
app.add_typer(schema_app, name="schema")
app.add_typer(sound_app, name="sound-library")
app.add_typer(workspace_app, name="workspace")
app.add_typer(artifact_app, name="artifact")
app.add_typer(script_app, name="script")
app.add_typer(package_app, name="package")
app.add_typer(batch_app, name="batch")
app.add_typer(editorial_app, name="editorial")
app.add_typer(av_app, name="av")
app.add_typer(video_app, name="video")
app.command("produce")(produce_command)
app.command("plan-direction")(direction_command)
app.command("approve-guides")(approval_command)
app.command("plan-visual")(visual_command)
app.command("plan-sound")(sound_plan_command)
app.command("plan-typography")(typography_command)


def _check_name(name: str) -> None:
    if name not in CONTRACTS:
        raise typer.BadParameter("Choose one of " + ", ".join(CONTRACTS))


@schema_app.command("export")
def schema_export(name: str) -> None:
    """Print JSON Schema for a named contract."""
    _check_name(name)
    typer.echo(export_schema(name), nl=False)


@app.command()
def validate(name: str, document: Path) -> None:
    """Check a JSON file against a named contract."""
    _check_name(name)
    try:
        CONTRACTS[name].model_validate_json(document.read_bytes())
    except OSError as error:
        typer.echo("Cannot read document: " + str(error.strerror), err=True)
        raise typer.Exit(1) from error
    except ValidationError as error:
        issue = error.errors(include_input=False)[0]
        location = ".".join(map(str, issue["loc"])) or "document"
        typer.echo(f"{location}: {issue['msg']}", err=True)
        raise typer.Exit(1) from error
    typer.echo(f"Valid {name}")
