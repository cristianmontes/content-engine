"""Sequential, evidence-driven single-episode production."""

import fcntl
import json
import os
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from time import monotonic
from uuid import uuid4

from pydantic import TypeAdapter

from ..batch_service import Preview, evaluate_batch, prepare_batch
from ..batch_status import Confirmation, export_id, status_batch
from ..creative_packages import receipt
from ..creative_packages.mapping import MappingError
from ..creative_packages.normalization import fingerprint
from ..creative_packages.transaction import InputError
from ..domain.common import Identifier, Sha256
from ..editorial import run_editorial
from ..editorial_history import load_batch
from ..storage import linux as fs
from ..storage.paths import StorageError
from . import cinematic
from .adapter import REV, Data, materialize
from .models import Target, Timeline
from .resolver import Review
from .review import Conflict, Derived, Effective
from .service import Stage, Stale, _current, execute
from .transcription import checksum
from .video import run_engine


@dataclass(frozen=True)
class Job:
    episode: str
    studio: Path
    preview: Preview
    runs: Path
    authorized: bool = False
    dry_run: bool = False
    editorial: Path | None = None
    operator: str | None = None
    audio_sha256: str | None = None
    script_sha256: str | None = None
    supersede: str | None = None
    review_root: Path | None = None
    review_sha256: str | None = None
    lufs: float | None = None
    concurrency: int = 2
    engine: Path = Path.home() / "workspace/video-engine"
    tools: Path = Path.home() / "workspace/video-tools/subtitle-poc"
    cinematic: Path | None = None


@dataclass
class Progress:
    episode: str
    folder: Path | None = None
    started: float = field(default_factory=monotonic)
    steps: list[Data] = field(default_factory=list)
    stage: str = "preflight"
    attempt: str = field(default_factory=lambda: uuid4().hex)

    def record(self, status: str = "OK", **details: object) -> Data:
        """Publish complete immutable checkpoints. Never authorize work from a log."""
        self.steps.append(
            dict(
                stage=self.stage,
                status=status,
                seconds=round(monotonic() - self.started, 3),
                **details,
            )
        )
        data = dict(
            schemaVersion="1.0",
            attempt=self.attempt,
            episode=self.episode,
            status=status,
            steps=self.steps,
        )
        if self.folder:
            name = f"{self.attempt}-{len(self.steps):02}.json"
            with tempfile.NamedTemporaryFile(dir=self.folder) as tmp:
                tmp.write(json.dumps(data, sort_keys=True, ensure_ascii=False).encode())
                tmp.flush()
                os.fsync(tmp.fileno())
                os.link(tmp.name, self.folder / name)
            with fs.directory(self.folder) as fd:
                os.fsync(fd)
        self.started = monotonic()
        return data


def runtime(job: Job, folder: Path, key: str, revision: str = REV) -> Path:
    """Only expose fully compiled runtimes. Keep failed renders resumable."""
    path = folder / key
    with fs.directory(folder) as fd:
        if not fs.present(fd, key):
            with tempfile.TemporaryDirectory(dir=folder) as tmp:
                script = (
                    Path(__file__).resolve().parents[3]
                    / "tools/prepare_video_runtime.sh"
                )
                subprocess.run(
                    [
                        "bash",
                        str(script),
                        str(job.engine),
                        str(Path(tmp) / "build"),
                        *([revision] if revision != REV else []),
                    ],
                    capture_output=True,
                    check=True,
                    timeout=600,
                )
                with fs.directory(Path(tmp)) as src:
                    fs.rename_exclusive(src, "build", fd, key)
                os.fsync(fd)
        with fs.directory(path) as child:
            fs.trusted(os.fstat(child), folder=True)
    return path


def previous_cache(video: Path, episode: str, wav: str) -> Path | None:
    """Offer copies of base clips only on restoration. Engine verifies every hit."""
    if (video / ".render-owner").exists():
        return None
    for prior in sorted(video.parent.iterdir()):
        if (
            prior == video
            or len(prior.name) != 64
            or prior.is_symlink()
            or not prior.is_dir()
        ):
            continue
        audio = prior / "public/episodes" / episode / "narration.wav"
        cache = prior / "output/.cache/scenes"
        if audio.resolve() != audio or cache.resolve() != cache:
            continue
        if audio.is_file() and cache.is_dir() and checksum(audio) == wav:
            return cache
    return None


def _run(job: Job, state: Progress) -> Data:
    ep, s, w = job.episode, job.studio, job.preview.root
    config = None
    if job.cinematic:
        state.stage = "cinematic.dependencies"
        try:
            config, environment = cinematic.validate(job, job.cinematic)
        except Review as exc:
            return state.record("REVIEW", message=str(exc))
        state.record(
            environment=environment,
            dependencies=config.model_dump(mode="json", by_alias=True),
        )
    state.stage = "prepare"
    batch = (evaluate_batch if job.dry_run else prepare_batch)(
        s, preview=job.preview, episodes=(ep,)
    )
    if job.dry_run and not batch.exit_code:
        plan: Data = dict(
            preparation=batch.model_dump(mode="json", by_alias=True),
            stages=[
                "prepare",
                "editorial" if job.editorial else "active export",
                "discovery",
                "associate",
                "av.prepare",
                "av.transcribe",
                "av.align",
                "av.review",
                "av.timeline",
                *(["cinematic.direction"] if config else []),
                "runtime",
                "materialize",
                "cinematic.render" if config else "render",
                "verify",
            ],
        )
        if job.editorial:
            state.stage = "editorial"
            doc, sha = load_batch(job.editorial)
            receipt.require(
                sum(r.episode_id == ep for r in (*doc.revisions, *doc.unchanged)) == 1
            )
            plan["editorialSha256"] = sha
        if (w / ep).exists():
            if job.editorial:
                (choice,) = run_editorial(
                    s, w, "preview", document=job.editorial, episode=ep
                )
                plan["target"] = choice.model_dump(mode="json", by_alias=True)
            plan["current"] = status_batch(s, w, episodes=(ep,)).model_dump(
                mode="json", by_alias=True
            )
        state.stage = "preview"
        return state.record("PLANNED", plan=plan)
    if (
        batch.exit_code
        or len(batch.results) != 1
        or batch.results[0].episode_id != ep
        or batch.results[0].outcome != "COMPLETED"
    ):
        return state.record(
            "FAILED" if not batch.exit_code else batch.outcome,
            report=batch.model_dump(mode="json", by_alias=True),
        )
    row = batch.results[0]
    state.record(
        archive=row.archive_sha256,
        action=row.import_result.status if row.import_result else row.outcome,
    )
    if job.editorial:
        state.stage = "editorial"
        (selection,) = run_editorial(s, w, "apply", document=job.editorial, episode=ep)
        state.record(
            revision=selection.active_revision,
            changed=selection.changed,
            selection=selection.selection_id,
        )
    state.stage = "discovery"
    report = status_batch(s, w, episodes=(ep,))
    (observed,) = report.results
    ready = observed.readiness
    if observed.outcome == "WAITING":
        return state.record(
            "WAITING", message="Supply one recording in studio/narrations"
        )
    if (
        not ready
        or not ready.export
        or len(ready.candidates) != 1
        or not ready.candidates[0].audio_sha256
        or report.outcome == "FAILED"
    ):
        return state.record(
            report.outcome if report.exit_code else "REVIEW",
            report=report.model_dump(mode="json", by_alias=True),
        )
    sha = ready.candidates[0].audio_sha256
    export = ready.export
    state.record(
        audio=sha,
        script=export.export_sha256,
        export=export_id(export),
        prior=ready.association.association_id if ready.association else None,
    )
    state.stage = "associate"
    if (
        job.audio_sha256
        and sha != job.audio_sha256
        or job.script_sha256
        and job.script_sha256 != export.export_sha256
    ):
        return state.record(
            "CONFLICT", message="Recording or canonical text differs from selection"
        )
    if ready.association_status != "CURRENT" or job.supersede:
        if not (job.operator and job.audio_sha256 and job.script_sha256):
            return state.record(
                "REVIEW",
                message=(
                    "Confirm --operator, --audio-sha256 and --script-sha256. "
                    "Replacement needs --supersede."
                ),
            )
        intent = Confirmation(
            episode_id=ep,
            operator_id=job.operator,
            export_id=export_id(export),
            audio_sha256=job.audio_sha256,
            supersede=job.supersede,
        )
        report = status_batch(s, w, confirmation=intent)
    if report.exit_code:
        return state.record(
            report.outcome, report=report.model_dump(mode="json", by_alias=True)
        )
    link, _ = _current(s, w / ep)
    receipt.require(link.export == export and link.audio_sha256 == sha)
    state.record(association=link.association_id)
    stages: tuple[Stage, ...] = ("prepare", "transcribe", "align", "review", "timeline")
    reviewed = None
    for stage in stages:
        state.stage = "av." + stage
        reuse = (
            (job.review_root, job.review_sha256)
            if stage == "review" and job.review_root and job.review_sha256
            else None
        )
        value, hit = execute(
            stage, s, w, ep, authorized=job.authorized, target=job.lufs, reuse=reuse
        )
        receipt.require(value.association_id == link.association_id)
        if isinstance(value, Effective) and value.status != "MATCHED":
            return state.record(
                "REVIEW",
                message="Inspect av review and resolve each blocked issue",
                issues=[
                    x.model_dump(mode="json", by_alias=True)
                    for x in value.groups
                    if x.state == "BLOCKED"
                ],
            )
        if isinstance(value, Timeline) and value.status != "RESOLVED":
            return state.record("REVIEW", message=value.reason)
        if isinstance(value, Effective):
            reviewed = value
            state.record(
                sha256=receipt.digest(value),
                derived=[
                    {"issue": g.issue, "from": g.decision.source_review}
                    for g in value.groups
                    if isinstance(g.decision, Derived)
                ],
            )
        else:
            state.record(sha256=receipt.digest(value), reused=hit)
    assert isinstance(value, Timeline) and state.folder
    if config:
        assert reviewed
        with fs.writer(w, ep):
            receipt.require(_current(s, w / ep)[0] == link)
        return cinematic.render(job, state, config, reviewed, value)
    state.stage = "runtime"
    key = fingerprint(
        [
            REV,
            receipt.digest(value),
            *[
                checksum(job.tools / n)
                for n in ("planner.py", "contract.py", "cronos.json")
            ],
        ]
    )
    video = runtime(job, state.folder, key)
    state.record(runtime=str(video))
    state.stage = "materialize"
    meta = materialize(video, s, w, ep, job.lufs, job.tools)
    receipt.require(meta["timeline"] == receipt.digest(value))
    state.record(snapshot=meta["fingerprint"], reused=meta["reused"])
    state.stage = "render"
    with fs.writer(w, ep):
        receipt.require(_current(s, w / ep)[0] == link)
        result = run_engine(
            video,
            ep,
            job.concurrency,
            True,
            False,
            seed=previous_cache(video, ep, value.wav_sha256),
        )
    receipt.require(result["fingerprint"] == meta["fingerprint"])
    state.record(report=result["report"])
    state.stage = "verify"
    receipt.require(_current(s, w / ep)[0] == link)
    return state.record(
        "COMPLETED",
        movie=result["movie"],
        sha256=result["report"]["final"]["artifactSha256"],
        frames=value.total_frames,
    )


def produce(job: Job) -> Data:
    """Reconcile from verified service artifacts under a cooperative run lock."""
    state = Progress(job.episode)
    try:
        TypeAdapter(Identifier).validate_python(job.episode)
        if job.lufs is not None:
            TypeAdapter(Target).validate_python(job.lufs)
        if not 1 <= job.concurrency <= 4:
            raise ValueError("Invalid concurrency")
        if job.dry_run:
            return _run(job, state)
        if not job.authorized:
            return state.record(
                "FAILED", message="Confirm experimental rights with --authorized"
            )
        if bool(job.review_root) != bool(job.review_sha256):
            return state.record("FAILED", message="Supply both review root and digest")
        for sha in (job.review_sha256, job.audio_sha256, job.script_sha256):
            if sha is not None:
                TypeAdapter(Sha256).validate_python(sha)
        for identity in (job.operator, job.supersede):
            if identity is not None:
                TypeAdapter(Identifier).validate_python(identity)
        runs = job.runs.absolute()
        protected = [job.studio, job.preview.root, job.engine, job.tools]
        if job.review_root:
            protected.append(job.review_root)
        for path in protected:
            if runs.is_relative_to(path.resolve()) or path.resolve().is_relative_to(
                runs
            ):
                return state.record("FAILED", message="Use a separate runs directory")
        with fs.directory(runs) as base, fs.directory(job.studio) as studio:
            fs.trusted(os.fstat(base), folder=True)
            fs.require_local(base)
            fcntl.flock(studio, fcntl.LOCK_EX | fcntl.LOCK_NB)
            folder = fs.control(runs, job.episode)
            with fs.directory(folder) as fd:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                state.folder = folder
                try:
                    return _run(job, state)
                except (Conflict, Stale, fs.Busy) as exc:
                    return state.record(
                        "CONFLICT",
                        message=f"{type(exc).__name__}. " + _hint(state.stage),
                    )
                except (
                    StorageError,
                    OSError,
                    ValueError,
                    MappingError,
                    InputError,
                    subprocess.SubprocessError,
                    KeyError,
                ) as exc:
                    return state.record(
                        "FAILED", message=f"{type(exc).__name__}. " + _hint(state.stage)
                    )
    except BlockingIOError:
        return state.record(
            "CONFLICT", message="Production busy. Retry after the active job."
        )
    except (
        StorageError,
        OSError,
        ValueError,
        MappingError,
        InputError,
        subprocess.SubprocessError,
        KeyError,
    ) as exc:
        state.folder = None
        return state.record(
            "FAILED",
            message=(
                f"{state.stage}: {type(exc).__name__}. "
                "Verify inputs, review pin and isolated runtime before retry."
            ),
        )


def _hint(stage: str) -> str:
    if stage.startswith("cinematic"):
        return "Check tools, original assets, guide pins and review identity."
    if stage == "av.review":
        return "Check source review SHA-256 and workspace. Omit both for manual review."
    if stage == "av.transcribe":
        return "Check offline video-tools environment and small model, then retry."
    if stage == "runtime":
        return "Check Node 24 on PATH, pinned Video Engine, dependencies and disk."
    if stage in {"render", "verify", "materialize"}:
        return "Check runtime and output integrity. Preserve conflicts in place."
    return "Verify the selected files and workspace integrity, then retry."
