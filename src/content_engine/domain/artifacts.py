"""Logical references with lexical path validation only."""

from pathlib import PureWindowsPath

from pydantic import Field, NonNegativeInt, field_validator

from .common import Contract, Identifier, Sha256, Text


class ArtifactReference(Contract):
    """Identify existing bytes relative to a future workspace root."""

    artifact_id: Identifier
    kind: Identifier
    relative_path: str = Field(
        pattern=r"^[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+)*(/[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+)*)*$"
    )
    sha256: Sha256
    size_bytes: NonNegativeInt
    media_type: Text

    @field_validator("relative_path")
    @classmethod
    def reject_devices(cls, value: str) -> str:
        """Exclude Windows device names in any component."""
        if any(PureWindowsPath(part).is_reserved() for part in value.split("/")):
            raise ValueError("reserved device name")
        return value
