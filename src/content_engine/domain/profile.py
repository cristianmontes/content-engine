"""Reusable editorial preferences."""

from typing import Literal

from pydantic import PositiveInt

from .common import Contract, Identifier, Language, Text


class ContentProfile(Contract):
    """Plan content independently of renderer and voice runtime settings."""

    profile_id: Identifier
    display_name: Text
    default_language: Language
    narrative_style: Text
    editorial_tone: Text
    target_words_per_minute: PositiveInt
    visual_style: Text
    orientation: Literal["portrait", "landscape", "square"]
    narration_profile_id: Identifier
    editorial_constraints: tuple[Text, ...] = ()
