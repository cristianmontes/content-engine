"""Attribution for authored and generated artifacts."""

import math
import re
from datetime import timedelta

from pydantic import AwareDatetime, JsonValue, NonNegativeFloat, field_validator

from .common import Contract, Identifier, Sha256, Text


def _check_value(value: JsonValue) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            name = re.sub("[^a-z0-9]", "", key.lower())
            if name.endswith(
                (
                    "apikey",
                    "authorization",
                    "password",
                    "secret",
                    "credential",
                    "credentials",
                    "token",
                    "privatekey",
                    "cookie",
                )
            ):
                raise ValueError("sensitive configuration key")
            _check_value(item)
    elif isinstance(value, list):
        for item in value:
            _check_value(item)
    elif isinstance(value, float) and not math.isfinite(value):
        raise ValueError("expected finite number")


class GenerationProvenance(Contract):
    """Record public generation inputs and measured usage when available."""

    provider_id: Identifier
    model_id: Text | None = None
    model_revision: Text | None = None
    configuration: dict[str, JsonValue]
    input_checksums: tuple[Sha256, ...] = ()
    prepared_input_sha256: Sha256
    seed: int | None = None
    generated_at: AwareDatetime
    execution_seconds: NonNegativeFloat | None = None
    cost_usd: NonNegativeFloat | None = None

    @field_validator("generated_at")
    @classmethod
    def require_utc(cls, value: AwareDatetime) -> AwareDatetime:
        """Require a zero offset."""
        if value.utcoffset() != timedelta(0):
            raise ValueError("expected UTC")
        return value

    @field_validator("configuration")
    @classmethod
    def check_configuration(cls, value: dict[str, JsonValue]) -> dict[str, JsonValue]:
        """Check nested public settings before persistence."""
        _check_value(value)
        return value
