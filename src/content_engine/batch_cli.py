"""Sequential batch commands."""

from pathlib import Path
from typing import Annotated

import typer
from pydantic import ValidationError

from .batch import BatchReport
from .batch_service import Preview, evaluate_batch, prepare_batch
from .batch_status import Confirmation, export_id, status_batch
from .creative_packages.report import Finding
from .storage.paths import canonical_json

batch_app = typer.Typer(help="Inspect, simulate or prepare a studio inbox.")
Studio = Annotated[
    Path, typer.Option("--transport-root", "--studio", help="Studio containing inbox/.")
]
Episodes = Annotated[
    list[str] | None,
    typer.Option("--episode", help="Mapped ID. Repeat to select more episodes."),
]
JsonOutput = Annotated[bool, typer.Option("--json")]


def _diagnostic(item: Finding) -> None:
    context = " ".join(x for x in (item.document, item.field, item.identifier) if x)
    typer.echo(f"  {item.severity} {item.code} {context} {item.message}")


def _show(report: BatchReport, machine: bool) -> None:
    if machine:
        typer.echo(canonical_json(report), nl=False)
    else:
        typer.echo(
            "Dry-run preparation (read-only)"
            if report.dry_run
            else "Inspection (read-only, headers)"
            if report.operation == "inspect"
            else "Narration readiness"
            if report.operation == "status"
            else "Transactional preparation"
        )
        for row in report.results:
            typer.echo(f"{row.source_path} | {row.episode_id or '-'} | {row.outcome}")
            if row.readiness:
                typer.echo(
                    f"  Eligibility {row.readiness.eligibility} | "
                    f"Workspace {row.readiness.workspace}"
                )
                if report.operation == "status":
                    r = row.readiness
                    typer.echo(
                        f"  Audio {r.discovery} | Association {r.association_status}"
                    )
                    if r.association:
                        typer.echo(f"  Association ID {r.association.association_id}")
                    if r.export:
                        typer.echo(f"  Export ID {export_id(r.export)}")
                    for candidate in r.candidates:
                        typer.echo(
                            f"  {candidate.relative_path} | {candidate.status} | "
                            f"{candidate.audio_sha256 or '-'}"
                        )
                        for issue in candidate.findings:
                            _diagnostic(issue)
            if row.import_result:
                typer.echo(
                    f"  Import {row.import_result.status} | "
                    f"Recovery {row.import_result.recovery_action}"
                )
                for item in row.import_result.findings:
                    _diagnostic(item)
            if row.readiness and row.readiness.export:
                action = (
                    "Verified"
                    if report.operation == "status"
                    else "Created"
                    if row.export_created
                    else "Reused"
                )
                typer.echo(f"  {action} {row.readiness.export.relative_path}")
            for item in row.findings:
                _diagnostic(item)
        for item in report.findings:
            _diagnostic(item)
        typer.echo(
            " ".join(
                f"{k}={v}" for k, v in report.totals.model_dump(by_alias=True).items()
            )
        )
        typer.echo(f"Overall: {report.outcome}")
    raise typer.Exit(report.exit_code)


@batch_app.command("inspect")
def inspect_command(
    studio: Studio, episode: Episodes = None, json_output: JsonOutput = False
) -> None:
    """Check archive inventories and PNG headers without decoding frames."""
    _show(evaluate_batch(studio, episodes=tuple(episode or ())), json_output)


@batch_app.command("prepare")
def prepare_command(
    studio: Studio,
    root: Annotated[Path, typer.Option("--root")],
    profile: Annotated[Path, typer.Option("--profile")],
    policy: Annotated[Path | None, typer.Option("--policy")] = None,
    audience: Annotated[str | None, typer.Option("--audience")] = None,
    objective: Annotated[str | None, typer.Option("--objective")] = None,
    format_name: Annotated[str | None, typer.Option("--format")] = None,
    dry_run: Annotated[bool, typer.Option("--dry-run")] = False,
    episode: Episodes = None,
    json_output: JsonOutput = False,
) -> None:
    """Prepare and export narration. Use --dry-run for read-only preview."""
    run = evaluate_batch if dry_run else prepare_batch
    preview = Preview(root, profile, policy, audience, objective, format_name)
    _show(
        run(studio, preview=preview, episodes=tuple(episode or ())),
        json_output,
    )


@batch_app.command("discover")
@batch_app.command("status")
def status_command(
    studio: Studio,
    root: Annotated[Path, typer.Option("--root")],
    episode: Episodes = None,
    json_output: JsonOutput = False,
) -> None:
    """Discover external recordings and inspect readiness without writing."""
    _show(status_batch(studio, root, episodes=tuple(episode or ())), json_output)


@batch_app.command("associate")
def associate_command(
    studio: Studio,
    root: Annotated[Path, typer.Option("--root")],
    episode: Annotated[str, typer.Option("--episode")],
    operator: Annotated[str, typer.Option("--operator")],
    export: Annotated[str, typer.Option("--export-id")],
    audio: Annotated[str, typer.Option("--audio-sha256")],
    supersede: Annotated[
        str | None,
        typer.Option("--supersede", help="Exact prior association ID to replace."),
    ] = None,
    origin: Annotated[str, typer.Option("--origin")] = "UNKNOWN",
    provider: Annotated[str | None, typer.Option("--provider")] = None,
    json_output: JsonOutput = False,
) -> None:
    """Confirm transfer completion and bind the reviewed identities without approval."""
    try:
        intent = Confirmation.model_validate(
            dict(
                episode_id=episode,
                operator_id=operator,
                export_id=export,
                audio_sha256=audio,
                origin=origin,
                provider_id=provider,
                supersede=supersede,
            )
        )
    except ValidationError as exc:
        raise typer.BadParameter(
            "Check identifiers, origin and audio SHA-256."
        ) from exc
    _show(status_batch(studio, root, confirmation=intent), json_output)
