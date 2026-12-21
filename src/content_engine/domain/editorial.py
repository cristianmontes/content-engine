"""Reusable editorial intent independent of production profiles."""

from .common import Contract, Identifier, Text


class EditorialPolicy(Contract):
    """Explicit editorial inputs shared across episodes."""

    policy_id: Identifier
    display_name: Text
    audience: Text
    objective: Text
    format: Text
