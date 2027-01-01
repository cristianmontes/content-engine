"""CE-only semantic projections. VE still owns rendered object identities."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from ..creative_packages import receipt
from ..creative_packages.contracts import Storyboard
from ..creative_packages.mapping import Identifiers
from ..creative_packages.normalization import fingerprint
from ..domain.common import Contract, Identifier, Record, Sha256
from .direction import ExecutionPlan, Unit
from .resolver import Review

type Pose = tuple[Annotated[float, Field(ge=1, le=1.6)], float, float]
type Point = tuple[Unit, Unit]


class Depth(Record):
    start: Pose
    end: Pose
    region: tuple[Point, ...] = Field(min_length=3, max_length=80)
    feather: float = Field(ge=0.04, le=0.4)

    @model_validator(mode="after")
    def region_area(self) -> Self:
        pts = self.region
        area = abs(
            sum(
                x * v - y * u
                for (x, y), (u, v) in zip(pts, pts[1:] + pts[:1], strict=True)
            )
        )
        if not 0.0001 < area < 2:
            raise ValueError("Empty or full depth mask")
        return self


class Track(Record):
    scene_id: Identifier
    start: Pose
    end: Pose
    easing: Literal["linear", "smoothstep", "quadratic"]
    depth: Depth | None = None

    @model_validator(mode="after")
    def covered(self) -> Self:
        for name in ("start", "end"):
            pose = getattr(self, name)
            if self.depth:
                near = getattr(self.depth, name)
                if any(
                    abs(a - b) > limit + 1e-10
                    for a, b, limit in zip(near, pose, (0.15, 0.05, 0.05), strict=True)
                ):
                    raise ValueError("Excessive depth displacement")
            for s, x, y in [pose] + ([getattr(self.depth, name)] if self.depth else []):
                if 2 * max(abs(x), abs(y)) > s - 1 + 1e-9:
                    raise ValueError("Uncovered edge")
        return self


class CameraGuide(Record):
    version: Literal[1]
    plan_sha256: Sha256
    tracks: tuple[Track, ...] = Field(min_length=1)


class BreakGuide(Record):
    version: Literal[1]
    plan_sha256: Sha256
    before_words: tuple[Annotated[int, Field(ge=0)], ...]


class Image(Record):
    sha256: Sha256
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    protected: tuple[Unit, Unit, Unit, Unit] | None = None

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.protected:
            a, b, c, d = self.protected
            if a >= c or b >= d:
                raise ValueError("Invalid protected region")
        return self


def images(folder: Path, verified: receipt.Verified) -> dict[str, Image]:
    """Read dimensions only from verified original PNGs."""
    board = Storyboard.model_validate_json(
        (folder / "artifacts/source/storyboard.json").read_bytes()
    )
    refs = {x.relative_path: x.sha256 for x in verified.originals}
    ids = Identifiers()
    result = {}
    for scene in board.scenes:
        rel = "artifacts/source/" + scene.image_path
        with (folder / rel).open("rb") as f:
            header = f.read(24)
        receipt.require(header[:8] == b"\x89PNG\r\n\x1a\n" and header[12:16] == b"IHDR")
        result[ids.assign("scene", scene.scene_id)] = Image(
            sha256=refs[rel],
            width=int.from_bytes(header[16:20]),
            height=int.from_bytes(header[20:24]),
        )
    return result


def key(domain: str, *values: object) -> str:
    """Use existing canonical serialization with a versioned namespace."""
    return fingerprint(["ce.direction", 1, domain, *values])


class Dependencies(Record):
    geometry: dict[Identifier, Sha256]
    camera: dict[Identifier, Sha256]
    timing: Sha256
    transitions: dict[Identifier, Sha256]
    title: Sha256
    subtitles: Sha256
    layout: Sha256
    typography: Sha256
    narration: Sha256
    music: Sha256
    effects: Sha256
    mix: Sha256
    export: Sha256
    sources: Sha256


class Runtime(Record):
    motion: Sha256
    text: Sha256
    dsp: Sha256
    mux: Sha256


def project(
    p: ExecutionPlan,
    pictures: dict[str, Image],
    camera: CameraGuide,
    breaks: BreakGuide,
    evidence: str,
    fonts: str,
    runtime: Runtime,
) -> Dependencies:
    """Validate binding and project effective inputs without registration IDs."""
    # Fail closed when a producer adds a field without a projection decision.
    known = set(
        """schema_version episode_id direction_sha256 sound_sha256
        export_sha256 alignment_sha256 timeline_sha256 wav_sha256 fps sample_rate
        base_frames presentation_frames samples_per_channel profile shots title
        shared_intervals captions transitions assets events music_break status
        findings""".split()
    )
    if set(type(p).model_fields) != known:
        raise Review("Unsupported execution-plan dependencies")
    ids = [s.scene_id for s in p.shots]
    if (
        p.status != "RESOLVED"
        or camera.plan_sha256 != receipt.digest(p)
        or breaks.plan_sha256 != camera.plan_sha256
    ):
        raise Review("Unresolved plan or stale guide binding")
    if (
        set(ids) != set(pictures)
        or ids != [t.scene_id for t in camera.tracks]
        or len(set(ids)) != len(ids)
    ):
        raise Review("Camera coverage or scene order changed")
    words = breaks.before_words
    if (
        len(set(words)) != len(words)
        or any(
            not any(c.words[0] < n < c.words[1] for c in p.captions)
            or any(g.words[0] < n < g.words[1] for g in p.shared_intervals)
            for n in words
        )
        or any(sum(c.words[0] < n < c.words[1] for n in words) > 1 for c in p.captions)
    ):
        raise Review("Invalid or ambiguous subtitle break")
    for shot, track in zip(p.shots, camera.tracks, strict=True):
        motion = shot.camera
        if bool(track.depth) != bool(motion and motion.motion == "parallax"):
            raise Review("Depth does not match camera direction")
        if motion:
            if (
                motion.easing != track.easing
                or (motion.motion == "static" and track.start != track.end)
                or (motion.zoom and motion.zoom != (track.start[0], track.end[0]))
            ):
                raise Review("Camera conflicts with approved shot")
            if motion.focus:
                for scale, x, y in (track.start, track.end):
                    if any(
                        abs((0.5 - f) * (scale - 1) - offset) > 1e-8
                        for f, offset in zip(motion.focus, (x, y), strict=True)
                    ):
                        raise Review("Camera focus differs")
    profile = p.profile
    style = profile.caption_style
    geom = {
        i: key("geometry", pic.model_dump(), style.canvas)
        for i, pic in pictures.items()
    }
    timing = key(
        "timing",
        p.fps,
        p.sample_rate,
        p.base_frames,
        p.presentation_frames,
        p.samples_per_channel,
        profile.tail_frames,
        profile.continue_camera,
        profile.opening_fade_frames,
        profile.closing_fade_frames,
        [(s.scene_id, s.frames) for s in p.shots],
    )
    cams = {}
    for shot, track in zip(p.shots, camera.tracks, strict=True):
        sid = shot.scene_id
        handles = [
            t.window
            for t in p.transitions
            if t.kind == "dissolve" and t.cut in shot.frames
        ]
        cams[sid] = key(
            "camera",
            geom[sid],
            track.model_dump(),
            shot.camera.model_dump() if shot.camera else None,
            shot.frames,
            p.fps,
            handles,
            (p.base_frames, profile.continue_camera) if sid == ids[-1] else None,
            runtime.motion,
        )
    windows = {}
    for t in p.transitions:
        index = ids.index(t.before_scene)
        if not index:
            raise Review("Transition before first scene")
        windows[t.before_scene] = key(
            "transition",
            t.model_dump(),
            cams[ids[index - 1]],
            cams[t.before_scene],
            (profile.light_rgb, profile.light_strength) if t.kind == "light" else None,
        )
    typography = key(
        "typography",
        fonts,
        runtime.text,
        profile.profile_id,
        profile.category_font,
        profile.category_weight,
        profile.heading_font,
        profile.tagline_font,
        style.font,
    )
    title = key(
        "title",
        p.title.model_dump() if p.title else None,
        typography,
        profile.title_fade_samples,
        style.canvas,
    )
    subs = key(
        "subtitles",
        p.export_sha256,
        [c.model_dump() for c in p.captions],
        [s.model_dump() for s in p.shared_intervals],
    )
    layout = key("layout", subs, style.model_dump(), sorted(words), typography)
    narration = key("narration", p.wav_sha256, p.sample_rate, evidence)

    def bus(name: str) -> str:
        events = [e for e in p.events if e.bus == name]
        used = {e.asset_id for e in events}
        return key(
            name,
            [e.model_dump() for e in events],
            [a.model_dump() for a in p.assets if a.asset_id in used],
            p.music_break if name == "music" and p.music_break else None,
            p.sample_rate,
            runtime.dsp,
        )

    music, effects = bus("music"), bus("fx")
    mix = key("mix", music, effects, p.wav_sha256, p.samples_per_channel, runtime.dsp)
    export = key("export", cams, windows, title, layout, timing, mix, runtime.mux)
    return Dependencies(
        geometry=geom,
        camera=cams,
        timing=timing,
        transitions=windows,
        title=title,
        subtitles=subs,
        layout=layout,
        typography=typography,
        narration=narration,
        music=music,
        effects=effects,
        mix=mix,
        export=export,
        sources=key(
            "sources",
            sorted(
                {
                    (e.bus, a.source_id, a.sha256)
                    for a in p.assets
                    for e in p.events
                    if e.asset_id == a.asset_id
                }
            ),
            sorted({a.sha256 for a in p.assets}),
        ),
    )


class Approval(Contract):
    rule: Literal["guide-reuse-v1"]
    operator: Identifier
    approved_at: datetime
    scope: Literal["equivalent", "visual-only"]
    episode_id: Identifier
    source_plan: Sha256
    camera: Sha256
    breaks: Sha256
    dependencies: Dependencies

    def authorize(
        self, plan: ExecutionPlan, current: Dependencies, camera: str, breaks: str
    ) -> None:
        """A trusted pin delegates specific decisions, never media rights."""
        if self.episode_id != plan.episode_id or (self.camera, self.breaks) != (
            camera,
            breaks,
        ):
            raise Review("Approval episode or source guide hash mismatch")
        if self.approved_at.tzinfo is None or self.approved_at > datetime.now(UTC):
            raise Review("Invalid approval timestamp")
        if self.dependencies.sources != current.sources:
            raise Review("New sources require rights and placement review")
        for name in Dependencies.model_fields:
            if getattr(self.dependencies, name) == getattr(current, name):
                continue
            if (
                name in {"mix", "music", "effects", "export"}
                and self.scope == "visual-only"
            ):
                continue
            raise Review("Approval does not cover changed " + name)
