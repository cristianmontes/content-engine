"""Pinned E-B production bridge for Video Engine."""

from __future__ import annotations

import fcntl
import json
import os
import subprocess
import tempfile
import wave
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING

from ..creative_packages.normalization import fingerprint
from ..creative_packages.receipt import digest, require, verify_import
from ..domain.common import Contract, Record, Sha256
from ..storage import linux as fs
from ..storage.paths import StorageError, canonical_json
from . import identities as ids
from .adapter import Data, inventory, materialize, snapshot
from .direction import (
    CinematicProfile,
    CreativeDirection,
    ExecutionPlan,
    SoundDirection,
)
from .direction_inputs import load, read_json, verify_assets
from .models import Timeline
from .resolver import Review, resolve
from .review import Derived, Effective
from .service import _current, _original
from .transcription import checksum

if TYPE_CHECKING:
    from .production import Job, Progress

REV = "1da14842ae532af68065efa935307626c5e51901"
FONT = "b11456a460e9e86f771c08e2f5958bb4109332206a2c5e5e37a61eb3a3776c3e"


class Pin(Record):
    path: Path
    sha256: Sha256

    def check(self) -> None:
        require(
            self.path.resolve() == self.path.absolute()
            and self.path.is_file()
            and checksum(self.path) == self.sha256
        )


class Origin(Record):
    root: Path
    review: Sha256


class Config(Contract):
    direction: Pin
    profile: Pin
    sound: Pin
    camera: Pin
    breaks: Pin
    assets: Path
    motion: Path
    dsp: Path
    record: Pin | None = None
    origin: Origin | None = None
    approval: Pin | None = None


def probe(*args: str) -> str:
    return subprocess.run(
        args, capture_output=True, text=True, check=True, timeout=30
    ).stdout.strip()


def tools(engine: Path, c: Config) -> Data:
    """Check the supported renderer environment before any editorial writes."""
    require(probe("git", "-C", str(engine), "rev-parse", "HEAD") == REV)
    require(
        not probe(
            "git",
            "-C",
            str(engine),
            "--no-optional-locks",
            "status",
            "--porcelain",
            "--untracked-files=no",
            "--",
            "scripts",
            "fonts",
            "package-lock.json",
        )
    )
    versions = {"node": probe("node", "-v")}
    require(versions["node"] == "v24.22.3")
    for tool in ("ffmpeg", "ffprobe"):
        versions[tool] = probe(tool, "-version").partition("\n")[0]
        require(versions[tool].startswith(tool + " version 6.1.1-3ubuntu5 "))
    for key, python, package, version in (
        ("motion", c.motion, "opencv-python-headless", "4.13.0.92"),
        ("dsp", c.dsp, "scipy", "1.17.0"),
    ):
        require(
            python.is_absolute()
            and python.name in {"python", "python3", "python3.12"}
            and (python.parent.parent / "pyvenv.cfg").is_file()
        )
        versions[key] = probe(
            str(python),
            "-IB",
            "-c",
            "import sys,importlib.metadata as m;"
            "print(sys.version.split()[0],m.version('numpy'),"
            f"m.version('{package}'))",
        )
        require(
            versions[key].startswith("3.12.")
            and versions[key].split()[1:] == ["2.3.5", version]
        )
    for name, expected in {
        "remotion": "4.0.547",
        "typescript": "5.9.3",
        "zod": "4.6.7",
    }.items():
        versions[name] = json.loads(
            (engine / "node_modules" / name / "package.json").read_bytes()
        )["version"]
        require(versions[name] == expected)
    manifest = engine / "fonts/cinematic-v1/manifest.json"
    require(checksum(manifest) == FONT)
    for font in json.loads(manifest.read_bytes())["fonts"]:
        require(checksum(manifest.parent / font["path"]) == font["sha256"])
    return dict(
        revision=REV,
        fonts=FONT,
        versions=versions,
        lock=checksum(engine / "package-lock.json"),
    )


def check_pins(c: Config) -> None:
    for pin in (c.direction, c.profile, c.sound, c.camera, c.breaks, c.record):
        if pin:
            pin.check()


def validate(job: Job, path: Path) -> tuple[Config, Data]:
    """Read-only preflight, including hash-pinned external dependencies."""
    c = load(path, Config)
    if not c.approval:
        check_pins(c)
    else:
        try:
            check_pins(c)
            c.approval.check()
            load(c.approval.path, ids.Approval)
        except (ValueError, StorageError, OSError) as exc:
            raise Review("Invalid portable approval or input pin") from exc
        if c.origin or c.record:
            raise Review("Portable guides cannot use origin or D.2 records")
    require(load(c.direction.path, CreativeDirection).episode_id == job.episode)
    load(c.profile.path, CinematicProfile)
    sound = load(c.sound.path, SoundDirection)
    require(sound.episode_id == job.episode)
    try:
        verify_assets(c.assets, sound)
    except (EOFError, wave.Error) as exc:
        raise ValueError("Invalid WAV source") from exc
    return c, tools(job.engine, c)


def compatible(active: ExecutionPlan, prior: ExecutionPlan) -> None:
    """The sole allowed differences are the two registration wrapper digests."""
    if (
        active.status != "RESOLVED"
        or prior.status != "RESOLVED"
        or active.model_copy(
            update={
                "alignment_sha256": prior.alignment_sha256,
                "timeline_sha256": prior.timeline_sha256,
            }
        )
        != prior
    ):
        raise Review("Unresolved or different direction. Review the active plan.")


def select(
    folder: Path, c: Config, review: Effective, clock: Timeline, state: Progress
) -> tuple[ExecutionPlan, tuple[Path, Effective] | None]:
    check_pins(c)
    intent = load(c.direction.path, CreativeDirection)
    style = load(c.profile.path, CinematicProfile)
    spec = load(c.sound.path, SoundDirection)
    plan = resolve(review, clock, intent, style, spec)
    if plan.status != "RESOLVED":
        raise Review(" / ".join(plan.findings))
    historical = None
    if c.origin:
        source = c.origin.root / folder.name
        prior, key = _original(source, c.origin.review)
        current, active_key = _original(folder, digest(review))
        require(
            current == review
            and active_key == key
            and len(current.groups) == len(prior.groups)
        )
        for old, new in zip(prior.groups, current.groups, strict=True):
            decision = new.decision
            require(
                old.edits == new.edits
                and old.state == new.state
                and old.decision
                == (decision.original if isinstance(decision, Derived) else decision)
            )
        base, _ = snapshot(source, prior)
        original = resolve(prior, base, intent, style, spec)
        compatible(plan, original)
        state.record(
            activePlan=digest(plan),
            sourcePlan=digest(original),
            sourceReview=c.origin.review,
            equivalence=key,
        )
        historical = (source, prior)
        plan = original
    if c.approval:
        if c.origin or c.record:
            raise Review("Portable guides cannot use origin or D.2 records")
        return plan, None
    for pin in (c.camera, c.breaks):
        guide = json.loads(pin.path.read_bytes())
        if not isinstance(guide, dict) or guide.get("planSha256") != digest(plan):
            raise Review("Supply approved guides for plan " + digest(plan))
    return plan, historical


def publish(folder: Path, name: str, raw: bytes) -> Path:
    path = folder / name
    if not path.exists():
        with tempfile.NamedTemporaryFile(dir=folder) as tmp:
            tmp.write(raw)
            tmp.flush()
            os.fsync(tmp.fileno())
            os.link(tmp.name, path)
        with fs.directory(folder) as fd:
            os.fsync(fd)
    require(path.resolve() == path and path.is_file() and path.read_bytes() == raw)
    return path


def invoke(
    video: Path, output: Path, c: Config, plan: ExecutionPlan, path: Path
) -> Data:
    args = [
        "node",
        "output/.episode-tools/scripts/render-cinematic.js",
        "--episode",
        plan.episode_id,
        "--variant",
        "E-B",
        "--execution-plan",
        str(path),
        "--plan-sha256",
        digest(plan),
        "--snapshot-root",
        str(video),
        "--assets",
        str(c.assets.absolute()),
        "--camera-guide",
        str(c.camera.path.absolute()),
        "--camera-sha256",
        c.camera.sha256,
        "--layout-breaks",
        str(c.breaks.path.absolute()),
        "--breaks-sha256",
        c.breaks.sha256,
        "--motion-python",
        str(c.motion),
        "--dsp-python",
        str(c.dsp),
        "--output",
        str(output),
        "--json",
    ]
    if c.record:
        args += [
            "--d2-record",
            str(c.record.path.absolute()),
            "--d2-sha256",
            c.record.sha256,
        ]
    # Retain the lock in Node if the orchestrator is interrupted first.
    with fs.directory(output) as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        proc = subprocess.run(
            args,
            pass_fds=(lock,),
            cwd=video,
            capture_output=True,
            timeout=3600,
            check=True,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        )
    result: Data = json.loads(proc.stdout)
    return result


def verify(
    output: Path, result: Data, c: Config, plan: ExecutionPlan, meta: Data
) -> Path:
    final = result["final"]
    movie = Path(final["file"])
    manifest = movie.with_name("manifest.json")
    require(
        movie.resolve() == movie
        and movie.is_relative_to(output / "cinematic" / plan.episode_id)
        and movie.name == "media.mp4"
        and movie.parent.name == final["key"]
        and str(manifest) == final["manifest"]
        and not manifest.is_symlink()
    )
    require(
        json.loads(manifest.read_bytes())
        == {k: final[k] for k in ("version", "key", "sha256", "evidence")}
        and checksum(movie) == final["sha256"]
    )
    e = final["evidence"]
    pins = result["pins"]
    require(
        e["pins"] == pins
        and pins["id"] == plan.episode_id
        and pins["variant"] == "E-B"
        and pins["plan"] == digest(plan)
        and pins["camera"] == c.camera.sha256
        and pins["breaks"] == c.breaks.sha256
        and pins["voice"] == plan.wav_sha256
        and pins["snapshot"] == meta["fingerprint"]
        and pins.get("record") == (c.record.sha256 if c.record else None)
    )
    require(
        e["samples"] == plan.samples_per_channel
        and e["expected"]["durationInFrames"] == plan.presentation_frames
        and e["expected"]["fps"] == plan.fps
        and [e["expected"]["width"], e["expected"]["height"]]
        == list(plan.profile.caption_style.canvas)
        and e["experimental"] is True
        and e["picture"]["encodedMatch"] is True
        and e["sound"]["encodedMatch"] is True
        and result["mix"]["samples"] == plan.samples_per_channel
    )
    return movie


def render(
    job: Job, state: Progress, c: Config, review: Effective, clock: Timeline
) -> Data:
    from .production import runtime

    assert state.folder
    ep = job.episode
    w = job.preview.root
    state.stage = "cinematic.direction"
    try:
        plan, historical = select(w / ep, c, review, clock, state)
        if c.approval:
            try:
                c = derive_guides(w / ep, c, plan, state, job.engine)
            except Review:
                raise
            except (ValueError, StorageError, KeyError) as exc:
                raise Review("Invalid approval, guide schema or evidence") from exc
    except Review as exc:
        return state.record("REVIEW", message=str(exc))
    path = publish(state.folder, digest(plan) + ".json", canonical_json(plan))
    state.record(
        sha256=digest(plan),
        frames=plan.presentation_frames,
        samples=plan.samples_per_channel,
    )
    state.stage = "runtime"
    key = fingerprint(
        [
            REV,
            plan.timeline_sha256,
            *[
                checksum(job.tools / n)
                for n in ("planner.py", "contract.py", "cronos.json")
            ],
        ]
    )
    hit = (state.folder / key).exists()
    video = runtime(job, state.folder, key, REV)
    for rel in (
        "scripts/cinematic_motion.py",
        "scripts/cinematic_dsp.py",
        "fonts/cinematic-v1/manifest.json",
        "package-lock.json",
        "node_modules/typescript/package.json",
        "node_modules/remotion/package.json",
        "node_modules/zod/package.json",
    ):
        require(
            (video / rel).resolve() == video / rel
            and checksum(video / rel) == checksum(job.engine / rel)
        )
    compiled = inventory(video / "output/.episode-tools")
    require("scripts/render-cinematic.js" in compiled)
    publish(state.folder, key + ".compiled", fingerprint(compiled).encode())
    state.record(runtime=str(video), reused=hit, compiled=fingerprint(compiled))
    state.stage = "materialize"
    meta = materialize(
        video,
        job.studio,
        w,
        ep,
        job.lufs,
        job.tools,
        revision=REV,
        historical=historical,
        expected_review=digest(review),
    )
    require(
        meta["timeline"] == plan.timeline_sha256
        and meta["review"] == plan.alignment_sha256
    )
    state.record(snapshot=meta["fingerprint"], reused=meta["reused"])
    output = fs.control(state.folder, "cinematic")
    state.stage = "cinematic.render"
    with fs.writer(w, ep):
        link, _ = _current(job.studio, w / ep)
        require(
            link.association_id == review.association_id
            and link.export.export_sha256 == plan.export_sha256
        )
        check_pins(c)
        result = invoke(video, output, c, plan, path)
        state.stage = "verify"
        require(_current(job.studio, w / ep)[0] == link)
        movie = verify(output, result, c, plan, meta)
        return state.record(
            "COMPLETED",
            movie=str(movie),
            sha256=result["final"]["sha256"],
            frames=plan.presentation_frames,
            reused=result["final"]["hit"],
            renderer=result,
        )


def component_runtime(engine: Path, c: Config) -> ids.Runtime:
    """Scope verified toolchain changes to the workers that consume them."""
    env = tools(engine, c)
    versions = env["versions"]

    def worker(domain: str, files: tuple[str, ...], names: tuple[str, ...]) -> str:
        return ids.key(
            domain,
            {n: checksum(engine / "scripts" / n) for n in files},
            {n: versions[n] for n in names},
        )

    return ids.Runtime(
        motion=worker(
            "motion",
            ("cinematic-motion.ts", "cinematic_motion.py"),
            ("motion", "node", "ffmpeg"),
        ),
        text=worker(
            "text",
            ("cinematic-title.ts", "subtitles/ass/cinematic.ts"),
            ("node", "remotion", "ffmpeg"),
        ),
        dsp=worker(
            "dsp", ("cinematic-audio.ts", "cinematic_dsp.py"), ("dsp", "ffmpeg")
        ),
        mux=worker("mux", ("render-cinematic.ts",), ("node", "ffmpeg", "ffprobe")),
    )


def guide_inputs(
    folder: Path,
    c: Config,
    p: ExecutionPlan,
    source: str,
    engine: Path | None = None,
) -> tuple[ids.Dependencies, bytes, bytes]:
    """Replay current evidence and rebind only the plan token in memory."""

    check_pins(c)
    camera, breaks = [read_json(pin.path) for pin in (c.camera, c.breaks)]
    current = digest(p)

    def bind(pin: Pin, raw: bytes) -> bytes:
        parsed = json.loads(raw)
        if (
            sha256(raw).hexdigest() != pin.sha256
            or raw.count(source.encode()) != 1
            or not isinstance(parsed, dict)
            or parsed.get("planSha256") != source
        ):
            raise Review("Source guide does not match approved plan")
        return raw.replace(source.encode(), current.encode())

    cam = bind(c.camera, camera)
    lines = bind(c.breaks, breaks)
    report, evidence = _original(folder, p.alignment_sha256)
    base, _ = snapshot(folder, report)
    if digest(base) != p.timeline_sha256 or report.context.wav_sha256 != p.wav_sha256:
        raise Review("Unverified narration or timeline")
    runtime = component_runtime(engine or Path.home() / "workspace/video-engine", c)
    projection = ids.project(
        p,
        ids.images(folder, verify_import(folder)),
        ids.CameraGuide.model_validate_json(cam),
        ids.BreakGuide.model_validate_json(lines),
        evidence,
        FONT,
        runtime,
    )
    return projection, cam, lines


def derive_guides(
    folder: Path,
    c: Config,
    p: ExecutionPlan,
    state: Progress,
    engine: Path | None = None,
) -> Config:
    """Publish a new provenance record per attempt, never an approval."""
    assert state.folder
    if not c.approval or c.origin or c.record:
        raise Review("Supply explicit portable guide approval only")

    raw_approval = read_json(c.approval.path)
    if sha256(raw_approval).hexdigest() != c.approval.sha256:
        raise Review("Approval digest mismatch")
    approval = ids.Approval.model_validate_json(raw_approval)
    deps, cam, lines = guide_inputs(folder, c, p, approval.source_plan, engine)
    approval.authorize(p, deps, c.camera.sha256, c.breaks.sha256)

    def store(raw: bytes) -> Pin:
        assert state.folder
        sha = sha256(raw).hexdigest()
        return Pin(
            path=publish(state.folder, "guide-" + sha + ".json", raw), sha256=sha
        )

    camera = store(cam)
    breaks = store(lines)
    proof = dict(
        rule=approval.rule,
        attempt=state.attempt,
        derivedAt=datetime.now(UTC).isoformat(),
        approval=approval.model_dump(mode="json", by_alias=True),
        approvalSha256=c.approval.sha256,
        destinationPlan=digest(p),
        destination=deps.model_dump(by_alias=True),
        derivedCamera=camera.sha256,
        derivedBreaks=breaks.sha256,
        equivalent=[
            k
            for k in ids.Dependencies.model_fields
            if getattr(approval.dependencies, k) == getattr(deps, k)
        ],
    )
    raw = json.dumps(
        proof, ensure_ascii=False, sort_keys=True, allow_nan=False
    ).encode()
    name = "derivation-" + sha256(raw).hexdigest() + ".json"
    publish(state.folder, name, raw)
    state.record(derivation=name, scope=approval.scope, operator=approval.operator)
    return c.model_copy(update=dict(camera=camera, breaks=breaks))
