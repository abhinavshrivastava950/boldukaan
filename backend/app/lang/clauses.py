"""Boundaries between spoken commands, keeping numeric punctuation intact."""

import re

from .corrections import starts_correction

_BOUNDARY = re.compile(
    r"(?<!\d),|,(?!\d)|(?<!\brs)\.(?!\d)|[;!?।\n]+|\s+(?:aur|and|phir|then|और|फिर)\s+",
    re.IGNORECASE,
)
_LEADING_JOIN = re.compile(r"^(?:aur|and|phir|then|और|फिर)\s+", re.IGNORECASE)


def split_clauses(text: str) -> list[str]:
    parts = []
    for raw in _BOUNDARY.split(text):
        part = _LEADING_JOIN.sub("", raw.strip()).strip()
        if not part:
            continue
        if parts and starts_correction(part):
            parts[-1] += f", {part}"
        else:
            parts.append(part)
    return parts
