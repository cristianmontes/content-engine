"""Local Creative Package report presentation."""

import json
from pathlib import Path
from typing import Annotated

import typer
from pydantic import ValidationError

from .cli_common import JsonOutput, Root
from .creative_packages import (
    ImportRequest,
    PackageReport,
    import_package,
    inspect_package,
    plan_package,
    validate_package,
)
from .creative_packages.importer import invalid_request

package_app = typer.Typer(
    help="Inspect, validate, plan or import a Creative Package ZIP."
)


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


@package_app.command("plan")
def plan_command(
    zip_path: Path,
    profile: Annotated[Path, typer.Option("--profile")],
    policy: Annotated[Path | None, typer.Option("--policy")] = None,
    audience: Annotated[str | None, typer.Option()] = None,
    objective: Annotated[str | None, typer.Option()] = None,
    format_name: Annotated[str | None, typer.Option("--format")] = None,
    json_output: JsonOutput = False,
) -> None:
    """Plan a fully checked package in memory, without importing it."""
    plan = plan_package(
        zip_path,
        profile=profile,
        policy=policy,
        audience=audience,
        objective=objective,
        format_name=format_name,
    )
    if json_output:
        typer.echo(plan.model_dump_json(by_alias=True))
    else:
        c = plan.summary
        title = (
            json.dumps(plan.normalized.script.title[:200], ensure_ascii=False)
            if plan.normalized
            else "-"
        )
        typer.echo(f"{plan.episode_id or '-'} {title} | {plan.status}")
        typer.echo(
            f"Full validation: {plan.validation.status} | "
            f"Profile: {plan.profile_id or '-'}"
        )
        if plan.editorial and plan.editorial.policy_id:
            typer.echo(f"Editorial policy: {plan.editorial.policy_id}")
        words = plan.narrative.words if plan.narrative else "-"
        typer.echo(f"Target: {plan.target_duration_seconds or '-'} s | Words: {words}")
        typer.echo(
            f"{c.segments} segments, {c.scenes} scenes, {c.characters} characters"
        )
        typer.echo(
            f"{c.verified_source_artifacts} verified source artifacts, "
            f"{c.planned_artifacts} planned, "
            f"{c.external_references} external references"
        )
        typer.echo(
            "Proposed documents: " + (", ".join(plan.proposed_documents) or "none")
        )
        typer.echo(
            "Normalized identity: " + (plan.normalized_fingerprint or "incomplete")
        )
        for item in plan.findings:
            typer.echo(
                f"{item.severity} {item.code} "
                f"{item.field or item.identifier or ''} {item.message}"
            )
        typer.echo("Persistence: none. No approval or path reservation.")
    raise typer.Exit({"READY": 0, "BLOCKED": 1, "REVIEW": 3}[plan.status])


@package_app.command("import")
def import_command(
    zip_path: Path,
    profile: Annotated[Path, typer.Option("--profile")],
    root: Root,
    transport_root: Annotated[Path | None, typer.Option("--transport-root")] = None,
    policy: Annotated[Path | None, typer.Option("--policy")] = None,
    audience: Annotated[str | None, typer.Option()] = None,
    objective: Annotated[str | None, typer.Option()] = None,
    format_name: Annotated[str | None, typer.Option("--format")] = None,
    json_output: JsonOutput = False,
) -> None:
    """Publish one verified episode or check an existing import without replacement."""
    try:
        request = ImportRequest(
            archive=zip_path,
            workspace_root=root,
            transport_root=transport_root,
            profile=profile,
            policy=policy,
            audience=audience,
            objective=objective,
            format_name=format_name,
        )
    except ValidationError:
        result = invalid_request()
    else:
        result = import_package(request)
    if json_output:
        typer.echo(result.model_dump_json(by_alias=True))
    else:
        typer.echo(f"{result.episode_id or '-'} | {result.status}")
        typer.echo(
            f"Publication: {result.publication_state} | "
            f"Destination: {result.destination_state}"
        )
        typer.echo(f"Recovery: {result.recovery_action}")
        if result.normalized_fingerprint:
            typer.echo(f"Normalized identity: {result.normalized_fingerprint}")
        for item in result.findings:
            typer.echo(f"{item.severity} {item.code} {item.field or ''} {item.message}")
    raise typer.Exit(
        {
            "IMPORTED": 0,
            "ALREADY_IMPORTED": 0,
            "BLOCKED": 1,
            "FAILED": 1,
            "REVIEW": 3,
            "CONFLICT": 4,
        }[result.status]
    )
