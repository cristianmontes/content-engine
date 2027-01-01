"""Named document types and reproducible JSON Schema output."""

import json

from .audiovisual.direction import (
    CinematicProfile,
    CreativeDirection,
    ExecutionPlan,
    SoundDirection,
)
from .audiovisual.models import Alignment, PreparedAudio, Timeline, Transcript
from .audiovisual.sound_intent import (
    SoundHistory,
    SoundOverrides,
    SoundPolicy,
    SoundProposal,
)
from .audiovisual.sound_library import (
    SoundAsset,
    SoundLibrary,
    SoundProvenance,
    SoundUsage,
)
from .batch import BatchEpisodeResult, BatchReport
from .creative_packages.import_models import ImportManifest, ImportResult
from .creative_packages.plan_models import PlanReport
from .domain import (
    ArtifactReference,
    ContentProfile,
    EditorialPolicy,
    EpisodeBrief,
    GenerationProvenance,
    ScriptDocument,
)
from .domain.common import Contract
from .readiness import (
    EpisodeReadiness,
    NarrationAssociation,
    NarrationCandidate,
    NarrationScriptExport,
)
from .storage.manifest import ArtifactManifest, WorkspaceMetadata

CONTRACTS: dict[str, type[Contract]] = {
    "creative-direction": CreativeDirection,
    "cinematic-profile": CinematicProfile,
    "sound-direction": SoundDirection,
    "sound-policy": SoundPolicy,
    "sound-overrides": SoundOverrides,
    "sound-history": SoundHistory,
    "sound-proposal": SoundProposal,
    "sound-library": SoundLibrary,
    "sound-asset": SoundAsset,
    "sound-provenance": SoundProvenance,
    "sound-usage": SoundUsage,
    "av-execution-plan": ExecutionPlan,
    "prepared-audio": PreparedAudio,
    "audio-transcript": Transcript,
    "editorial-alignment": Alignment,
    "scene-timeline": Timeline,
    "batch-episode-result": BatchEpisodeResult,
    "batch-report": BatchReport,
    "episode-readiness": EpisodeReadiness,
    "narration-association": NarrationAssociation,
    "narration-candidate": NarrationCandidate,
    "narration-script-export": NarrationScriptExport,
    "artifact": ArtifactReference,
    "plan": PlanReport,
    "import-manifest": ImportManifest,
    "import-result": ImportResult,
    "workspace": WorkspaceMetadata,
    "manifest": ArtifactManifest,
    "editorial-policy": EditorialPolicy,
    "brief": EpisodeBrief,
    "profile": ContentProfile,
    "provenance": GenerationProvenance,
    "script": ScriptDocument,
}


def export_schema(name: str) -> str:
    """Return a stable schema for a known contract name."""
    return (
        json.dumps(
            CONTRACTS[name].model_json_schema(by_alias=True), indent=2, sort_keys=True
        )
        + "\n"
    )
