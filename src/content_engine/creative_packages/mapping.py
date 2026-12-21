"""Deterministic scoped identifiers and verified source member proposals."""

import re

from pydantic import TypeAdapter, ValidationError

from ..domain import ArtifactReference
from ..domain.common import Identifier
from .contracts import Manifest
from .plan_models import IdMapping, PlannedArtifact, Scope, VisualReference
from .report import PackageReport


class MappingError(Exception):
    """Carry only a stable machine code, never input data."""


class Identifiers:
    """Maintain one collision domain per type within the current package."""

    def __init__(self) -> None:
        self.rows: list[IdMapping] = []
        self._taken: set[tuple[Scope, str]] = set()

    def assign(self, scope: Scope, value: str) -> str:
        """Reuse compatible IDs, folding ASCII case and separator runs otherwise."""
        candidate = re.sub("[-_]+", "-", value.lower()).strip("-")
        if candidate[:1].isdigit():
            candidate = "id-" + candidate
        row = IdMapping(
            scope=scope,
            external=value,
            internal=TypeAdapter(Identifier).validate_python(candidate),
            rule="reuse" if candidate == value else "slug",
        )
        return self._record(row)

    def derive(self, scope: Scope, episode: str) -> str:
        """Create only IDs absent by contract."""
        if scope == "script":
            return self._record(
                IdMapping(
                    scope=scope,
                    external=None,
                    internal=f"{episode}-script",
                    rule="episode-script",
                )
            )
        if scope == "artifact":
            return self._record(
                IdMapping(
                    scope=scope,
                    external=None,
                    internal="source-manifest",
                    rule="source-manifest",
                )
            )
        raise ValueError("Unknown derivation")

    def _record(self, row: IdMapping) -> str:
        key = row.scope, row.internal
        if key in self._taken:
            raise MappingError("IDENTIFIER_COLLISION")
        self._taken.add(key)
        self.rows.append(row)
        return row.internal


def source_artifacts(
    report: PackageReport, manifest: Manifest, ids: Identifiers
) -> tuple[PlannedArtifact, ...]:
    """Reserve no paths. Compare proposed portable names within the plan only."""
    entries = {f.path: f for f in manifest.files}
    paths = set()
    result = []
    for member in sorted(report.inventory, key=lambda item: item.path):
        path = member.path
        destination = f"artifacts/source/{path}"
        if destination.casefold() in paths:
            raise MappingError("ARTIFACT_PATH_COLLISION")
        paths.add(destination.casefold())
        if path == "manifest.json":
            artifact_id = ids.derive("artifact", manifest.episode_id)
            mime = "application/json"
            kind = "source-manifest"
        else:
            artifact_id = ids.assign("artifact", entries[path].id)
            mime = entries[path].mime_type
            kind = "approved-image" if mime == "image/png" else "source-document"
        try:
            ref = ArtifactReference(
                schema_version="1.0",
                artifact_id=artifact_id,
                kind=kind,
                relative_path=destination,
                sha256=member.sha256,
                size_bytes=member.size_bytes,
                media_type=mime,
            )
        except ValidationError as exc:
            raise MappingError("ARTIFACT_PATH_INVALID") from exc
        result.append(PlannedArtifact(member_path=path, reference=ref))
    return tuple(result)


def visual_references(
    manifest: Manifest,
    report: PackageReport,
    ids: Identifiers,
    images: dict[str, ArtifactReference],
) -> tuple[VisualReference, ...]:
    """Keep distinct direct-path and catalog edges, including unused entries."""
    outside = {x.id: x.sha256 for x in report.external_references}
    result = [
        VisualReference(
            source_id=path,
            catalog_id=None,
            artifact_id=image.artifact_id,
            sha256=image.sha256,
            status="VERIFIED_LOCAL",
        )
        for path, image in sorted(images.items())
    ]
    for item in sorted(manifest.reference_catalog, key=lambda x: x.id):
        internal = ids.assign("catalog", item.id)
        if outside.get(item.id) == item.sha256:
            result.append(
                VisualReference(
                    source_id=item.id,
                    catalog_id=internal,
                    artifact_id=None,
                    sha256=item.sha256,
                    status="UNVERIFIED_EXTERNAL",
                )
            )
        else:
            image = images.get(item.source)
            if image is None or image.sha256 != item.sha256:
                raise MappingError("REFERENCE_UNRESOLVED")
            result.append(
                VisualReference(
                    source_id=item.id,
                    catalog_id=internal,
                    artifact_id=image.artifact_id,
                    sha256=image.sha256,
                    status="VERIFIED_LOCAL",
                )
            )
    return tuple(result)
