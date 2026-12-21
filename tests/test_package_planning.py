"""Planning uses synthetic snapshots and a simulated local decoder only."""

import subprocess
from collections.abc import Iterator
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from unittest.mock import Mock, patch
from zipfile import ZIP_DEFLATED

import pytest
from pydantic import TypeAdapter, ValidationError
from typer.testing import CliRunner

from content_engine.cli import app
from content_engine.creative_packages import (
    ImportPlan,
    Limits,
    PlanReport,
    VisualProfile,
    normalization,
    plan_package,
    planning,
)
from content_engine.creative_packages.contracts import Manifest
from content_engine.creative_packages.mapping import (
    Identifiers,
    MappingError,
    source_artifacts,
)
from content_engine.creative_packages.service import _run
from content_engine.domain.common import Language
from tests.test_creative_packages import (
    DECODER,
    IMAGE,
    _chunk,
    _cover,
    _edit,
    _files,
    _zip,
)

PROFILE = (
    Path(__file__).resolve().parents[1]
    / "examples/profiles/mythology-cinematic-v1.json"
)


@pytest.fixture(autouse=True)
def decoder() -> Iterator[Mock]:
    with patch(DECODER, return_value=subprocess.CompletedProcess([], 0)) as mock:
        yield mock


def complete(path: Path, profile: Path = PROFILE) -> ImportPlan:
    return plan_package(
        path,
        profile=profile,
        audience="Grupo",
        objective="Saludar",
        format_name="Relato",
    )


@pytest.mark.parametrize("tag", ["es", "eng", "en-US", "es-419", "abc-001"])
def test_language(tag: str) -> None:
    assert TypeAdapter(Language).validate_python(tag) == tag


@pytest.mark.parametrize(
    "tag", ["ES", "es-41", "es-4190", "es-4US", "es-us", "es_419", "es-٤١٩", "es-Latn"]
)
def test_bad_language(tag: str) -> None:
    with pytest.raises(ValidationError):
        TypeAdapter(Language).validate_python(tag)


def test_brief(tmp_path: Path) -> None:
    path = _zip(tmp_path, _files())
    p = plan_package(path, profile=PROFILE)
    assert p.status == "REVIEW" and p.validation.status == "VALID"
    assert p.normalized and p.normalized.brief is None and not p.normalized_fingerprint
    assert p.missing_brief_fields == ("audience", "objective", "format")
    assert p.summary.reviews == 3
    assert p.narrative and p.narrative.difference == "IDENTICAL"
    assert complete(path).status == "READY"


def test_text_roles_timing(tmp_path: Path, decoder: Mock) -> None:
    files = _files(2)
    for i, text in enumerate(("¡Árbol!", "¿Sí?")):
        _edit(files, "script", f"segments.{i}.text", text)
        _edit(files, "storyboard", f"scenes.{i}.narrationExcerpt", text)
        _edit(
            files, "storyboard", f"scenes.{i}.suggestedDurationSeconds", (3.1, 7.9)[i]
        )
    _edit(files, "script", "narrativeText", "¡Árbol! ¿Sí?")
    _edit(files, "script", "targetDurationSeconds", 11)
    _cover(files)
    p = complete(_zip(tmp_path, files))
    assert decoder.call_count == 2
    assert p.status == "READY" and p.normalized and p.normalized.brief
    assert p.target_duration_seconds == 11 and p.suggested_seconds == Decimal("11")
    assert p.scenes[0].suggested_seconds == Decimal("3.1")
    assert p.normalized.original_narrative == "¡Árbol! ¿Sí?"
    s = p.normalized.script
    assert s.narrative_text() == "¡Árbol!\n\n¿Sí?"
    assert [x.role for x in s.segments] == ["narration"] * 2
    assert (
        p.narrative
        and p.narrative.words == 2
        and p.narrative.difference == "SEPARATORS_ONLY"
    )
    assert p.narrative.neutral_segments == ("part1", "part2")
    assert (
        p.narrative.internal_sha256 == sha256(s.narrative_text().encode()).hexdigest()
    )
    for role, status in (("hook", "READY"), ("future", "REVIEW")):
        _edit(files, "script", "segments.0.role", role)
        _cover(files)
        q = complete(_zip(tmp_path, files))
        assert q.status == status and q.normalized
        assert q.normalized.script.segments[0].role == role
        assert q.normalized_fingerprint != p.normalized_fingerprint
    _edit(files, "script", "narrativeText", "¿Sí? ¡Árbol!")
    _cover(files)
    assert complete(_zip(tmp_path, files)).status == "BLOCKED"


def test_relationships(tmp_path: Path) -> None:
    files = _files(3)
    p = complete(_zip(tmp_path, files))
    assert p.status == "READY" and p.summary.scenes == 3
    assert p.characters[0].scene_ids == ("s1", "s2", "s3")
    assert p.characters[0].character_id == "c" and p.characters[0].external_id == "C"
    assert p.scenes[0].image_ids == ("scene-01",)
    assert p.references[-1].artifact_id == "scene-01"
    assert all(x.status == "VERIFIED_LOCAL" for x in p.references)
    assert len(p.artifacts) == 10
    for a in p.artifacts:
        assert a.reference.relative_path == "artifacts/source/" + a.member_path
        assert a.reference.sha256 == sha256(files[a.member_path]).hexdigest()
        assert a.reference.size_bytes == len(files[a.member_path])
    for doc in ("manifest", "storyboard"):
        _edit(
            files,
            doc,
            "referenceCatalog.0.source",
            "SOURCE-A, referencia externa de producción",
        )
    _edit(files, "storyboard", "scenes.0.scriptSegmentIds", ["part1", "part2"])
    _cover(files)
    q = complete(_zip(tmp_path, files))
    assert q.status == q.validation.status == "REVIEW" and not q.normalized_fingerprint
    assert q.scenes[0].segment_ids == ("part1", "part2")
    assert q.references[-1].status == "UNVERIFIED_EXTERNAL"
    assert q.references[-1].artifact_id is None
    _edit(files, "character-bible", "characters.0.referenceImages", ["unknown"])
    _cover(files)
    assert complete(_zip(tmp_path, files)).status == "BLOCKED"


def test_collisions(tmp_path: Path) -> None:
    ids = Identifiers()
    assert ids.assign("segment", "9_A") == "id-9-a"
    assert ids.assign("scene", "s1") == "s1"
    with pytest.raises(ValidationError):
        ids.assign("scene", "bad/path")
    files = _files(2)
    _edit(files, "manifest", "files.0.id", "SCENE_02")
    p = complete(_zip(tmp_path, files))
    assert p.status == "BLOCKED" and any(
        f.code == "IDENTIFIER_COLLISION" for f in p.findings
    )
    snap = _run(_zip(tmp_path, _files()), "validate", Limits(), VisualProfile())
    manifest = snap.documents["manifest.json"]
    assert isinstance(manifest, Manifest)
    snap.report.inventory.append(snap.report.inventory[0])
    with pytest.raises(MappingError, match="ARTIFACT_PATH_COLLISION"):
        source_artifacts(snap.report, manifest, Identifiers())


@pytest.mark.parametrize(
    "issue", ["inspect", "digest", "manifest", "decode", "identity"]
)
def test_incomplete(tmp_path: Path, issue: str) -> None:
    path = _zip(tmp_path, _files())
    snap = _run(
        path, "inspect" if issue == "inspect" else "validate", Limits(), VisualProfile()
    )
    assert snap.report.status == "VALID"
    if issue == "digest":
        snap.report.content_fingerprint = None
    elif issue == "manifest":
        snap.report.checks.manifest = "NOT_RUN"
    elif issue == "decode":
        snap.report.images[0].decode = "NOT_RUN"
    elif issue == "identity":
        snap.report.archive_sha256 = "0" * 64
    with patch.object(planning, "_run", return_value=snap):
        p = complete(path)
    assert p.status == "REVIEW" and not p.normalized and not p.normalized_fingerprint


def test_replaced_input(tmp_path: Path, decoder: Mock) -> None:
    path = _zip(tmp_path, _files())
    snap = _run(path, "validate", Limits(), VisualProfile())
    path.write_bytes(b"replacement")
    with patch.object(planning, "_run", return_value=snap):
        p = complete(path)
    assert p.status == "READY" and p.archive_sha256 == snap.report.archive_sha256
    assert decoder.call_count == 1
    assert complete(path).status == "BLOCKED"
    decoder.side_effect = FileNotFoundError()
    q = complete(_zip(tmp_path, _files()))
    assert q.status != "READY" and not q.normalized_fingerprint


def test_identity(tmp_path: Path) -> None:
    files = _files()
    path = _zip(tmp_path, files)
    p = complete(path)
    assert p.normalized_fingerprint and p == complete(path)
    for method in (0, ZIP_DEFLATED):
        q = complete(_zip(tmp_path, dict(reversed(files.items())), method))
        assert q.archive_sha256 != p.archive_sha256
        assert (q.content_fingerprint, q.normalized_fingerprint) == (
            p.content_fingerprint,
            p.normalized_fingerprint,
        )
    _edit(files, "metadata", "shortDescription", "changed")
    _edit(files, "metadata", "extension", "private")
    _cover(files)
    q = complete(_zip(tmp_path, files))
    assert (
        q.content_fingerprint != p.content_fingerprint
        and q.normalized_fingerprint == p.normalized_fingerprint
    )
    assert "private" not in q.model_dump_json()
    assert any(r.category == "metadata.json.extensions" for r in q.preservation)
    with patch.object(normalization, "POLICY_VERSION", "2.0"):
        assert complete(path).normalized_fingerprint != p.normalized_fingerprint
    profile = tmp_path / "profile.json"
    profile.write_text(PROFILE.read_text().replace("90", "91"))
    q = complete(path, profile)
    assert (
        p.profile_id == q.profile_id and p.profile_fingerprint != q.profile_fingerprint
    )
    assert (
        q.normalized_fingerprint
        and q.normalized_fingerprint != p.normalized_fingerprint
    )
    _edit(files, "script", "segments.0.text", "Adiós")
    _edit(files, "script", "narrativeText", "Adiós")
    _edit(files, "storyboard", "scenes.0.narrationExcerpt", "Adiós")
    _cover(files)
    q = complete(_zip(tmp_path, files))
    assert (
        q.normalized_fingerprint
        and q.normalized_fingerprint != p.normalized_fingerprint
    )
    files[IMAGE] = (
        files[IMAGE][:-12] + _chunk(b"tEXt", b"test\x00value") + files[IMAGE][-12:]
    )
    for doc in ("manifest", "storyboard"):
        _edit(files, doc, "referenceCatalog.0.sha256", sha256(files[IMAGE]).hexdigest())
    _cover(files)
    changed = complete(_zip(tmp_path, files))
    assert (
        changed.normalized_fingerprint
        and changed.normalized_fingerprint != q.normalized_fingerprint
    )


def test_cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    path = _zip(tmp_path, _files())
    runner = CliRunner()
    base = ["package", "plan", str(path)]
    assert runner.invoke(app, base).exit_code == 2
    opts = [*base, "--profile", str(PROFILE)]
    result = runner.invoke(app, opts)
    assert (
        result.exit_code == 3
        and "Sample" in result.output
        and "Persistence: none" in result.output
    )
    invalid = tmp_path / "bad.json"
    invalid.write_text('{"secret":"private"}')
    for args in (
        [*base, "--profile", str(invalid)],
        ["package", "plan", "missing", "--profile", str(PROFILE)],
    ):
        result = runner.invoke(app, [*args, "--json"])
        assert (
            result.exit_code == 1
            and PlanReport.model_validate_json(result.output).status == "BLOCKED"
        )
        assert "private" not in result.output

    def state() -> dict[Path, bytes]:
        return {p: p.read_bytes() if p.is_file() else b"" for p in tmp_path.rglob("*")}

    for exists in (False, True):
        if exists:
            (tmp_path / "workspaces").mkdir()
            (tmp_path / "workspaces" / "keep").write_bytes(b"existing")
        before = state()
        args = [
            *opts,
            "--audience",
            "Grupo",
            "--objective",
            "Saludar",
            "--format",
            "Relato",
            "--json",
        ]
        result = runner.invoke(app, args)
        assert (
            result.exit_code == 0 and result.output == runner.invoke(app, args).output
        )
        assert PlanReport.model_validate_json(result.output).status == "READY"
        assert not any(
            v in result.output for v in ("hidden fixture", "Hola", "Grupo", "\x1b")
        )
        assert state() == before


def test_diagnostic_wording_is_not_semantic(tmp_path: Path) -> None:
    path = _zip(tmp_path, _files())
    p = complete(path)
    snap = _run(path, "validate", Limits(), VisualProfile())
    snap.report.findings[0].message = "Alternative diagnostic wording."
    with patch.object(planning, "_run", return_value=snap):
        q = complete(path)
    assert p.findings != q.findings
    assert p.normalized_fingerprint == q.normalized_fingerprint


def test_external_language_outside_domain(tmp_path: Path) -> None:
    files = _files()
    _edit(files, "script", "language", "es-Latn")
    _cover(files)
    p = complete(_zip(tmp_path, files))
    assert p.status == "BLOCKED" and p.validation.status == "VALID"
    assert any(f.code == "LANGUAGE_UNSUPPORTED" for f in p.findings)
