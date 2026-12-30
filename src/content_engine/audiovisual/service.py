"""One explicit stage per invocation under the existing episode writer."""

import shutil
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

from pydantic import TypeAdapter

from ..batch_status import _evidence, export_id
from ..creative_packages import receipt
from ..creative_packages.boundaries import workspace_boundary
from ..creative_packages.contracts import Storyboard
from ..creative_packages.mapping import Identifiers
from ..creative_packages.normalization import fingerprint
from ..creative_packages.transaction import source
from ..domain import ArtifactReference, ScriptDocument
from ..domain.common import Identifier
from ..editorial_history import Evidence
from ..narration_export import _aliases, _check_directory, describe, qualify_studio
from ..narration_intake import inventory, observe
from ..readiness import NarrationAssociation
from ..storage import linux as fs
from ..storage.artifacts import _register
from ..storage.paths import MAX_IMPORT_DOCUMENT, StorageError, canonical_json
from ..storage.workspace import read_manifest
from . import audio, equivalence, review, transcription
from .alignment import align, timeline
from .models import (
    Alignment,
    Binding,
    PreparedAudio,
    SceneText,
    Target,
    Timeline,
    Transcript,
)

type Stage = Literal["prepare", "transcribe", "align", "timeline", "review", "resolve"]
type Result = PreparedAudio | Transcript | Alignment | Timeline | review.Effective


class Stale(StorageError):
    """Current evidence does not authorize reuse."""


def _current(studio: Path, folder: Path) -> tuple[NarrationAssociation, Path]:
    verified = receipt.verify_import(folder)
    export, link = _evidence(studio, folder, verified)
    if not link or export != link.export or export.language.split("-")[0] != "es":
        raise Stale("Missing or stale Spanish export")
    drop = studio / "narrations"
    with fs.directory(studio) as base, fs.directory(drop) as fd:
        _aliases(base, "narrations")
        _check_directory(base, fd)
        names = inventory(fd, {folder.name}, []).get(folder.name, [])
        if len(names) != 1:
            raise Stale("Expected exactly one recording")
        item = observe(fd, folder.name, names[0], False)
        fs.bound(drop, fd)
        if (
            item.status != "UNVERIFIED"
            or item.audio_sha256 != link.audio_sha256
            or item.size_bytes != link.audio_bytes
        ):
            raise Stale("Recording changed")
        return link, drop / names[0]


def _scenes(folder: Path, ref: ArtifactReference) -> tuple[SceneText, ...]:
    entries = {e.reference.artifact_id: e for e in read_manifest(folder).entries}
    script = receipt._document(folder, ref.relative_path, ScriptDocument)
    board = Storyboard.model_validate_json(
        (folder / "artifacts/source/storyboard.json").read_bytes()
    )
    inputs = entries[ref.artifact_id].input_ids
    durations = [s.suggested_duration_seconds for s in board.scenes]
    if ref.artifact_id != receipt.verify_import(folder).receipt.script_id:
        evidence = receipt._document(
            folder, entries[inputs[1]].reference.relative_path, Evidence
        )
        durations = [s.suggested_duration_seconds for s in evidence.revision.segments]
    ids = Identifiers()
    scenes = []
    for seg, scene, duration in zip(
        script.segments, board.scenes, durations, strict=True
    ):
        if (
            len(scene.script_segment_ids) != 1
            or ids.assign("segment", scene.script_segment_ids[0]) != seg.segment_id
        ):
            raise ValueError("Unresolved scene mapping")
        scenes.append(
            SceneText(
                segment_id=seg.segment_id,
                scene_id=ids.assign("scene", scene.scene_id),
                text=seg.text,
                provisional_seconds=float(duration),
            )
        )
    return tuple(scenes)


def _binary(
    folder: Path, path: Path, kind: str, key: str, parent: str
) -> ArtifactReference:
    name = f"{kind}-{key}"
    media = {
        ".wav": "audio/wav",
        ".mp3": "audio/mpeg",
        ".flac": "audio/flac",
        ".m4a": "audio/mp4",
    }
    ref = ArtifactReference(
        schema_version="1.0",
        artifact_id=name,
        kind=kind,
        relative_path=f"artifacts/av/{name}{path.suffix}",
        sha256=transcription.checksum(path),
        size_bytes=path.stat().st_size,
        media_type=media[path.suffix],
    )
    for entry in read_manifest(folder).entries:
        if entry.reference.artifact_id == name:
            receipt.require(entry.reference == ref and entry.input_ids == (parent,))
            return ref
    return _register(
        folder.parent,
        folder.name,
        path,
        expected=ref,
        artifact_id=name,
        kind=kind,
        destination=ref.relative_path,
        media_type=ref.media_type,
        input_ids=(parent,),
    )


def _pipeline(
    stage: Stage,
    folder: Path,
    work: Path,
    link: NarrationAssociation,
    path: Path,
    guard: Callable[[], None],
    target: float | None,
    fps: int,
    timeout: int,
    request: review.Request | None,
    reuse: tuple[Path, str] | None = None,
) -> tuple[Result, bool]:
    script = link.export.script
    entries = {e.reference.artifact_id: e for e in read_manifest(folder).entries}

    def cache_key(name: Stage, settings: list[object]) -> str:
        return fingerprint([name, "v1", receipt.digest(link), settings])

    def document[T: Binding](
        name: Stage,
        model: type[T],
        settings: list[object],
        parents: tuple[str, ...],
        build: Callable[[Binding], T],
    ) -> tuple[T, bool]:
        key = cache_key(name, settings)
        binding = Binding(
            schema_version="1.0",
            episode_id=folder.name,
            association_id=link.association_id,
            source_sha256=link.audio_sha256,
            script_sha256=script.sha256,
            cache_key=key,
        )
        # Listing and deciding never publish a derived report. Timeline pins it.
        if name == "review" and stage in ("review", "resolve"):
            return build(binding), False
        artifact = f"{name}-{key}"
        relative = f"artifacts/av/{artifact}.json"
        entry = entries.get(artifact)
        if entry:
            receipt.require(
                entry.input_ids == parents
                and entry.reference.relative_path == relative
                and entry.reference.kind == name
            )
            cached = receipt._document(folder, relative, model)
            receipt.require(
                all(getattr(cached, k) == v for k, v in binding.model_dump().items())
            )
            if name == "review":
                receipt.require(cached == build(binding))
            return cached, True
        if stage != name and not (stage == "timeline" and name == "review"):
            raise Stale(f"Run {name} first")
        value = build(binding)
        guard()
        if len(canonical_json(value)) > MAX_IMPORT_DOCUMENT:
            raise StorageError("Report exceeds workspace limit")
        _register(
            folder.parent,
            folder.name,
            value,
            artifact_id=artifact,
            kind=name,
            destination=relative,
            media_type="application/json",
            input_ids=parents,
        )
        return value, False

    versions = audio.version("ffmpeg"), audio.version("ffprobe")
    ext = path.suffix.lower()
    source_key = fingerprint([receipt.digest(link), ext])
    settings: list[object] = [target, ext, *versions]
    audio_key = cache_key("prepare", settings)

    def decode(binding: Binding) -> PreparedAudio:
        copy = work / ("input" + ext)
        with source(path) as src, copy.open("xb") as dst:
            shutil.copyfileobj(src, dst)
        receipt.require(transcription.checksum(copy) == link.audio_sha256)
        wav = work / "managed.wav"
        original, output, samples, gain = audio.prepare(copy, wav, target)
        guard()
        raw = _binary(folder, copy, "recording", source_key, link.association_id)
        pcm = _binary(folder, wav, "pcm", binding.cache_key, raw.artifact_id)
        return PreparedAudio(
            **binding.model_dump(),
            source=raw,
            wav=pcm,
            original=original,
            output=output,
            samples=samples,
            gain_db=gain,
            target_lufs=target,
            ffmpeg=versions[0],
            ffprobe=versions[1],
        )

    prepared, reused = document(
        "prepare", PreparedAudio, settings, ("pcm-" + audio_key,), decode
    )
    if reused:
        receipt.require(
            prepared.target_lufs == target
            and (prepared.ffmpeg, prepared.ffprobe) == versions
        )
        for ref, expected, parent in (
            (prepared.source, "recording-" + source_key, link.association_id),
            (prepared.wav, "pcm-" + audio_key, prepared.source.artifact_id),
        ):
            receipt.require(
                ref.artifact_id == expected
                and expected in entries
                and entries[expected].reference == ref
                and entries[expected].input_ids == (parent,)
            )
    if stage == "prepare":
        return prepared, reused
    deps = transcription.dependencies()
    python, tool, model, mh, th, rh = deps

    def recognize(binding: Binding) -> Transcript:
        result = transcription.transcribe(
            folder / prepared.wav.relative_path,
            work,
            prepared.output.duration,
            timeout,
            python,
            tool,
            model,
        )
        receipt.require(deps == transcription.dependencies())
        return Transcript(
            **binding.model_dump(),
            wav_sha256=prepared.wav.sha256,
            model="small",
            device="cpu",
            compute_type="int8",
            model_sha256=mh,
            tool_sha256=th,
            runtime_sha256=rh,
            result=result,
        )

    transcript, reused = document(
        "transcribe",
        Transcript,
        [receipt.digest(prepared), mh, th, rh],
        ("prepare-" + audio_key,),
        recognize,
    )
    receipt.require(
        transcript.wav_sha256 == prepared.wav.sha256
        and (transcript.model_sha256, transcript.tool_sha256, transcript.runtime_sha256)
        == (mh, th, rh)
    )
    if stage == "transcribe":
        return transcript, reused
    aligned, reused = document(
        "align",
        Alignment,
        [receipt.digest(transcript)],
        ("transcribe-" + transcript.cache_key, script.artifact_id),
        lambda b: align(b, _scenes(folder, script), transcript),
    )
    receipt.require(aligned.transcript_sha256 == receipt.digest(transcript))
    if stage == "align":
        return aligned, reused
    raw_id = "align-" + aligned.cache_key
    context = review.Context(
        episode_id=folder.name,
        export_id=export_id(link.export),
        export_sha256=link.export.export_sha256,
        wav_sha256=prepared.wav.sha256,
        transcript_sha256=receipt.digest(transcript),
        alignment_sha256=receipt.digest(aligned),
    )
    key = equivalence.evidence(
        prepared,
        transcript,
        aligned,
        context,
        receipt._document(folder, script.relative_path, ScriptDocument),
    )
    history: list[review.Decision] = []
    parents = [raw_id]
    for entry in entries.values():
        ref = entry.reference
        if ref.kind not in ("alignment-decision", "derived-decision"):
            continue
        item: review.Decision
        if ref.kind == "derived-decision":
            item = receipt._document(folder, ref.relative_path, review.Derived)
        else:
            item = receipt._document(folder, ref.relative_path, review.Decision)
        identity = ref.kind + "-" + item.request.issue
        receipt.require(
            ref.artifact_id == identity
            and ref.relative_path == f"artifacts/av/{identity}.json"
        )
        if (
            item.context.alignment_sha256 == context.alignment_sha256
            or raw_id in entry.input_ids
        ):
            receipt.require(entry.input_ids == (raw_id,))
            if isinstance(item, review.Derived):
                receipt.require(
                    item.evidence_sha256 == key
                    and item.original.edits == item.edits
                    and item.recorded_at == item.original.recorded_at
                    and item.request
                    == item.original.request.model_copy(
                        update={"issue": item.request.issue}
                    )
                )
            history.append(item)
            parents.append(identity)
    groups, new = review.resolve(
        context, review.classify(aligned, context), tuple(history), request
    )
    if reuse and any(
        isinstance(d, review.Derived) and d.source_review != reuse[1] for d in history
    ):
        raise review.Conflict("Different source review already registered")
    if reuse and stage == "review" and any(g.state == "BLOCKED" for g in groups):
        origin, pin = reuse
        source_review, source_key = _original(origin / folder.name, pin)
        candidates = equivalence.derive(
            source_review, source_key, key, context, review.classify(aligned, context)
        )
        if candidates:
            # Check the whole set before publishing even the first projection.
            for previous in history:
                if previous not in candidates:
                    raise review.Conflict("Conflicting evidence")
            groups, _ = review.resolve(
                context, review.classify(aligned, context), candidates, None
            )
            for candidate in candidates:
                if candidate in history:
                    continue
                guard()
                identity = "derived-decision-" + candidate.request.issue
                _register(
                    folder.parent,
                    folder.name,
                    candidate,
                    artifact_id=identity,
                    kind="derived-decision",
                    destination=f"artifacts/av/{identity}.json",
                    media_type="application/json",
                    input_ids=(raw_id,),
                )
                parents.append(identity)
                history.append(candidate)
    if new:
        guard()
        identity = "alignment-decision-" + new.request.issue
        _register(
            folder.parent,
            folder.name,
            new,
            artifact_id=identity,
            kind="alignment-decision",
            destination=f"artifacts/av/{identity}.json",
            media_type="application/json",
            input_ids=(raw_id,),
        )
        parents.append(identity)
        history.append(new)
    settings = [context.model_dump(), *[receipt.digest(x) for x in history]]

    def build_review(binding: Binding) -> review.Effective:
        return review.effective(binding, aligned, context, groups)

    effective, _ = document(
        "review", review.Effective, settings, tuple(parents), build_review
    )
    if stage in ("review", "resolve"):
        return effective, new is None
    clock, reused = document(
        "timeline",
        Timeline,
        [receipt.digest(effective), fps],
        ("review-" + effective.cache_key,),
        lambda b: timeline(b, effective, prepared.wav.sha256, prepared.samples, fps),
    )
    receipt.require(
        clock.alignment_sha256 == receipt.digest(effective)
        and clock.samples == prepared.samples
        and clock.wav_sha256 == prepared.wav.sha256
        and clock.fps == fps
    )
    return clock, reused


def execute(
    stage: Stage,
    studio: Path,
    root: Path,
    episode: str,
    *,
    authorized: bool,
    target: float | None = None,
    fps: int = 30,
    timeout: int = 600,
    request: review.Request | None = None,
    reuse: tuple[Path, str] | None = None,
) -> tuple[Result, bool]:
    """Require permission and validate the active chain even on cache hits."""
    if (stage == "resolve") != (request is not None):
        raise ValueError("Invalid review options")
    if not authorized or not 1 <= fps <= 240 or timeout <= 0:
        raise ValueError("Authorization or settings missing")
    TypeAdapter(Identifier).validate_python(episode)
    if target is not None:
        target = TypeAdapter(Target).validate_python(target)
    studio, root = studio.absolute(), root.absolute()
    folder = root / episode
    qualify_studio(studio)
    with (
        workspace_boundary(
            root,
            inbox=studio / "inbox",
            transport_root=studio,
            profile=None,
            policy=None,
        ) as boundary,
        fs.writer(root, episode),
        fs.directory(folder) as fd,
    ):
        receipt.require(fs.mount_id(fd) == fs.mount_id(boundary.fd))
        link, path = _current(studio, folder)

        def guard() -> None:
            boundary.check_anchor()
            fs.bound(folder, fd)
            if _current(studio, folder) != (link, path):
                raise Stale("Recording or export changed")

        with TemporaryDirectory(dir=fs.control(root, ".av")) as temp:
            result = _pipeline(
                stage,
                folder,
                Path(temp),
                link,
                path,
                guard,
                target,
                fps,
                timeout,
                request,
                reuse,
            )
            guard()
            return result


def _original(folder: Path, pin: str) -> tuple[review.Effective, str]:
    """Replay only registered, hash-pinned historical evidence without writing."""
    verified = receipt.verify_import(folder)
    entries = read_manifest(folder).entries

    def load[T: Binding](kind: str, sha: str, model: type[T]) -> T:
        (ref,) = (
            e.reference
            for e in entries
            if e.reference.kind == kind and e.reference.sha256 == sha
        )
        value = receipt._document(folder, ref.relative_path, model)
        receipt.require(
            receipt.digest(value) == sha
            and ref.artifact_id == kind + "-" + value.cache_key
        )
        return value

    report = load("review", pin, review.Effective)
    raw = load("align", report.context.alignment_sha256, Alignment)
    tr = load("transcribe", report.context.transcript_sha256, Transcript)
    (entry,) = (
        e for e in entries if e.reference.artifact_id == "transcribe-" + tr.cache_key
    )
    (parent,) = entry.input_ids
    (ref,) = (e.reference for e in entries if e.reference.artifact_id == parent)
    prepared = load("prepare", ref.sha256, PreparedAudio)
    (assoc,) = (
        e.reference
        for e in entries
        if e.reference.kind == "narration-association"
        and e.reference.artifact_id == report.association_id
    )
    link = receipt._document(folder, assoc.relative_path, NarrationAssociation)
    receipt.require(
        link.association_id == report.association_id
        and link.audio_sha256 == prepared.source.sha256
        and prepared.wav.sha256 == report.context.wav_sha256
    )

    script = receipt._document(folder, link.export.script.relative_path, ScriptDocument)
    receipt.require(
        receipt.digest(script) == link.export.script.sha256
        and describe(verified, link.export.script, script)[0] == link.export
    )

    def readonly() -> None:
        raise Stale("Read-only review origin")

    rebuilt, _ = _pipeline(
        "review",
        folder,
        folder,
        link,
        folder / prepared.source.relative_path,
        readonly,
        prepared.target_lufs,
        30,
        600,
        None,
    )
    receipt.require(
        rebuilt == report
        and align(
            Binding.model_validate(raw.model_dump(include=set(Binding.model_fields))),
            _scenes(folder, link.export.script),
            tr,
        )
        == raw
    )
    return report, equivalence.evidence(
        prepared,
        tr,
        raw,
        report.context,
        script,
    )
