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
from .service import Stage, Stale, execute

av_app = typer.Typer(no_args_is_help=True)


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
    as_json: bool = typer.Option(False, "--json"),
) -> None:
    """Register or reuse one stage. Supply the same audio settings throughout."""

    def fail(code: int, message: str) -> Never:
        typer.echo('{"error":"' + message + '"}' if as_json else message, err=True)
        raise typer.Exit(code)

    if not authorized:
        fail(2, "Explicit processing permission required")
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
        )
    except Stale as exc:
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
    review = isinstance(result, (Alignment, Timeline)) and result.status == "REVIEW"
    if as_json:
        typer.echo(canonical_json(result).decode(), nl=False)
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
