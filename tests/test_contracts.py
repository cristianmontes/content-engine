"""Contract boundaries and reproducible distribution examples."""

import json
from hashlib import sha256
from pathlib import Path

import pytest
from pydantic import ValidationError
from typer.testing import CliRunner

from content_engine.cli import app
from content_engine.contracts import CONTRACTS
from content_engine.domain import (
    ArtifactReference,
    GenerationProvenance,
    ScriptDocument,
)

ROOT = Path(__file__).parents[1]
EXAMPLES = ROOT / "examples"
runner = CliRunner()


@pytest.mark.parametrize("name", CONTRACTS)
def test_examples_and_export(name: str) -> None:
    path = EXAMPLES / f"{name}.json"
    if name == "editorial-policy":
        path = EXAMPLES / "policies/mythology-shorts-v1.json"
    raw = path.read_bytes()
    model = CONTRACTS[name]
    value = model.model_validate_json(raw)
    encoded = value.model_dump_json(by_alias=True, exclude_unset=True)
    assert json.loads(encoded) == json.loads(raw)
    assert model.model_validate_json(encoded) == value
    assert runner.invoke(app, ["validate", name, str(path)]).exit_code == 0
    assert path.read_bytes() == raw
    result = runner.invoke(app, ["schema", "export", name])
    assert result.exit_code == 0
    assert result.output == (ROOT / "schemas" / f"{name}.schema.json").read_text()
    assert json.loads(result.output)["properties"]["schemaVersion"]["const"] == "1.0"


@pytest.mark.parametrize(
    ("name", "key", "value"),
    [
        ("brief", "schemaVersion", "2.0"),
        ("brief", "unknown", None),
        ("brief", "topic", " \t"),
        ("brief", "episodeId", "../bad"),
        ("brief", "language", "Spanish"),
        ("brief", "targetDurationSeconds", 0),
        ("brief", "targetDurationSeconds", -1),
        ("brief", "targetDurationSeconds", True),
        ("brief", "targetDurationSeconds", "60"),
        ("profile", "targetWordsPerMinute", 0),
        ("profile", "editorialConstraints", [" "]),
        ("artifact", "sha256", "z" * 64),
        ("artifact", "sha256", "a" * 63),
        ("artifact", "mediaType", " "),
        ("artifact", "sizeBytes", -1),
        ("script", "segments", []),
        ("script", "editorialNotes", " "),
        ("provenance", "generatedAt", "2026-12-15T01:00:00+01:00"),
        ("provenance", "generatedAt", "2026-12-15T00:00:00"),
        ("provenance", "costUsd", -1),
        ("provenance", "executionSeconds", float("inf")),
        ("provenance", "configuration", {"nested": [float("nan")]}),
        ("provenance", "configuration", {"nested": [{"api_key": None}]}),
        ("provenance", "configuration", {"headers": {"Authorization": None}}),
    ],
)
def test_invalid_fields(name: str, key: str, value: object) -> None:
    data = json.loads((EXAMPLES / f"{name}.json").read_bytes())
    data[key] = value
    with pytest.raises(ValidationError):
        CONTRACTS[name].model_validate_json(json.dumps(data))


@pytest.mark.parametrize(
    "path",
    [
        "/tmp/a",
        "../x",
        "a/../b",
        "a/./b",
        "a//b",
        "C:/x",
        "C:x",
        r"C:\x",
        r"\\host\x",
        "a/NUL.txt",
        "a.",
        "%2e%2e/x",
        "",
    ],
)
def test_unsafe_paths(path: str) -> None:
    data = json.loads((EXAMPLES / "artifact.json").read_bytes())
    data["relativePath"] = path
    with pytest.raises(ValidationError):
        ArtifactReference.model_validate_json(json.dumps(data))


def test_example_dependencies_and_order() -> None:
    artifact = ArtifactReference.model_validate_json(
        (EXAMPLES / "artifact.json").read_bytes()
    )
    raw = (ROOT / artifact.relative_path).read_bytes()
    assert len(raw) == artifact.size_bytes
    assert sha256(raw).hexdigest() == artifact.sha256
    script = ScriptDocument.model_validate_json(raw)
    first, second = script.segments
    assert script.narrative_text() == first.text + "\n\n" + second.text
    manual = GenerationProvenance.model_validate_json(
        (EXAMPLES / "provenance.json").read_bytes()
    )
    assert (
        manual.prepared_input_sha256
        == sha256(script.narrative_text().encode()).hexdigest()
    )
    assert manual.model_id is None and manual.cost_usd is None
    assert manual.input_checksums == (
        sha256((EXAMPLES / "brief.json").read_bytes()).hexdigest(),
    )


@pytest.mark.parametrize(
    "change",
    [{"segmentId": "darkness"}, {"text": " "}, {"startMs": 0}, {"emphasis": ""}],
)
def test_invalid_segment(change: dict[str, object]) -> None:
    data = json.loads((EXAMPLES / "script.json").read_bytes())
    data["segments"][1].update(change)
    with pytest.raises(ValidationError):
        ScriptDocument.model_validate_json(json.dumps(data))


def test_configuration_and_zero_measurements() -> None:
    manual = GenerationProvenance.model_validate_json(
        (EXAMPLES / "provenance.json").read_bytes()
    )
    data = manual.model_dump()
    data.update(
        configuration={"layers": [None, True, {"weight": 0.5}]}, cost_usd=0, seed=0
    )
    value = GenerationProvenance.model_validate(data)
    assert value.cost_usd == value.seed == 0
    assert (
        GenerationProvenance.model_validate_json(value.model_dump_json(by_alias=True))
        == value
    )
    data["configuration"] = {"path": Path(".")}
    with pytest.raises(ValidationError):
        GenerationProvenance.model_validate(data)


def test_cli_failures(tmp_path: Path) -> None:
    path = tmp_path / "bad.json"
    args = ["validate", "brief", str(path)]
    assert runner.invoke(app, args).exit_code == 1
    for raw in ("{", '{"targetDurationSeconds":"private detail"}'):
        path.write_text(raw)
        result = runner.invoke(app, args)
        assert result.exit_code == 1
        assert result.output and "private detail" not in result.output
        assert path.read_text() == raw
    assert runner.invoke(app, ["schema", "export", "unknown"]).exit_code == 2


def test_conflicting_aliases_rejected() -> None:
    data = json.loads((EXAMPLES / "brief.json").read_bytes())
    data["episode_id"] = "another-episode"
    with pytest.raises(ValidationError):
        CONTRACTS["brief"].model_validate_json(json.dumps(data))
