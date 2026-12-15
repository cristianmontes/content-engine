"""Thin Typer presentation layer for the bootstrap commands."""

from typing import Annotated

import typer

from content_engine import __version__
from content_engine.diagnostics import collect_diagnostics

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
