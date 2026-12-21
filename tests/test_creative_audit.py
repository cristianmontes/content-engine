"""Synthetic archives only. No provider, decoder or external assets."""

import json
import stat
import struct
import zipfile
import zlib
from pathlib import Path

import pytest

from tools.audit_creative_packages import (
    SUFFIX,
    audit,
    discover,
    inspect_entries,
    matrix,
    parse_json,
    png,
)


@pytest.mark.parametrize(
    ("path", "flag"),
    [
        ("x/../bad", "traversal"),
        ("/x", "absolute"),
        ("C:/x", "drive"),
        (r"x\bad", "backslash"),
        ("x/NUL.txt", "ambiguous"),
        ("x//file", "ambiguous"),
    ],
)
def test_names(path: str, flag: str) -> None:
    out: dict[str, object] = {}
    with pytest.raises(ValueError, match="unsafe_archive"):
        inspect_entries([zipfile.ZipInfo(path)], out)
    assert flag in json.dumps(out["flags"])


def test_security_flags() -> None:
    link = zipfile.ZipInfo("x/link")
    link.external_attr = (stat.S_IFLNK | 0o777) << 16
    link.flag_bits = 1
    link.file_size = 201
    link.compress_size = 1
    out: dict[str, object] = {}
    with pytest.raises(ValueError):
        inspect_entries([link, zipfile.ZipInfo("x/LINK"), link], out)
    assert set(json.loads(json.dumps(out["flags"]))) >= {
        "duplicates",
        "normalized",
        "casefold",
        "encrypted",
        "symlink",
        "member_limit",
    }


@pytest.mark.parametrize(
    "value", [b'{"a":{"x":0,"x":1}}', b'{"a":NaN}', b'{"a":1e999}', b'{"a":-Infinity}']
)
def test_json_rejection(value: bytes) -> None:
    with pytest.raises(ValueError):
        parse_json(value)


def test_shape() -> None:
    sample = discover({"a": {"scenes": [{"id": 1}, {"id": None}, {}], "empty": []}})
    field = matrix({"one": sample, "two": discover({"a": {}})})["a.scenes[].id"]
    assert field["missingInParents"] == 1 and field["absent"] == ["two"]
    assert sample["a.scenes[].id"]["types"] == {"integer": 1, "null": 1}
    assert sample["a.empty"]["empty"] == 1


def header(w: int, h: int) -> bytes:
    body = b"IHDR" + struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\r" + body + struct.pack(">I", zlib.crc32(body))
    )


def test_png_profile() -> None:
    result = png(header(864, 1536), False)
    assert result["profile"] and result["upscale"] == 1.25 and result["decoded"] is None
    assert not png(header(1080, 1080), False)["profile"]
    with pytest.raises(ValueError):
        png(header(864, 1536)[:-1], False)


def test_failures_are_isolated(tmp_path: Path) -> None:
    bad = tmp_path / ("a" + SUFFIX)
    bad.write_bytes(b"broken")
    other = tmp_path / ("b" + SUFFIX)
    with zipfile.ZipFile(other, "w") as z:
        z.writestr("b/script.json", b'{"a":1,"a":2}')
    before = other.read_bytes()
    report = audit(tmp_path)
    assert report == audit(tmp_path)
    assert report["audit-summary"]["failures"] == ["a", "b"]
    assert report["package-inventory"]["b"]["memberErrors"] == {
        "script.json": "duplicate_json_key"
    }
    assert other.read_bytes() == before
    other.write_bytes(before.replace(b'"a":2', b'"b":2'))
    assert audit(tmp_path)["package-inventory"]["b"]["crc"] == "failed"


def test_integrity_is_independent_of_zip_crc(tmp_path: Path) -> None:
    """Exercise a miniature seven-document shape, without decoding any media."""
    from hashlib import sha256

    member = "images/scene-01.png"
    scene = dict(
        sceneId="scene-01", characters=[], referenceImages=[], imagePath=member
    )
    common = dict(episodeId="sample", schemaVersion="1.0")
    docs: dict[str, dict[str, object]] = {
        "metadata": dict(title="Fixture"),
        "character-bible": dict(characters=[]),
        "script": dict(
            language="es",
            targetDurationSeconds=5,
            title="Fixture",
            wordCount=1,
            narrativeText="Test",
            segments=[dict(id="s", order=1, text="Test")],
        ),
        "storyboard": dict(
            target=dict(width=864, height=1536),
            timing="draft",
            referenceCatalog=[],
            scenes=[
                dict(
                    **scene,
                    order=1,
                    scriptSegmentIds=["s"],
                    narrationExcerpt="Test",
                    suggestedDurationSeconds=5,
                )
            ],
        ),
        "research": dict(sources=[]),
        "quality-report": dict(
            requested=1,
            generated=1,
            approved=1,
            regenerations=[],
            scenes=[
                dict(
                    sceneId="scene-01",
                    status="approved",
                    width=864,
                    height=1536,
                    scaleToCover=1.25,
                    coverLossPercent=0,
                    aspectDeviationPercent=0,
                    horizontalCropSourcePixels=0,
                )
            ],
        ),
    }
    members = {
        k + ".json": json.dumps({**common, **v}).encode() for k, v in docs.items()
    }
    members[member] = header(864, 1536)
    for valid in (True, False):
        files = [
            dict(
                id=Path(k).stem,
                path=k,
                sizeBytes=len(v),
                sha256=sha256(v).hexdigest() if valid or k != member else "0" * 64,
                mimeType="image/png" if k == member else "application/json",
            )
            for k, v in members.items()
        ]
        manifest = dict(
            **common,
            requestedScenes=1,
            includedImages=1,
            generatedImages=1,
            referenceCatalog=[],
            scenes=[scene],
            files=files,
            packageType="test",
            status="complete",
            generatedAt=None,
        )
        with zipfile.ZipFile(tmp_path / ("sample" + SUFFIX), "w") as z:
            z.writestr("sample/manifest.json", json.dumps(manifest))
            for k, v in members.items():
                z.writestr("sample/" + k, v)
        report = audit(tmp_path)
        row = report["package-inventory"]["sample"]
        assert row["crc"] == "passed" and row["integrity"] is valid
        assert report["compatibility-matrix"]["sample"]["unlisted"] == ["manifest.json"]
        assert report["audit-summary"]["failures"] == ([] if valid else ["sample"])
