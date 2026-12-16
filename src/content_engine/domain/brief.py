"""Editorial requests."""

from pydantic import PositiveInt

from .common import Contract, Identifier, Language, Text


class EpisodeBrief(Contract):
    """Describe the requested episode before writing its script."""

    episode_id: Identifier
    profile_id: Identifier
    topic: Text
    language: Language
    target_duration_seconds: PositiveInt
    audience: Text
    objective: Text
    format: Text
    tone: Text
    required_topics: tuple[Text, ...] = ()
    excluded_topics: tuple[Text, ...] = ()
    editorial_notes: Text | None = None
