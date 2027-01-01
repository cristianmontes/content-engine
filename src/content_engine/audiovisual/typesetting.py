"""Read-only composition through the local Video Engine measurement adapter."""

import json
import subprocess
from fractions import Fraction
from pathlib import Path

from pydantic import BaseModel, TypeAdapter

from ..creative_packages.contracts import Metadata
from .adapter import snapshot
from .direction import Anchor, Caption, CinematicProfile, CreativeDirection
from .identities import key
from .resolver import Clock, Review, captions, nearest
from .service import _original
from .typography import (
    Overrides,
    Policy,
    Script,
    boundary,
    layout_scope,
    optimize,
    penalty,
    token,
    validate_breaks,
)
from .visual import inventory


class Box(BaseModel):
    left: float
    top: float
    right: float
    bottom: float
    lines: int = 1


class Heading(Box):
    text: str
    id: str
    size: int


class Measurement(BaseModel):
    headingBoxes: list[Heading]
    boxes: list[Box]
    ass: str
    layer: str
    pngHash: str
    assHash: str
    fonts: list[str]


def measure(engine: Path, request: dict[str, object]) -> bytes:
    result = subprocess.run(
        ["node", "output/.episode-tools/scripts/typography.js"],
        cwd=engine,
        input=json.dumps(request).encode(),
        capture_output=True,
        timeout=120,
        check=False,
    )
    if result.returncode:
        raise Review("Check VE build, fonts, title width and B2 geometry")
    return result.stdout


def position(
    box: Box,
    frames: tuple[int, int],
    p: Policy,
    o: Overrides,
    default: int,
    previous: int,
    title_end: int,
) -> int:
    """Regions are conservative screen envelopes including motion and handles."""
    for y in dict.fromkeys([previous, default, *p.alternatives]):
        top, bottom = box.top + y - default, box.bottom + y - default
        if (
            top < p.margin
            or bottom >= p.bottom
            or frames[0] * 1600 < title_end
            and top < 1000
        ):
            continue
        if all(
            end <= frames[0]
            or start >= frames[1]
            or x > box.right
            or right <= box.left
            or bottom < upper
            or top >= lower
            for r in o.protected
            for start, end in [r.frames]
            for x, upper, right, lower in [r.box]
        ):
            return y
    raise Review(f"No safe position for frames {frames}")


def propose(
    folder: Path,
    engine: Path,
    profile: CinematicProfile,
    p: Policy,
    pin: str | None,
    override: Overrides | None,
    intent: CreativeDirection | None,
    assets: bool,
) -> dict[str, object]:
    export, items = inventory(folder, pin)
    meta = Metadata.model_validate_json(
        (folder / "artifacts/source/metadata.json").read_bytes()
    )
    o = override or Overrides(schema_version="1.0", export_sha256=export)
    if (
        o.export_sha256 != export
        or meta.episode_id != folder.name
        or intent
        and (
            intent.export_sha256 != export
            or intent.episode_id != folder.name
            or intent.profile_id != profile.profile_id
            or not pin
        )
    ):
        raise Review("Check active export, episode, profile and resolved alignment")
    if (
        profile.heading_font,
        profile.tagline_font,
        profile.category_font,
        profile.category_weight,
    ) not in [
        ("Cormorant Garamond Bold", "Cormorant Garamond Bold Italic", "Jost", v)
        for v in (400, 500)
    ]:
        raise Review("Unsupported title faces")
    style = profile.caption_style
    words: list[str] = []
    starts: list[int] = []
    cuts = []
    scene_starts: set[int] = set()
    end = 0
    for shot in items:
        if words:
            scene_starts.add(len(words))
        row = shot.text.split()
        words.extend(row)
        starts.extend(end + i * shot.frames * 1600 // len(row) for i in range(len(row)))
        end += shot.frames * 1600
        cuts.append(end)
    total = end + profile.tail_frames * 1600
    locked: set[int] = set()
    pauses: set[int] = set()
    groups = []
    intro = 15840
    stop = min(211200, cuts[0])
    heading = o.heading or meta.title.upper()
    category = o.category or meta.category.upper()
    secondary = o.secondary
    if pin:
        report, _ = _original(folder, pin)
        timeline, _ = snapshot(folder, report)
        clock = Clock(report, timeline, profile.tail_frames)
        if (
            clock.samples != total
            or timeline.fps != 30
            or timeline.sample_rate != 48000
            or words != [w for scene in report.scenes for w in scene.text.split()]
        ):
            raise Review("Expected matching 30 fps / 48 kHz clock")
        last = 0
        for i in range(len(words)):
            if i and clock.groups[i] is clock.groups[i - 1]:
                locked.add(i)
                starts[i] = starts[i - 1]
                continue
            heard = [e.heard for e in clock.groups[i].edits if e.heard]
            if not heard:
                raise Review("Missing acoustic interval")
            starts[i] = nearest(Fraction(str(heard[0].start)) * 48000)
            if starts[i] - last >= p.pause_ms * 48:
                pauses.add(i)
            last = nearest(Fraction(str(heard[-1].end)) * 48000)
        if intent:
            groups = list(captions(clock, report, intent, style))
            if intent.title:
                if any((o.heading, o.category, o.secondary, o.alternatives)):
                    raise Review("Conflicting explicit titles")
                t = intent.title
                heading, category, secondary = t.heading, t.category, t.tagline
                intro, stop = clock.interval(t.start, t.end, "Title")
    if (
        intro + sum(profile.title_fade_samples) > stop
        or stop > cuts[0]
        or any(
            r.frames[0] >= r.frames[1]
            or r.frames[1] * 1600 > total
            or not r.box[0] < r.box[2] <= 1080
            or r.box[1] >= r.box[3]
            for r in o.protected
        )
    ):
        raise Review("Check intro fades or protected regions")
    s = Script(words, starts + [total], cuts[:-1], locked, pauses, scene_starts)
    request: dict[str, object] = dict(
        version=1, style=style.model_dump(by_alias=True), margin=p.margin
    )
    explicit = bool(groups)
    if not groups:
        lines = s.lines(p)
        widths = TypeAdapter(list[int]).validate_json(
            measure(engine, dict(request, lines=lines)), strict=True
        )
        names = {
            token(w)
            for w in (meta.title + " " + " ".join(meta.keywords)).split()
            if w.istitle() and len(w) > 3
        }
        names.update(
            token(w) for w in words if w.istitle() and words.count(w) > 1 and len(w) > 3
        )
        groups, points, reasons = optimize(
            s, p, dict(zip(lines, widths, strict=True)), names, sum(style.fade_samples)
        )
    else:
        points = []
        reasons = [
            dict(rule="explicit", expression=s.text(*g.gold_words))
            if g.gold_words
            else {}
            for g in groups
        ]
    scope = layout_scope(export, groups, locked, style.model_dump(), p.margin)
    if o.before_words is not None:
        if scope != o.layout_scope:
            raise Review(f"Stale break override. Expected {scope}")
        points = list(o.before_words)
    elif explicit:
        lines = s.lines(p)
        widths = TypeAdapter(list[int]).validate_json(
            measure(engine, dict(request, lines=lines)), strict=True
        )
        width = dict(zip(lines, widths, strict=True))
        for g in groups:
            if width.get(g.text):
                continue
            a, b = g.words
            options = [
                (abs(x - y) + 40 * penalty(words, k, p), k)
                for k in range(a + 1, b)
                if k not in locked
                and (x := width.get(s.text(a, k)))
                and (y := width.get(s.text(k, b)))
            ]
            if not options:
                raise Review(f"Check explicit group {g.words}")
            points.append(min(options)[1])
    validate_breaks(groups, points, locked)
    wire = [g.model_dump(by_alias=True) for g in groups]
    default = style.position[1]
    positions = [default] * len(groups)
    request.update(captions=wire, breaks=points, positions=positions)
    for candidate in (heading, *o.alternatives):
        parts = candidate.split()
        splits = (
            [i for i in range(1, len(parts)) if penalty(parts, i, p) < 15]
            if p.two_lines
            else []
        )
        request.update(
            title=dict(
                heading=candidate,
                category=category,
                tagline=secondary,
                minimum=p.minimum_size,
                splits=splits,
                width=p.title_width,
            )
        )
        try:
            proof = Measurement.model_validate_json(measure(engine, request))
            break
        except Review:
            if candidate == (o.alternatives or (heading,))[-1]:
                raise
    for r in o.protected:
        if r.frames[0] * 1600 < stop and intro < r.frames[1] * 1600 and r.box[1] < 1000:
            raise Review("Protected envelope intersects introduction layer")
    direction = None
    if pin:
        if explicit:
            direction = intent
        else:
            candidate_direction = intent or CreativeDirection(
                schema_version="1.0",
                episode_id=folder.name,
                export_sha256=export,
                profile_id=profile.profile_id,
            )
            authored = []
            for group in groups:
                index = group.words[0]
                edit = next(
                    e for e in clock.groups[index].edits if e.canonical_index == index
                )
                start = Anchor(
                    edge="word-start",
                    word_index=index,
                    expected=edit.canonical_word,
                    segment_id=edit.segment_id,
                )
                authored.append(
                    Caption(
                        words=group.words,
                        gold_words=group.gold_words,
                        crossing=group.crossing,
                        start=start,
                    )
                )
            direction = CreativeDirection.model_validate(
                {
                    **candidate_direction.model_dump(),
                    "captions": tuple(authored),
                    "caption_end": Anchor(edge="presentation-end"),
                }
            )
            if captions(clock, report, direction, style) != tuple(groups):
                raise Review("Check resolved caption anchor precision")
    previous = default
    for i, (g, box) in enumerate(zip(groups, proof.boxes, strict=True)):
        if g.samples[0] in s.cuts:
            previous = default
        previous = position(box, g.frames, p, o, default, previous, stop)
        positions[i] = previous
    if any(y != default for y in positions):
        proof = Measurement.model_validate_json(measure(engine, request))
    cps = [
        round(len(g.text) * 48000 / (g.samples[1] - g.samples[0]), 2) for g in groups
    ]
    ids = dict(
        title=key("heading", candidate, category, secondary),
        grouping=key("groups", export, [g.words for g in groups]),
        timing=key("timing", [g.samples for g in groups]),
        emphasis=key("gold", [g.gold_words for g in groups]),
        layout=key("breaks", scope, points, positions),
        typography=key(
            "faces", proof.fonts, style.model_dump(), proof.headingBoxes[0].size
        ),
        titleRaster=proof.pngHash,
        ass=proof.assHash,
    )
    return dict(
        status="RESOLVED" if pin else "PROVISIONAL",
        episode=folder.name,
        exportSha256=export,
        reviewSha256=pin,
        approved=False,
        captionDirection=direction.model_dump(by_alias=True) if direction else None,
        policyIdentity=key("es-2", p.model_dump()),
        overrideIdentity=key("override", o.model_dump()) if override else None,
        profileId=profile.profile_id,
        metadataTitle=meta.title,
        title=request["title"],
        intro=[intro, stop],
        fade=profile.title_fade_samples,
        groups=wire,
        beforeWords=points,
        layoutScope=scope,
        positions=positions,
        emphasis=reasons,
        shared=sorted(locked),
        cps=cps,
        sceneStarts=sorted(scene_starts),
        cutFrames=[c // 1600 for c in s.cuts],
        semanticCrossings=[
            n + 1
            for n, g in enumerate(groups)
            if any(g.words[0] < k < g.words[1] for k in scene_starts)
        ],
        internalStops=[
            n + 1
            for n, g in enumerate(groups)
            if any(boundary(words, k) for k in range(*g.words) if k > g.words[0])
        ],
        identities=ids,
        subject="UNVERIFIED" if not o.protected else "SUPPLIED ENVELOPES ONLY",
        warnings=[f"Fast group {i + 1}" for i, c in enumerate(cps) if c > p.max_cps],
        **proof.model_dump(exclude=set() if assets else {"ass", "layer"}),
    )
