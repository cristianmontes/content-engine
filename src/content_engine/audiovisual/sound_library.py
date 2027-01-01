"""Versioned, external catalog of original cinematic PCM sources."""

import struct
import wave
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import Field, PositiveFloat, PositiveInt, model_validator

from ..creative_packages.report import Limits
from ..creative_packages.transaction import read_at
from ..domain.common import Contract, Identifier, Record, Sha256, Text
from ..storage import linux as fs
from ..storage.paths import StorageError
from .direction import Asset, SoundDirection, Unit
from .identities import key

type Category = Literal["music", "ambience", "effect", "transition"]
type Decision = Literal["UNKNOWN", "DENIED", "APPROVED"]
type Operation = Literal[
    "adapt", "trim", "loop", "reverse", "filter", "tempo", "redistribute"
]
type ClassName = Annotated[str, Field(pattern=r"^[A-Z][A-Z0-9]*(_[A-Z0-9]+)*$")]
type Relative = Annotated[
    str, Field(pattern=r"^[A-Za-z0-9_][A-Za-z0-9_.-]*(/[A-Za-z0-9_][A-Za-z0-9_.-]*)*$")
]


class Evidence(Record):
    path: Relative
    sha256: Sha256


class SoundProvenance(Contract):
    source: Text
    author: Text | None
    license: Text | None
    evidence: Annotated[tuple[Evidence, ...], Field(min_length=1)]


class SoundUsage(Contract):
    episodes: (
        Literal["ALL"] | Annotated[tuple[Identifier, ...], Field(min_length=1)] | None
    )
    experimental: Decision
    commercial: Decision
    editorial: Decision
    publication: Decision
    permitted: tuple[Operation, ...] | None
    evidence: tuple[Evidence, ...]

    @model_validator(mode="after")
    def unique(self) -> Self:
        for values in (self.permitted, self.episodes):
            if isinstance(values, tuple) and len(set(values)) != len(values):
                raise ValueError("Duplicate permission or episode")
        return self


class SoundAsset(Contract):
    asset_id: Identifier
    category: Category
    path: Relative
    sha256: Sha256
    samples: PositiveInt
    sample_rate: Literal[48000]
    channels: Literal[2]
    format: Literal["wav-pcm-s16le"]
    classes: Annotated[tuple[ClassName, ...], Field(min_length=1)]
    emotions: tuple[Text, ...] | None
    narrative: tuple[Text, ...] | None
    intensity: Unit | None
    loopable: bool | None
    bpm: PositiveFloat | None
    musical_key: Text | None
    provenance: SoundProvenance
    usage: SoundUsage

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if not self.path.lower().endswith(".wav"):
            raise ValueError("Expected a WAV source")
        if len(set(self.classes)) != len(self.classes):
            raise ValueError("Duplicate classification")
        if "loop" in (self.usage.permitted or ()) and self.loopable is False:
            raise ValueError("Non-loopable source permits looping")
        if self.provenance.license and self.provenance.license.strip().casefold() in {
            "unknown",
            "none",
            "n/a",
            "pending",
        }:
            raise ValueError("Use null for unknown licensing")
        return self

    def source(self) -> Asset:
        """Neutral source descriptor. Editorial variants remain in SoundDirection."""
        return Asset(
            source_id=self.asset_id,
            asset_id=self.asset_id,
            sha256=self.sha256,
            samples=self.samples,
            sample_rate=self.sample_rate,
        )


class Classification(Record):
    category: Category
    name: ClassName


class SoundLibrary(Contract):
    taxonomy: tuple[Classification, ...] = ()

    library_id: Identifier
    assets: Annotated[tuple[SoundAsset, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def distinct(self) -> Self:
        if len(set(self.taxonomy)) != len(self.taxonomy):
            raise ValueError("Repeated taxonomy entry")
        sources: set[str] = set()
        evidence: dict[str, str] = {}
        for a in self.assets:
            for ref in (*a.provenance.evidence, *a.usage.evidence):
                if evidence.setdefault(ref.path, ref.sha256) != ref.sha256:
                    raise ValueError("Conflicting evidence hashes")
            sources.add(a.path)
        if len({a.asset_id for a in self.assets}) != len(self.assets):
            raise ValueError("Duplicate asset identity")
        if len(sources) != len(self.assets) or sources.intersection(evidence):
            raise ValueError("Conflicting resource paths")
        if len({a.sha256 for a in self.assets}) != len(self.assets):
            raise ValueError("Duplicate audio content")
        return self


def _read(root: Path, relative: str) -> bytes:
    file = root / relative
    with fs.directory(file.parent) as fd:
        raw = read_at(fd, file.name, Limits().source_bytes)
        fs.bound(file.parent, fd)
    return raw


def _technical(root: Path, a: SoundAsset) -> str:
    try:
        raw = _read(root, a.path)
    except FileNotFoundError:
        return "MISSING_AUDIO"
    except (StorageError, OSError):
        return "UNSAFE_OR_UNREADABLE_AUDIO"
    if sha256(raw).hexdigest() != a.sha256:
        return "HASH_MISMATCH"
    if len(raw) < 44 or int.from_bytes(raw[4:8], "little") + 8 != len(raw):
        return "INVALID_WAV"
    # Only integer PCM is in the v1 renderer contract. Reject contradictory
    # block alignment and trailing partial samples even if wave rounds down.
    offset = 12
    chunks: set[bytes] = set()
    while offset < len(raw):
        if offset + 8 > len(raw):
            return "INVALID_WAV"
        tag = raw[offset : offset + 4]
        size = int.from_bytes(raw[offset + 4 : offset + 8], "little")
        offset += 8
        if offset + size > len(raw) or tag in chunks:
            return "INVALID_WAV"
        if tag in (b"fmt ", b"data"):
            chunks.add(tag)
        if tag == b"fmt " and (
            size < 16
            or struct.unpack_from("<HHIIHH", raw, offset)
            != (1, 2, 48000, 192000, 4, 16)
        ):
            return "PCM_METADATA_MISMATCH"
        if tag == b"data" and size != 4 * a.samples:
            return "PCM_METADATA_MISMATCH"
        offset += size + size % 2
    if offset != len(raw):
        return "INVALID_WAV"
    try:
        with wave.open(BytesIO(raw), "rb") as wav:
            if (
                wav.getframerate(),
                wav.getnchannels(),
                wav.getsampwidth(),
                wav.getnframes(),
            ) != (a.sample_rate, a.channels, 2, a.samples):
                return "PCM_METADATA_MISMATCH"
            if len(wav.readframes(a.samples + 1)) != 4 * a.samples:
                return "TRUNCATED_PCM"
    except (EOFError, wave.Error, ValueError, RuntimeError, struct.error):
        return "INVALID_WAV"
    return "VALID"


class Assessment(Record):
    asset_id: Identifier
    category: Category
    technical: str
    provenance_verified: bool
    usage_verified: bool
    in_scope: bool
    operations_allowed: bool
    experimental: bool
    editorial: bool
    commercial: bool
    publication: bool
    audio_identity: Sha256
    eligibility_identity: Sha256


def assess(
    root: Path,
    asset: SoundAsset,
    episode: str | None,
    operations: tuple[Operation, ...] = (),
) -> Assessment:
    """Check one immutable revision, independently of catalog siblings."""
    technical = _technical(root, asset)
    u = asset.usage
    prov = asset.provenance

    def verified(refs: tuple[Evidence, ...]) -> bool:
        try:
            return bool(refs) and all(
                bool(data := _read(root, x.path))
                and sha256(data).hexdigest() == x.sha256
                for x in refs
            )
        except (StorageError, OSError):
            return False

    origin = verified(prov.evidence)
    rights = verified(u.evidence)
    scope = u.episodes == "ALL" or (
        isinstance(u.episodes, tuple) and episode in u.episodes
    )
    allowed = set(operations) <= set(u.permitted or ()) and (
        "loop" not in operations or asset.loopable is True
    )
    eligible = origin and rights and scope and allowed
    audio = key("sound-source", asset.category, asset.source().model_dump())
    return Assessment(
        asset_id=asset.asset_id,
        category=asset.category,
        technical=technical,
        provenance_verified=origin,
        usage_verified=rights,
        in_scope=scope,
        operations_allowed=allowed,
        experimental=eligible and u.experimental == "APPROVED",
        commercial=eligible and u.commercial == "APPROVED" and prov.license is not None,
        editorial=origin and rights and scope and u.editorial == "APPROVED",
        publication=eligible and u.publication == "APPROVED",
        audio_identity=audio,
        eligibility_identity=key(
            "sound-eligibility",
            audio,
            episode,
            sorted(set(operations)),
            prov.model_dump(),
            u.model_dump(),
            asset.loopable,
            origin,
            rights,
        ),
    )


def inventory(
    library: SoundLibrary,
    root: Path,
    episode: str | None,
    selected: tuple[str, ...],
    operations: tuple[Operation, ...],
) -> tuple[list[Assessment], dict[str, dict[str, int]]]:
    """Report integrity and taxonomy counts, never rank or assign a cue."""
    assets = {x.asset_id: x for x in library.assets}
    if len(set(selected)) != len(selected) or not set(selected) <= assets.keys():
        raise ValueError("Unknown or repeated asset")
    rows = []
    counts: dict[str, dict[str, int]] = {
        term.category + "/" + term.name: dict(
            total=0, technical=0, experimental=0, commercial=0
        )
        for term in library.taxonomy
    }
    for name in sorted(selected or tuple(assets)):
        asset = assets[name]
        row = assess(root, asset, episode, operations)
        rows.append(row)
        for tag in asset.classes:
            bucket = counts.setdefault(
                asset.category + "/" + tag,
                dict(total=0, technical=0, experimental=0, commercial=0),
            )
            valid = row.technical == "VALID"
            bucket["total"] += 1
            bucket["technical"] += valid
            bucket["experimental"] += valid and row.experimental
            bucket["commercial"] += valid and row.commercial
    return rows, counts


def check_direction(
    library: SoundLibrary, direction: SoundDirection
) -> tuple[str, ...]:
    """Check only source bindings, never grant rights or edit the explicit plan."""
    sources = {a.asset_id: a for a in library.assets}
    selected = set()
    for variant in direction.assets:
        a = sources.get(variant.source_id)
        if not a or (a.sha256, a.samples, a.sample_rate) != (
            variant.sha256,
            variant.samples,
            variant.sample_rate,
        ):
            raise ValueError("Unknown or stale SoundDirection source")
        if any(
            (cue.bus == "music") != (a.category == "music")
            for cue in direction.cues
            if cue.asset_id == variant.asset_id
        ):
            raise ValueError("Wrong source category for cinematic bus")
        selected.add(a.asset_id)
    return tuple(sorted(selected))
