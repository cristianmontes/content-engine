"""Materialize a verified, immutable snapshot for Video Engine 0.3.0."""

import json
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter

from ..creative_packages import receipt
from ..creative_packages.contracts import Storyboard
from ..creative_packages.mapping import Identifiers
from ..creative_packages.normalization import fingerprint
from ..domain.common import Identifier
from ..storage import linux as fs
from ..storage.workspace import read_editorial, read_manifest
from .alignment import _TOKEN, timeline
from .models import Binding, Timeline
from .review import Effective
from .service import _current, execute
from .transcription import checksum

type Data = dict[str, Any]
REV = "83835c4565da5d318191710eb4375bfeac89d1d2"


def camera(direction: str, previous: str) -> tuple[str, bool]:
    """Prefer explicit stillness. Approximate vertical detail moves with push-ins."""
    text = direction.strip().casefold()
    for prefix, preset in (
        ("fijo", "static"),
        ("static", "static"),
        ("acercamiento", "zoom-in"),
        ("zoom-in", "zoom-in"),
        ("alejamiento", "zoom-out"),
        ("zoom-out", "zoom-out"),
        ("pan", "pan"),
    ):
        if text.startswith(prefix):
            return preset, False
    if text.startswith("descenso") and previous != "zoom-in":
        return "zoom-in", True
    return "static", True


def caption_units(review: Effective) -> list[list[Data]]:
    """One visible token per acoustic group, retaining editorial punctuation."""
    if review.status != "MATCHED":
        raise ValueError("Alignment requires review")
    result: list[list[Data]] = []
    groups = iter(review.groups)
    cursor = 0
    for scene in review.scenes:
        words = scene.text.split()
        units: list[Data] = []
        pos = 0
        while pos < len(words):
            group = next(groups, None)
            if not group or group.state == "BLOCKED":
                raise ValueError("Incomplete alignment")
            refs = [e for e in group.edits if e.canonical_index is not None]
            heard = [e.heard for e in group.edits if e.heard]
            count = len(refs)
            if (
                not count
                or not heard
                or pos + count > len(words)
                or any(
                    e.scene_id != scene.scene_id
                    or e.segment_id != scene.segment_id
                    or e.canonical_index != cursor + j
                    or not e.canonical_word
                    or _TOKEN.findall(unicodedata.normalize("NFC", words[pos + j]))
                    != [e.canonical_word]
                    for j, e in enumerate(refs)
                )
            ):
                raise ValueError("Cannot safely map canonical tokens")
            units.append(
                dict(
                    text=" ".join(words[pos : pos + count]),
                    start_ms=round(heard[0].start * 1000),
                    end_ms=round(heard[-1].end * 1000),
                )
            )
            cursor += count
            pos += count
        result.append(units)
    if next(groups, None) is not None:
        raise ValueError("Extra acoustic group")
    return result


# Use the existing planner only for grouping. Disable episode-specific edits.
_PLANNER = """
import json,sys
sys.path.insert(0,sys.argv[1])
from planner import plan
cfg=json.load(open(sys.argv[1]+'/cronos.json'))
cfg.update(corrections={},groups=[],emphasis=[])
cfg['planning'].update(max_line_chars=18,max_words=6)
print(json.dumps([plan(source,cfg) for source in json.load(sys.stdin)]))
"""


def subtitles(
    review: Effective, samples: int, tools: Path
) -> tuple[Data, Data, dict[str, str]]:
    """Adapt legacy cue boundaries directly to semantic v1 without rewriting text."""
    units = caption_units(review)
    duration = round(samples / 48)
    sources = [
        dict(
            language="es",
            duration_ms=units[i + 1][0]["start_ms"] if i + 1 < len(units) else duration,
            words=words,
        )
        for i, words in enumerate(units)
    ]
    raw = subprocess.run(
        [sys.executable, "-I", "-B", "-c", _PLANNER, str(tools)],
        input=json.dumps(sources),
        text=True,
        capture_output=True,
        timeout=30,
        check=True,
    )
    cues: list[Data] = []
    breaks = []
    owners = {}
    index = 0
    for scene, expected, plan in zip(
        review.scenes, units, json.loads(raw.stdout), strict=True
    ):
        received = []
        for cue in plan["cues"]:
            cid = f"cue-{len(cues) + 1:04}"
            owners[cid] = scene.scene_id
            tokens: list[Data] = []
            for line in cue["lines"]:
                if tokens:
                    breaks.append(
                        dict(cueId=cid, afterWordId=tokens[-1]["id"], mode="required")
                    )
                for w in line:
                    received.append({k: w[k] for k in ("text", "start_ms", "end_ms")})
                    tokens.append(
                        dict(
                            id=f"word-{index:04}",
                            text=w["text"],
                            startMs=w["start_ms"],
                            endMs=w["end_ms"],
                            sourceIndex=index,
                            emphasis="none",
                        )
                    )
                    index += 1
            cues.append(
                dict(id=cid, startMs=cue["start_ms"], endMs=cue["end_ms"], words=tokens)
            )
        if received != expected:
            raise ValueError("Planner changed canonical units")
    doc = dict(
        schemaVersion=1,
        language="es",
        sourceDurationMs=duration,
        cues=cues,
        source=dict(
            narrationSha256=review.context.wav_sha256,
            transcriptSha256=review.context.transcript_sha256,
        ),
    )
    return doc, dict(schemaVersion=1, breaks=breaks), owners


def snapshot(folder: Path, review: Effective) -> tuple[Timeline, Path]:
    """Require an already published timeline and its exact effective review."""
    refs = {e.reference.sha256: e.reference for e in read_manifest(folder).entries}
    key = receipt.digest(review)
    if key not in refs or refs[key].kind != "review":
        raise ValueError("Run av timeline first")
    clocks = []
    for ref in refs.values():
        if ref.kind == "timeline":
            clock = receipt._document(folder, ref.relative_path, Timeline)
            if clock.alignment_sha256 == key and clock.fps == 30:
                clocks.append(clock)
    (clock,) = clocks
    wav = refs[review.context.wav_sha256]
    if (
        wav.kind != "pcm"
        or clock.status != "RESOLVED"
        or clock.association_id != review.association_id
    ):
        raise ValueError("Expected resolved PCM timing")
    binding = Binding.model_validate(
        clock.model_dump(include=set(Binding.model_fields))
    )
    if timeline(binding, review, wav.sha256, clock.samples) != clock:
        raise ValueError("Timing evidence changed")
    return clock, folder / wav.relative_path


def write(path: Path, value: object) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf8",
    )


def inventory(folder: Path) -> dict[str, str]:
    files = {}
    for path in folder.rglob("*"):
        if path.is_symlink() or not (path.is_file() or path.is_dir()):
            raise ValueError("Unsafe episode entry")
        if path.is_file() and path != folder / "provenance.json":
            files[path.relative_to(folder).as_posix()] = checksum(path)
    return files


def build(
    dest: Path,
    folder: Path,
    review: Effective,
    style: Path,
    tools: Path,
    revision: str = REV,
    evidence: Path | None = None,
) -> Data:
    clock, wav = snapshot(evidence or folder, review)
    _, brief, _ = read_editorial(folder)
    source = folder / "artifacts/source"
    board = Storyboard.model_validate_json((source / "storyboard.json").read_bytes())
    originals = {
        ref.relative_path: ref.sha256 for ref in receipt.verify_import(folder).originals
    }
    ids = Identifiers()
    scenes = []
    ranges = []
    previous = ""
    for scene, span in zip(board.scenes, clock.scenes, strict=True):
        if ids.assign("scene", scene.scene_id) != span.scene_id:
            raise ValueError("Storyboard order differs")
        direction = scene.suggested_camera_motion
        preset, fallback = camera(direction, previous)
        previous = preset
        image = span.scene_id + ".png"
        shutil.copyfile(source / scene.image_path, dest / image)
        if checksum(dest / image) != originals["artifacts/source/" + scene.image_path]:
            raise ValueError("Scene image differs from import receipt")
        frames = span.end_frame - span.start_frame
        scenes.append(
            dict(
                id=span.scene_id,
                image=image,
                camera=preset,
                durationSeconds=frames / clock.fps,
            )
        )
        ranges.append(
            dict(
                id=span.scene_id,
                start=span.start_frame,
                end=span.end_frame,
                direction=direction,
                camera=preset,
                fallback=fallback,
            )
        )
    shutil.copyfile(wav, dest / "narration.wav")
    sub = dest / "subtitles"
    sub.mkdir()
    doc, hints, owners = subtitles(review, clock.samples, tools)
    write(sub / "document.json", doc)
    write(sub / "layout-hints.json", hints)
    shutil.copyfile(style, sub / "cinematic.json")
    write(
        dest / "episode.json",
        dict(
            id=folder.name,
            title=brief.topic,
            video=dict(width=1080, height=1920, fps=30),
            scenes=scenes,
            audio=dict(narration="narration.wav", narrationVolume=1),
            subtitles=dict(
                enabled=True,
                document="subtitles/document.json",
                style="subtitles/cinematic.json",
                layoutHints="subtitles/layout-hints.json",
            ),
        ),
    )
    data: Data = dict(
        version=1,
        engine=revision,
        context=review.context.model_dump(by_alias=True),
        episode=folder.name,
        review=receipt.digest(review),
        timeline=receipt.digest(clock),
        frames=clock.total_frames,
        ranges=ranges,
        cueScenes=owners,
        files=inventory(dest),
        planner={
            n: checksum(tools / n) for n in ("planner.py", "contract.py", "cronos.json")
        },
    )
    if data["files"]["narration.wav"] != review.context.wav_sha256:
        raise ValueError("Narration changed")
    data["fingerprint"] = fingerprint(data)
    write(dest / "provenance.json", data)
    return data


def location(runtime: Path, episode: str, revision: str = REV) -> Path:
    TypeAdapter(Identifier).validate_python(episode)
    if not runtime.is_absolute() or runtime.resolve() != runtime:
        raise ValueError("Use a real absolute runtime")
    base = runtime / "public/episodes"
    if (
        base.resolve() != base
        or (runtime / ".content-engine-runtime").is_symlink()
        or (runtime / ".content-engine-runtime").read_text().strip() != revision
    ):
        raise ValueError("Expected isolated Video Engine runtime")
    return base / episode


def materialize(
    runtime: Path,
    studio: Path,
    root: Path,
    episode: str,
    target: float | None,
    tools: Path,
    *,
    revision: str = REV,
    historical: tuple[Path, Effective] | None = None,
    expected_review: str | None = None,
) -> Data:
    """Build privately and publish once. Exact snapshots can be reused."""
    dest = location(runtime, episode, revision)
    for path in (studio.resolve(), root.resolve(), tools.resolve()):
        if path.is_relative_to(runtime) or runtime.is_relative_to(path):
            raise ValueError("Runtime must be isolated")
    review, _ = execute("review", studio, root, episode, authorized=True, target=target)
    if not isinstance(review, Effective) or review.status != "MATCHED":
        raise ValueError("Review required")
    if expected_review and receipt.digest(review) != expected_review:
        raise ValueError("Review changed")
    with (
        fs.writer(root.absolute(), episode),
        fs.directory(dest.parent) as fd,
        tempfile.TemporaryDirectory(dir=runtime) as tmp,
    ):
        folder = root.absolute() / episode

        def guard() -> None:
            link, _ = _current(studio.absolute(), folder)
            if (
                link.association_id != review.association_id
                or link.export.export_sha256 != review.context.export_sha256
            ):
                raise ValueError("Selection changed")

        guard()
        data = build(
            Path(tmp),
            folder,
            historical[1] if historical else review,
            runtime / "cinematic.json",
            tools,
            revision,
            historical[0] if historical else None,
        )
        guard()
        if dest.is_symlink() or (dest / "provenance.json").is_symlink():
            raise ValueError("Unsafe destination")
        if dest.exists():
            if (
                inventory(dest) != data["files"]
                or (dest / "provenance.json").read_bytes()
                != (Path(tmp) / "provenance.json").read_bytes()
            ):
                raise ValueError("Episode differs. Use a fresh runtime")
            return dict(reused=True, **data)
        with fs.directory(runtime) as parent:
            fs.rename_exclusive(parent, Path(tmp).name, fd, episode)
        return dict(reused=False, **data)
