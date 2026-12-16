"""Single-writer filesystem boundaries and interrupted publications."""

import json
import os
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

import pytest
from pydantic import ValidationError
from typer.testing import CliRunner

from content_engine.cli import app
from content_engine.domain import (
    ArtifactReference,
    ContentProfile,
    EpisodeBrief,
    GenerationProvenance,
    ScriptDocument,
)
from content_engine.storage.artifacts import register
from content_engine.storage.paths import StorageError, canonical_json
from content_engine.storage.verify import verify
from content_engine.storage.workspace import (
    initialize,
    inspect_workspace,
    read_manifest,
)

EX = Path(__file__).parents[1] / "examples"
BRIEF = EpisodeBrief.model_validate_json((EX / "brief.json").read_bytes())
PROFILE = ContentProfile.model_validate_json((EX / "profile.json").read_bytes())
DEST = "artifacts/data/item.bin"


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    initialize(tmp_path, BRIEF, PROFILE, "draft")
    return tmp_path / "draft"


def add(
    folder: Path,
    source: Path = EX / "script.json",
    name: str = "first",
    dest: str = DEST,
) -> ArtifactReference:
    return register(
        folder.parent,
        folder.name,
        source,
        artifact_id=name,
        kind="data",
        destination=dest,
        media_type="application/octet-stream",
    )


def test_initialize(folder: Path) -> None:
    report = inspect_workspace(folder.parent, "draft")
    assert report.artifact_count == report.total_bytes == 0
    assert report.episode_id == "prometheus"
    assert report.profile_id == PROFILE.profile_id
    assert report.workspace_id == "draft"
    assert (folder / "brief.json").read_bytes() == canonical_json(BRIEF)
    assert (folder / "profile.json").read_bytes() == canonical_json(PROFILE)
    assert verify(folder.parent, "draft").ok
    with pytest.raises(StorageError):
        initialize(folder.parent, BRIEF, PROFILE, "draft")
    assert read_manifest(folder).entries == ()


def test_invalid_init(tmp_path: Path) -> None:
    with pytest.raises(StorageError):
        initialize(tmp_path, BRIEF, PROFILE.model_copy(update={"profile_id": "other"}))
    for name in ("", "../escape", "C:drive", "bad/name"):
        with pytest.raises(ValidationError):
            initialize(tmp_path, BRIEF, PROFILE, name)
    assert not list(tmp_path.iterdir())


def test_init_failure(tmp_path: Path) -> None:
    keep = tmp_path / "keep"
    keep.mkdir()
    with patch.object(Path, "rename", side_effect=OSError), pytest.raises(OSError):
        initialize(tmp_path, BRIEF, PROFILE)
    assert list(tmp_path.iterdir()) == [keep]


@pytest.mark.parametrize("size", [0, 1048579])
def test_streaming_copy(folder: Path, size: int) -> None:
    src = folder.parent / "source"
    raw = b"\xff" * size
    src.write_bytes(raw)
    ref = add(folder, src)
    assert ref.size_bytes == size
    assert ref.sha256 == sha256(raw).hexdigest()
    assert src.read_bytes() == (folder / DEST).read_bytes() == raw
    assert not src.samefile(folder / DEST)
    second = add(folder, src, "second", "artifacts/other")
    assert second.sha256 == ref.sha256
    assert inspect_workspace(folder.parent, "draft").total_bytes == size * 2
    assert verify(folder.parent, "draft").ok


def test_json_and_dependencies(folder: Path) -> None:
    script = ScriptDocument.model_validate_json((EX / "script.json").read_bytes())
    provenance = GenerationProvenance.model_validate_json(
        (EX / "provenance.json").read_bytes()
    )
    add(folder)
    ref = register(
        folder.parent,
        "draft",
        script,
        artifact_id="script",
        kind="script",
        destination="artifacts/script.json",
        media_type="application/json",
        input_ids=("first",),
        provenance=provenance,
    )
    raw = (folder / ref.relative_path).read_bytes()
    assert raw == canonical_json(script)
    assert raw.endswith(b"}\n") and b'"editorialNotes": null' in raw
    assert "época".encode() in raw
    assert ScriptDocument.model_validate_json(raw) == script
    entry = read_manifest(folder).entries[1]
    assert entry.provenance == provenance and entry.input_ids == ("first",)
    assert sha256(raw).hexdigest() == ref.sha256


def test_no_overwrite(folder: Path) -> None:
    add(folder)
    with pytest.raises(StorageError):
        add(folder, dest="artifacts/new")
    (folder / DEST).unlink()
    with pytest.raises(StorageError):
        add(folder, name="other")
    existing = folder / "artifacts/unlisted"
    existing.write_bytes(b"keep")
    with pytest.raises(StorageError):
        add(folder, name="other", dest="artifacts/unlisted")
    assert existing.read_bytes() == b"keep"


@pytest.mark.parametrize(
    "dest",
    [
        "workspace.json",
        "profile.json",
        "manifest.json",
        "brief.json",
        "reports/file",
        "artifacts/../brief.json",
        "artifacts//a",
        "artifacts/C:x",
        "C:/x",
        r"artifacts\x",
        "/tmp/file",
        "artifacts/NUL",
    ],
)
def test_invalid_destination(folder: Path, dest: str) -> None:
    with pytest.raises((StorageError, ValidationError)):
        add(folder, dest=dest)
    assert verify(folder.parent, "draft").ok


def test_bad_sources(folder: Path) -> None:
    link = folder.parent / "link"
    link.symlink_to(EX / "brief.json")
    pipe = folder.parent / "pipe"
    os.mkfifo(pipe)
    for path in (folder, folder / "missing", link, pipe):
        with pytest.raises(StorageError):
            add(folder, path)
    assert not read_manifest(folder).entries


def test_links(folder: Path) -> None:
    outside = folder.parent / "outside"
    outside.mkdir()
    (folder / "artifacts/data").symlink_to(outside)
    with pytest.raises(StorageError):
        add(folder)
    assert not list(outside.iterdir())
    assert verify(folder.parent, "draft").findings[0].status == "invalid_path"
    alias = folder.parent / "alias"
    alias.symlink_to(folder)
    with pytest.raises(StorageError):
        initialize(folder.parent, BRIEF, PROFILE, "alias")
    assert not verify(folder.parent, "alias").ok
    root = folder.parent / "linked"
    root.symlink_to(outside)
    with pytest.raises(StorageError):
        initialize(root, BRIEF, PROFILE)


def test_manifest_link(folder: Path) -> None:
    path = folder / "manifest.json"
    copy = folder.parent / "copy"
    path.rename(copy)
    path.symlink_to(copy)
    with pytest.raises(StorageError):
        add(folder)
    assert verify(folder.parent, "draft").findings[0].status == "invalid_manifest"
    assert path.is_symlink()


def test_artifact_failure(folder: Path) -> None:
    original = (folder / "manifest.json").read_bytes()
    with patch.object(Path, "hardlink_to", side_effect=OSError), pytest.raises(OSError):
        add(folder)
    assert not list((folder / DEST).parent.iterdir())
    assert (folder / "manifest.json").read_bytes() == original
    assert verify(folder.parent, "draft").ok


def test_manifest_failure(folder: Path) -> None:
    add(folder)
    original = (folder / "manifest.json").read_bytes()
    with (
        patch.object(Path, "replace", side_effect=OSError),
        pytest.raises(StorageError, match="unregistered"),
    ):
        add(folder, name="second", dest="artifacts/second")
    assert (folder / "manifest.json").read_bytes() == original
    report = verify(folder.parent, "draft")
    assert not report.ok
    assert [f.status for f in report.findings] == ["valid", "unregistered"]
    assert (folder / "artifacts/second").read_bytes() == (
        EX / "script.json"
    ).read_bytes()


def test_integrity(folder: Path) -> None:
    ref = add(folder)
    path = folder / DEST
    for data, expected in [
        (b"x" * ref.size_bytes, "checksum_mismatch"),
        (b"x", "size_mismatch"),
    ]:
        path.write_bytes(data)
        before = path.stat().st_mtime_ns
        report = verify(folder.parent, "draft")
        assert not report.ok and report.findings[0].status == expected
        assert path.read_bytes() == data and path.stat().st_mtime_ns == before
    path.unlink()
    assert verify(folder.parent, "draft").findings[0].status == "missing"
    path.symlink_to(EX / "script.json")
    assert verify(folder.parent, "draft").findings[0].status == "invalid_path"


def test_invalid_manifest_and_metadata(folder: Path) -> None:
    add(folder)
    path = folder / "manifest.json"
    data = json.loads(path.read_bytes())
    data["entries"] *= 2
    path.write_text(json.dumps(data))
    assert verify(folder.parent, "draft").findings[0].status == "invalid_manifest"
    (folder / "brief.json").write_bytes((EX / "brief.json").read_bytes())
    assert verify(folder.parent, "draft").findings[0].status == "invalid_metadata"


def test_cli(tmp_path: Path) -> None:
    runner = CliRunner()
    root = ["--root", str(tmp_path)]
    init = [
        "workspace",
        "init",
        *root,
        "--brief",
        str(EX / "brief.json"),
        "--profile",
        str(EX / "profile.json"),
    ]
    assert runner.invoke(app, init).exit_code == 0
    assert runner.invoke(app, init).exit_code == 1
    args = [
        "artifact",
        "register",
        *root,
        "--workspace",
        "prometheus",
        "--id",
        "script",
        "--source",
        str(EX / "script.json"),
        "--destination",
        DEST,
        "--kind",
        "script",
        "--media-type",
        "application/json",
    ]
    assert runner.invoke(app, args).exit_code == 0
    assert runner.invoke(app, args).exit_code == 1
    inspect = runner.invoke(
        app, ["workspace", "inspect", *root, "prometheus", "--json"]
    )
    assert json.loads(inspect.output)["artifactCount"] == 1
    check = ["workspace", "verify", *root, "prometheus", "--json"]
    assert runner.invoke(app, check).exit_code == 0
    (tmp_path / "prometheus" / DEST).unlink()
    result = runner.invoke(app, check)
    assert result.exit_code == 1 and not json.loads(result.output)["ok"]


def test_missing_artifact_cannot_become_directory(folder: Path) -> None:
    add(folder)
    (folder / DEST).unlink()
    with pytest.raises(StorageError):
        add(folder, name="next", dest=DEST + "/nested")
    assert not (folder / DEST).exists()


def test_unknown_input_rejected_before_publication(folder: Path) -> None:
    with pytest.raises(ValidationError):
        register(
            folder.parent,
            "draft",
            EX / "script.json",
            artifact_id="second",
            kind="script",
            media_type="application/json",
            destination=DEST,
            input_ids=("unknown",),
        )
    assert not (folder / DEST).exists()
    assert verify(folder.parent, "draft").ok
