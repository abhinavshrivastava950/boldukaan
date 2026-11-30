"""Replace a spoken value only when a correction has compatible values on both sides."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .lexicon import FUNCTION_KEYS, UNIT_KEYS, tags_for
from .normalize import Token, pkey, tokenize
from .numbers import read_number

if TYPE_CHECKING:
    from .parse import Matcher


_MARKERS = tuple(tuple(map(pkey, marker.split())) for marker in (
    "no wait", "arre nahi", "are nahi", "arre nahin", "galti se",
    "nahi", "nahin", "matlab", "sorry",
))
_CASE = {"KA", "KO", "NE", "SE"}


def _marker(words: list[Token], start: int) -> int:
    return next((len(keys) for keys in _MARKERS
                 if tuple(word.key for word in words[start:start + len(keys)]) == keys), 0)


def starts_correction(text: str) -> bool:
    return bool(_marker(tokenize(text), 0))


def _value(words: list[Token], start: int) -> tuple[int, str | None] | None:
    hit = read_number(words, start)
    if hit is None:
        return None
    end = hit[1]
    if end == len(words):
        return end, None
    token = words[end]
    if token.key in UNIT_KEYS:
        return end + 1, UNIT_KEYS[token.key][0]
    if "MONEY" in tags_for(token.key):
        return end + 1, "money"
    return end, None


def _numeric(words: list[Token], left: int, right: int) -> tuple[int, int, list[Token]] | None:
    after = _value(words, right)
    if after is None:
        return None
    after_end, after_kind = after
    for start in range(left):
        before = _value(words, start)
        if before is None or before[0] != left:
            continue
        before_kind = before[1]
        if before_kind and after_kind and before_kind != after_kind:
            continue
        inherited = [words[left - 1]] if before_kind and not after_kind else []
        return start, after_end, [*words[right:after_end], *inherited]
    return None


def _name(words: list[Token], left: int, right: int, matcher: Matcher) -> tuple[int, int, list[Token]] | None:
    # A case marker makes the replacement slot explicit: “not Mohan ko ...”.
    end = next((i for i in range(right, min(len(words), right + 4))
                if tags_for(words[i].key) & _CASE), right)
    if end <= right:
        return None

    def plausible(span: list[Token]) -> bool:
        return bool(span and all(word.roman.isalpha() and word.key not in FUNCTION_KEYS
                                 and not word.sep and word.key not in UNIT_KEYS for word in span)
                    and not matcher.product_at(span, 0, fuzzy=False))

    replacement = words[right:end]
    if not plausible(replacement):
        return None
    for start in range(max(0, left - 3), left):
        span = words[start:left]
        if not plausible(span):
            continue
        hit = matcher.customer_at(span, 0)
        if (hit and hit[1] == len(span)) or start == 0 or words[start - 1].sep:
            return start, end, replacement
    return None


def correct_inline(text: str, matcher: Matcher) -> str:
    """Keep the transcript as-is unless a complete correction can be made."""
    words = tokenize(text)
    changed = False
    i = 1
    while i < len(words):
        size = _marker(words, i)
        right = i + size
        if not size or right >= len(words):
            i += 1
            continue
        left = i - int(words[i - 1].raw == ",")
        if words[right].raw == ",":
            right += 1
        correction = _numeric(words, left, right) or _name(words, left, right, matcher)
        if correction is None:
            i += size
            continue
        start, end, replacement = correction
        words[start:end] = replacement
        changed = True
        i = start + len(replacement)
    return " ".join(word.raw for word in words) if changed else text
