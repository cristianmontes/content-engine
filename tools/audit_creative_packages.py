"""Empirical Creative Studio audit. No extraction, persistence or import."""

import argparse
import hashlib
import json
import math
import posixpath
import re
import stat
import struct
import subprocess
import sys
import unicodedata
import zipfile
import zlib
from collections import Counter, defaultdict
from itertools import groupby
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any, Never

from pydantic import ValidationError

from content_engine.domain import (
    ArtifactReference,
    ContentProfile,
    EpisodeBrief,
    GenerationProvenance,
    ScriptDocument,
)
from content_engine.script_generation.budget import count_words

# Dynamic JSON is the subject of discovery. Restrict Any to heterogeneous records.
type Row = dict[str, Any]
MIB = 1 << 20
DOCS = (
    "manifest",
    "research",
    "script",
    "character-bible",
    "storyboard",
    "metadata",
    "quality-report",
)
SUFFIX = "-creative-package-v1.zip"
EXPECTED = """apollo-daphne arachne birth-aphrodite birth-athena icarus king-midas
narcissus orpheus-eurydice pandora perseus-medusa poseidon-athena prometheus
sisyphus theseus-minotaur""".split()


def digest(raw: bytes) -> str:
    """Return the lowercase content identity."""
    return hashlib.sha256(raw).hexdigest()


def duplicates(items: list[str]) -> list[str]:
    """Find repeated names deterministically."""
    return sorted(k for k, n in Counter(items).items() if n > 1)


def parse_json(raw: bytes) -> Row:
    """Reject ambiguous objects and non-finite numbers at all levels."""

    def pairs(items: list[tuple[str, object]]) -> Row:
        if len(dict(items)) != len(items):
            raise ValueError("duplicate_json_key")
        return dict(items)

    def reject(_: str) -> Never:
        raise ValueError("nonfinite_json")

    def number(s: str) -> float:
        x = float(s)
        if not math.isfinite(x):
            reject(s)
        return x

    data = json.loads(
        raw.decode("utf-8"),
        object_pairs_hook=pairs,
        parse_constant=reject,
        parse_float=number,
    )
    if not isinstance(data, dict):
        raise ValueError("non_object_root")
    return data


def preflight(path: Path, out: Row) -> None:
    """Bound central directory allocation before constructing ZipFile."""
    if path.is_symlink() or not path.is_file():
        raise ValueError("unsafe_input")
    size = path.stat().st_size
    out["bytes"] = size
    if size > 128 * MIB:
        raise ValueError("archive_limit")
    with path.open("rb") as f:
        out["sha256"] = hashlib.file_digest(f, "sha256").hexdigest()
        f.seek(max(0, size - 65557))
        tail = f.read(65557)
    end = tail.rfind(b"PK\x05\x06")
    if end < 0 or len(tail) - end < 22:
        raise ValueError("bad_end_record")
    _, disk, start, n, total, length, offset, comment = struct.unpack_from(
        "<4s4H2IH", tail, end
    )
    if (
        disk
        or start
        or tail[end - 20 : end - 16] == b"PK\x06\x07"
        or n != total
        or total > 128
        or length > 65536
        or offset + length + 22 + comment != size
    ):
        raise ValueError("central_directory_limit")


def inspect_entries(entries: list[zipfile.ZipInfo], out: Row) -> None:
    """Check names, flags, types and expansion budgets before reading members."""
    names = [i.orig_filename for i in entries]
    norm = [
        unicodedata.normalize("NFC", posixpath.normpath(s.replace(chr(92), "/")))
        for s in names
    ]
    leaves = {
        s.casefold() for i, s in zip(entries, norm, strict=True) if not i.is_dir()
    }
    flags = {
        "duplicates": duplicates(names),
        "normalized": duplicates(norm),
        "casefold": duplicates([s.casefold() for s in norm]),
    }
    for i, name in zip(entries, names, strict=True):
        parts = name.removesuffix("/").split("/")
        kind = stat.S_IFMT(i.external_attr >> 16)
        checks = {
            "prefix": any(
                str(p).casefold() in leaves for p in PurePosixPath(name).parents
            ),
            "absolute": name.startswith(("/", "\\")),
            "drive": bool(PureWindowsPath(name).drive),
            "traversal": ".." in name.replace(chr(92), "/").split("/"),
            "backslash": chr(92) in name,
            "ambiguous": any(
                not re.fullmatch(r"[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*", p)
                or PureWindowsPath(p).is_reserved()
                for p in parts
            ),
            "symlink": stat.S_ISLNK(kind),
            "special": kind not in (0, stat.S_IFDIR, stat.S_IFREG),
            "encrypted": bool(i.flag_bits & 65),
            "compression": i.compress_type not in (0, 8),
            "member_limit": i.file_size
            > (2 if name.lower().endswith(".json") else 16) * MIB
            or i.file_size > 100 * max(1, i.compress_size),
        }
        for key, bad in checks.items():
            if bad:
                flags.setdefault(key, []).append(name)
    raw = sum(i.file_size for i in entries)
    packed = sum(i.compress_size for i in entries)
    roots = sorted({s.split("/")[0] for s in names})
    out.update(
        entries=len(entries),
        roots=roots,
        methods=sorted({i.compress_type for i in entries}),
        compressed=packed,
        uncompressed=raw,
        ratio=raw / max(1, packed),
        maxRatio=max(
            (i.file_size / max(1, i.compress_size) for i in entries), default=0
        ),
        flags={k: v for k, v in flags.items() if v},
        crc="unchecked",
    )
    if (
        out["flags"]
        or len(entries) > 128
        or raw > 128 * MIB
        or sum(i.file_size for i in entries if i.filename.endswith(".json")) > 8 * MIB
    ):
        raise ValueError("unsafe_archive")
    if len(roots) != 1:
        raise ValueError("unexpected_roots")


def png(raw: bytes, decode: bool) -> Row:
    """Validate signature and IHDR. Optionally decode a single frame to a null sink."""
    if (
        raw[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
        or len(raw) < 33
        or zlib.crc32(raw[12:29]) != int.from_bytes(raw[29:33])
    ):
        raise ValueError("bad_png_header")
    w, h, depth, color = struct.unpack(">IIBB", raw[16:26])
    if not w or not h or max(w, h) > 8192 or w * h > 16000000:
        raise ValueError("png_limits")
    r = w / h / (9 / 16)
    scale = max(1080 / w, 1920 / h)
    crop = 1 - min(r, 1 / r)
    result: Row = dict(
        signature=raw[:8].hex(),
        width=w,
        height=h,
        depth=depth,
        color=color,
        aspect=w / h,
        upscale=scale,
        deviation=abs(r - 1),
        crop=crop,
        profile=w >= 864
        and h >= 1536
        and scale <= 1.25
        and abs(r - 1) <= 0.01
        and crop <= 0.01,
        decoded=None,
    )
    if decode:
        proc = subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-xerror",
                "-max_alloc",
                "134217728",
                "-protocol_whitelist",
                "pipe",
                "-f",
                "image2pipe",
                "-c:v",
                "png",
                "-threads",
                "1",
                "-i",
                "pipe:0",
                "-frames:v",
                "1",
                "-f",
                "null",
                "-",
            ],
            input=raw,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=10,
            check=False,
        )
        result["decoded"] = proc.returncode == 0
    return result


def discover(docs: dict[str, Row]) -> dict[str, Row]:
    """Summarize normalized paths without retaining free text."""
    fields: dict[str, Row] = {}

    def walk(x: object, p: str, parent: str, level: int) -> None:
        if level > 48 or len(fields) > 4096:
            raise ValueError("shape_limit")
        f = fields.setdefault(p, dict(parent=parent, count=0, types={}, empty=0))
        f["count"] += 1
        typ = {
            dict: "object",
            list: "array",
            str: "string",
            int: "integer",
            float: "number",
            bool: "boolean",
            type(None): "null",
        }[type(x)]
        f["types"][typ] = f["types"].get(typ, 0) + 1
        if isinstance(x, (list, dict)):
            f["empty"] += int(not x)
            f["minLength"] = min(f.get("minLength", len(x)), len(x))
            f["maxLength"] = max(f.get("maxLength", 0), len(x))
            if isinstance(x, dict):
                for k, v in x.items():
                    if not re.fullmatch(r"[\w-]{1,100}", k):
                        raise ValueError("ambiguous_key")
                    walk(v, p + "." + k, p, level + 1)
            else:
                for item in x:
                    walk(item, p + "[]", p, level + 1)
        elif type(x) in (int, float):
            f["min"] = min(f.get("min", x), x)
            f["max"] = max(f.get("max", x), x)
        elif isinstance(x, str):
            if p.split(".")[-1] in (
                "schemaVersion",
                "packageType",
                "status",
                "language",
                "mimeType",
                "aspectRatio",
                "fit",
                "position",
                "profileId",
            ) and re.fullmatch(r"[\w./:-]{1,40}", x):
                f.setdefault("values", {})[x] = f.get("values", {}).get(x, 0) + 1

    for key, doc in docs.items():
        walk(doc, key, "", 0)
    return fields


def matrix(samples: dict[str, dict[str, Row]]) -> dict[str, Row]:
    """Count occurrences by package and by containing object."""
    result: dict[str, Row] = {}
    for p in sorted({p for sample in samples.values() for p in sample}):
        rows = {k: v[p] for k, v in samples.items() if p in v}
        parent = next(iter(rows.values()))["parent"]
        total = sum(r["count"] for r in rows.values())
        possible = (
            sum(
                s.get(parent, {}).get("types", {}).get("object", 0)
                for s in samples.values()
            )
            if parent and not p.endswith("[]")
            else total
        )
        result[p] = dict(
            packages=len(rows),
            count=total,
            missingInParents=possible - total,
            absent=sorted(samples.keys() - rows.keys()),
            observations=rows,
        )
    return result


def model_checks(docs: dict[str, Row]) -> Row:
    """Try strict direct validation and an explicit artifact field projection."""
    tests: Row = {}
    for model in (
        EpisodeBrief,
        ContentProfile,
        ScriptDocument,
        ArtifactReference,
        GenerationProvenance,
    ):
        accepted = []
        for name, doc in docs.items():
            try:
                model.model_validate_json(json.dumps(doc))
            except ValidationError as exc:
                if model is ScriptDocument and name == "script":
                    tests["scriptErrors"] = dict(
                        Counter(x["type"] for x in exc.errors(include_input=False))
                    )
            else:
                accepted.append(name)
        tests[model.__name__] = accepted
    invalid = []
    for file in docs["manifest"]["files"]:
        try:
            ArtifactReference(
                schema_version="1.0",
                artifact_id=file["id"],
                kind="image" if file["mimeType"] == "image/png" else "document",
                relative_path=file["path"],
                sha256=file["sha256"],
                size_bytes=file["sizeBytes"],
                media_type=file["mimeType"],
            )
        except (ValidationError, KeyError):
            invalid.append(file["path"])
    tests["invalidMappedReferences"] = invalid
    return tests


def compare(
    key: str, d: dict[str, Row], files: dict[str, Row], images: dict[str, Row]
) -> Row:
    """Compare the observed seven documents, with no inferred repairs."""
    m, s, b, c, q, r, meta = (
        d[n]
        for n in (
            "manifest",
            "script",
            "storyboard",
            "character-bible",
            "quality-report",
            "research",
            "metadata",
        )
    )
    scenes = b["scenes"]
    seg = s["segments"]
    chars = c["characters"]
    attempts = q["regenerations"]
    quality = q["scenes"]
    catalog = m["referenceCatalog"]

    def ids(rows: list[Row], field: str = "id") -> list[str]:
        return [x[field] for x in rows]

    listed = ids(m["files"], "path")
    sid = ids(scenes, "sceneId")
    paths = ids(scenes, "imagePath")
    groups = [x["scriptSegmentIds"] for x in scenes]
    links = [v for group in groups for v in group]
    refs = [v for x in scenes for v in x["referenceImages"]]
    bible = [v for x in chars for v in x["referenceImages"]]
    used = [v for x in scenes for v in x["characters"]]
    ci = set(ids(catalog))
    texts = {x["id"]: x["text"] for x in seg}
    by_scene = {x["sceneId"]: x for x in scenes}
    qc = {x["sceneId"]: x for x in quality}
    checks: Row = {}
    for f in m["files"]:
        path = f["path"]
        actual = files.get(path, {})
        checks[path] = {
            k: (
                "missing"
                if k not in f
                else "match"
                if f[k] == actual.get(k)
                else "invalid"
            )
            for k in ("sizeBytes", "sha256")
        }
        checks[path]["mime"] = f.get("mimeType") == (
            "image/png" if path in images else "application/json"
        )
        checks[path]["dimensions"] = all(
            f[k] == images.get(path, {}).get(k) for k in ("width", "height") if k in f
        )
    durations = [x["suggestedDurationSeconds"] for x in scenes]
    words = count_words(s["narrativeText"])
    target = s["targetDurationSeconds"]
    empty = [not x["characters"] for x in scenes]
    regen = Counter(ids(attempts, "sceneId"))
    urls = ids(r["sources"], "url")
    img_refs = [v for v in bible if v in images]
    local = [x for x in catalog if x["source"] in images]
    extra = [x for x in catalog if x["source"] not in images]
    regenerations = []
    for x in attempts:
        formats = []
        for k in ("originalReference", "newReference"):
            v = x[k]
            if isinstance(v, list):
                formats.append("catalog" if set(v) <= ci else "unresolved")
            elif v in images:
                formats.append("includedPath")
            elif re.fullmatch("[a-f0-9]{64}", v):
                formats.append("digest")
            else:
                formats.append("other")
        regenerations.append(
            dict(
                scene=x["sceneId"],
                forms=formats,
                rejectedIncluded=(
                    x["rejectedSha256"] in [i["sha256"] for i in images.values()]
                    if "rejectedSha256" in x
                    else None
                ),
            )
        )
    return dict(
        sceneIds=sid,
        segmentIds=ids(seg),
        artifactIds=ids(m["files"]),
        episode=m["episodeId"],
        rootMatches=m["episodeId"] == key,
        episodesAgree=all(v["episodeId"] == key for v in d.values()),
        versions={k: v["schemaVersion"] for k, v in d.items()},
        packageType=m["packageType"],
        packageVersion=m.get("packageVersion"),
        packageId=m.get("packageId"),
        status=m["status"],
        generatedAt=m["generatedAt"],
        requested=m["requestedScenes"],
        generated=m["generatedImages"],
        included=m["includedImages"],
        manifestChecks=checks,
        missingFiles=sorted(set(listed) - files.keys()),
        unlisted=sorted(files.keys() - set(listed)),
        selfListed="manifest.json" in listed,
        duplicatePaths=duplicates(listed),
        duplicateIds={
            k: duplicates(v)
            for k, v in dict(
                files=ids(m["files"]),
                segments=ids(seg),
                characters=ids(chars),
                catalog=ids(catalog),
                scenes=sid,
                manifest=ids(m["scenes"], "sceneId"),
                quality=ids(quality, "sceneId"),
                images=paths,
            ).items()
        },
        sceneListsAgree=sid == ids(m["scenes"], "sceneId") == ids(quality, "sceneId"),
        manifestSceneMismatch=[
            x["sceneId"]
            for x in m["scenes"]
            if any(by_scene.get(x["sceneId"], {}).get(k) != v for k, v in x.items())
        ],
        countsAgree=m["requestedScenes"]
        == q["requested"]
        == len(scenes)
        == len(images)
        == m["includedImages"]
        == q["approved"]
        == sum(x["status"] == "approved" for x in quality),
        generatedAgree=m["generatedImages"]
        == q["generated"]
        == q["approved"] + len(attempts),
        regenerations=regenerations,
        unknownRegenerationScenes=sorted(regen.keys() - set(sid)),
        attemptsDeclared=sum(x["attempts"] for x in quality)
        if all("attempts" in x for x in quality)
        else None,
        attemptMismatch=[
            k
            for k, x in qc.items()
            if "attempts" in x and x["attempts"] != 1 + regen[k]
        ],
        qualityMismatch=[
            k
            for k, x in qc.items()
            if k not in by_scene
            or any(
                images.get(by_scene[k]["imagePath"], {}).get(f) != x[f]
                for f in ("width", "height")
            )
            or x.get("approvedAsset", by_scene[k]["imagePath"])
            != by_scene[k]["imagePath"]
        ],
        missingImages=sorted(set(paths) - images.keys()),
        orphanImages=sorted(images.keys() - set(paths)),
        segmentOrder=[x["order"] for x in seg] == list(range(1, len(seg) + 1)),
        sceneOrder=[x["order"] for x in scenes] == list(range(1, len(scenes) + 1)),
        linksInOrder=links == ids(seg),
        segmentsPerScene=dict(Counter(map(len, groups))),
        scenesPerSegment=dict(Counter(Counter(links).values())),
        unknownSegments=sorted(set(links) - texts.keys()),
        unusedSegments=sorted(texts.keys() - set(links)),
        reconstructed=" ".join(ids(seg, "text")) == s["narrativeText"],
        excerptMismatch=[
            x["sceneId"]
            for x in scenes
            if x["narrationExcerpt"]
            != " ".join(texts.get(v, "") for v in x["scriptSegmentIds"])
        ],
        catalogEqual=catalog == b["referenceCatalog"],
        catalogSize=len(ci),
        catalogLocal=len(local),
        externalOrMissing=len(extra),
        externalHashMatches=sum(
            x["sha256"] in [i["sha256"] for i in images.values()] for x in extra
        ),
        catalogHashMismatch=[
            x["id"] for x in local if x["sha256"] != images[x["source"]]["sha256"]
        ],
        scenePathRefs=sorted(set(refs) & images.keys()),
        unknownSceneRefs=sorted(set(refs) - ci - images.keys()),
        catalogIds=ids(catalog),
        catalogSourcesRepeated=len(duplicates([x["source"] for x in local])),
        sceneRefs=len(refs),
        bibleRefs=len(bible),
        target=b["target"],
        geometryMismatch=[
            k
            for k, x in qc.items()
            if k in by_scene
            and (image := images.get(by_scene[k]["imagePath"]))
            and any(
                abs(x[field] - expected) > 1e-8
                for field, expected in (
                    ("scaleToCover", image["upscale"]),
                    ("coverLossPercent", 100 * image["crop"]),
                    ("aspectDeviationPercent", 100 * image["deviation"]),
                    (
                        "horizontalCropSourcePixels",
                        max(0, image["width"] - image["height"] * 9 / 16),
                    ),
                )
            )
        ],
        unknownBibleRefs=sorted(set(bible) - ci - images.keys()),
        biblePathCount=len(img_refs),
        unusedCatalog=sorted(ci - set(refs) - set(bible)),
        duplicateRefs=[
            x.get("sceneId", x.get("id"))
            for x in scenes + chars
            if duplicates(x["referenceImages"]) or duplicates(x.get("characters", []))
        ],
        characterIds=ids(chars),
        unknownCharacters=sorted(set(used) - set(ids(chars))),
        unusedCharacters=sorted(set(ids(chars)) - set(used)),
        firstByCharacter={
            k: next((i for i, x in enumerate(scenes, 1) if k in x["characters"]), None)
            for k in ids(chars)
        },
        emptyScenes=sum(empty),
        longestEmpty=max(
            (len(list(g)) for flag, g in groupby(empty) if flag), default=0
        ),
        firstCharacter=next((i for i, v in enumerate(empty, 1) if not v), None),
        explicitProtagonist=None,
        language=s["language"],
        declaredWords=s["wordCount"],
        words=words,
        segments=len(seg),
        scenes=len(scenes),
        targetSeconds=target,
        durations=durations,
        minSeconds=min(durations),
        maxSeconds=max(durations),
        totalSeconds=sum(durations),
        positive=min(durations) > 0,
        wpm=words * 60 / target,
        timingKeys=sorted(b["timing"]) if isinstance(b["timing"], dict) else "text",
        timingTargetMatches=not isinstance(b["timing"], dict)
        or b["timing"]["targetDurationSeconds"] == target,
        titleMatches=meta["title"] == s["title"],
        sources=len(urls),
        duplicateUrls=len(duplicates(urls)),
        httpSources=sum(bool(re.match(r"https?://[^/]+", u)) for u in urls),
        models=model_checks(d),
    )


def inspect_zip(
    path: Path, out: Row, images: dict[str, Row], decode: bool
) -> tuple[dict[str, Row], dict[str, Row]]:
    """Read bounded members only after metadata passes preflight."""
    preflight(path, out)
    files: dict[str, Row] = {}
    docs: dict[str, Row] = {}
    out["files"] = files
    errors: dict[str, str] = {}
    with zipfile.ZipFile(path) as z:
        entries = z.infolist()
        inspect_entries(entries, out)
        for i in sorted(entries, key=lambda i: i.filename):
            if i.is_dir():
                continue
            name = i.filename.partition("/")[2]
            with z.open(i) as f:
                raw = f.read(i.file_size + 1)
            if len(raw) != i.file_size:
                raise ValueError("length")
            info = dict(
                sizeBytes=len(raw),
                sha256=digest(raw),
                compressed=i.compress_size,
                method=i.compress_type,
                ratio=len(raw) / max(i.compress_size, 1),
            )
            files[name] = info
            try:
                if name.endswith(".json"):
                    docs[name[:-5]] = parse_json(raw)
                if name.endswith(".png"):
                    images[name] = {**info, **png(raw, decode)}
            except (ValueError, RecursionError, subprocess.TimeoutExpired) as exc:
                errors[name] = (
                    str(exc)
                    if str(exc)
                    in (
                        "duplicate_json_key",
                        "nonfinite_json",
                        "bad_png_header",
                        "png_limits",
                    )
                    else type(exc).__name__
                )
    out.update(
        crc="passed",
        jsonCount=sum(k.endswith(".json") for k in files),
        pngCount=sum(k.endswith(".png") for k in files),
        missing=sorted(set(DOCS) - docs.keys()),
        additional=sorted(
            k
            for k in files
            if k not in {n + ".json" for n in DOCS}
            and not re.fullmatch(r"images/scene-\d+\.png", k)
        ),
        memberErrors=errors,
    )
    fields = discover(docs)
    shape = [(p, sorted(f["types"])) for p, f in sorted(fields.items())]
    out["shape"] = digest(json.dumps(shape).encode())
    out["content"] = digest(
        json.dumps(sorted((k, v["sha256"]) for k, v in files.items())).encode()
    )
    out["documentShapes"] = {
        name: digest(
            json.dumps([x for x in shape if x[0].split(".")[0] == name]).encode()
        )
        for name in docs
    }
    return fields, docs


def audit(directory: Path, decode: bool = False) -> Row:
    """Collect independent results for every matching archive, including failures."""
    inventory: dict[str, Row] = {}
    images: dict[str, dict[str, Row]] = {}
    samples: dict[str, dict[str, Row]] = {}
    comparisons: dict[str, Row] = {}
    hashes: dict[str, list[str]] = defaultdict(list)
    for path in sorted(directory.glob("*" + SUFFIX)):
        key = path.name.removesuffix(SUFFIX)
        out: Row = {"filename": path.name}
        inventory[key] = out
        images[key] = {}
        try:
            samples[key], docs = inspect_zip(path, out, images[key], decode)
            if out["memberErrors"] or out["missing"]:
                raise ValueError("documents_or_images")
            row = compare(out["roots"][0], docs, out["files"], images[key])
            row["filenameMatches"] = key == row["episode"]
            comparisons[key] = row
            out["integrity"] = not (
                row["missingFiles"]
                or row["duplicatePaths"]
                or set(row["unlisted"]) - {"manifest.json"}
                or row["catalogHashMismatch"]
            ) and all(
                v["sizeBytes"] == v["sha256"] == "match"
                for v in row["manifestChecks"].values()
            )
            out["structuralIssues"] = [
                k
                for k in (
                    "filenameMatches",
                    "episodesAgree",
                    "rootMatches",
                    "sceneListsAgree",
                    "generatedAgree",
                    "countsAgree",
                    "catalogEqual",
                    "positive",
                    "sceneOrder",
                    "segmentOrder",
                    "reconstructed",
                )
                if not row[k]
            ]
            out["structuralIssues"] += [
                k
                for k in (
                    "unknownCharacters",
                    "unknownSegments",
                    "unknownSceneRefs",
                    "unknownBibleRefs",
                    "missingImages",
                    "orphanImages",
                    "manifestSceneMismatch",
                    "qualityMismatch",
                    "attemptMismatch",
                    "unknownRegenerationScenes",
                    "excerptMismatch",
                )
                if row[k]
            ]
            if (
                out["additional"]
                or out["structuralIssues"]
                or any(row["duplicateIds"].values())
            ):
                out["error"] = "structure"
            if not out["integrity"] or any(
                x["decoded"] is False for x in images[key].values()
            ):
                out["error"] = "integrity_or_decode"
        except (
            OSError,
            ValueError,
            KeyError,
            IndexError,
            TypeError,
            AttributeError,
            ArithmeticError,
            zipfile.BadZipFile,
            NotImplementedError,
            RecursionError,
            zlib.error,
            EOFError,
            struct.error,
        ) as exc:
            out["error"] = (
                str(exc)
                if str(exc)
                in (
                    "unsafe_archive",
                    "unsafe_input",
                    "central_directory_limit",
                    "archive_limit",
                    "unexpected_roots",
                    "documents_or_images",
                    "bad_end_record",
                    "shape_limit",
                )
                else type(exc).__name__
            )
            if isinstance(exc, zipfile.BadZipFile) and "CRC" in str(exc):
                out["crc"] = "failed"
        for name, x in images[key].items():
            hashes[x["sha256"]].append(key + "/" + name)
    all_images = [x for pkg in images.values() for x in pkg.values()]
    summary = dict(
        discovered=len(inventory),
        compared=len(comparisons),
        shapes=dict(Counter(v["shape"] for v in inventory.values() if "shape" in v)),
        jsonCount=sum(v.get("jsonCount", 0) for v in inventory.values()),
        failures=sorted(k for k, v in inventory.items() if "error" in v),
        missing=sorted(set(EXPECTED) - inventory.keys()),
        additional=sorted(inventory.keys() - set(EXPECTED)),
        bytes=sum(x.get("bytes", 0) for x in inventory.values()),
        images=len(all_images),
        decoded=sum(x["decoded"] is True for x in all_images),
        profilePass=sum(x["profile"] for x in all_images),
        duplicateImages={k: v for k, v in hashes.items() if len(v) > 1},
    )
    return {
        "audit-summary": summary,
        "package-inventory": inventory,
        "image-analysis": images,
        "compatibility-matrix": comparisons,
        "field-matrix": matrix(samples),
    }


def main() -> int:
    """Emit deterministic JSON to stdout or exclusively create five reports."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--reports", type=Path)
    parser.add_argument(
        "--decode", action="store_true", help="Use local FFmpeg null sink"
    )
    args = parser.parse_args()
    if not args.directory.is_dir():
        parser.error("Expected an input directory")
    results = audit(args.directory, args.decode)

    def encode(value: Row) -> str:
        return json.dumps(value, sort_keys=True, indent=2, allow_nan=False)

    if args.reports:
        dest = args.reports.resolve()
        if dest.is_relative_to(args.directory.resolve()):
            parser.error("Keep reports outside the inbox")
        try:
            dest.mkdir(parents=True, exist_ok=True)
            if any((dest / (k + ".json")).exists() for k in results):
                parser.error("Reports already exist")
            for name, data in results.items():
                with (dest / (name + ".json")).open("x", encoding="utf8") as stream:
                    print(encode(data), file=stream)
        except OSError:
            parser.error("Could not create reports")
        print(encode(results["audit-summary"]))
    else:
        print(encode(results))
    return int(
        not results["audit-summary"]["discovered"]
        or bool(results["audit-summary"]["failures"])
    )


if __name__ == "__main__":
    sys.exit(main())
