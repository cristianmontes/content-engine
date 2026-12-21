"""Reusable editorial inputs, agreement and public planning evidence."""

import json
import subprocess
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import patch

import pytest
from pydantic import ValidationError
from typer.testing import CliRunner

from content_engine.cli import app
from content_engine.creative_packages import PlanReport, plan_package
from content_engine.creative_packages.editorial import resolve_editorial
from content_engine.domain import EditorialPolicy
from content_engine.storage.paths import canonical_json
from tests.test_creative_packages import DECODER, _cover, _edit, _files, _zip
from tests.test_package_planning import PROFILE

POLICY = PROFILE.parents[1] / "policies/mythology-shorts-v1.json"
FIELDS = ("audience", "objective", "format")


@pytest.fixture
def policy() -> EditorialPolicy:
    return EditorialPolicy.model_validate_json(POLICY.read_bytes())


@pytest.fixture
def archive(tmp_path: Path) -> Iterator[Path]:
    with patch(DECODER, return_value=subprocess.CompletedProcess([], 0)):
        yield _zip(tmp_path, _files())


def test_contract(policy: EditorialPolicy) -> None:
    data = json.loads(POLICY.read_bytes())
    raw = canonical_json(policy)
    assert json.loads(raw) == data
    assert policy.audience.startswith("Público general")
    assert policy.display_name.encode() in raw
    for field in data:
        partial = data.copy()
        del partial[field]
        with pytest.raises(ValidationError):
            EditorialPolicy.model_validate(partial)
        for value in (None, "", " \n", False, 1, ["bad"]):
            with pytest.raises(ValidationError):
                EditorialPolicy.model_validate(data | {field: value})
    for change in (
        {"policyId": "../BAD"},
        {"schemaVersion": "2.0"},
        {"episodeId": "x"},
    ):
        with pytest.raises(ValidationError):
            EditorialPolicy.model_validate(data | change)


def test_resolution(policy: EditorialPolicy) -> None:
    assert resolve_editorial().missing == FIELDS
    single = resolve_editorial(audience="A")
    assert single.missing == ("objective", "format")
    assert single.provenance.audience == "explicit"
    assert single.provenance.format == "missing"
    sourced = resolve_editorial(policy, objective=policy.objective)
    assert sourced.objective == policy.objective
    assert sourced.provenance.objective == "both"
    assert resolve_editorial(
        policy, audience=policy.audience + " "
    ).provenance.conflicts == ("audience",)
    assert sourced.provenance.format == "policy"
    assert sourced.provenance.policy_id == policy.policy_id
    assert sourced.missing == sourced.provenance.conflicts == ()
    with pytest.raises(ValidationError):
        resolve_editorial(policy, format_name="  ")


@pytest.mark.parametrize("field", FIELDS)
def test_conflict(archive: Path, field: str) -> None:
    args = [
        "package",
        "plan",
        str(archive),
        "--profile",
        str(PROFILE),
        "--policy",
        str(POLICY),
        "--" + field,
        "Other input",
        "--json",
    ]
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 3 and "Other input" not in result.output
    p = PlanReport.model_validate_json(result.output)
    assert p.editorial and p.editorial.conflicts == (field,)
    assert getattr(p.editorial, field) == "conflict"
    assert p.status == "REVIEW" and not p.normalized_fingerprint
    assert p.missing_brief_fields == ()
    assert [(f.code, f.field) for f in p.findings if f.severity == "REVIEW"] == [
        ("EDITORIAL_VALUE_CONFLICT", field)
    ]


def test_multiple(archive: Path) -> None:
    p = plan_package(
        archive,
        profile=PROFILE,
        policy=POLICY,
        audience="a",
        objective="o",
        format_name="f",
    )
    assert p.editorial and p.editorial.conflicts == FIELDS
    assert p.normalized and p.normalized.brief is None
    assert p.normalized.draft.audience is None and p.summary.reviews == 3
    assert (
        plan_package(archive, profile=PROFILE, policy=POLICY, objective=" ").status
        == "BLOCKED"
    )
    archive.write_bytes(b"invalid")
    blocked = plan_package(archive, profile=PROFILE, policy=POLICY, audience="a")
    assert (
        blocked.status == "BLOCKED"
        and blocked.editorial
        and blocked.editorial.conflicts
    )


def test_identity(archive: Path, policy: EditorialPolicy, tmp_path: Path) -> None:
    other = tmp_path / "other.json"
    other.write_bytes(canonical_json(policy))
    p = plan_package(archive, profile=PROFILE, policy=POLICY)
    assert p.status == "READY" and p.normalized_fingerprint and p.editorial
    assert p == plan_package(archive, profile=PROFILE, policy=other)
    manual = plan_package(
        archive,
        profile=PROFILE,
        audience=policy.audience,
        objective=policy.objective,
        format_name=policy.format,
    )
    mixed = plan_package(
        archive,
        profile=PROFILE,
        policy=POLICY,
        audience=policy.audience,
        objective=policy.objective,
        format_name=policy.format,
    )
    assert (
        p.normalized_fingerprint
        == manual.normalized_fingerprint
        == mixed.normalized_fingerprint
    )
    assert p.normalized == manual.normalized == mixed.normalized
    assert manual.editorial and manual.editorial.policy_id is None
    assert mixed.editorial and mixed.editorial.format == "both"
    data = json.loads(other.read_bytes())
    for change in (
        {"displayName": "Otro nombre"},
        {"policyId": "other"},
        {"format": "Nuevo relato"},
    ):
        other.write_text(json.dumps(data | change))
        q = plan_package(archive, profile=PROFILE, policy=other)
        assert (
            q.editorial
            and q.editorial.policy_fingerprint != p.editorial.policy_fingerprint
        )
        assert q.normalized_fingerprint and (
            p.normalized_fingerprint != q.normalized_fingerprint
        ) == ("format" in change)


def test_cli(
    archive: Path,
    policy: EditorialPolicy,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()
    base = ["package", "plan"]
    assert "--policy" in runner.invoke(app, [*base, "--help"]).output
    args = [*base, str(archive), "--profile", str(PROFILE), "--json"]
    before = archive.read_bytes()
    with_policy = [*args, "--policy", str(POLICY)]
    result = runner.invoke(app, with_policy)
    assert (
        result.exit_code == 0
        and result.output == runner.invoke(app, with_policy).output
    )
    assert policy.audience not in result.output and "\x1b" not in result.output
    assert PlanReport.model_validate_json(result.output).status == "READY"
    assert runner.invoke(app, args).exit_code == 3
    assert list(tmp_path.iterdir()) == [archive] and archive.read_bytes() == before
    invalid = tmp_path / "invalid.json"
    for raw in (
        None,
        b"{",
        b'{"unexpected":"private"}',
        b'{"policyId":"a","policyId":"b"}',
    ):
        if raw is not None:
            invalid.write_bytes(raw)
        result = runner.invoke(app, [*args, "--policy", str(invalid)])
        assert result.exit_code == 1 and "private" not in result.output
        p = PlanReport.model_validate_json(result.output)
        assert p.status == "BLOCKED" and not p.normalized_fingerprint
        assert [f.code for f in p.findings if f.severity in ("REVIEW", "ERROR")] == [
            "POLICY_INVALID"
        ]


def test_external(archive: Path, tmp_path: Path) -> None:
    files = _files()
    for doc in ("manifest", "storyboard"):
        _edit(
            files,
            doc,
            "referenceCatalog.0.source",
            "SOURCE-A, referencia externa de producción",
        )
    _cover(files)
    p = plan_package(_zip(tmp_path, files), profile=PROFILE, policy=POLICY)
    assert p.status == "REVIEW" and p.normalized and p.normalized.brief
    assert not p.normalized_fingerprint and p.summary.external_references == 1
    assert any(f.code == "REFERENCE_EXTERNAL_UNVERIFIED" for f in p.findings)
