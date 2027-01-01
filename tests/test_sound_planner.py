"""Synthetic editorial tests, using the real rights gate and no audio."""

from dataclasses import replace
from hashlib import sha256
from pathlib import Path

import pytest
from pydantic import ValidationError

from content_engine.audiovisual.direction_inputs import load
from content_engine.audiovisual.resolver import Clock, Review
from content_engine.audiovisual.sound_intent import (
    Pin,
    Request,
    SceneChoice,
    SoundHistory,
    SoundOverrides,
    SoundPolicy,
    Trigger,
)
from content_engine.audiovisual.sound_library import Evidence, SoundAsset, SoundLibrary
from content_engine.audiovisual.sound_planner import Context, Supply, interpret, plan
from tests.test_direction import EXAMPLES, evidence

H = "a" * 64
S = Context(
    "s0", "El amor nació.", "arena", "calma", "inicio", "mar", "static", "cut", 30, 0
)


def policy() -> SoundPolicy:
    return load(EXAMPLES / "sound-policy.json", SoundPolicy)


@pytest.fixture
def supply(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Supply:
    monkeypatch.setattr(
        "content_engine.audiovisual.sound_library._technical", lambda root, a: "VALID"
    )
    a = load(EXAMPLES / "sound-asset.json", SoundAsset)
    (tmp_path / "proof").write_bytes(b"fixture")
    ref = Evidence(path="proof", sha256=sha256(b"fixture").hexdigest())
    music = a.model_copy(
        update=dict(
            category="music",
            classes=("DIVINE_BEAUTY",),
            samples=48000,
            provenance=a.provenance.model_copy(update=dict(evidence=(ref,))),
            usage=a.usage.model_copy(
                update=dict(experimental="APPROVED", evidence=(ref,))
            ),
        )
    )
    return Supply(
        SoundLibrary(schema_version="1.0", library_id="library", assets=(music,)),
        tmp_path,
        "sample",
        policy(),
    )


def override(**fields: object) -> SoundOverrides:
    return SoundOverrides.model_validate(
        dict(schema_version="1.0", episode_id="sample", export_sha256=H, **fields)
    )


def test_ambiguous_history_scope_and_order(supply: Supply) -> None:
    a = supply.library.assets[0]
    b = a.model_copy(update=dict(asset_id="other", path="a.wav", sha256="b" * 64))
    pair = replace(
        supply, library=supply.library.model_copy(update=dict(assets=(a, b)))
    )
    result = plan([S], pair, H, 0, H)
    assert result.blocked and result.events[0].status == "AMBIGUOUS"
    assert result == plan(
        [S],
        replace(pair, library=pair.library.model_copy(update=dict(assets=(b, a)))),
        H,
        0,
        H,
    )
    pin = Pin(asset_id=a.asset_id, sha256=H)
    history = SoundHistory(schema_version="1.0", recent=(pin,))
    state = replace(pair, history=history)
    selected = plan([S], state, H, 0, H)
    assert selected.events[0].selected == Pin(asset_id="other", sha256="b" * 64)
    assert plan([S], state, H, 0, H, override(music=pin)).events[0].selected == pin
    assert history.recent == (pin,)
    other = b.model_copy(update=dict(category="effect"))
    assert plan([S], supply, H, 0, H) == plan(
        [S],
        replace(
            supply, library=pair.library.model_copy(update=dict(assets=(a, other)))
        ),
        H,
        0,
        H,
    )


def test_stale_pins_rights_and_clock(supply: Supply) -> None:
    base = plan([S], supply, H, 0, H)
    assert base.events[0].selected and not base.executable
    a = supply.library.assets[0]
    for updated in (
        a.model_copy(update=dict(sha256="c" * 64)),
        a.model_copy(
            update=dict(usage=a.usage.model_copy(update=dict(experimental="DENIED")))
        ),
    ):
        changed = replace(
            supply, library=supply.library.model_copy(update=dict(assets=(updated,)))
        )
        x = plan([S], changed, H, 0, H, override(music=base.events[0].selected))
        assert x.blocked and x.events[0].status == "PIN_REJECTED"
        assert x.visual_identity == base.visual_identity
        if updated.sha256 == H:
            assert (
                x.events[0].candidates[0].audio_identity
                == base.events[0].candidates[0].audio_identity
            )
            assert x.identities["eligibility"] != base.identities["eligibility"]
    with pytest.raises(Review):
        plan([S], supply, "b" * 64, 0, H, override())
    longer = plan([S], supply, H, 30, H)
    assert longer.blocked and longer.events[0].candidates[0].operations == ("loop",)
    assert longer.identities["timing"] != base.identities["timing"]
    assert (
        plan([replace(S, text="Duelo.")], supply, "b" * 64, 0, H).music_family
        == "TRAGIC"
    )


def test_silence_density_and_missing(supply: Supply) -> None:
    scene = replace(S, text="Las alas y las plumas.", environment="costa")
    silent = plan(
        [scene],
        supply,
        H,
        0,
        H,
        override(scenes=(SceneChoice(scene_id="s0", silent=True),)),
    )
    assert not silent.events and not silent.blocked and silent.scenes[0].silent
    req = Request(category="effect", resource="FIRE", priority="ESSENTIAL")
    for required in (True, False):
        choice = SceneChoice(
            scene_id="s0",
            events=(
                req if required else req.model_copy(update=dict(priority="OPTIONAL")),
            ),
        )
        result = plan(
            [scene], supply, H, 0, H, override(mute_music=True, scenes=(choice,))
        )
        assert result.blocked == required and result.events[0].status == "MISSING"
        assert result.events[0].window.samples is None
    limited = replace(
        supply, policy=supply.policy.model_copy(update=dict(max_layers=1))
    )
    assert len(plan([S, replace(scene, scene_id="s1")], limited, H, 0, H).events) == 1
    with pytest.raises(ValidationError):
        override(mute_music=True, family="TRAGIC")


@pytest.mark.parametrize(
    "text",
    [
        "Si caes al agua, te hundirás.",
        "No caes al agua.",
        "Nunca caes al agua.",
        "Como si caes al agua.",
    ],
)
def test_conditional(text: str) -> None:
    rule = Trigger(
        category="effect",
        resource="UNDERWATER",
        priority="OPTIONAL",
        terms=("caes al agua",),
    )
    notes: list[str] = []
    assert interpret(replace(S, text=text), rule, policy(), None, notes) is None
    assert notes


def test_shared_intervals_and_pause(supply: Supply) -> None:
    review, t = evidence()
    clock = Clock(review, t, 30)
    scene = replace(S, text="Al ajustar las")
    rule = Trigger(
        category="effect", resource="WINGS", priority="OPTIONAL", terms=("las",)
    )
    hit = interpret(scene, rule, supply.policy, clock, [])
    assert hit and hit[1].samples == clock.shared[0].samples
    assert hit[1].start.word_index == 1 and hit[1].end.word_index == 2
    second = replace(S, scene_id="s1", text="alas", tone="silencio", offset=3)
    x = plan([scene, second], supply, H, 30, H, override(family="TRAGIC"), clock, H)
    assert x.music_pauses[0].samples == (t.scenes[1].start_frame * 1600, clock.samples)
    assert x.events[0].window.samples == (0, clock.samples)


def test_unclassified_and_cooldown(supply: Supply) -> None:
    x = replace(S, text="Las olas.", environment="costa")
    result = plan([x, replace(x, scene_id="s1")], supply, H, 0, H)
    assert result.music_family is None and result.blocked
    assert any("cooldown" in note for note in result.scenes[-1].omissions)


def test_context_without_an_action(supply: Supply) -> None:
    for words in ["Alzó su hacha.", "Se volvió."]:
        x = plan(
            [replace(S, text=words, environment="palacio sobre el río")],
            supply,
            H,
            0,
            H,
        )
        assert not x.events
    x = plan([replace(S, text="De un golpe abrió la puerta.")], supply, H, 0, H)
    assert [e.resource for e in x.events] == ["IMPACT"]


def test_emphasis_and_relative_anchors() -> None:
    clock = Clock(*evidence(), 30)
    r = Trigger(
        category="effect",
        resource="IMPACT",
        priority="OPTIONAL",
        terms=("al",),
        anchor="emphasis",
    )
    scene = replace(S, text="¡Al! ajustar las")
    result = interpret(scene, r, policy(), clock, [])
    assert result and result[1].start.word_index == 0
    assert not interpret(replace(scene, text="Al ajustar las"), r, policy(), clock, [])
    cut = r.model_copy(
        update=dict(anchor="progress", field="transition", terms=("cut",))
    )
    hit = interpret(scene, cut, policy(), clock, [])
    assert hit and hit[1].samples and hit[1].start.progress == 0.35


def test_editorial_pin_and_policy_guard(supply: Supply) -> None:
    with pytest.raises(Review):
        plan([S], supply, H, 0, H, override(scenes=(SceneChoice(scene_id="absent"),)))
    request = Request(category="effect", resource="WATER", priority="OPTIONAL")
    with pytest.raises(ValidationError):
        SceneChoice(scene_id="s0", events=(request, request))
    choice = SceneChoice(scene_id="s0", events=(request,))
    with pytest.raises(Review):
        plan(
            [S],
            replace(supply, policy=supply.policy.model_copy(update=dict(max_layers=1))),
            H,
            0,
            H,
            override(scenes=(choice,)),
        )
