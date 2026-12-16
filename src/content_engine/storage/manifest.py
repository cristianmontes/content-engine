"""Versioned workspace documents and registration constraints."""

from datetime import timedelta
from pathlib import PurePosixPath
from typing import Annotated, Literal, Self

from pydantic import AfterValidator, AwareDatetime, model_validator

from ..domain import ArtifactReference, GenerationProvenance
from ..domain.common import Contract, Identifier, Record, Sha256


def _utc(value: AwareDatetime) -> AwareDatetime:
    if value.utcoffset() != timedelta(0):
        raise ValueError("expected UTC")
    return value


Timestamp = Annotated[AwareDatetime, AfterValidator(_utc)]


class WorkspaceMetadata(Contract):
    """Bind a workspace to its original editorial snapshots."""

    workspace_id: Identifier
    episode_id: Identifier
    profile_id: Identifier
    created_at: Timestamp
    brief_path: Literal["brief.json"]
    brief_sha256: Sha256
    profile_path: Literal["profile.json"]
    profile_sha256: Sha256


class Registration(Record):
    """Describe one immutable publication and earlier inputs."""

    reference: ArtifactReference
    registered_at: Timestamp
    provenance: GenerationProvenance | None = None
    input_ids: tuple[Identifier, ...] = ()


class ArtifactManifest(Contract):
    """Ordered history of explicit registrations in one workspace."""

    workspace_id: Identifier
    entries: tuple[Registration, ...]

    @model_validator(mode="after")
    def check_entries(self) -> Self:
        """Require unique names and already registered dependencies."""
        ids: set[str] = set()
        paths: set[str] = set()
        directories: set[str] = set()
        for entry in self.entries:
            ref = entry.reference
            if not ref.relative_path.startswith("artifacts/"):
                raise ValueError("destination must be under artifacts/")
            if ref.artifact_id in ids or ref.relative_path in paths:
                raise ValueError("duplicate artifact id or path")
            parents = {str(p) for p in PurePosixPath(ref.relative_path).parents}
            if ref.relative_path in directories or not paths.isdisjoint(parents):
                raise ValueError("artifact file cannot be a directory")
            directories.update(parents)
            if not ids.issuperset(entry.input_ids) or len(set(entry.input_ids)) != len(
                entry.input_ids
            ):
                raise ValueError("expected distinct earlier inputs")
            ids.add(ref.artifact_id)
            paths.add(ref.relative_path)
        return self
