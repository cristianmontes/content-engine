"""Deterministic, read-only visual proposals. No rendering or caption generation."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Literal, Self

from pydantic import Field, model_validator

from ..creative_packages import receipt
from ..creative_packages.contracts import CharacterBible, Script, Storyboard
from ..creative_packages.mapping import Identifiers
from ..creative_packages.normalization import relationships
from ..creative_packages.plan_models import PlannedScene
from ..domain import ScriptDocument
from ..domain.common import Contract, Identifier, Record, Sha256, Text
from ..editorial_history import active
from ..storage.workspace import read_manifest
from .adapter import Data, snapshot
from .direction import Camera, CinematicProfile, CreativeDirection, Transition, Unit
from .identities import Depth, Image, Point, Pose, Track, images, key
from .resolver import Review
from .service import _original, _scenes

RULE = "visual-v1"
type Motion = Literal[
    "static", "push", "pull", "pan-right", "pan-left", "pan-up", "pan-down"
]
type Cut = Literal["cut", "dissolve", "light"]
VOCAB: dict[str, tuple[Motion, int | None]] = {
    **dict.fromkeys(
        (
            "static",
            "plano fijo",
            "fijo",
            "mantener fijo",
            "plano fijo sin recorte para preservar la cima",
        ),
        ("static", 0),
    ),
    **dict.fromkeys(
        (
            "zoom-in",
            "acercamiento leve",
            "acercamiento",
            "avance lento",
            "avance suave",
        ),
        ("push", None),
    ),
    **dict.fromkeys(
        (
            "zoom-out",
            "alejamiento lento",
            "retroceso lento",
            "retroceder lentamente",
            "abrir ligeramente",
        ),
        ("pull", None),
    ),
    "retroceso 2%": ("pull", 2),
    "acercamiento 3%": ("push", 3),
    "pan-left": ("pan-left", None),
    "pan-right": ("pan-right", None),
    "pan-down": ("pan-down", None),
    "pan-up": ("pan-up", None),
}


class Policy(Contract):
    detail_percent: int = Field(default=4, ge=1, le=8)
    general_percent: int = Field(default=8, ge=1, le=12)
    percent_per_second: float = Field(default=2, gt=0, le=5)
    dissolve_frames: int = Field(default=8, ge=2, le=30)
    light_frames: int = Field(default=10, ge=2, le=30)


class Hint(Record):
    scene_id: Identifier
    image_sha256: Sha256
    motion: Motion | None = None
    focus: Point | None = None
    protected_box: tuple[Unit, Unit, Unit, Unit] | None = None
    transition: Cut | None = None
    depth: Depth | None = None
    percent: float | None = Field(default=None, gt=0, le=30)

    @model_validator(mode="after")
    def valid(self) -> Self:
        if self.protected_box:
            x, y, u, v = self.protected_box
            if x >= u or y >= v:
                raise ValueError("Empty protected region")
        if self.percent and self.motion in (None, "static"):
            raise ValueError("Motion required")
        return self


class Intent(Contract):
    episode_id: Identifier
    export_sha256: Sha256
    scenes: tuple[Hint, ...] = Field(min_length=1)


class Override(Intent):
    operator: Identifier
    reason: Text
    scope: Literal["visual-v1"]


@dataclass(frozen=True)
class Shot:
    scene: PlannedScene
    image: Image
    frames: int
    text: str


def inventory(folder: Path, review_sha: str | None) -> tuple[str, list[Shot]]:
    """Reconstruct normalized links and use active editorial text and durations."""
    verified = receipt.verify_import(folder)
    manifest = read_manifest(folder)
    choice = active(folder, verified, manifest)
    script_id = choice.script_id if choice else verified.receipt.script_id
    ref = next(
        e.reference for e in manifest.entries if e.reference.artifact_id == script_id
    )
    script = receipt._document(folder, ref.relative_path, ScriptDocument)
    export = sha256(script.narrative_text().encode()).hexdigest()
    source = folder / "artifacts/source"
    board = Storyboard.model_validate_json((source / "storyboard.json").read_bytes())
    pics = images(folder, verified)
    scenes, _ = relationships(
        board,
        CharacterBible.model_validate_json(
            (source / "character-bible.json").read_bytes()
        ),
        Script.model_validate_json((source / "script.json").read_bytes()),
        script,
        {
            a.relative_path.removeprefix("artifacts/source/"): a.artifact_id
            for a in verified.originals
        },
        Identifiers(),
    )
    texts = _scenes(folder, ref)
    frames = [max(1, round(x.provisional_seconds * 30)) for x in texts]
    if review_sha is not None:
        report, _ = _original(folder, review_sha)
        timeline, _ = snapshot(folder, report)
        if (
            report.context.export_sha256 != export
            or timeline.script_sha256 != ref.sha256
            or [(f.scene_id, f.segment_id) for f in timeline.scenes]
            != [(x.scene_id, x.segment_id) for x in texts]
        ):
            raise Review("Timeline and active script differ")
        frames = [f.end_frame - f.start_frame for f in timeline.scenes]
    return export, [
        Shot(s, pics[t.scene_id], n, t.text)
        for s, t, n in zip(scenes, texts, frames, strict=True)
    ]


def normalized(text: str) -> str:
    return " ".join(text.casefold().split())


def transition(prev: Shot | None, item: Shot, explicit: Cut | None) -> tuple[Cut, str]:
    if explicit:
        return explicit, "explicit"
    if not prev:
        return "cut", "opening"
    s = item.scene
    if normalized(s.camera_motion) == "corte en el destello":
        return "cut", "explicit flash cut, not motion"
    if normalized(s.emotional_tone) in {"revelación", "revelation"} and any(
        token in normalized(s.narrative_purpose).split()
        for token in ("emerge", "revelación", "revela", "reveal")
    ):
        return "light", "revelation with matching purpose"
    travel = {
        "tránsito",
        "viaje",
        "transición",
        "viajan",
        "travesía",
        "paso",
        "lleva",
        "travel",
    }
    if (
        set(normalized(s.narrative_purpose).replace(":", "").split())
        | {normalized(s.emotional_tone)}
    ) & travel and (
        prev.scene.environment != s.environment or prev.scene.lighting == s.lighting
    ):
        return "dissolve", "travel with spatial change or continuous light"
    return "cut", "no supported transition cue"


def visible(image: Image, canvas: tuple[int, int], pose: Pose) -> bool:
    """The safe set is convex under the worker's common interpolation phase."""
    if image.protected is None:
        return True
    scale, x, y = pose
    w, h = canvas
    cover = max(w / image.width, h / image.height)
    left, t, r, b = image.protected
    for lo, hi, size, out, offset in [
        (left, r, image.width, w, x),
        (t, b, image.height, h, y),
    ]:
        ratio = cover * size / out * scale
        if (
            0.5 + offset + (lo - 0.5) * ratio < -1e-9
            or 0.5 + offset + (hi - 0.5) * ratio > 1 + 1e-9
        ):
            return False
    return True


def poses(motion: Motion, pct: float, focus: Point | None) -> tuple[Pose, Pose]:
    delta = pct / 100
    center: Pose = (1.0, 0.0, 0.0)
    x, y = focus or (0.5, 0.5)
    zoom: Pose = (1 + delta, (0.5 - x) * delta, (0.5 - y) * delta)
    if motion == "static":
        return center, center
    if motion == "push":
        return center, zoom
    if motion == "pull":
        return zoom, center
    dx = {"pan-left": 1, "pan-right": -1}.get(motion, 0) * delta * 0.4
    dy = {"pan-up": 1, "pan-down": -1}.get(motion, 0) * delta * 0.4
    return (1 + delta, -dx, -dy), (1 + delta, dx, dy)


def hints(
    doc: Intent | None, episode: str, export: str, items: list[Shot]
) -> dict[str, Hint]:
    if not doc:
        return {}
    lookup = {s.scene.links.scene_id: s.image.sha256 for s in items}
    result = {x.scene_id: x for x in doc.scenes}
    if (
        doc.episode_id != episode
        or doc.export_sha256 != export
        or len(result) != len(doc.scenes)
        or any(lookup.get(i) != x.image_sha256 for i, x in result.items())
    ):
        raise Review("Stale or duplicate scene, image or script reference")
    return result


def window_for(
    previous: Shot | None,
    item: Shot,
    explicit: Cut | None,
    policy: Policy,
    start: int,
    last_end: int,
) -> tuple[Cut, str, Transition | None, str | None]:
    """Keep a window inside its adjacent shots and outside prior windows."""
    cut, reason = transition(previous, item, explicit)
    if cut == "cut":
        return cut, reason, None, None
    width = policy.light_frames if cut == "light" else policy.dissolve_frames
    left = start - width // 2
    if (
        not previous
        or left < max(last_end, start - previous.frames)
        or left + width > start + item.frames
    ):
        return (
            "cut",
            "insufficient nonoverlapping handles",
            None,
            "explicit transition does not fit" if explicit else None,
        )
    return (
        cut,
        reason,
        Transition(before_scene=item.scene.links.scene_id, kind=cut, frames=width),
        None,
    )


def apply_handles(rows: list[Data], cuts: list[Transition]) -> None:
    """Match VE motionSchedule for dissolves without adding frames."""
    for j, row in enumerate(rows):
        left, right = row["frames"]
        for cut_item in cuts:
            if cut_item.kind != "dissolve":
                continue
            if cut_item.before_scene == row["sceneId"]:
                left -= cut_item.frames // 2
            if j + 1 < len(rows) and cut_item.before_scene == rows[j + 1]["sceneId"]:
                right += cut_item.frames - cut_item.frames // 2
        row["handles"] = [left, right]


def compile_visual(
    episode: str,
    export: str,
    items: list[Shot],
    profile: CinematicProfile,
    policy: Policy,
    review_sha: str | None = None,
    intent: Intent | None = None,
    override: Override | None = None,
) -> Data:
    """Compile proposals, retaining the registration pin outside creative identity."""
    lower = hints(intent, episode, export, items)
    higher = hints(override, episode, export, items)
    if (
        not items
        or len({x.scene.links.scene_id for x in items}) != len(items)
        or any(x.frames <= 0 for x in items)
    ):
        raise Review("Invalid scene coverage")
    canvas = profile.caption_style.canvas
    tracks: list[Track] = []
    cameras: list[Camera] = []
    cuts: list[Transition] = []
    rows: list[Data] = []
    start = last_end = 0
    for i, item in enumerate(items):
        s = item.scene
        sid = s.links.scene_id
        base = lower.get(sid)
        top = higher.get(sid)
        box = (top.protected_box if top else None) or (
            base.protected_box if base else None
        )
        focus = (top.focus if top else None) or (base.focus if base else None)
        explicit = (top.transition if top else None) or (
            base.transition if base else None
        )
        chosen = top if top and top.motion else base if base and base.motion else None
        if item.image.protected and box and item.image.protected != box:
            raise Review("Conflicting protected region for " + sid)
        box = box or item.image.protected
        image = item.image.model_copy(update={"protected": box})
        token = normalized(s.camera_motion)
        parsed = VOCAB.get(token)
        requested: Motion = (
            chosen.motion
            if chosen and chosen.motion
            else parsed[0]
            if parsed
            else "static"
        )
        detail = not any(
            word in normalized(s.shot_type).split()
            for word in ("general", "wide", "panorámica")
        )
        limit = policy.detail_percent if detail else policy.general_percent
        n = item.frames + (profile.tail_frames if i == len(items) - 1 else 0)
        moving = n if profile.continue_camera else item.frames
        target = (
            0.0
            if requested == "static"
            else float(
                (
                    chosen.percent
                    if chosen and chosen.motion
                    else parsed[1]
                    if parsed
                    else None
                )
                or limit
            )
        )
        pct = min(target, limit, policy.percent_per_second * (moving - 1) / 30)
        if top and top.motion and top.percent:
            pct = target
        movement = requested
        fallback = None
        block = None
        if (
            not box
            and max(
                image.width * canvas[1] / (image.height * canvas[0]),
                image.height * canvas[0] / (image.width * canvas[1]),
            )
            > 1.1
        ):
            block = "substantial unverified cover crop"
        if not visible(image, canvas, (1.0, 0.0, 0.0)):
            block = "protected region outside base crop"
        if not parsed and not (chosen and chosen.motion):
            fallback = (
                "transition only"
                if token == "corte en el destello"
                else "ambiguous or unknown camera vocabulary"
            )
        if requested.startswith("pan") and not box:
            fallback = "pan needs protected region"
        if (
            focus
            and box
            and not (box[0] <= focus[0] <= box[2] and box[1] <= focus[1] <= box[3])
        ):
            block = "focus outside protected subject"
        if requested != "static" and (moving < 2 or pct < 0.1):
            fallback = "insufficient motion interval"
        if (
            requested != "static"
            and not chosen
            and i >= 2
            and rows[-1]["selected"] == rows[-2]["selected"] == requested
        ):
            fallback = "repeated motion, rest"
        first, last = poses(requested, pct, focus)
        if not all(visible(image, canvas, p) for p in (first, last)):
            fallback = "motion clips protected region"
        if fallback or block:
            if top and top.motion and fallback:
                block = block or "approved movement unsafe"
            movement = "static"
            pct = 0.0
            first, last = poses(movement, pct, None)
        cut, reason, window, conflict = window_for(
            items[i - 1] if i else None, item, explicit, policy, start, last_end
        )
        if conflict:
            block = block or conflict
        if window:
            cuts.append(window)
            last_end = start - window.frames // 2 + window.frames
        depth = top.depth if top else None
        if depth:
            if (
                not box
                or movement == "static"
                or not all(
                    visible(image, canvas, pose) for pose in (depth.start, depth.end)
                )
            ):
                block = "approved depth requires safe motion and protected subject"
                depth = None
        track = Track(
            scene_id=sid, start=first, end=last, easing="smoothstep", depth=depth
        )
        tracks.append(track)
        cameras.append(
            Camera(
                scene_id=sid,
                motion="parallax"
                if depth
                else "static"
                if movement == "static"
                else "focus",
                zoom=(first[0], last[0]),
                focus=focus if movement in ("push", "pull") else None,
            )
        )
        rows.append(
            dict(
                episode=episode,
                sceneId=sid,
                segmentIds=s.links.segment_ids,
                text=item.text,
                original=s.camera_motion,
                normalized=parsed[0] if parsed else None,
                requested=requested,
                selected=movement,
                parallax=bool(depth),
                depthWarning="requires verified override"
                if base and base.depth and not depth
                else None,
                requestedPercent=target,
                effectivePercent=round(pct, 8),
                limitReason="duration or shot cap" if 0 < pct < target else None,
                source="override"
                if chosen and chosen.motion and chosen is top
                else "intent"
                if chosen and chosen.motion
                else "storyboard"
                if parsed
                else "fallback",
                rule=RULE,
                profile=profile.profile_id,
                shot=s.shot_type,
                purpose=s.narrative_purpose,
                tone=s.emotional_tone,
                environment=s.environment,
                light=s.lighting,
                image=image.model_dump(by_alias=True),
                frames=[start, start + n],
                transition=cut,
                reason=reason,
                geometry="BLOCKED" if block else "COVERED",
                subject="protected" if box and not block else "unverified",
                confidence="low"
                if fallback or block
                else "high"
                if box or movement == "static"
                else "medium",
                fallback=fallback,
                intervention=block,
                status="REVIEW"
                if block
                else "CONSERVATIVE_FALLBACK"
                if fallback
                else "AUTOMATIC",
            )
        )
        start += n
    apply_handles(rows, cuts)
    if profile.opening_fade_frames + profile.closing_fade_frames >= start:
        raise Review("Presentation fades overlap")
    direction = CreativeDirection(
        schema_version="1.0",
        episode_id=episode,
        export_sha256=export,
        profile_id=profile.profile_id,
        cameras=tuple(cameras),
        transitions=tuple(cuts),
    )
    data = dict(
        direction=direction.model_dump(mode="json", by_alias=True),
        tracks=[
            t.model_dump(mode="json", by_alias=True, exclude_none=True) for t in tracks
        ],
        scenes=rows,
        profile=profile.model_dump(mode="json", by_alias=True),
        policy=policy.model_dump(mode="json", by_alias=True),
        fps=30,
        presentationFrames=start,
    )
    return dict(
        **data,
        rule=RULE,
        reviewSha256=review_sha,
        overrideSha256=receipt.digest(override) if override else None,
        creativeFingerprint=key(RULE, data),
        status="REVIEW"
        if any(x["intervention"] for x in rows)
        else "RESOLVED"
        if review_sha
        else "PROVISIONAL",
        renderAuthorized=False,
    )
