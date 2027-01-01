"""Geometry supplied at the adapter boundary. No media or browser required."""

import pytest

from content_engine.audiovisual.resolver import Review
from content_engine.audiovisual.typesetting import Box, position
from content_engine.audiovisual.typography import (
    Overrides,
    Policy,
    Region,
    Script,
    layout_scope,
    optimize,
    validate_breaks,
)
from tests.test_identities import ALT, P, R, project

POLICY = Policy(schema_version="1.0")


def test_crossing_and_shared() -> None:
    words = "«¡Ícaro!» ajustar las alas.".split()
    script = Script(words, [0, 24000, 24000, 72000, 96000], [48000], {2}, set())
    width = {s: 0 for s in script.lines(POLICY)}
    width["«¡Ícaro!»"] = 340
    width["ajustar las alas."] = 650
    result = optimize(script, POLICY, width, {"ícaro"}, 6200)
    assert result == optimize(script, POLICY, width, {"ícaro"}, 6200)
    groups, points, reasons = result
    assert len(groups) == 1 and groups[0].crossing and points == [1]
    assert groups[0].text == " ".join(words)
    assert reasons[0]["expression"] == "«¡Ícaro!»"
    validate_breaks(groups, points, {2})
    for invalid in ([2], [3, 3], [1, 3], [4]):
        with pytest.raises(Review):
            validate_breaks(groups, invalid, {2})
    assert layout_scope("a", groups, {2}, {}, 50) != layout_scope(
        "b", groups, {2}, {}, 50
    )
    with pytest.raises(Review):
        optimize(script, POLICY, {s: 0 for s in width}, set(), 0)


def test_balance_and_regroup() -> None:
    script = Script(
        "Vio dos alas rotas".split(), [0, 24000, 48000, 72000, 96000], [], set(), set()
    )
    width = {s: len(s.split()) * 200 for s in script.lines(POLICY)}
    width["Vio dos alas rotas"] = 0
    assert optimize(script, POLICY, width, set(), 0)[1] == [2]
    width = {s: 200 if len(s.split()) == 1 else 0 for s in width}
    groups, points, _ = optimize(script, POLICY, width, set(), 0)
    assert [g.frames for g in groups] == [(0, 30), (30, 60)] and points == [1, 3]


def test_envelope_and_intro() -> None:
    o = Overrides(
        schema_version="1.0",
        export_sha256="a" * 64,
        protected=(Region(frames=(0, 100), box=(0, 1300, 1080, 1700)),),
    )
    box = Box(left=100, right=900, top=1340, bottom=1460)
    assert position(box, (0, 60), POLICY, o, 1400, 1400, 12000) == 1190
    with pytest.raises(Review):
        position(
            box,
            (0, 60),
            POLICY.model_copy(update={"alternatives": (800,)}),
            o,
            1400,
            1400,
            12000,
        )


def test_projection_isolation() -> None:
    original = project()
    font = project(runtime=R.model_copy(update={"text": ALT}))
    assert font.camera == original.camera and font.layout != original.layout
    from content_engine.audiovisual.direction import Overlay

    title = project(
        P.model_copy(
            update={
                "title": Overlay(
                    heading="Otro",
                    category="A",
                    tagline="B",
                    fade_in=(0, 19200),
                    fade_out=(20000, 36800),
                )
            }
        )
    )
    assert (
        title.title != original.title
        and title.layout == original.layout
        and title.camera == original.camera
    )
    for field, value in [
        ("gold_words", None if P.captions[0].gold_words else (0, 1)),
        ("samples", (1, 40000)),
    ]:
        c = P.captions[0].model_copy(update={field: value})
        change = project(P.model_copy(update={"captions": (c, *P.captions[1:])}))
        assert change.camera == original.camera and change.mix == original.mix
        assert change.layout != original.layout and change.title == original.title


def test_dialogue_and_dramatic_beats() -> None:
    words = (
        "Le temblaban las manos. «Ícaro, sígueme. Y otro poco. "
        "La cera se derritió. «¡Padre!»"
    ).split()
    starts = [i * 24000 for i in range(len(words))] + [360000]
    s = Script(words, starts, [96000, 216000], set(), set(), {4, 9})
    widths = {text: 38 * len(text) if len(text) < 25 else 0 for text in s.lines(POLICY)}
    groups, _, _ = optimize(s, POLICY, widths, set(), 0)
    assert [g.text for g in groups] == [
        "Le temblaban las manos.",
        "«Ícaro, sígueme.",
        "Y otro poco.",
        "La cera se derritió.",
        "«¡Padre!»",
    ]
    assert [g.samples for g in groups] == [
        (starts[g.words[0]], starts[g.words[1]]) for g in groups
    ]


def test_preference_can_wrap_without_changing_content_or_duration() -> None:
    script = Script(
        "El viento sopló fuerte.".split(),
        [0, 24000, 48000, 72000, 96000],
        [],
        set(),
        set(),
    )
    width = {text: len(text.split()) * 205 for text in script.lines(POLICY)}

    def layout(pref: int) -> tuple[list[str], list[int]]:
        p = Policy(schema_version="1.0", preferred_width=pref)
        groups, breaks, _ = optimize(script, p, width, set(), 0)
        return [g.text for g in groups], breaks

    assert layout(630) == (["El viento sopló fuerte."], [2])
    assert layout(900) == (["El viento sopló fuerte."], [])
    assert layout(630) == layout(630)


def test_scene_membership_is_independent_of_frame_overlap() -> None:
    from content_engine.audiovisual.typography import editorial_cost

    script = Script(
        "Él cayó. Ella huyó.".split(),
        [0, 24000, 48000, 72000, 96000],
        [40000],
        set(),
        set(),
        {2},
    )
    assert editorial_cost(script, 0, 2) == 0
    assert editorial_cost(script, 0, 4) > editorial_cost(script, 1, 2)
    width = {text: len(text) * 27 for text in script.lines(POLICY)}
    groups, _, _ = optimize(script, POLICY, width, set(), 0)
    assert groups[0].crossing and groups[0].frames == (0, 30)
    assert groups[0].text == "Él cayó."
    short = Script(
        "Entre dos mundos".split(), [0, 16000, 32000, 48000], [24000], set(), set(), {1}
    )
    combined, _, _ = optimize(
        short, POLICY, {line: len(line) * 30 for line in short.lines(POLICY)}, set(), 0
    )
    assert len(combined) == 1 and combined[0].crossing


def test_spanish_prepositional_phrases() -> None:
    from content_engine.audiovisual.typography import phrase_cost

    for clause in ("en medio de", "mucho antes de", "justo frente a"):
        words = clause.split()
        assert phrase_cost(words, 2) > phrase_cost(words, 1)
        assert phrase_cost(words, len(words)) == 0
