"""Resolve editorial values without choosing a winner on disagreement."""

from pydantic import TypeAdapter

from ..domain import EditorialPolicy
from ..domain.common import Record, Text
from .normalization import fingerprint
from .plan_models import EditorialProvenance, Origin


class Resolution(Record):
    """Only agreed values may enter the brief."""

    audience: Text | None
    objective: Text | None
    format: Text | None
    missing: tuple[str, ...]
    provenance: EditorialProvenance


def resolve_editorial(
    policy: EditorialPolicy | None = None,
    *,
    audience: str | None = None,
    objective: str | None = None,
    format_name: str | None = None,
) -> Resolution:
    """Validate explicit values before comparing exact, unmodified text."""
    text = TypeAdapter(Text)

    def resolve(
        explicit: str | None, supplied: str | None
    ) -> tuple[str | None, Origin]:
        if explicit is None:
            return (supplied, "policy") if supplied is not None else (None, "missing")
        value = text.validate_python(explicit, strict=True)
        if supplied is None:
            return value, "explicit"
        return (value, "both") if value == supplied else (None, "conflict")

    resolved_audience, audience_origin = resolve(
        audience, policy.audience if policy else None
    )
    resolved_objective, objective_origin = resolve(
        objective, policy.objective if policy else None
    )
    resolved_format, format_origin = resolve(
        format_name, policy.format if policy else None
    )
    origins = {
        "audience": audience_origin,
        "objective": objective_origin,
        "format": format_origin,
    }
    return Resolution(
        audience=resolved_audience,
        objective=resolved_objective,
        format=resolved_format,
        missing=tuple(k for k, v in origins.items() if v == "missing"),
        provenance=EditorialProvenance(
            policy_id=policy.policy_id if policy else None,
            policy_fingerprint=fingerprint(
                policy.model_dump(mode="json", by_alias=True)
            )
            if policy
            else None,
            audience=audience_origin,
            objective=objective_origin,
            format=format_origin,
            conflicts=tuple(k for k, v in origins.items() if v == "conflict"),
        ),
    )
