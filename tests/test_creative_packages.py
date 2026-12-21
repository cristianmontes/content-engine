"""Small synthetic wire packages. The test suite never calls a real decoder."""

import json
import stat
import struct
import subprocess
import zlib
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import pytest
from typer.testing import CliRunner

from content_engine.cli import app
from content_engine.creative_packages import (
    Limits,
    PackageReport,
    VisualProfile,
    inspect_package,
    validate_package,
)

type Files = dict[str, bytes]
IMAGE = "images/scene-01.png"
DECODER = "content_engine.creative_packages.images.subprocess.run"


def _chunk(kind: bytes, data: bytes) -> bytes:
    return (
        struct.pack(">I", len(data))
        + kind
        + data
        + struct.pack(">I", zlib.crc32(kind + data))
    )


def _png(w: int = 1, h: int = 1, color: int = 2) -> bytes:
    header = struct.pack(">IIBBBBB", w, h, 8, color, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", header)
        + _chunk(b"IDAT", zlib.compress(bytes(4)))
        + _chunk(b"IEND", b"")
    )


def _document(**values: object) -> bytes:
    return json.dumps(dict(schemaVersion="1.0", episodeId="sample", **values)).encode()


def _files(n: int = 1) -> Files:
    links = [
        dict(
            sceneId=f"s{i}",
            characters=["C"],
            imagePath=f"images/scene-{i:02}.png",
            referenceImages=["ref"],
        )
        for i in range(1, n + 1)
    ]
    data = {f"images/scene-{i:02}.png": _png() for i in range(1, n + 1)}
    refs = [
        dict(
            id="ref",
            source=IMAGE,
            description="test",
            sha256=sha256(data[IMAGE]).hexdigest(),
        )
    ]
    scenes = [
        dict(
            **link,
            order=i,
            scriptSegmentIds=[f"part{i}"],
            narrationExcerpt="Hola",
            narrativePurpose="open",
            visualDescription="test",
            environment="test",
            shotType="test",
            cameraAngle="test",
            composition="test",
            lighting="test",
            colorPalette=["red"],
            emotionalTone="test",
            imagePrompt="hidden fixture text",
            framing="center",
            suggestedCameraMotion="test",
            suggestedDurationSeconds=10 / n,
        )
        for i, link in enumerate(links, 1)
    ]
    quality = [
        dict(
            sceneId=f"s{i}",
            status="approved",
            width=1,
            height=1,
            aspectDeviationPercent=0,
            coverLossPercent=0,
            horizontalCropSourcePixels=0,
            scaleToCover=1,
            review="test",
            composition="test",
            motion="test",
            anatomy="test",
            narrativeMatch="test",
            cinematography="test",
        )
        for i in range(1, n + 1)
    ]
    data.update(
        {
            "script.json": _document(
                language="es-419",
                title="Sample",
                targetDurationSeconds=10,
                wordCount=n,
                narrativeText=" ".join(["Hola"] * n),
                segments=[
                    dict(id=f"part{i}", order=i, text="Hola") for i in range(1, n + 1)
                ],
            ),
            "storyboard.json": _document(
                scenes=scenes,
                timing="draft",
                referenceCatalog=refs,
                target=dict(width=1, height=1),
            ),
            "metadata.json": _document(
                title="Sample",
                alternativeTitles=[],
                shortDescription="test",
                extendedDescription="test",
                hashtags=[],
                keywords=[],
                thumbnailText="test",
                category="test",
            ),
            "research.json": _document(
                mythology="test",
                selectedVersion="test",
                sources=[dict(work="test", url="https://example.org", finding="test")],
                adaptations=[],
            ),
            "character-bible.json": _document(
                characters=[
                    dict(
                        id="C",
                        name="Character",
                        apparentAge=20,
                        appearance="test",
                        facialFeatures="test",
                        hairAndBeard="test",
                        build="test",
                        clothing="test",
                        accessories="test",
                        colorPalette="red",
                        invariants=["test"],
                        referenceImages=[IMAGE],
                    )
                ],
                visualGuide=dict(
                    aesthetic="test",
                    artDirection="test",
                    lighting="test",
                    architecture="test",
                    setting="test",
                    color=["red"],
                    scale="test",
                ),
            ),
            "quality-report.json": _document(
                requested=n,
                generated=n,
                approved=n,
                reviewMethod="test",
                regenerations=[],
                scenes=quality,
            ),
            "manifest.json": _document(
                packageType="creative-package",
                status="complete",
                generatedAt="2026-01-01T00:00:00Z",
                requestedScenes=n,
                generatedImages=n,
                includedImages=n,
                referenceCatalog=refs,
                files=[],
                scenes=links,
            ),
        }
    )
    _cover(data)
    return data


def _edit(data: Files, name: str, key: str, value: object) -> None:
    doc = json.loads(data[name + ".json"])
    obj = doc
    *parents, last = key.split(".")
    for part in parents:
        obj = obj[int(part) if part.isdigit() else part]
    obj[last] = value
    data[name + ".json"] = json.dumps(doc).encode()


def _cover(data: Files) -> None:
    _edit(
        data,
        "manifest",
        "files",
        [
            dict(
                id=Path(k).stem,
                path=k,
                sizeBytes=len(v),
                sha256=sha256(v).hexdigest(),
                mimeType="image/png" if k.endswith(".png") else "application/json",
            )
            for k, v in data.items()
            if k != "manifest.json"
        ],
    )


def _zip(tmp: Path, files: Files, method: int = 0) -> Path:
    path = tmp / "renamed.zip"
    with ZipFile(path, "w", compression=method) as z:
        for k, v in files.items():
            z.writestr("sample/" + k, v)
    return path


def codes(r: PackageReport) -> set[str]:
    return {x.code for x in r.findings}


def test_identity(tmp_path: Path) -> None:
    files = _files(3)
    path = _zip(tmp_path, files)
    original = inspect_package(path)
    assert original.status == "VALID" and original.checks.decoding == "NOT_RUN"
    assert original == inspect_package(path)
    assert original.archive_sha256 == sha256(path.read_bytes()).hexdigest()
    assert original.content_fingerprint
    assert original.editorial and original.editorial.scenes == 3
    assert original.editorial.suggested_seconds == pytest.approx(10)
    assert {"IMAGE_DUPLICATE", "IMAGE_PROFILE_DEVIATION"} <= codes(original)
    reordered = inspect_package(
        _zip(tmp_path, dict(reversed(files.items())), ZIP_DEFLATED)
    )
    assert reordered.archive_sha256 != original.archive_sha256
    assert reordered.content_fingerprint == original.content_fingerprint
    files["manifest.json"] += b" "
    assert (
        inspect_package(_zip(tmp_path, files)).content_fingerprint
        != original.content_fingerprint
    )


@pytest.mark.parametrize(
    "path", ["../a", "/x", "D:x", r"\\host\x", r"x\y", "a//b", "aux.json", "a.zip"]
)
def test_unsafe_member(tmp_path: Path, path: str) -> None:
    report = inspect_package(_zip(tmp_path, {path: b"data"}))
    assert "ARCHIVE_UNSAFE_PATH" in codes(report)
    assert not report.inventory


@pytest.mark.parametrize(("first", "second"), [("a", "A"), ("é", "e\u0301")])
def test_collisions(tmp_path: Path, first: str, second: str) -> None:
    assert "ARCHIVE_DUPLICATE_ENTRY" in codes(
        inspect_package(_zip(tmp_path, {first + ".json": b"", second + ".json": b""}))
    )


def test_duplicates_and_special(tmp_path: Path) -> None:
    p = _zip(tmp_path, {"a.json": b""})
    with ZipFile(p, "a") as z, pytest.warns(UserWarning):
        z.writestr("sample/a.json", b"")
    assert "ARCHIVE_DUPLICATE_ENTRY" in codes(inspect_package(p))
    for mode in (stat.S_IFLNK, stat.S_IFIFO):
        info = ZipInfo("sample/x.json")
        info.external_attr = mode << 16
        with ZipFile(p, "w") as z:
            z.writestr(info, b"data")
        assert "ARCHIVE_SPECIAL_ENTRY" in codes(inspect_package(p))


@pytest.mark.parametrize(
    "limits",
    [
        Limits(source_bytes=1),
        Limits(entries=1),
        Limits(json_bytes=1),
        Limits(total_bytes=1),
        Limits(image_bytes=1),
        Limits(ratio=1),
    ],
)
def test_limits(tmp_path: Path, limits: Limits) -> None:
    assert "ARCHIVE_LIMIT_EXCEEDED" in codes(
        inspect_package(_zip(tmp_path, _files(), ZIP_DEFLATED), limits=limits)
    )


@pytest.mark.parametrize(
    ("offset", "code"),
    [(8, "ARCHIVE_ENCRYPTED"), (10, "ARCHIVE_UNSUPPORTED"), (20, "ARCHIVE_INVALID")],
)
def test_bad_central_metadata(tmp_path: Path, offset: int, code: str) -> None:
    p = _zip(tmp_path, {"a.json": b"123"})
    raw = bytearray(p.read_bytes())
    raw[raw.index(b"PK\x01\x02") + offset] ^= 1
    p.write_bytes(raw)
    assert code in codes(inspect_package(p))


def test_malformed_zip(tmp_path: Path) -> None:
    p = _zip(tmp_path, {"a.json": b"unique-data"})
    raw = p.read_bytes()
    for data in (
        raw[:-2],
        b"invalid",
        raw.replace(b"sample/", b"sample\0"),
        raw.replace(b"a.json", b"b.json", 1),
    ):
        p.write_bytes(data)
        assert inspect_package(p).status == "INVALID"
    p.write_bytes(raw.replace(b"unique-data", b"change-data"))
    assert "ARCHIVE_CRC_INVALID" in codes(inspect_package(p))


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        (b"\xff", "JSON_INVALID"),
        (b"{", "JSON_INVALID"),
        (b"[]", "JSON_INVALID_ROOT"),
        (b'{"x":{"a":0,"a":1}}', "JSON_DUPLICATE_KEY"),
        (b"[" * 60 + b"]" * 60, "JSON_LIMIT_EXCEEDED"),
        (b'{"x":NaN}', "JSON_NONFINITE"),
        (b'{"x":Infinity}', "JSON_NONFINITE"),
        (b'{"x":1e999}', "JSON_NONFINITE"),
    ],
)
def test_bad_json(tmp_path: Path, raw: bytes, code: str) -> None:
    files = _files()
    files["metadata.json"] = raw
    _cover(files)
    r = inspect_package(_zip(tmp_path, files))
    assert code in codes(r) and r.status == "INVALID"
    assert "hidden fixture text" not in r.model_dump_json()


@pytest.mark.parametrize(
    ("doc", "field", "value", "code"),
    [
        ("manifest", "generatedImages", True, "DOCUMENT_STRUCTURE_UNSUPPORTED"),
        ("script", "episodeId", "other", "EPISODE_MISMATCH"),
        ("script", "segments.1.id", "part1", "IDENTIFIER_DUPLICATE"),
        ("script", "segments.0.order", 2, "SEGMENT_ORDER"),
        ("script", "narrativeText", "different", "NARRATIVE_MISMATCH"),
        ("metadata", "title", "different", "TITLE_MISMATCH"),
        ("storyboard", "scenes.0.suggestedDurationSeconds", 1.1, "DURATION_MISMATCH"),
        (
            "storyboard",
            "scenes.0.suggestedDurationSeconds",
            True,
            "DOCUMENT_STRUCTURE_UNSUPPORTED",
        ),
        ("storyboard", "scenes.0.order", 2, "SCENE_ORDER"),
        (
            "storyboard",
            "scenes.0.scriptSegmentIds",
            ["absent"],
            "SEGMENT_REFERENCE_INVALID",
        ),
        (
            "storyboard",
            "scenes.0.imagePath",
            "images/no.png",
            "IMAGE_REFERENCE_INVALID",
        ),
        ("storyboard", "scenes.0.characters", ["other"], "CHARACTER_REFERENCE_INVALID"),
        ("storyboard", "timing", {"random": "shape"}, "DOCUMENT_STRUCTURE_UNSUPPORTED"),
        (
            "character-bible",
            "characters.0.referenceImages",
            ["missing"],
            "REFERENCE_UNKNOWN",
        ),
        ("quality-report", "scenes.0.sceneId", "missing", "SCENE_REFERENCE_INVALID"),
        ("quality-report", "approved", 1, "SCENE_COUNT_MISMATCH"),
        ("quality-report", "generated", 1, "GENERATION_COUNT_MISMATCH"),
        ("quality-report", "scenes.0.attempts", 2, "QUALITY_MISMATCH"),
        ("manifest", "files.0.path", "../x", "DOCUMENT_STRUCTURE_UNSUPPORTED"),
        ("manifest", "files.0.sha256", "0" * 64, "MANIFEST_HASH_MISMATCH"),
        ("manifest", "files.0.sizeBytes", 0, "MANIFEST_SIZE_MISMATCH"),
        ("manifest", "files.0.id", "scene-02", "MANIFEST_DUPLICATE"),
        (
            "manifest",
            "referenceCatalog.0.source",
            "images/gone.png",
            "REFERENCE_UNKNOWN",
        ),
        ("manifest", "referenceCatalog.0.sha256", "0" * 64, "REFERENCE_HASH_MISMATCH"),
        ("manifest", "status", "partial", "DOCUMENT_STRUCTURE_UNSUPPORTED"),
        ("manifest", "episode_id", "sample", "DOCUMENT_STRUCTURE_UNSUPPORTED"),
    ],
)
def test_rejections(
    tmp_path: Path, doc: str, field: str, value: object, code: str
) -> None:
    data = _files(2)
    _edit(data, doc, field, value)
    if doc != "manifest":
        _cover(data)
    r = inspect_package(_zip(tmp_path, data))
    assert r.status == "INVALID" and code in codes(r)
    if r.checks.manifest == "FAIL":
        assert r.content_fingerprint is None


def test_coverage(tmp_path: Path) -> None:
    data = _files()
    del data[IMAGE]
    r = inspect_package(_zip(tmp_path, data))
    assert r.status == "INVALID" and "ARTIFACT_MISSING" in codes(r)
    data = _files()
    del data["metadata.json"]
    assert "DOCUMENT_MISSING" in codes(inspect_package(_zip(tmp_path, data)))
    data = _files()
    data["images/extra.png"] = _png()
    r = inspect_package(_zip(tmp_path, data))
    assert "ARTIFACT_ORPHANED" in codes(r) and not r.content_fingerprint


@pytest.mark.parametrize(
    "timing",
    [
        {"targetDurationSeconds": 10.0, "provisional": True, "description": "sample"},
        {"targetDurationSeconds": 10, "status": "x", "note": "sample"},
        {
            "targetDurationSeconds": 10,
            "status": "x",
            "profileId": "voice",
            "wordsPerMinute": 90,
        },
    ],
)
def test_known_variants(tmp_path: Path, timing: dict[str, object]) -> None:
    data = _files()
    _edit(data, "storyboard", "timing", timing)
    _edit(
        data,
        "storyboard",
        "scenes.0.framing",
        dict(aspectRatio="1:1", fit="cover", position="center"),
    )
    _edit(data, "storyboard", "scenes.0.colorPalette", "red")
    _edit(data, "character-bible", "characters.0.apparentAge", "adult")
    _edit(data, "character-bible", "characters.0.accessories", [])
    _edit(data, "character-bible", "characters.0.invariants", "red")
    _edit(data, "character-bible", "characters.0.colorPalette", ["red"])
    _edit(data, "character-bible", "visualGuide.color", "red")
    _edit(data, "quality-report", "scenes.0.approvedAsset", IMAGE)
    _edit(data, "quality-report", "scenes.0.attempts", 2)
    _edit(data, "quality-report", "generated", 2)
    _edit(
        data,
        "quality-report",
        "regenerations",
        [
            dict(
                sceneId="s1",
                reason="test",
                result="test",
                newReference=["ref"],
                originalReference=[],
                originalPrompt="sample",
                newPrompt="sample",
                rejectedSha256="0" * 64,
            )
        ],
    )
    _edit(data, "manifest", "generatedImages", 2)
    _edit(data, "manifest", "packageType", "creative-package-v1")
    _edit(data, "metadata", "newMetadata", {"nested": ["not in report"]})
    _cover(data)
    for field in ("width", "height"):
        _edit(data, "manifest", "files.0." + field, 1)
    report = inspect_package(_zip(tmp_path, data))
    assert report.status == "VALID" and "DOCUMENT_ADDITIVE_FIELDS" in codes(report)
    assert "not in report" not in report.model_dump_json()
    assert {
        "manifest:dimensions",
        "age:text",
        "regeneration:list",
        "quality:attempts",
        "framing:object",
    } <= set(report.variants)


def test_unsupported_document(tmp_path: Path) -> None:
    data = _files()
    data["script.json"] = b'{"schemaVersion":"9.0"}'
    _cover(data)
    r = inspect_package(_zip(tmp_path, data))
    assert r.status == "REVIEW" and r.checks.semantics == "NOT_RUN"
    assert codes(r) == {"DOCUMENT_VERSION_UNSUPPORTED", "IMAGE_PROFILE_DEVIATION"}
    _edit(data, "manifest", "packageType", "future")
    r = inspect_package(_zip(tmp_path, data))
    assert r.status == "REVIEW" and "PACKAGE_TYPE_UNSUPPORTED" in codes(r)
    assert not r.content_fingerprint


def test_external_and_ambiguous(tmp_path: Path) -> None:
    data = _files(2)
    for doc in ("manifest", "storyboard"):
        _edit(
            data,
            doc,
            "referenceCatalog.0.source",
            "SOURCE-A, referencia externa de producción",
        )
    _edit(data, "storyboard", "scenes.0.scriptSegmentIds", ["part1", "part2"])
    _cover(data)
    r = inspect_package(_zip(tmp_path, data))
    assert r.status == "REVIEW"
    assert r.external_references[0].id == "ref"
    assert r.external_references[0].sha256 == sha256(data[IMAGE]).hexdigest()
    assert r.checks.external_references == "UNAVAILABLE"
    assert {"REFERENCE_EXTERNAL_UNVERIFIED", "SEGMENT_MAPPING_AMBIGUOUS"} <= codes(r)


@pytest.mark.parametrize(
    "raw",
    [
        b"invalid",
        _png(0),
        _png(2, 2, 1),
        _png(9000),
        _png(6000, 6000),
        _png()[:30] + b"bad",
    ],
)
def test_bad_images(tmp_path: Path, raw: bytes) -> None:
    data = _files()
    data[IMAGE] = raw
    _cover(data)
    with patch(DECODER) as decoder:
        result = validate_package(_zip(tmp_path, data))
        decoder.assert_not_called()
    assert "IMAGE_INVALID" in codes(result)
    assert result.status == "INVALID" and result.checks.headers == "FAIL"


def test_depth(tmp_path: Path) -> None:
    data = _files()
    data[IMAGE] = data[IMAGE][:-12]
    for doc in ("storyboard", "manifest"):
        _edit(data, doc, "referenceCatalog.0.sha256", sha256(data[IMAGE]).hexdigest())
    _cover(data)
    path = _zip(tmp_path, data)
    profile = VisualProfile(
        target_width=1, target_height=1, minimum_width=1, minimum_height=1
    )
    inspected = inspect_package(path, profile=profile)
    assert inspected.status == "VALID" and inspected.images[0].profile_pass
    with patch(DECODER) as decoder:
        r = validate_package(path)
        decoder.assert_not_called()
    assert r.status == "INVALID" and r.checks.decoding == "FAIL"


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (FileNotFoundError(), "IMAGE_DECODER_UNAVAILABLE"),
        (subprocess.TimeoutExpired("ffmpeg", 1), "IMAGE_DECODE_TIMEOUT"),
    ],
)
def test_unavailable(tmp_path: Path, error: Exception, expected: str) -> None:
    with patch(DECODER, side_effect=error):
        result = validate_package(_zip(tmp_path, _files()))
    assert result.status == "REVIEW" and expected in codes(result)
    assert result.checks.decoding == "UNAVAILABLE" and result.summary.decoded == 0


def test_decoder_rejection(tmp_path: Path) -> None:
    with patch(
        DECODER, return_value=subprocess.CompletedProcess([], 1, stderr=b"private")
    ) as run:
        result = validate_package(_zip(tmp_path, _files()))
    assert "IMAGE_DECODE_FAILED" in codes(result)
    assert "private" not in result.model_dump_json()
    assert run.call_args.kwargs["shell"] is False
    assert run.call_args.kwargs["stderr"] == subprocess.DEVNULL
    assert run.call_args.kwargs["timeout"] == 10


def test_package_cli(tmp_path: Path) -> None:
    runner = CliRunner()
    path = _zip(tmp_path, _files())
    args = ["package", "validate", str(path), "--json"]
    with patch(DECODER, return_value=subprocess.CompletedProcess([], 0)) as run:
        text = runner.invoke(app, ["package", "inspect", str(path)])
        assert text.exit_code == 0 and "Header inspection only" in text.output
        run.assert_not_called()
        result = runner.invoke(app, args)
        assert result.exit_code == 0
        assert json.loads(result.stdout)["summary"]["decoded"] == 1
        assert runner.invoke(app, args).stdout == result.stdout
    with patch(DECODER, side_effect=FileNotFoundError()):
        review = runner.invoke(app, args)
        assert review.exit_code == 3 and json.loads(review.stdout)["status"] == "REVIEW"
    path.write_bytes(b"bad")
    bad = runner.invoke(app, args)
    assert bad.exit_code == 1 and json.loads(bad.stdout)["status"] == "INVALID"
    args[2] = str(tmp_path / "missing.zip")
    missing = runner.invoke(app, args)
    assert missing.exit_code == 1 and json.loads(missing.stdout)["status"] == "INVALID"
    assert runner.invoke(app, ["package", "validate"]).exit_code == 2


def test_corrupt_pixel_stream_with_valid_chunk_crc(tmp_path: Path) -> None:
    data = _files()
    data[IMAGE] = (
        _png()[:33] + _chunk(b"IDAT", zlib.compress(bytes(4096))) + _chunk(b"IEND", b"")
    )
    for name in ("manifest", "storyboard"):
        _edit(data, name, "referenceCatalog.0.sha256", sha256(data[IMAGE]).hexdigest())
    _cover(data)
    with patch(DECODER) as run:
        report = validate_package(_zip(tmp_path, data))
        run.assert_not_called()
    assert report.checks.headers == "PASS" and report.checks.decoding == "FAIL"
    assert report.checks.manifest == "PASS" and report.status == "INVALID"


@pytest.mark.parametrize(
    "raw,code", [(b"PK\x03\x04", "ARCHIVE_NESTED"), (b"{}", "ARCHIVE_LIMIT_EXCEEDED")]
)
def test_zip_stream_guards(tmp_path: Path, raw: bytes, code: str) -> None:
    path = _zip(tmp_path, {"file.json": raw})
    if raw == b"{}":
        content = bytearray(path.read_bytes())
        struct.pack_into("<I", content, content.index(b"PK\x01\x02") + 20, 0)
        path.write_bytes(content)
    assert code in codes(inspect_package(path))


def test_deflate_declarations_cannot_hide_extra_bytes(tmp_path: Path) -> None:
    path = _zip(tmp_path, {"a.json": b"{} trailing"}, ZIP_DEFLATED)
    raw = bytearray(path.read_bytes())
    central = raw.index(b"PK\x01\x02")
    for offset in (22, central + 24):
        struct.pack_into("<I", raw, offset, 2)
    for offset in (14, central + 16):
        struct.pack_into("<I", raw, offset, zlib.crc32(b"{}"))
    path.write_bytes(raw)
    rejected = inspect_package(path)
    assert rejected.checks.archive == "FAIL" and rejected.archive_sha256
    assert not rejected.content_fingerprint


def test_ambiguous_root_and_linked_source(tmp_path: Path) -> None:
    path = _zip(tmp_path, _files())
    with ZipFile(path, "a") as z:
        z.writestr("other/extra.json", b"{}")
    assert codes(inspect_package(path)) == {"ARCHIVE_ROOT_AMBIGUOUS"}
    link = tmp_path / "alias.zip"
    link.symlink_to(path)
    assert codes(inspect_package(link)) == {"ARCHIVE_UNREADABLE"}


def test_non_default_duration_and_single_segment_reuse(tmp_path: Path) -> None:
    data = _files(2)
    _edit(data, "script", "targetDurationSeconds", 17)
    _edit(data, "script", "segments", [dict(order=1, id="only", text="Hola Hola")])
    for i, duration in enumerate((7.01, 9.99)):
        _edit(data, "storyboard", f"scenes.{i}.suggestedDurationSeconds", duration)
        _edit(data, "storyboard", f"scenes.{i}.scriptSegmentIds", ["only"])
    _cover(data)
    r = inspect_package(_zip(tmp_path, data))
    assert r.editorial and r.editorial.suggested_seconds == 17
    assert r.status == "REVIEW" and "SEGMENT_MAPPING_AMBIGUOUS" in codes(r)
    assert "DURATION_MISMATCH" not in codes(r)


def test_wire_error_does_not_disclose_prompt(tmp_path: Path) -> None:
    data = _files()
    _edit(data, "storyboard", "scenes.0.imagePrompt", ["untrusted-text"])
    _cover(data)
    result = inspect_package(_zip(tmp_path, data))
    assert "untrusted-text" not in result.model_dump_json()
    assert any(x.field == "scenes.0.imagePrompt" for x in result.findings)
