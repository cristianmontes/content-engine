"""Exercise the editorial wire contract and the actual preparation workflow."""

import json
import subprocess
from collections.abc import Iterator
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from content_engine import narration_export, narration_intake
from content_engine.audiovisual.service import Stale, execute
from content_engine.batch_service import Preview
from content_engine.cli import app
from content_engine.creative_packages.receipt import verify_import
from content_engine.editorial import run_editorial
from content_engine.editorial_history import (
    EditorialBatch,
    RevisionConflict,
    load_batch,
)
from content_engine.storage.workspace import read_manifest
from tests.test_batch_service import _inventory, args, assert_unchanged, cli, package
from tests.test_creative_packages import DECODER, _cover, _edit, _files
from tests.test_editorial_policy import POLICY
from tests.test_narration_intake import association, command
from tests.test_package_planning import PROFILE


@pytest.fixture(autouse=True)
def simulated_decoder() -> Iterator[None]:
    with patch(DECODER, return_value=subprocess.CompletedProcess([], 0)):
        yield


def prepare(tmp: Path, n: int = 2) -> tuple[Path, Path, Path]:
    studio = tmp / "studio"
    (studio / "inbox").mkdir(parents=True)
    (studio / "narrations").mkdir()
    root = tmp / "root"
    data = _files(n)
    durations = [(i % 4) + 3 for i in range(n)]
    for i, d in enumerate(durations):
        _edit(data, "storyboard", f"scenes.{i}.suggestedDurationSeconds", d)
    _edit(data, "script", "targetDurationSeconds", sum(durations))
    _cover(data)
    package(studio, files=data)
    ready = cli(args(studio, Preview(root, PROFILE, POLICY)), 0).results[0].readiness
    assert ready and ready.export
    segments = [
        dict(
            segmentId=f"part{i + 1}",
            sceneId=f"s{i + 1}",
            text=f"¡Escena {i + 1}!",
            suggestedDurationSeconds=d + 1,
        )
        for i, d in enumerate(durations)
    ]
    raw = "\n\n".join(str(s["text"]) for s in segments).encode()
    rev = dict(
        episodeId="sample",
        baseExportSha256=ready.export.export_sha256,
        source="E.4",
        exportSha256=sha256(raw).hexdigest(),
        targetDurationSeconds=sum(durations) + n,
        segments=segments,
    )
    doc = tmp / "input.json"
    doc.write_text(
        json.dumps(
            dict(
                schemaVersion="1.0",
                batchId="batch-one",
                language="es-419",
                revisions=[rev],
                unchanged=[],
            )
        )
    )
    return studio, root, doc


@pytest.mark.parametrize("count", [10, 12, 15, 18])
def test_variable_scenes(tmp_path: Path, count: int) -> None:
    studio, root, doc = prepare(tmp_path, count)
    original = verify_import(root / "sample")
    before = _inventory(tmp_path)
    target = run_editorial(studio, root, "preview", document=doc)[0]
    assert_unchanged(tmp_path, before)
    assert target.seconds == sum(4 + i % 4 for i in range(count))
    active = run_editorial(studio, root, "apply", document=doc)[0]
    assert (
        active.changed
        and active.export == target.export
        and active.active_revision == "batch-one"
    )
    assert verify_import(root / "sample") == original
    assert len(list((root / "sample/artifacts/source/images").iterdir())) == count
    again = cli(args(studio, Preview(root, PROFILE, POLICY)), 0).results[0]
    assert (
        again.readiness
        and again.readiness.export == target.export
        and not again.export_created
    )
    before = _inventory(tmp_path)
    assert not run_editorial(studio, root, "apply", document=doc)[0].changed
    assert_unchanged(tmp_path, before)


@pytest.mark.parametrize(
    "key",
    [
        "sha",
        "text",
        "unknown",
        "seconds",
        "negative",
        "duplicate",
        "alias",
        "base",
        "scene",
        "segment",
        "language",
    ],
)
def test_reject(tmp_path: Path, key: str) -> None:
    studio, root, doc = prepare(tmp_path)
    data = json.loads(doc.read_bytes())
    row = data["revisions"][0]
    segment = row["segments"][0]
    if key == "sha":
        row["exportSha256"] = "0" * 64
    elif key == "text":
        segment["text"] = "edited"
    elif key == "unknown":
        row["extra"] = 1
    elif key == "seconds":
        row["targetDurationSeconds"] += 1
    elif key == "negative":
        segment["suggestedDurationSeconds"] = -3
    elif key == "duplicate":
        data["revisions"].append(row)
    elif key == "alias":
        data["batch_id"] = data.pop("batchId")
    elif key == "base":
        row["baseExportSha256"] = "1" * 64
    elif key == "scene":
        segment["sceneId"] = "different"
    elif key == "segment":
        segment["segmentId"] = "different"
    elif key == "language":
        data["language"] = "en"
    doc.write_text(json.dumps(data))
    before = _inventory(tmp_path)
    with pytest.raises((RevisionConflict, ValueError)):
        run_editorial(studio, root, "apply", document=doc)
    assert_unchanged(tmp_path, before)


def test_interruption_and_conflict(tmp_path: Path) -> None:
    studio, root, doc = prepare(tmp_path)
    old = run_editorial(studio, root, "status", episode="sample")[0]
    with patch.object(narration_export, "_register", side_effect=OSError()):
        with pytest.raises(OSError):
            run_editorial(studio, root, "apply", document=doc)
    assert (
        run_editorial(studio, root, "status", episode="sample")[0].export == old.export
    )
    revised = run_editorial(studio, root, "apply", document=doc)[0]
    assert revised.changed
    doc.write_bytes(doc.read_bytes().replace(b"E.4", b"E.5"))
    with pytest.raises(RevisionConflict):
        run_editorial(studio, root, "apply", document=doc)
    assert (
        run_editorial(studio, root, "status", episode="sample")[0].export
        == revised.export
    )


def test_rollback_stale(tmp_path: Path) -> None:
    studio, root, doc = prepare(tmp_path)
    drop = studio / "narrations"
    (drop / "sample.wav").write_bytes(b"audio")
    with patch.object(narration_intake, "_probe", return_value=True):
        bound = cli(association(drop), 0).results[0].readiness
        assert bound and bound.association
        run_editorial(studio, root, "apply", document=doc)
        with pytest.raises(Stale):
            execute("prepare", studio, root, "sample", authorized=True)
        stale = cli(command(drop), 4).results[0].readiness
        assert (
            stale
            and stale.association_status == "STALE"
            and stale.association == bound.association
        )
        for revision, code in [("original", 0), ("batch-one", 4)]:
            result = CliRunner().invoke(
                app,
                [
                    "editorial",
                    "select",
                    "--root",
                    str(root),
                    "--studio",
                    str(studio),
                    "--episode",
                    "sample",
                    "--revision",
                    revision,
                    "--json",
                ],
            )
            assert (
                result.exit_code == 0
                and json.loads(result.stdout)[0]["activeRevision"] == revision
            )
            cli(command(drop), code)
    assert (
        sum(
            e.reference.kind == "editorial-selection"
            for e in read_manifest(root / "sample").entries
        )
        == 3
    )


def test_duplicate_keys(tmp_path: Path) -> None:
    doc = tmp_path / "duplicate.json"
    doc.write_text('{"batchId":"a","batchId":"b"}')
    with pytest.raises(ValueError, match="JSON_DUPLICATE_KEY"):
        load_batch(doc)


def test_preserve_conflicting_export(tmp_path: Path) -> None:
    studio, root, doc = prepare(tmp_path)
    proposed = run_editorial(studio, root, "preview", document=doc)[0]
    path = studio / proposed.export.relative_path
    path.write_bytes(b"manual")
    before = _inventory(tmp_path)
    with pytest.raises(RevisionConflict):
        run_editorial(studio, root, "apply", document=doc)
    assert_unchanged(tmp_path, before)


def test_concurrent_rollback(tmp_path: Path) -> None:
    studio, root, doc = prepare(tmp_path)
    run_editorial(studio, root, "apply", document=doc)

    def changed(path: Path) -> tuple[EditorialBatch, str]:
        result = load_batch(path)
        if mock.call_count == 2:
            run_editorial(studio, root, "select", episode="sample", revision="original")
        return result

    with patch("content_engine.editorial.load_batch", side_effect=changed) as mock:
        with pytest.raises(RevisionConflict):
            run_editorial(studio, root, "apply", document=doc)
    assert (
        run_editorial(studio, root, "status", episode="sample")[0].active_revision
        == "original"
    )


def test_selected_episode_preserves_batch_identity(tmp_path: Path) -> None:
    studio, root, doc = prepare(tmp_path)
    data = json.loads(doc.read_bytes())
    data["unchanged"] = [{"episodeId": "other", "baseExportSha256": "a" * 64}]
    doc.write_text(json.dumps(data))
    digest = sha256(doc.read_bytes()).hexdigest()
    with pytest.raises(RevisionConflict):
        run_editorial(studio, root, "apply", document=doc, episode="missing")
    (result,) = run_editorial(studio, root, "apply", document=doc, episode="sample")
    assert result.changed and not (root / "other").exists()
    assert any(
        digest in file.read_text()
        for file in (root / "sample/artifacts").rglob("revision-*.json")
    )
