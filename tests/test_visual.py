"""Visual policy, fallback and geometry tests with synthetic normalized scenes."""

from decimal import Decimal

import pytest
from pydantic import ValidationError

from content_engine.audiovisual.adapter import Data
from content_engine.audiovisual.identities import Depth, Image, Track
from content_engine.audiovisual.resolver import Review
from content_engine.audiovisual.visual import (
    Hint,
    Intent,
    Override,
    Policy,
    Shot,
    compile_visual,
)
from content_engine.creative_packages.plan_models import PlannedScene, SceneLinks
from tests.test_direction import style

H = "a" * 64


def shot(i: int, motion: str = "static", frames: int = 90) -> Shot:
    link = SceneLinks(
        external_id=f"s{i}",
        scene_id=f"s{i}",
        order=i + 1,
        segment_ids=(f"part{i}",),
        character_ids=(),
        image_ids=(f"pic{i}",),
        visual_references=(),
        suggested_seconds=Decimal(3),
    )
    scene = PlannedScene(
        links=link,
        camera_motion=motion,
        framing="cover",
        composition="portrait",
        narrative_purpose="travel",
        narration_excerpt="obsolete",
        shot_type="detail",
        camera_angle="front",
        lighting="gold",
        visual_description="zoom-in",
        environment="sea",
        emotional_tone="calm",
        color_palette="gold",
    )
    return Shot(scene, Image(sha256=H, width=941, height=1672), frames, "current")


def compile_case(
    items: list[Shot], intent: Intent | None = None, override: Override | None = None
) -> Data:
    return compile_visual(
        "sample",
        H,
        items,
        style(),
        Policy(schema_version="1.0"),
        intent=intent,
        override=override,
    )


def intent(*hints: Hint) -> Intent:
    return Intent(
        schema_version="1.0", episode_id="sample", export_sha256=H, scenes=hints
    )


@pytest.mark.parametrize("count", [10, 12, 15, 18])
def test_clock(count: int) -> None:
    items = [shot(i, frames=3 + i * 7) for i in range(count)]
    data = compile_case(items)
    assert data == compile_case(items) and data["status"] == "PROVISIONAL"
    assert not data["renderAuthorized"] and "obsolete" not in str(data)
    assert (
        data["presentationFrames"] == sum(x.frames for x in items) + style().tail_frames
    )
    end = 0
    for t in data["direction"]["transitions"]:
        cut = data["scenes"][int(t["beforeScene"][1:])]["frames"][0]
        assert cut - t["frames"] // 2 >= end
        end = cut - t["frames"] // 2 + t["frames"]
    for row in data["scenes"]:
        assert (
            row["handles"][0]
            <= row["frames"][0]
            < row["frames"][1]
            <= row["handles"][1]
        )


@pytest.mark.parametrize(
    ("text", "move", "pct"),
    [
        ("Fijo", "static", 0),
        ("plano fijo", "static", 0),
        ("mantener fijo", "static", 0),
        ("retroceso 2%", "pull", 2),
        ("acercamiento 3%", "push", 3),
        ("zoom-in", "push", 4),
        ("zoom-out", "pull", 4),
        ("alejamiento lento", "pull", 4),
        ("acercamiento leve", "push", 4),
    ],
)
def test_dictionary(text: str, move: str, pct: int) -> None:
    row = compile_case([shot(0, text)])["scenes"][0]
    assert (row["status"], row["selected"], row["effectivePercent"]) == (
        "AUTOMATIC",
        move,
        pct,
    )


@pytest.mark.parametrize("motion", ["pan-right", "pan-left", "pan-up", "pan-down"])
def test_conservative_pan(motion: str) -> None:
    items = [shot(0, motion)]
    assert compile_case(items)["scenes"][0]["status"] == "CONSERVATIVE_FALLBACK"
    hint = Hint(scene_id="s0", image_sha256=H, protected_box=(0.3, 0.3, 0.7, 0.7))
    data = compile_case(items, intent(hint))
    assert data["scenes"][0]["selected"] == motion
    assert data["tracks"][0]["start"] != data["tracks"][0]["end"]
    with pytest.raises(Review):
        compile_case(items, intent(hint, hint))
    with pytest.raises(Review):
        compile_case(items, intent(hint.model_copy(update={"image_sha256": "b" * 64})))
    bad = hint.model_copy(update={"protected_box": (0.0, 0.0, 1.0, 1.0)})
    assert compile_case(items, intent(bad))["status"] == "REVIEW"


def test_override_and_depth() -> None:
    items = [shot(0, "untrusted prompt")]
    h = Hint(
        scene_id="s0",
        image_sha256=H,
        motion="push",
        focus=(0.4, 0.5),
        protected_box=(0.25, 0.25, 0.75, 0.75),
    )
    depth = Depth(
        start=(1.0, 0.0, 0.0),
        end=(1.1, 0.0, 0.0),
        region=((0.3, 0.3), (0.7, 0.3), (0.5, 0.7)),
        feather=0.1,
    )
    approved = Override(
        schema_version="1.0",
        episode_id="sample",
        export_sha256=H,
        operator="fixture",
        scope="visual-v1",
        reason="test",
        scenes=(h.model_copy(update={"depth": depth, "percent": 12.0}),),
    )
    assert compile_case(items)["scenes"][0]["status"] == "CONSERVATIVE_FALLBACK"
    result = compile_case(
        items, intent(h.model_copy(update={"motion": "pull"})), approved
    )
    assert result["scenes"][0]["effectivePercent"] == 12
    assert result["direction"]["cameras"][0]["motion"] == "parallax"
    with pytest.raises(ValidationError):
        Track(
            scene_id="s0", start=(1.0, 0.01, 0.0), end=(1.0, 0.0, 0.0), easing="linear"
        )


def test_transition_only_and_revelation() -> None:
    a = shot(0, "corte en el destello")
    b = shot(1)
    rev = Shot(
        b.scene.model_copy(
            update={
                "emotional_tone": "revelación",
                "narrative_purpose": "Afrodita emerge",
            }
        ),
        b.image,
        60,
        "current",
    )
    d = compile_case([a, rev])
    assert d["scenes"][0]["fallback"] == "transition only"
    assert d["scenes"][1]["transition"] == "light"


def test_unsafe_base_and_stale_export() -> None:
    detail = shot(0, "zoom-in")
    unsafe = Shot(
        detail.scene, detail.image.model_copy(update={"width": 2000}), 60, detail.text
    )
    assert compile_case([unsafe])["status"] == "REVIEW"
    old = intent(Hint(scene_id="s0", image_sha256=H)).model_copy(
        update={"export_sha256": "0" * 64}
    )
    with pytest.raises(Review, match="Stale"):
        compile_case([detail], old)
    assert (
        compile_case([shot(0, "zoom-in", frames=18), shot(1)])["scenes"][0][
            "effectivePercent"
        ]
        < 4
    )


def test_explicit_short_window_requires_review() -> None:
    cfg = intent(Hint(scene_id="s1", image_sha256=H, transition="dissolve"))
    d = compile_case([shot(0, frames=2), shot(1)], cfg)
    assert d["status"] == "REVIEW" and d["direction"]["transitions"] == []
