"""Logical references with lexical path validation only."""

from pathlib import PureWindowsPath
from typing import Annotated

from pydantic import AfterValidator, Field, NonNegativeInt

from .common import Contract, Identifier, Sha256, Text


def _reject_devices(value: str) -> str:
    if any(PureWindowsPath(part).is_reserved() for part in value.split("/")):
        raise ValueError("reserved device name")
    return value


PortablePath = Annotated[
    str,
    Field(
        pattern=r"^[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+)*(/[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+)*)*$"
    ),
    AfterValidator(_reject_devices),
]


class ArtifactReference(Contract):
    """Identify existing bytes relative to a future workspace root."""

    artifact_id: Identifier
    kind: Identifier
    relative_path: PortablePath
    sha256: Sha256
    size_bytes: NonNegativeInt
    media_type: Text
