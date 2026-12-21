"""Constrained JSON parsing, wire version dispatch and compatibility evidence."""

import json
import math
import re
from typing import Never

from pydantic import ValidationError

from .contracts import DOCUMENTS, Document
from .report import Limits, PackageReport


class InvalidJSON(ValueError):
    """Safe code for a rejected JSON representation."""


def _pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise InvalidJSON("JSON_DUPLICATE_KEY")
    return result


def _reject(_: str) -> Never:
    raise InvalidJSON("JSON_NONFINITE")


def _number(value: str) -> float:
    x = float(value)
    return x if math.isfinite(x) else _reject(value)


def _integer(value: str) -> int:
    if len(value) > 20:
        raise InvalidJSON("JSON_NUMBER_LIMIT")
    return int(value)


def _object(raw: bytes, limits: Limits) -> dict[str, object]:
    text = raw.decode("utf8")
    depth = nodes = 0
    quoted = escaped = False
    for ch in text:
        if escaped:
            escaped = False
        elif quoted and ch == "\\":
            escaped = True
        elif ch == '"':
            quoted = not quoted
        elif not quoted:
            if ch in "{[":
                depth += 1
            elif ch in "}]":
                depth -= 1
            if ch in "{[,:":
                nodes += 1
            if depth > limits.depth or nodes > limits.json_nodes:
                raise InvalidJSON("JSON_LIMIT_EXCEEDED")
    data: object = json.loads(
        text,
        object_pairs_hook=_pairs,
        parse_constant=_reject,
        parse_float=_number,
        parse_int=_integer,
    )
    if not isinstance(data, dict):
        raise InvalidJSON("JSON_INVALID_ROOT")
    json.dumps(data, ensure_ascii=False).encode("utf8")
    return data


def parse(
    name: str, raw: bytes, limits: Limits, report: PackageReport
) -> Document | None:
    """Reject invalid critical types and avoid validating unknown versions as 1.0."""
    try:
        data = _object(raw, limits)
    except (ValueError, RecursionError) as exc:
        report.add(
            str(exc) if isinstance(exc, InvalidJSON) else "JSON_INVALID",
            "Check JSON syntax, encoding and limits.",
            name,
        )
        return None
    if name not in DOCUMENTS:
        report.add("ARTIFACT_ORPHANED", "Unexpected JSON document.", name)
        return None
    version = data.get("schemaVersion")
    if not isinstance(version, str) or not re.fullmatch(r"[\w.-]{1,32}", version):
        report.add(
            "DOCUMENT_INVALID", "Expected a version string.", name, "schemaVersion"
        )
        return None
    report.versions[name] = version
    if version != "1.0":
        report.add(
            "DOCUMENT_VERSION_UNSUPPORTED",
            "Review document version before processing.",
            name,
            "schemaVersion",
            severity="REVIEW",
        )
        return None
    if name == "manifest.json":
        if "packageVersion" in data:
            report.add(
                "PACKAGE_VERSION_UNSUPPORTED",
                "Review explicit package version.",
                name,
                "packageVersion",
                severity="REVIEW",
            )
            return None
        kind = data.get("packageType")
        if isinstance(kind, str) and re.fullmatch(r"[\w.-]{1,64}", kind):
            report.package_type = kind
            if kind not in ("creative-package", "creative-package-v1"):
                report.add(
                    "PACKAGE_TYPE_UNSUPPORTED",
                    "Review unknown package type.",
                    name,
                    "packageType",
                    severity="REVIEW",
                )
                return None
    extras: set[str] = set()
    try:
        doc = DOCUMENTS[name].model_validate(data, context=extras)
    except ValidationError as exc:
        for issue in exc.errors(
            include_input=False, include_context=False, include_url=False
        )[:8]:
            field = ".".join(map(str, issue["loc"]))
            report.add(
                "DOCUMENT_STRUCTURE_UNSUPPORTED",
                "Check required fields, types and known variants.",
                name,
                field,
            )
        return None
    if extras:
        report.add(
            "DOCUMENT_ADDITIVE_FIELDS",
            "Unknown additive fields ignored.",
            name,
            severity="WARNING",
        )
    return doc
