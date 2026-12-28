"""Disposable external recording handoffs. No installed media tools required."""

import os
import subprocess
from collections.abc import Iterator
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

import pytest

from content_engine import narration_intake
from content_engine.batch_service import Preview
from content_engine.batch_status import export_id
from content_engine.domain import ScriptDocument
from content_engine.readiness import NarrationAssociation, NarrationScriptExport
from content_engine.storage import linux as fs
from content_engine.storage.artifacts import register
from content_engine.storage.workspace import read_manifest
from tests.test_batch_service import (
    _inventory,
    args,
    assert_unchanged,
    cli,
    package,
)
from tests.test_creative_packages import DECODER
from tests.test_editorial_policy import POLICY
from tests.test_package_planning import PROFILE


@pytest.fixture
def prepared(tmp_path: Path) -> Iterator[Path]:
    studio = tmp_path / "studio"
    (studio / "inbox").mkdir(parents=True)
    drop = studio / "narrations"
    drop.mkdir()
    package(studio)
    with patch(DECODER, return_value=subprocess.CompletedProcess([], 0)):
        cli(args(studio, Preview(tmp_path / "root", PROFILE, POLICY)), 0)
    with patch.object(narration_intake, "_probe", return_value=True):
        yield drop


def command(drop: Path, action: str = "status") -> list[str]:
    return [
        "batch",
        action,
        "--studio",
        str(drop.parent),
        "--root",
        str(drop.parents[1] / "root"),
    ]


def association(drop: Path) -> list[str]:
    ready = cli(command(drop, "discover"), 3).results[0].readiness
    assert ready and ready.export and ready.association_status == "UNBOUND"
    item = ready.candidates[0]
    assert item.audio_sha256 == sha256(b"audio").hexdigest()
    return [
        *command(drop, "associate"),
        "--episode",
        "sample",
        "--operator",
        "test",
        "--audio-sha256",
        item.audio_sha256,
        "--export-id",
        export_id(ready.export),
        "--origin",
        "EXTERNAL",
        "--provider",
        "test-provider",
    ]


def test_waiting_and_absent_directory(prepared: Path) -> None:
    before = _inventory(prepared.parents[1])
    with patch.object(fs, "writer", side_effect=AssertionError):
        assert cli(command(prepared), 0).totals.waiting == 1
    assert_unchanged(prepared.parents[1], before)
    prepared.rmdir()
    assert cli(command(prepared), 1).findings[-1].code == "INTAKE_UNAVAILABLE"


@pytest.mark.parametrize("ext", ["wav", "MP3", "m4a", "FlAc"])
def test_confirm_and_reuse(prepared: Path, ext: str) -> None:
    audio = prepared / f"sample.{ext}"
    audio.write_bytes(b"audio")
    request = association(prepared)
    first = cli(request, 0)
    ready = first.results[0].readiness
    assert ready and ready.ready_for_audio_validation and ready.association
    assert ready.association.provider_id == "test-provider"
    assert not ready.association.license_reference
    assert (
        ready.semantic
        == ready.technical
        == ready.editorial
        == ready.authorization
        == "NOT_EVALUATED"
    )
    folder = prepared.parents[1] / "root/sample"
    before = _inventory(folder)
    assert cli(request, 0) == first
    assert_unchanged(folder, before)
    assert audio.read_bytes() == b"audio"
    audio.write_bytes(b"other")
    changed = cli(command(prepared), 4).results[0].readiness
    assert changed and changed.association_status == "STALE"
    assert not changed.ready_for_audio_validation
    assert cli(request, 4).totals.conflicts == 1
    assert_unchanged(folder, before)


@pytest.mark.parametrize("other", ["sample.flac", "Sample.WAV", "sample.WAV"])
def test_ambiguous(prepared: Path, other: str) -> None:
    (prepared / "sample.wav").write_bytes(b"audio")
    request = association(prepared)
    (prepared / other).write_bytes(b"audio")
    ready = cli(request, 4).results[0].readiness
    assert ready and ready.discovery == "CONFLICT" and not ready.association
    assert len(ready.candidates) == (1 if other.startswith("Sample") else 2)
    assert all(c.status == "AMBIGUOUS" for c in ready.candidates)


@pytest.mark.parametrize(
    "kind", ["link", "hardlink", "fifo", "folder", "empty", "invalid", "unstable"]
)
def test_unsafe(prepared: Path, kind: str) -> None:
    audio = prepared / "sample.wav"
    if kind == "link":
        audio.symlink_to(PROFILE.absolute())
    elif kind == "hardlink":
        original = prepared.parent / "original"
        original.write_bytes(b"audio")
        audio.hardlink_to(original)
    elif kind == "fifo":
        os.mkfifo(audio)
    elif kind == "folder":
        audio.mkdir()
    else:
        audio.write_bytes(b"" if kind == "empty" else b"invalid")

    def probe(fd: int, extension: str) -> bool:
        if kind == "unstable":
            audio.write_bytes(b"swap")
            return True
        return False

    with patch.object(narration_intake, "_probe", probe):
        row = cli(command(prepared), 3 if kind == "empty" else 1).results[0]
    assert row.readiness and not row.readiness.ready_for_audio_validation


def test_other_names(prepared: Path) -> None:
    for name in ("sample.wav.part", "unmatched.wav", "sample.ogg", "Sample.mp3"):
        (prepared / name).write_bytes(b"bytes")
    report = cli(command(prepared), 3)
    assert {f.code for f in report.findings} == {
        "AUDIO_TEMPORARY",
        "AUDIO_UNMATCHED",
        "AUDIO_UNSUPPORTED",
    }
    assert report.totals.candidates == 0
    assert any(f.code == "AUDIO_STEM_CASE" for f in report.results[0].findings)


def test_changed_selection_or_export(prepared: Path) -> None:
    (prepared / "sample.wav").write_bytes(b"audio")
    request = association(prepared)
    request[request.index("--export-id") + 1] = "wrong"
    assert cli(request, 4).totals.conflicts == 1
    (path,) = (prepared.parent / "narration-scripts/sample").glob("*.txt")
    path.write_bytes(b"edited")
    row = cli(command(prepared), 4).results[0]
    assert row.readiness and not row.readiness.export
    assert not any(
        e.reference.kind == "narration-association"
        for e in read_manifest(prepared.parents[1] / "root/sample").entries
    )


def historical(
    root: Path, export: NarrationScriptExport, digest: str, size: int
) -> None:
    ep = export.episode_id
    original = ScriptDocument.model_validate_json(
        (root / ep / export.script.relative_path).read_bytes()
    )
    previous = original.model_copy(update={"script_id": "previous-selection"})
    ref = register(
        root,
        ep,
        previous,
        artifact_id="previous-script",
        kind="script",
        destination="artifacts/scripts/previous.json",
        media_type="application/json",
    )
    old = export.model_copy(update={"script": ref, "script_id": previous.script_id})
    key = export_id(old)
    register(
        root,
        ep,
        old,
        artifact_id=key,
        kind="narration-export",
        destination=f"artifacts/narration/{key}.json",
        media_type="application/json",
        input_ids=("import-receipt", ref.artifact_id),
    )
    evidence = NarrationAssociation(
        schema_version="1.0",
        association_id="association-previous",
        export=old,
        audio_sha256=digest,
        audio_bytes=size,
        associated_at=datetime.now(UTC),
        method="OPERATOR",
        operator_id="fixture",
        origin="OTHER",
    )
    register(
        root,
        ep,
        evidence,
        artifact_id=evidence.association_id,
        kind="narration-association",
        destination="artifacts/narration/association-previous.json",
        media_type="application/json",
        input_ids=(key,),
    )


def test_stale_script(prepared: Path) -> None:
    audio = prepared / "sample.wav"
    audio.write_bytes(b"audio")
    ready = cli(command(prepared), 3).results[0].readiness
    assert ready and ready.export
    historical(
        prepared.parents[1] / "root", ready.export, sha256(b"audio").hexdigest(), 5
    )
    stale = cli(command(prepared), 4).results[0].readiness
    assert stale and stale.association_status == "STALE"
    assert (
        stale.association
        and stale.association.export.export_sha256 == ready.export.export_sha256
    )


def test_drop_link_and_pending(prepared: Path) -> None:
    (prepared / "sample.wav").write_bytes(b"audio")
    request = association(prepared)
    marker = prepared.parents[1] / "root/.locks/sample.pending"
    marker.write_bytes(b"pending")
    assert cli(request, 1).totals.failures == 1
    assert marker.read_bytes() == b"pending"
    actual = prepared.rename(prepared.with_name("actual"))
    prepared.symlink_to(actual, target_is_directory=True)
    assert cli(command(prepared), 1).findings[-1].code == "INTAKE_UNAVAILABLE"


def test_conflict_during_confirmation(prepared: Path) -> None:
    (prepared / "sample.wav").write_bytes(b"audio")
    request = association(prepared)
    original = _inventory(prepared.parents[1] / "root/sample")
    calls = 0

    def compete(fd: int, extension: str) -> bool:
        nonlocal calls
        calls += 1
        if calls == 2:
            (prepared / "sample.mp3").write_bytes(b"other")
        return True

    with patch.object(narration_intake, "_probe", compete):
        assert cli(request, 1).totals.failures == 1
    assert_unchanged(prepared.parents[1] / "root/sample", original)


def test_dry_run_never_probes_or_binds(prepared: Path) -> None:
    (prepared / "sample.wav").write_bytes(b"audio")
    before = _inventory(prepared.parents[1])
    with (
        patch(DECODER, return_value=subprocess.CompletedProcess([], 0)),
        patch.object(narration_intake, "_probe", side_effect=AssertionError),
    ):
        result = cli(
            [
                *args(
                    prepared.parent,
                    Preview(prepared.parents[1] / "root", PROFILE, POLICY),
                ),
                "--dry-run",
            ],
            0,
        )
    assert result.dry_run and result.totals.candidates == 0
    assert_unchanged(prepared.parents[1], before)
