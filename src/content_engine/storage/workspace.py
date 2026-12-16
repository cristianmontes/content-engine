"""Staged initialization and read-only workspace inspection."""

from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from ..domain import ArtifactReference, ContentProfile, EpisodeBrief
from ..domain.common import Record
from .manifest import ArtifactManifest, Timestamp, WorkspaceMetadata
from .paths import StorageError, canonical_json, regular, workspace_path


def initialize(
    root: Path,
    brief: EpisodeBrief,
    profile: ContentProfile,
    workspace_id: str | None = None,
) -> WorkspaceMetadata:
    """Publish validated editorial snapshots together under a fresh name."""
    name = brief.episode_id if workspace_id is None else workspace_id
    target = workspace_path(root, name)
    if target.exists():
        raise StorageError("Workspace already exists")
    if brief.profile_id != profile.profile_id:
        raise StorageError("Brief and profile identities differ")
    bdata = canonical_json(brief)
    pdata = canonical_json(profile)
    metadata = WorkspaceMetadata(
        schema_version="1.0",
        workspace_id=name,
        episode_id=brief.episode_id,
        profile_id=profile.profile_id,
        created_at=datetime.now(UTC),
        brief_path="brief.json",
        profile_path="profile.json",
        brief_sha256=sha256(bdata).hexdigest(),
        profile_sha256=sha256(pdata).hexdigest(),
    )
    manifest = ArtifactManifest(schema_version="1.0", workspace_id=name, entries=())
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent, prefix=".init-") as staging:
        stage = Path(staging)
        (stage / "artifacts").mkdir()
        (stage / "reports").mkdir()
        (stage / "brief.json").write_bytes(bdata)
        (stage / "profile.json").write_bytes(pdata)
        (stage / "manifest.json").write_bytes(canonical_json(manifest))
        (stage / "workspace.json").write_bytes(canonical_json(metadata))
        stage.rename(target)
    return metadata


def read_editorial(
    folder: Path,
) -> tuple[WorkspaceMetadata, EpisodeBrief, ContentProfile]:
    """Verify editorial snapshot checksums and identities."""
    meta = WorkspaceMetadata.model_validate_json(
        regular(folder / "workspace.json").read_bytes()
    )
    bdata = regular(folder / meta.brief_path).read_bytes()
    pdata = regular(folder / meta.profile_path).read_bytes()
    brief = EpisodeBrief.model_validate_json(bdata)
    profile = ContentProfile.model_validate_json(pdata)
    if not (
        meta.workspace_id == folder.name
        and meta.episode_id == brief.episode_id
        and meta.profile_id == brief.profile_id == profile.profile_id
        and meta.brief_sha256 == sha256(bdata).hexdigest()
        and meta.profile_sha256 == sha256(pdata).hexdigest()
    ):
        raise StorageError("Inconsistent workspace metadata or editorial snapshots")
    return meta, brief, profile


def read_metadata(folder: Path) -> WorkspaceMetadata:
    """Return metadata after verifying the associated snapshots."""
    return read_editorial(folder)[0]


def read_manifest(folder: Path) -> ArtifactManifest:
    """Validate the registration list and its workspace binding."""
    manifest = ArtifactManifest.model_validate_json(
        regular(folder / "manifest.json").read_bytes()
    )
    if manifest.workspace_id != folder.name:
        raise StorageError("Manifest belongs to another workspace")
    return manifest


class Inspection(Record):
    """Registered totals from validated metadata."""

    workspace_id: str
    episode_id: str
    profile_id: str
    created_at: Timestamp
    artifact_count: int
    total_bytes: int
    artifacts: tuple[ArtifactReference, ...]


def inspect_workspace(root: Path, workspace_id: str) -> Inspection:
    """Summarize recorded sizes without opening artifact files."""
    folder = workspace_path(root, workspace_id)
    meta = read_metadata(folder)
    refs = tuple(e.reference for e in read_manifest(folder).entries)
    return Inspection(
        workspace_id=meta.workspace_id,
        episode_id=meta.episode_id,
        profile_id=meta.profile_id,
        created_at=meta.created_at,
        artifact_count=len(refs),
        total_bytes=sum(r.size_bytes for r in refs),
        artifacts=refs,
    )
