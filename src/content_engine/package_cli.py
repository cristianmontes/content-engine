"""Local Creative Package report presentation."""

from pathlib import Path

import typer

from .cli_common import JsonOutput
from .creative_packages import PackageReport, inspect_package, validate_package

package_app = typer.Typer(help="Inspect or validate a local Creative Package ZIP.")


def _show(report: PackageReport, as_json: bool) -> None:
    if as_json:
        typer.echo(report.model_dump_json(by_alias=True))
    else:
        counts = report.summary
        typer.echo(
            f"{report.mode} ({report.depth}) "
            f"{report.episode_id or '-'}: {report.status}"
        )
        typer.echo(
            f"{counts.documents} JSON, {counts.images} PNG, {counts.decoded} decoded"
        )
        if report.mode == "inspect":
            typer.echo("Header inspection only. Run package validate for decoding.")
        typer.echo(
            f"{counts.errors} errors, "
            f"{counts.reviews} reviews, {counts.warnings} warnings"
        )
        for f in report.findings:
            where = " ".join(x for x in (f.document, f.field, f.identifier) if x)
            typer.echo(f"{f.severity} {f.code} {where} {f.message}")
    raise typer.Exit({"VALID": 0, "INVALID": 1, "REVIEW": 3}[report.status])


@package_app.command("inspect")
def inspect_command(zip_path: Path, json_output: JsonOutput = False) -> None:
    """Check inventory and header-level validity without decoding PNG frames."""
    _show(inspect_package(zip_path), json_output)


@package_app.command("validate")
def validate_command(zip_path: Path, json_output: JsonOutput = False) -> None:
    """Run complete supported checks including local PNG decoding."""
    _show(validate_package(zip_path), json_output)
