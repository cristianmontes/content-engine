"""Manifest coverage and byte identity, independent of editorial quality."""

import hashlib
import json

from .contracts import Manifest
from .report import PackageReport


def verify_manifest(m: Manifest, report: PackageReport) -> None:
    """Check every payload and hash the ordered inventory including the manifest."""
    doc = "manifest.json"
    inventory = {x.path: x for x in report.inventory}
    images = {x.path: x for x in report.images}
    listed = set()
    ids = set()
    start = len(report.findings)
    inventory[doc].integrity = "NOT_APPLICABLE"
    for index, f in enumerate(m.files):
        field = f"files.{index}"
        if f.id in ids or f.path in listed or f.path == doc:
            report.add(
                "MANIFEST_DUPLICATE",
                "Require unique file IDs and paths excluding manifest.",
                doc,
                field,
                f.id,
            )
            continue
        ids.add(f.id)
        listed.add(f.path)
        item = inventory.get(f.path)
        if item is None:
            report.add(
                "ARTIFACT_MISSING", "Declared file missing.", doc, field + ".path", f.id
            )
            continue
        before = len(report.findings)
        if f.sha256 != item.sha256:
            report.add(
                "MANIFEST_HASH_MISMATCH",
                "Member SHA-256 differs.",
                doc,
                field + ".sha256",
                f.id,
            )
        if f.size_bytes != item.size_bytes:
            report.add(
                "MANIFEST_SIZE_MISMATCH",
                "Member size differs.",
                doc,
                field + ".sizeBytes",
                f.id,
            )
        if (f.mime_type == "image/png") != (f.path in images):
            report.add(
                "MANIFEST_TYPE_MISMATCH",
                "MIME and member type differ.",
                doc,
                field + ".mimeType",
                f.id,
            )
        if f.width is not None and f.path in images:
            image = images[f.path]
            if (f.width, f.height) != (image.width, image.height):
                report.add(
                    "IMAGE_DIMENSION_MISMATCH",
                    "Manifest dimensions differ.",
                    doc,
                    field,
                    f.id,
                )
        item.integrity = "PASS" if before == len(report.findings) else "FAIL"
    for path in sorted(inventory.keys() - listed - {doc}):
        inventory[path].integrity = "FAIL"
        report.add("ARTIFACT_ORPHANED", "File missing from manifest.", path)
    if len(report.findings) != start:
        report.checks.manifest = "FAIL"
        return
    report.checks.manifest = "PASS"
    payload = [
        "creative-members-v1",
        [[k, inventory[k].sha256] for k in sorted(inventory)],
    ]
    report.content_fingerprint = hashlib.sha256(
        json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()
