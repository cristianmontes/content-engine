"""Metadata-only synthetic fixtures and a single silent PCM frame."""

import json
import struct
from hashlib import sha256
from pathlib import Path

import pytest
from pydantic import ValidationError
from typer.testing import CliRunner

from content_engine.audiovisual.direction import SoundDirection
from content_engine.audiovisual.direction_inputs import load
from content_engine.audiovisual.sound_library import (
    Evidence,
    SoundAsset,
    SoundLibrary,
    assess,
    check_direction,
    inventory,
)
from content_engine.cli import app
from tests.test_identities import ALT, P, project

EXAMPLES = Path(__file__).parents[1] / "examples"
WAV = struct.pack(
    "<4sI4s4sIHHIIHH4sII",
    b"RIFF",
    40,
    b"WAVE",
    b"fmt ",
    16,
    1,
    2,
    48000,
    192000,
    4,
    16,
    b"data",
    4,
    0,
)


@pytest.fixture
def source(tmp_path: Path) -> SoundAsset:
    a = load(EXAMPLES / "sound-asset.json", SoundAsset)
    (tmp_path / "proof.txt").write_bytes(b"test")
    (tmp_path / "test.wav").write_bytes(WAV)
    e = Evidence(path="proof.txt", sha256=sha256(b"test").hexdigest())
    return a.model_copy(
        update=dict(
            path="test.wav",
            samples=1,
            sha256=sha256(WAV).hexdigest(),
            provenance=a.provenance.model_copy(update=dict(evidence=(e,))),
            usage=a.usage.model_copy(
                update=dict(evidence=(e,), experimental="APPROVED")
            ),
        )
    )


def library(*assets: SoundAsset) -> SoundLibrary:
    return SoundLibrary(schema_version="1.0", library_id="test", assets=assets)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("path", "/x.wav"),
        ("path", "nested/../x.wav"),
        ("path", "s\\x.wav"),
        ("path", "a//x.wav"),
        ("path", "a.mp3"),
        ("path", "x.wav\x00"),
        ("schemaVersion", "2.0"),
        ("samples", 0),
        ("channels", 1),
        ("sampleRate", 44100),
        ("sha256", "bad"),
        ("format", "pcm_f32le"),
        ("provenance", None),
        ("usage", None),
        ("bpm", -1),
        ("extra", "x"),
    ],
)
def test_strict_source(field: str, value: object) -> None:
    data = json.loads((EXAMPLES / "sound-asset.json").read_bytes())
    data[field] = value
    with pytest.raises(ValidationError):
        SoundAsset.model_validate_json(json.dumps(data))


def test_duplicates_and_conflicts(source: SoundAsset) -> None:
    other = source.model_copy(update=dict(asset_id="other", path="else.wav"))
    with pytest.raises(ValidationError, match="identity"):
        library(source, source)
    with pytest.raises(ValidationError, match="content"):
        library(source, other)
    with pytest.raises(ValidationError, match="paths"):
        library(source, other.model_copy(update=dict(path=source.path, sha256=ALT)))
    u = source.usage.model_copy(
        update=dict(evidence=(Evidence(path="proof.txt", sha256=ALT),))
    )
    with pytest.raises(ValidationError, match="evidence"):
        library(source.model_copy(update=dict(usage=u)))


def test_integrity(tmp_path: Path, source: SoundAsset) -> None:
    path = tmp_path / source.path
    for raw in [
        b"",
        b"broken",
        WAV[:-1],
        WAV[:20] + b"\x03" + WAV[21:],
        WAV[:40] + b"\x03" + WAV[41:],
    ]:
        path.write_bytes(raw)
        assert assess(tmp_path, source, "sample").technical == "HASH_MISMATCH"
        bad = source.model_copy(update=dict(sha256=sha256(raw).hexdigest()))
        assert assess(tmp_path, bad, "sample").technical != "VALID"
    path.unlink()
    assert assess(tmp_path, source, "sample").technical == "MISSING_AUDIO"
    path.symlink_to("proof.txt")
    assert assess(tmp_path, source, "sample").technical == "UNSAFE_OR_UNREADABLE_AUDIO"
    (tmp_path / "linked").symlink_to(tmp_path)
    assert assess(tmp_path / "linked", source, "sample").technical != "VALID"


def test_restrictions(tmp_path: Path, source: SoundAsset) -> None:
    original = assess(tmp_path, source, "sample")
    assert original.experimental and original.technical == "VALID"
    assert not (original.commercial or original.publication or original.editorial)
    assert not assess(tmp_path, source, "another").experimental
    assert not assess(tmp_path, source, None).experimental
    for op in ("adapt", "loop", "trim", "redistribute"):
        assert not assess(tmp_path, source, "sample", (op,)).operations_allowed
    usage = source.usage.model_copy(
        update=dict(episodes="ALL", commercial="APPROVED", permitted=("trim", "loop"))
    )
    other = source.model_copy(update=dict(usage=usage))
    assert not assess(tmp_path, other, "sample").commercial
    licensed = other.model_copy(
        update=dict(
            provenance=source.provenance.model_copy(
                update=dict(license="synthetic-test")
            )
        )
    )
    updated = assess(tmp_path, licensed, "sample")
    assert updated.commercial and not updated.publication
    assert (
        original.audio_identity == updated.audio_identity
        and original.eligibility_identity != updated.eligibility_identity
    )
    assert not assess(tmp_path, licensed, "sample", ("loop",)).operations_allowed
    assert assess(tmp_path, licensed, "another", ("trim",)).operations_allowed
    (tmp_path / "proof.txt").write_bytes(b"edited")
    changed = assess(tmp_path, licensed, "sample")
    assert not changed.commercial and changed.technical == "VALID"
    assert changed.eligibility_identity != updated.eligibility_identity


def test_selection(tmp_path: Path, source: SoundAsset) -> None:
    more = source.model_copy(
        update=dict(asset_id="other", path="other.wav", sha256=ALT)
    )
    selected = (source.asset_id,)
    assert inventory(library(source), tmp_path, "sample", selected, ()) == inventory(
        library(more, source), tmp_path, "sample", selected, ()
    )
    with pytest.raises(ValueError):
        inventory(library(source), tmp_path, "sample", ("missing",), ())


def test_existing_buses(source: SoundAsset) -> None:
    fx = source.model_copy(
        update=dict(asset_id="tone", category="effect", samples=48000)
    )
    score = source.model_copy(
        update=dict(
            asset_id="score",
            path="score.wav",
            category="music",
            samples=48000,
            sha256="c" * 64,
        )
    )

    def inputs(m: SoundAsset, f: SoundAsset) -> tuple[SoundDirection, tuple[str, ...]]:
        spec = load(EXAMPLES / "sound-direction.json", SoundDirection)
        variants = (m.source(), f.source().model_copy(update=dict(asset_id="pulse")))
        direction = spec.model_copy(update=dict(assets=variants))
        return direction, check_direction(library(m, f), direction)

    d, ids = inputs(score, fx)
    assert ids == ("score", "tone")
    with pytest.raises(ValueError):
        check_direction(library(fx), d)
    music_event = P.events[0].model_copy(
        update=dict(asset_id="score", bus="music", cue_id="music")
    )

    def deps(m: SoundAsset, f: SoundAsset) -> dict[str, object]:
        x, _ = inputs(m, f)
        plan = P.model_copy(
            update=dict(assets=x.assets, events=(*P.events, music_event))
        )
        return project(plan).model_dump()

    base = deps(score, fx)
    for bus, projected in [
        ("music", deps(score.model_copy(update=dict(sha256=ALT)), fx)),
        ("effects", deps(score, fx.model_copy(update=dict(sha256=ALT)))),
    ]:
        assert {k for k in base if base[k] != projected[k]} == {
            bus,
            "mix",
            "export",
            "sources",
        }
    assert base == deps(
        score.model_copy(
            update=dict(
                usage=source.usage.model_copy(update=dict(experimental="DENIED"))
            )
        ),
        fx,
    )


def test_cli(tmp_path: Path, source: SoundAsset) -> None:
    runner = CliRunner()
    file = tmp_path / "library.json"
    file.write_text(library(source).model_dump_json(by_alias=True))
    snapshot = {p: p.read_bytes() for p in tmp_path.iterdir()}
    for command in ["inspect", "validate", "list", "coverage"]:
        args = ["sound-library", command, str(file), "--episode", "sample", "--json"]
        first = runner.invoke(app, args)
        assert first.exit_code == 0 and first.output == runner.invoke(app, args).output
        assert json.loads(first.output)["status"] == "VALID"
    assert snapshot == {p: p.read_bytes() for p in tmp_path.iterdir()}
    validate = ["sound-library", "validate", str(file)]
    assert runner.invoke(app, validate).exit_code == 3
    assert (
        runner.invoke(
            app, [*validate, "--episode", "sample", "--operation", "trim"]
        ).exit_code
        == 3
    )
    file.write_text('{"assets":[],"assets":[]}')
    assert runner.invoke(app, validate).exit_code == 2
