"""Editorial estimates independent of model tokens and audio timing."""

import re
import unicodedata

from ..domain import ContentProfile, EpisodeBrief
from ..domain.common import Record


class Budget(Record):
    """Inclusive integer range around the planning target."""

    target_words: int
    minimum_words: int
    maximum_words: int
    tolerance_percent: int = 10


def calculate_budget(brief: EpisodeBrief, profile: ContentProfile) -> Budget:
    """Round half up to at least one word, then round bounds inward."""
    target = max(
        1, (brief.target_duration_seconds * profile.target_words_per_minute + 30) // 60
    )
    return Budget(
        target_words=target,
        minimum_words=(9 * target + 9) // 10,
        maximum_words=11 * target // 10,
    )


def count_words(text: str) -> int:
    """Count Unicode alphanumeric runs joined by internal hyphens or apostrophes."""
    return len(
        re.findall(r"[^\W_]+(?:[-'’][^\W_]+)*", unicodedata.normalize("NFC", text))
    )
