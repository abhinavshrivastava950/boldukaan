"""Boundaries between spoken commands, keeping numeric punctuation intact."""

import re
from unicodedata import normalize

from .corrections import starts_correction
from .langs import close_clause_joiners

_PUNCTUATION = r"(?<!\d),|,(?!\d)|(?<!\brs)\.(?!\d)|[;!?।\n]+"
_CORE_JOINERS = ("aur", "and", "phir", "then", "और", "फिर")


def split_clauses(text: str, language: str | None = None) -> list[str]:
    joiners = "|".join(re.escape(word) for word in (*_CORE_JOINERS, *close_clause_joiners(language)))
    boundary = re.compile(rf"{_PUNCTUATION}|\s+(?:{joiners})\s+", re.IGNORECASE)
    leading_join = re.compile(rf"^(?:(?:{joiners})\s+)+", re.IGNORECASE)
    parts = []
    for raw in boundary.split(normalize("NFC", text)):
        part = leading_join.sub("", raw.strip()).strip()
        if not part:
            continue
        if parts and starts_correction(part):
            parts[-1] += f", {part}"
        else:
            parts.append(part)
    return parts
