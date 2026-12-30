"""Operator-controlled single episode stages."""

import wave
from pathlib import Path
from subprocess import TimeoutExpired
from typing import Annotated, Never, cast

import typer

from ..creative_packages.mapping import MappingError
from ..creative_packages.transaction import InputError
from ..storage.paths import StorageError, canonical_json
from .models import Alignment, PreparedAudio, Timeline
from .review import Conflict, Derived, Effective, Request
from .service import Stage, Stale, execute

av_app = typer.Typer(no_args_is_help=True)


@av_app.command(
    "review", help="List decisions, unresolved issues and warnings. Export with --json."
)
@av_app.command(
    "resolve",
    help="Record a decision with --issue, --operator, --reason and --decision.",
)
@av_app.command("prepare")
@av_app.command("transcribe")
@av_app.command("align")
@av_app.command("timeline")
def stage(
    ctx: typer.Context,
    studio: Annotated[Path, typer.Option()],
    root: Annotated[Path, typer.Option()],
    episode: str = typer.Option(...),
    authorized: bool = typer.Option(
        False,
        "--authorized",
        help="I have permission to process this recording for this purpose.",
    ),
    lufs: float | None = typer.Option(None, min=-40, max=-5),
    fps: int = typer.Option(30, min=1, max=240),
    timeout: int = typer.Option(600, min=1),
    issue: str | None = None,
    operator: str | None = None,
    reason: str | None = None,
    decision: str | None = None,
    as_json: bool = typer.Option(False, "--json"),
) -> None:
    """Register or reuse one stage. Supply the same audio settings throughout."""

    def fail(code: int, message: str) -> Never:
        typer.echo('{"error":"' + message + '"}' if as_json else message, err=True)
        raise typer.Exit(code)

    if not authorized:
        fail(2, "Explicit processing permission required")
    request = None
    if ctx.info_name == "resolve":
        try:
            request = Request.model_validate(
                dict(issue=issue, operator=operator, reason=reason, decision=decision)
            )
        except ValueError:
            fail(2, "Require issue SHA, operator ID, reason and decision")
    elif any(v is not None for v in (issue, operator, reason, decision)):
        fail(2, "Review decisions require av resolve")
    try:
        result, reused = execute(
            cast(Stage, ctx.info_name),
            studio,
            root,
            episode,
            authorized=authorized,
            target=lufs,
            fps=fps,
            timeout=timeout,
            request=request,
        )
    except (Stale, Conflict) as exc:
        fail(4, str(exc))
    except TimeoutExpired:
        fail(1, "External process timed out")
    except (
        OSError,
        ValueError,
        StorageError,
        InputError,
        MappingError,
        wave.Error,
        EOFError,
    ):
        fail(1, "Check workspace integrity, recording and local tools")
    review = (
        isinstance(result, (Alignment, Timeline, Effective))
        and result.status == "REVIEW"
    )
    if as_json:
        typer.echo(canonical_json(result).decode(), nl=False)
    elif isinstance(result, Effective):
        typer.echo(
            f"{episode} {result.status} raw WER {result.raw_wer:.2%} "
            f"coverage {result.raw_coverage:.2%}"
        )
        for group in result.groups:
            if group.state == "EXACT":
                continue
            text = " ".join(e.canonical_word for e in group.edits if e.canonical_word)
            words = [e.heard for e in group.edits if e.heard]
            heard = " ".join(w.word.strip() for w in words)
            span = f"{words[0].start}-{words[-1].end}s" if words else "untimed"
            scene = next((e.scene_id for e in group.edits if e.scene_id), "-")
            typer.echo(
                f"{group.state} {scene} {group.category} {text!r} → {heard!r} {span}"
            )
            if group.decision:
                if isinstance(group.decision, Derived):
                    typer.echo(f"  Derived from {group.decision.source_review}")
                typer.echo(
                    f"  {group.decision.request.decision} "
                    f"by {group.decision.request.operator}"
                )
            elif group.issue:
                typer.echo(
                    f"  --issue {group.issue} --decision {'|'.join(group.choices)}"
                )
    else:
        typer.echo(
            f"{episode} {ctx.info_name} {'REUSED' if reused else 'REGISTERED'} "
            f"{result.cache_key}"
        )
        if isinstance(result, PreparedAudio):
            typer.echo(
                f"{result.wav.relative_path} {result.output.duration}s "
                f"{result.output.integrated_lufs} LUFS "
                f"{result.output.true_peak_dbtp} dBTP"
            )
        elif isinstance(result, Alignment):
            typer.echo(
                f"{result.status} WER {result.wer:.2%} coverage {result.coverage:.2%}"
            )
        elif isinstance(result, Timeline):
            typer.echo(
                f"{result.status} {result.total_frames} frames at {result.fps} fps "
                f"{result.reason or ''}"
            )
        else:
            typer.echo(f"{sum(len(s.words) for s in result.result.segments)} words")
    if review:
        raise typer.Exit(3)
