"""Workspace boundary for request preparation and manual import."""

from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path

from pydantic import JsonValue

from ..domain import ArtifactReference, GenerationProvenance
from ..storage.artifacts import _register, measure
from ..storage.linux import writer
from ..storage.paths import StorageError, regular, workspace_path
from ..storage.workspace import read_editorial
from .prompt import ScriptRequest, prepare
from .validation import Assessment, parse_candidate


def workspace_request(root: Path, workspace: str) -> ScriptRequest:
    """Build a request using the exact snapshots verified by storage."""
    _, brief, profile = read_editorial(workspace_path(root, workspace))
    return prepare(brief, profile)


def validate_file(root: Path, workspace: str, source: Path) -> Assessment:
    """Check a candidate without writing any artifacts."""
    request = workspace_request(root, workspace)
    return parse_candidate(request, regular(source).read_bytes())[0]


def import_script(
    root: Path,
    workspace: str,
    source: Path,
    artifact_id: str,
    prompt_sha256: str | None = None,
) -> tuple[Assessment, ArtifactReference | None]:
    """Record manual ingestion separately from any supplied generation claims."""
    with writer(root, workspace):
        return _import_locked(root, workspace, source, artifact_id, prompt_sha256)


def _import_locked(
    root: Path,
    workspace: str,
    source: Path,
    artifact_id: str,
    prompt_sha256: str | None = None,
) -> tuple[Assessment, ArtifactReference | None]:
    """Record manual ingestion separately from any supplied generation claims."""
    request = workspace_request(root, workspace)
    raw = regular(source).read_bytes()
    report, script = parse_candidate(request, raw)
    if script is None:
        return report, None
    config: dict[str, JsonValue] = {
        "ingestion": "manual-import",
        "scriptId": script.script_id,
    }
    if prompt_sha256 is not None:
        if prompt_sha256 != request.prompt_sha256:
            raise StorageError("Prompt checksum does not match this workspace request")
        config.update(
            promptSha256=prompt_sha256,
            templateId=request.template_id,
            templateVersion=request.template_version,
        )
    digest, _ = measure(BytesIO(raw))
    provenance = GenerationProvenance(
        schema_version="1.0",
        provider_id="manual-import",
        configuration=config,
        prepared_input_sha256=digest,
        generated_at=datetime.now(UTC),
    )
    ref = _register(
        root,
        workspace,
        script,
        artifact_id=artifact_id,
        kind="script",
        destination=f"artifacts/scripts/{artifact_id}.json",
        media_type="application/json",
        provenance=provenance,
    )
    return report, ref
