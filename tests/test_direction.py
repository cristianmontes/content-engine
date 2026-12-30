"""Local synthetic evidence, no executables or media required."""

from fractions import Fraction
from pathlib import Path

import pytest
from pydantic import ValidationError

from content_engine.audiovisual import direction as d
from content_engine.audiovisual.alignment import timeline
from content_engine.audiovisual.direction_cli import load
from content_engine.audiovisual.models import Timeline
from content_engine.audiovisual.resolver import Clock, Review, resolve
from content_engine.audiovisual.review import Effective, classify, effective
from content_engine.creative_packages.receipt import digest
from tests.test_alignment_review import sample
from tests.test_audiovisual import BASE, HASH, heard

EXAMPLES = Path(__file__).parents[1] / "examples"


def evidence(count: int = 2) -> tuple[Effective, Timeline]:
    raw, ctx = sample(
        "Al ajustar las|" + "|".join(["alas"] * (count - 1)),
        heard("Al ajustarlas" + " alas" * (count - 1)),
    )
    review = effective(BASE, raw, ctx, classify(raw, ctx))
    return review, timeline(BASE, review, HASH, (count + 1) * 48000 + 1)


def style() -> d.CinematicProfile:
    return load(EXAMPLES / "cinematic-profile.json", d.CinematicProfile)


def documents() -> tuple[d.CreativeDirection, d.SoundDirection]:
    return load(EXAMPLES / "creative-direction.json", d.CreativeDirection), load(
        EXAMPLES / "sound-direction.json", d.SoundDirection
    )


@pytest.mark.parametrize("count", [10, 12, 15, 18])
def test_variable_clock(count: int) -> None:
    review, base = evidence(count)
    previous = digest(base)
    direction = d.CreativeDirection(
        schema_version="1.0",
        episode_id="sample",
        export_sha256=HASH,
        profile_id=style().profile_id,
        transitions=(d.Transition(before_scene="s1", kind="dissolve", frames=8),),
    )
    plan = resolve(review, base, direction, style())
    assert plan == resolve(review, base, direction, style())
    assert plan.presentation_frames == base.total_frames + 30
    assert plan.samples_per_channel == plan.presentation_frames * 1600
    assert len(plan.shots) == count
    assert plan.transitions[0].window == (
        base.scenes[1].start_frame - 4,
        base.scenes[1].start_frame + 4,
    )
    assert digest(base) == previous and base.total_frames == (count + 1) * 30 + 1
    assert plan.shared_intervals[0].words == (1, 3)


def test_semantic_resolution() -> None:
    review, base = evidence()
    clock = Clock(review, base, 30)
    start = d.Anchor(
        edge="word-start", word_index=1, expected="ajustar", segment_id="part0"
    )
    end = start.model_copy(
        update={"edge": "word-end", "word_index": 2, "expected": "las"}
    )
    assert clock.position(start) == clock.position(
        start.model_copy(update={"word_index": 2, "expected": "las"})
    )
    assert clock.interval(start, end, "span") == (24480, 34320)
    assert clock.position(
        d.Anchor(edge="progress", scene_id="s0", progress=0.5)
    ) == Fraction(base.scenes[0].end_frame * 1600, 2)
    with pytest.raises(Review, match="word"):
        clock.position(start.model_copy(update={"expected": "otro"}))
    with pytest.raises(Review, match="Unknown"):
        clock.position(d.Anchor(edge="scene-start", scene_id="absent"))
    with pytest.raises(Review, match="duration"):
        clock.interval(end, start, "inverted")
    with pytest.raises(ValidationError):
        d.Anchor(edge="episode-start", word_index=1)


def test_example_and_guardrails() -> None:
    review, base = evidence()
    intent, spec = documents()
    plan = resolve(review, base, intent, style(), spec)
    assert plan == load(EXAMPLES / "av-execution-plan.json", d.ExecutionPlan)
    assert plan.events[0].source_end_samples == 25000
    with pytest.raises(Review, match="MATCHED"):
        resolve(
            review.model_copy(update={"status": "REVIEW"}), base, intent, style(), spec
        )
    with pytest.raises(Review, match="WAV"):
        resolve(
            review,
            base.model_copy(update={"wav_sha256": "b" * 64}),
            intent,
            style(),
            spec,
        )
    with pytest.raises(Review, match="identities"):
        resolve(
            review,
            base,
            intent.model_copy(update={"export_sha256": "b" * 64}),
            style(),
            spec,
        )
    with pytest.raises(Review, match="shared"):
        left, right = intent.captions
        resolve(
            review,
            base,
            intent.model_copy(
                update={
                    "captions": (
                        left.model_copy(update={"words": (0, 2)}),
                        right.model_copy(update={"words": (2, 4)}),
                    )
                }
            ),
            style(),
            spec,
        )
    with pytest.raises(Review, match="source"):
        resolve(
            review,
            base,
            intent,
            style(),
            spec.model_copy(
                update={
                    "assets": (spec.assets[0].model_copy(update={"samples": 24999}),)
                }
            ),
        )
    cue = spec.cues[0]
    with pytest.raises(Review, match="fade"):
        resolve(
            review,
            base,
            intent,
            style(),
            spec.model_copy(
                update={"cues": (cue.model_copy(update={"fade_samples": (24000, 1)}),)}
            ),
        )
    music = cue.model_copy(update={"bus": "music", "approved_music_samples": 24001})
    changed = spec.model_copy(update={"cues": (music,)})
    candidate = resolve(review, base, intent, style(), changed)
    assert candidate.status == "REVIEW" and digest(candidate) != digest(plan)
    with pytest.raises(Review, match="interruption"):
        resolve(
            review,
            base,
            intent,
            style(),
            changed.model_copy(
                update={"music_break": (cue.start, d.Anchor(edge="episode-end"))}
            ),
        )


def test_cli_read_only_and_missing_evidence(tmp_path: Path) -> None:
    from unittest.mock import patch

    from typer.testing import CliRunner

    from content_engine.audiovisual import direction_cli
    from content_engine.cli import app
    from content_engine.storage.paths import canonical_json
    from tests.test_batch_service import _inventory, assert_unchanged

    intent, _ = documents()
    review, base = evidence()
    source = tmp_path / "intent.json"
    source.write_bytes(canonical_json(intent.model_copy(update={"sound_id": None})))
    args = [
        "plan-direction",
        "--root",
        str(tmp_path),
        "--episode",
        "sample",
        "--review-sha256",
        digest(review),
        "--direction",
        str(source),
        "--profile",
        str(EXAMPLES / "cinematic-profile.json"),
        "--json",
    ]
    before = _inventory(tmp_path)
    runner = CliRunner()
    assert runner.invoke(app, args).exit_code == 1
    with (
        patch.object(direction_cli, "_original", return_value=(review, HASH)),
        patch.object(direction_cli, "snapshot", return_value=(base, tmp_path)),
    ):
        first = runner.invoke(app, args)
        assert first.exit_code == 0, first.output
        assert first.stdout == runner.invoke(app, args).stdout
        assert d.ExecutionPlan.model_validate_json(first.stdout).events == ()
    assert_unchanged(tmp_path, before)


def test_crossing_requires_permission_and_transitions_preserve_time() -> None:
    review, base = evidence()
    intent, spec = documents()
    c1, c2 = intent.captions
    later = c2.start.model_copy(update={"offset_samples": 3200})
    c2 = c2.model_copy(update={"start": later})
    with pytest.raises(Review, match="crossing"):
        resolve(
            review,
            base,
            intent.model_copy(update={"captions": (c1, c2)}),
            style(),
            spec,
        )
    approved = intent.model_copy(
        update={"captions": (c1.model_copy(update={"crossing": True}), c2)}
    )
    plan = resolve(review, base, approved, style(), spec)
    assert plan.captions[0].frames[1] == base.scenes[0].end_frame + 2
    with pytest.raises(ValidationError):
        d.ExecutionPlan.model_validate(plan.model_dump() | {"samples_per_channel": 1})
    with pytest.raises(Review, match="transition"):
        resolve(
            review,
            base,
            intent.model_copy(
                update={
                    "transitions": (
                        d.Transition(before_scene="s1", kind="light", frames=400),
                    )
                }
            ),
            style(),
            spec,
        )


def test_real_direction_example_is_configuration() -> None:
    folder = EXAMPLES / "cinematic"
    intent = load(folder / "icarus-e1.json", d.CreativeDirection)
    spec = load(folder / "icarus-sound-e1.json", d.SoundDirection)
    profile = load(folder / "mythology-cinematic-e1.json", d.CinematicProfile)
    assert len(intent.captions) == 25 and intent.captions[21].crossing
    assert len(spec.cues) == 16 and spec.cues[14].start.offset_samples == -560
    assert profile.continue_camera and profile.tail_frames == 30
    assert intent.profile_id == profile.profile_id and spec.sound_id == intent.sound_id
