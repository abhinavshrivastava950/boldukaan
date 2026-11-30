"""Local phrase-bank suggestions. Matching never dispatches a command."""

from functools import lru_cache
from pathlib import Path

from .lang.normalize import tokenize

_BACKEND = Path(__file__).resolve().parents[1]
_BANKS = (_BACKEND / "tests/phrases.tsv", _BACKEND / "evals/phrases_devanagari.tsv")
_NON_COMMANDS = {"", "unknown", "show_unknown", "empty", "confirm", "deny", "choose", "undo", "cancel"}
_ORDINALS = ("pehla", "doosra", "teesra")
_ORDINAL_ALIASES = (("पहला", "पहले", "pahla", "pehle", "first"),
                    ("दूसरा", "दूसरे", "dusra", "dusre", "second"),
                    ("तीसरा", "तीसरे", "tisra", "tisre", "third"))


def _normalize(text: str) -> str:
    return " ".join(token.key for token in tokenize(text) if not token.sep and token.key)


def _trigrams(text: str) -> frozenset[str]:
    padded = f"  {text}  "
    return frozenset(padded[i:i + 3] for i in range(len(padded) - 2))


@lru_cache(maxsize=1)
def _bank() -> list[tuple[str, frozenset[str]]]:
    entries = {}
    for path in _BANKS:
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            phrase, _, rest = line.partition("\t")
            intent = rest.partition("\t")[0].strip()
            if intent not in _NON_COMMANDS and (key := _normalize(phrase)):
                entries.setdefault(key, phrase.strip())
    return [(phrase, _trigrams(key)) for key, phrase in entries.items()]


def closest(text: str) -> list[str]:
    key = _normalize(text)
    if not key:
        return []
    query = _trigrams(key)
    ranked = sorted(((len(query & trigrams) / (len(query) * len(trigrams)) ** .5, phrase)
                     for phrase, trigrams in _bank()), key=lambda match: -match[0])
    return [phrase for _, phrase in ranked[:3]] if ranked and ranked[0][0] >= .45 else []


def selection(text: str, options: list[dict]) -> str | None:
    """Accept only an explicit ordinal or the text of a displayed option."""
    key = _normalize(text)
    for i, option in enumerate(options):
        if key == _normalize(option["send"]):
            return option["send"]
        for ordinal in (_ORDINALS[i], *_ORDINAL_ALIASES[i]):
            if key in {_normalize(ordinal), _normalize(f"{ordinal} wala")}:
                return option["send"]
    return None
