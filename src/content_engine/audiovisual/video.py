"""Thin single-episode interface to an isolated, compiled Video Engine checkout."""

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Annotated

import typer

from ..creative_packages.mapping import MappingError
from ..creative_packages.normalization import fingerprint
from ..creative_packages.transaction import InputError
from ..storage.paths import StorageError
from .adapter import REV, Data, inventory, location, materialize
from .transcription import checksum

video_app = typer.Typer(no_args_is_help=True)

# Reuse the engine's non-writing preflight subset, including ASS compilation,
# font identification and exact scene mapping. Full preflight creates directories.
_PLAN = """
const {capturePipelineInputs}=
require('./output/.episode-tools/scripts/pipeline-preflight');
const {planEpisode}=require('./output/.episode-tools/scripts/episode-plan');
(async()=>{
 const root=process.cwd(), id=process.argv[1];
 const snapshot=await capturePipelineInputs(root,id);
 if (!snapshot.subtitles) throw Error("Missing cinematic captions");
 const {plan}=await planEpisode(root,id,Number(process.argv[2]));
 console.log(JSON.stringify({...plan,inputFingerprint:snapshot.fingerprint}));
})().catch(e=>{console.error(e.message);process.exitCode=1});
"""


def check_plan(plan: Data, meta: Data) -> None:
    """Fail before rendering if decimal transport changed even one boundary."""
    if plan["totalFrames"] != meta["frames"] or plan["video"] != dict(
        width=1080, height=1920, fps=30
    ):
        raise ValueError("Unexpected video profile or frame count")
    for actual, expected in zip(plan["scenes"], meta["ranges"], strict=True):
        if (actual["sceneId"], actual["startFrame"], actual["durationInFrames"]) != (
            expected["id"],
            expected["start"],
            expected["end"] - expected["start"],
        ):
            raise ValueError("Video Engine changed scene timing")


def run_engine(
    runtime: Path,
    episode: str,
    concurrency: int,
    render: bool,
    full: bool,
    *,
    seed: Path | None = None,
) -> Data:
    """Verify inputs before every run. The engine owns incremental media caches."""
    dest = location(runtime, episode)
    if dest.is_symlink() or (dest / "provenance.json").is_symlink():
        raise ValueError("Unsafe snapshot")
    meta = json.loads((dest / "provenance.json").read_bytes())
    key = meta.pop("fingerprint")
    if (
        meta["engine"] != REV
        or meta["episode"] != episode
        or fingerprint(meta) != key
        or inventory(dest) != meta["files"]
    ):
        raise ValueError("Snapshot integrity failed")
    output = runtime / "output"
    if output.resolve() != output or any(p.is_symlink() for p in output.rglob("*")):
        raise ValueError("Unsafe output")
    marker = runtime / ".render-owner"
    if marker.is_symlink() or (marker.exists() and marker.read_text() != key):
        raise ValueError("Unrelated runtime")
    if (full or not marker.exists()) and any(
        p.name != ".episode-tools" for p in output.iterdir()
    ):
        raise ValueError("Full execution requires a fresh runtime")
    args = ["--episode", episode, "--concurrency", str(concurrency)]
    raw = subprocess.run(
        ["node", "-e", _PLAN, episode, str(concurrency)],
        cwd=runtime,
        timeout=300,
        capture_output=True,
        check=True,
    )
    plan = json.loads(raw.stdout)
    check_plan(plan, meta)
    if not render:
        return dict(action="plan", fingerprint=key, plan=plan)
    if not marker.exists():
        with tempfile.NamedTemporaryFile(dir=runtime) as handle:
            handle.write(key.encode())
            handle.flush()
            os.fsync(handle.fileno())
            os.link(handle.name, marker)
        if seed and not full:
            if seed.resolve() != seed or any(
                x.is_symlink() or not (x.is_dir() or x.is_file())
                for x in seed.rglob("*")
            ):
                raise ValueError("Unsafe scene cache")
            with tempfile.TemporaryDirectory(dir=runtime) as tmp:
                fresh = Path(tmp) / "cache"
                shutil.copytree(seed, fresh / "scenes")
                fresh.rename(output / ".cache")
    final = output / "final/subtitled"
    movie = final / (episode + ".mp4")
    report = final / (episode + ".pipeline.json")
    if report.exists():
        prior = json.loads(report.read_bytes())
        if (
            prior["episodeId"] != episode
            or prior["inputFingerprint"] != plan["inputFingerprint"]
        ):
            raise ValueError("Unrelated publication")
        if movie.exists() and checksum(movie) != prior["final"]["artifactSha256"]:
            raise ValueError("Modified MP4")
    elif movie.exists():
        raise ValueError("Unrecognized previous MP4")
    subprocess.run(
        ["node", "output/.episode-tools/scripts/render-incremental.js", *args],
        cwd=runtime,
        timeout=86400,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        check=True,
    )
    data = json.loads(report.read_bytes())
    if (
        data["status"] != "SUCCESS"
        or data["inputFingerprint"] != plan["inputFingerprint"]
        or data["final"]["artifactSha256"] != checksum(movie)
        or data["final"]["video"]["frames"] != meta["frames"]
        or not data["final"]["audio"]
        or inventory(dest) != meta["files"]
    ):
        raise ValueError("Output identity failed")
    return dict(action="render", fingerprint=key, movie=str(movie), report=data)


@video_app.command("materialize")
@video_app.command("plan")
@video_app.command("render")
def video(
    ctx: typer.Context,
    runtime: Annotated[Path, typer.Option()],
    episode: Annotated[str, typer.Option()],
    studio: Path | None = None,
    root: Path | None = None,
    tools: Path | None = None,
    lufs: float | None = None,
    concurrency: Annotated[int, typer.Option(min=1, max=4)] = 2,
    full: bool = False,
    authorized: bool = False,
    as_json: bool = typer.Option(False, "--json"),
) -> None:
    """Use a dedicated runtime. Full rendering requires an empty media output tree."""

    def fail(message: str) -> None:
        typer.echo(json.dumps({"error": message}) if as_json else message, err=True)
        raise typer.Exit(1)

    if not authorized or (full and ctx.info_name != "render"):
        fail("Confirm permission with --authorized. Use --full only for render")
    if ctx.info_name != "materialize" and any(
        v is not None for v in (root, studio, lufs, tools)
    ):
        fail(
            "Only materialize accepts source options. Plan and render use the snapshot"
        )
    try:
        if ctx.info_name == "materialize":
            if studio is None or root is None:
                fail("Provide --studio and --root")
            assert studio is not None and root is not None
            result = materialize(
                runtime,
                studio,
                root,
                episode,
                lufs,
                tools or Path.home() / "workspace/video-tools/subtitle-poc",
            )
        else:
            result = run_engine(
                runtime, episode, concurrency, ctx.info_name == "render", full
            )
    except subprocess.CalledProcessError as exc:
        # Never echo external diagnostics, which can contain absolute paths.
        error = str(exc.stderr)
        stage = next(
            (
                name
                for name in ("scenes", "subtitles", "assembly", "audio", "export")
                if f"failed during {name}" in error
            ),
            "preflight or planner",
        )
        fail(f"External failure during {stage} (exit {exc.returncode})")
    except subprocess.TimeoutExpired:
        fail("External command timed out")
    except (
        ValueError,
        StorageError,
        OSError,
        MappingError,
        InputError,
        KeyError,
        TypeError,
    ):
        fail("Verify locked inputs, runtime, tools and output ownership")
    if as_json:
        typer.echo(json.dumps(result, ensure_ascii=False, sort_keys=True))
    else:
        typer.echo(f"{episode} {ctx.info_name} {result['fingerprint']}")
        if "movie" in result:
            typer.echo(result["movie"])
        if "plan" in result:
            plan = result["plan"]
            typer.echo(
                f"{plan['totalFrames']} frames, {plan['buildCount']} build, "
                f"{plan['reuseCount']} reuse"
            )
