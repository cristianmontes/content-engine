"""Single-episode command."""

import json
from pathlib import Path
from typing import Annotated

import typer

from ..batch_service import Preview
from .production import Job, produce


def command(
    episode: Annotated[str, typer.Option()],
    studio: Annotated[Path, typer.Option()],
    root: Annotated[Path, typer.Option()],
    runs: Annotated[Path, typer.Option()],
    profile: Annotated[Path, typer.Option()],
    policy: Path | None = None,
    editorial: Path | None = None,
    operator: str | None = None,
    audio_sha256: str | None = None,
    script_sha256: str | None = None,
    supersede: str | None = None,
    review_root: Path | None = None,
    review_sha256: str | None = None,
    lufs: float | None = None,
    concurrency: Annotated[int, typer.Option(min=1, max=4)] = 2,
    authorized: bool = False,
    dry_run: bool = False,
    cinematic: Path | None = None,
    as_json: bool = typer.Option(False, "--json"),
) -> None:
    """Prepare one episode and resume through validated subtitled export."""
    result = produce(
        Job(
            episode,
            studio,
            Preview(root, profile, policy),
            runs,
            authorized=authorized,
            dry_run=dry_run,
            editorial=editorial,
            operator=operator,
            audio_sha256=audio_sha256,
            script_sha256=script_sha256,
            supersede=supersede,
            review_root=review_root,
            review_sha256=review_sha256,
            lufs=lufs,
            concurrency=concurrency,
            cinematic=cinematic,
        )
    )
    if as_json:
        typer.echo(json.dumps(result, sort_keys=True, ensure_ascii=False))
    else:
        for step in result["steps"]:
            typer.echo(f"{step['stage']} {step['status']} {step.get('message', '')}")
            for name in (
                "script",
                "audio",
                "prior",
                "association",
                "runtime",
                "movie",
                "sha256",
                "frames",
            ):
                if step.get(name) is not None:
                    typer.echo(f"  {name} {step[name]}")
            if step.get("reused"):
                typer.echo("  reused")
            for decision in step.get("derived", []):
                typer.echo(f"  {decision['issue']} derived from {decision['from']}")
            for issue in step.get("issues", []):
                typer.echo(f"  {issue['category']} {issue['issue']}")
            if "plan" in step:
                typer.echo("  " + " → ".join(step["plan"]["stages"]))
            if "report" in step and step["status"] != "OK":
                for row in step["report"]["results"]:
                    typer.echo(f"  {row['outcome']} {row.get('sourcePath')}")
                    for finding in row["findings"]:
                        typer.echo(f"  {finding['code']} {finding['message']}")
                for finding in step["report"]["findings"]:
                    typer.echo(f"  {finding['code']} {finding['message']}")
    raise typer.Exit(
        {"COMPLETED": 0, "PLANNED": 0, "WAITING": 0, "REVIEW": 3, "CONFLICT": 4}.get(
            result["status"], 1
        )
    )
