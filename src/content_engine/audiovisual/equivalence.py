"""Exact, versioned recognition evidence. No license or release fields."""

from ..creative_packages.normalization import fingerprint
from ..creative_packages.receipt import digest
from ..domain import ScriptDocument
from .models import Alignment, PreparedAudio, Transcript
from .review import Context, Derived, Effective, Group


def evidence(
    audio: PreparedAudio,
    transcript: Transcript,
    raw: Alignment,
    context: Context,
    script: ScriptDocument,
) -> str:
    """Discard only registration identities and hashes of identity-bearing wrappers."""
    local = {"cache_key", "association_id", "script_sha256"}
    return fingerprint(
        [
            "pcm-v1/asr-v1/align-v1/review-v1",
            context.export_sha256,
            script.model_dump(mode="json", exclude={"script_id"}),
            audio.model_dump(mode="json", exclude=local | {"source", "wav"}),
            audio.source.size_bytes,
            audio.source.media_type,
            audio.wav.sha256,
            audio.wav.size_bytes,
            transcript.model_dump(mode="json", exclude=local),
            raw.model_dump(mode="json", exclude=local | {"transcript_sha256"}),
        ]
    )


def derive(
    source: Effective,
    original_key: str,
    target_key: str,
    context: Context,
    groups: tuple[Group, ...],
) -> tuple[Derived, ...]:
    """Require a complete one-to-one match, including unchanged surrounding groups."""
    if (
        source.status != "MATCHED"
        or original_key != target_key
        or source.context.episode_id != context.episode_id
        or source.context.export_sha256 != context.export_sha256
        or source.context.wav_sha256 != context.wav_sha256
        or len(groups) != len(source.groups)
    ):
        return ()
    result = []
    for old, current in zip(source.groups, groups, strict=True):
        if old.edits != current.edits or old.category != current.category:
            return ()
        if current.state != "BLOCKED":
            if current.state != old.state or old.decision:
                return ()
            continue
        item = old.decision
        if (
            not current.issue
            or not item
            or isinstance(item, Derived)
            or old.state != "HUMAN"
            or item.context != source.context
            or item.request.issue != old.issue
            or item.edits != old.edits
            or item.request.decision not in current.choices
            or item.request.decision not in ("confirmed", "asr-error")
        ):
            return ()
        result.append(
            Derived(
                schema_version="1.0",
                context=context,
                request=item.request.model_copy(update={"issue": current.issue}),
                recorded_at=item.recorded_at,
                edits=item.edits,
                original=item,
                source_review=digest(source),
                evidence_sha256=target_key,
            )
        )
    return tuple(result)
