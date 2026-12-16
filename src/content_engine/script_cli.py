"""Prompt preparation and manual script commands."""

from pathlib import Path
from typing import Annotated

import typer

from .cli_common import JsonOutput, Root, command_errors
from .script_generation.service import import_script, validate_file, workspace_request
from .script_generation.validation import Assessment

script_app = typer.Typer(help="Plan, review and import scripts.")
Source = Annotated[Path, typer.Option("--source")]


@script_app.command("budget")
def budget_command(root: Root, workspace: str, json_output: JsonOutput = False) -> None:
    """Estimate an editorial word range from verified snapshots."""
    with command_errors():
        budget = workspace_request(root, workspace).budget
        if json_output:
            typer.echo(budget.model_dump_json(by_alias=True))
        else:
            typer.echo(
                f"{budget.target_words} words "
                f"({budget.minimum_words}–{budget.maximum_words}, "
                f"±{budget.tolerance_percent}%)"
            )


@script_app.command("prompt")
def prompt_command(root: Root, workspace: str, json_output: JsonOutput = False) -> None:
    """Print the exact prompt or the full prepared request with --json."""
    with command_errors():
        request = workspace_request(root, workspace)
        if json_output:
            typer.echo(request.model_dump_json(by_alias=True))
        else:
            typer.echo(request.prompt.encode(), nl=False)


def _show(report: Assessment, json_output: bool) -> None:
    if json_output:
        typer.echo(report.model_dump_json(by_alias=True))
    else:
        if report.word_count is not None:
            typer.echo(f"Narrative words: {report.word_count}")
        for warning in report.warnings:
            typer.echo(f"Warning: {warning}")
        for error in report.errors:
            typer.echo(f"Error: {error}", err=True)
        if report.valid:
            typer.echo("Valid script")
    if not report.valid:
        raise typer.Exit(1)


@script_app.command("validate")
def validate_command(
    root: Root, workspace: str, source: Source, json_output: JsonOutput = False
) -> None:
    """Check structure and editorial fit without storing the script."""
    with command_errors():
        _show(validate_file(root, workspace, source), json_output)


@script_app.command("import")
def import_command(
    root: Root,
    workspace: str,
    source: Source,
    artifact_id: Annotated[str, typer.Option("--id")],
    prompt_sha256: Annotated[
        str | None, typer.Option(help="Explicitly associate the current prompt digest.")
    ] = None,
) -> None:
    """Register a validated candidate under a new immutable artifact ID."""
    with command_errors():
        report, ref = import_script(root, workspace, source, artifact_id, prompt_sha256)
        _show(report, False)
        if ref is not None:
            typer.echo(f"Registered {ref.artifact_id} at {ref.relative_path}")
