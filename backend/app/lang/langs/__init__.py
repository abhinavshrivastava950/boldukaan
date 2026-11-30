"""Offline, dictionary-based normalization of shop-counter speech."""

import re
from collections import Counter, defaultdict
from unicodedata import decimal, normalize

from ..indic import romanize, script
from ..lexicon import FUNCTION_KEYS, UNIT_KEYS
from ..navigation import SCREENS
from ..normalize import pkey
from ..numbers import FRACTION_WORDS, SCALE_WORDS, UNIT_WORDS
from . import bn, gu, kn, ml, mr, mwr, pa, sd, ta, te

PACKS = {pack.__name__.rsplit(".", 1)[-1]: pack for pack in (kn, ta, te, mr, bn, gu, pa, ml, sd, mwr)}
LANGUAGES = [
    {"code": f"{code}-IN", "label": label, "name": name, "tts": tts}
    for code, label, name, tts in (
        ("hi", "हिन्दी", "Hindi", "hi-IN"), ("en", "English", "English", "en-IN"),
        ("kn", "ಕನ್ನಡ", "Kannada", "kn-IN"), ("ta", "தமிழ்", "Tamil", "ta-IN"),
        ("te", "తెలుగు", "Telugu", "te-IN"), ("mr", "मराठी", "Marathi", "mr-IN"),
        ("bn", "বাংলা", "Bengali", "bn-IN"), ("gu", "ગુજરાતી", "Gujarati", "gu-IN"),
        ("pa", "ਪੰਜਾਬੀ", "Punjabi", "pa-IN"), ("ml", "മലയാളം", "Malayalam", "ml-IN"),
        ("sd", "सिंधी", "Sindhi", "hi-IN"), ("mwr", "मारवाड़ी", "Marwari", "hi-IN"),
    )
]

_WORD = re.compile(r"[A-Za-z]+|[\u0900-\u0D7F\u200C\u200D]+")
_JOINERS = str.maketrans("", "", "\u200c\u200d")
_CORE_KEYS = FUNCTION_KEYS | UNIT_KEYS.keys() | UNIT_WORDS.keys() | SCALE_WORDS.keys() | FRACTION_WORDS.keys()
_SHARED_ROMAN = {"be", "she", "so", "go", "ace", "and", "are", "din", "aam", "aata", "atta", "oil",
                 "taka", "ate", "ari", "dim", "lot", "ten", "bar", "bad", "date", "don", "sol", "nav"}
_ACTIONS = {"de do", "please", "hatao", "undo", "remind", "chuka diya", "aaj ki bikri", "khata mein likho"}
_YES_NO = {"haan", "nahi"}


def _key(word):
    word = word.casefold().translate(_JOINERS)
    return re.sub(r"(aa|ee|ii|oo|uu)", lambda m: {"ee": "i", "oo": "u"}.get(m[0], m[0][0]), word)


def _spellings(word):
    yield tuple(_key(part) for part in word.split())
    if not word.isascii():
        yield tuple(_key(part) for part in romanize(word).split())


def _navigation_keys(variants):
    return {key for spelling in variants.split("|") if spelling for key in _spellings(spelling)}


def _navigation_vocabulary(pack):
    verbs = _navigation_keys(pack.NAVIGATION["show"] + "|" + pack.NAVIGATION["open"])
    shared_verbs = _navigation_keys("show|open|dikhao|kholo|दिखाओ|खोलो")
    result = defaultdict(set)
    for view, (label, _, aliases) in SCREENS.items():
        command = "dukaan online" if view == "online" else view
        names = _navigation_keys(pack.NAVIGATION.get(view, ""))
        shared_names = _navigation_keys(f"{view}|{label}|{aliases}")
        for name in names:
            result[name].add(command)
        for screen_names, actions in ((names, verbs | shared_verbs), (shared_names, verbs)):
            for screen in screen_names:
                for action in actions:
                    result[screen + action].add(command)
                    result[action + screen].add(command)
    return result


_NAVIGATION = {code: _navigation_vocabulary(pack) for code, pack in PACKS.items()}


def rewrite_navigation(text: str, language: str | None = None) -> str | None:
    """Normalize a whole screen command, if it matches a regional vocabulary."""
    # Match only the complete command. A customer name, amount or extra
    # instruction belongs to the regular parser, even beside a screen name.
    words = normalize("NFC", text).strip(" \t\r\n,.!?।॥").split()
    key = tuple(_key(word) for word in words)
    hint = (language or "").replace("_", "-").split("-")[0].lower()
    if hint in _NAVIGATION and len(hinted := _NAVIGATION[hint].get(key, ())) == 1:
        return next(iter(hinted))
    candidates = set().union(*(table.get(key, ()) for table in _NAVIGATION.values()))
    return candidates.pop() if len(candidates) == 1 else None


def _vocabulary(pack):
    entries = [(spelling, "sau" if number == "100" else number)
               for spelling, number in pack.NUMBERS.items()]
    entries.extend((spelling, replacement) for replacement, variants in pack.WORDS.items()
                   for spelling in variants.split("|"))
    # Explicit transcriptions take precedence over automatically romanized forms.
    lookup = defaultdict(set)
    for spelling, replacement in entries:
        for key in _spellings(spelling):
            lookup[key].add(replacement)
    table = {key: values.pop() for key, values in lookup.items() if len(values) == 1}
    table.update({tuple(_key(part) for part in spelling.split()): replacement
                  for spelling, replacement in entries})
    return table


_VOCABULARY = {code: _vocabulary(pack) for code, pack in PACKS.items()}
_PRODUCTS = {code: {key: name
                    for name, variants in pack.PRODUCTS.items()
                    for spelling in variants.split("|") for key in _spellings(spelling)}
             for code, pack in PACKS.items()}
# Catalog names can identify a language without rewriting the owner's product.
_ITEM_KEYS = {code: {key for variants in pack.ITEM_NAMES.values()
                     for spelling in variants.split("|") for key in _spellings(spelling)}
              for code, pack in PACKS.items()}
_MAX_SPAN = max(map(len, (key for table in [*_VOCABULARY.values(), *_PRODUCTS.values(), *_ITEM_KEYS.values()]
                          for key in table)))


def _spans(text, matches, start):
    end = min(len(matches), start + _MAX_SPAN)
    for i in range(start + 1, end):
        if not text[matches[i - 1].end():matches[i].start()].isspace():
            end = i
            break
    return range(end, start, -1)


def _detect(text, matches, keys, hint):
    scripts = Counter(code for word in matches for ch in word[0] if (code := script(ch)))
    scripts.pop("mr", None)  # Marathi and Hindi share Devanagari.
    if scripts:
        return [scripts.most_common(1)[0][0]]
    if hint in PACKS:
        return [hint]

    scores = Counter()
    distinctive = set()
    catalog = Counter()
    requests = set()
    i = 0
    while i < len(keys):
        for end in _spans(text, matches, i):
            key = tuple(keys[i:end])
            if len(key) == 1 and pkey(romanize(key[0])) in _CORE_KEYS:
                continue
            hits = [code for code in PACKS
                    if key in _VOCABULARY[code] or key in _PRODUCTS[code] or key in _ITEM_KEYS[code]]
            if not hits:
                continue
            for code in hits:
                replacement = _VOCABULARY[code].get(key)
                if replacement in {"de do", "please"}:
                    requests.add(code)
                if replacement is None and key not in _PRODUCTS[code]:
                    catalog[code] += 1
                    continue
                if len(key) == 1 and key[0] in _SHARED_ROMAN:
                    scores[code] += 1
                    continue
                distinctive.add(code)
                standalone = len(keys) == len(key) and replacement is not None
                strong = replacement in _ACTIONS or (
                    standalone and (replacement in _YES_NO or replacement.isdecimal())
                )
                scores[code] += 2 if strong or len(key) > 1 else 1
            i = end - 1
            break
        i += 1
    # Use the expanded catalog as evidence only alongside a request verb.
    # Shared words like aloo occur in ordinary Hinglish feature commands.
    for code in requests:
        if catalog[code]:
            scores[code] += catalog[code]
            distinctive.add(code)
    best = max((scores[code] for code in distinctive), default=0)
    return [code for code in PACKS if code in distinctive and scores[code] == best and best >= 2]


def rewrite(text: str, language: str | None = None) -> str:
    """Translate counter vocabulary into the core parser's shared tokens."""
    if navigation := rewrite_navigation(text, language):
        return navigation
    text = normalize("NFC", text)
    # Digits are handled independently of the language and of adjacent words.
    text = "".join(str(decimal(ch, ch)) for ch in text)
    matches = list(_WORD.finditer(text))
    keys = [_key(match[0]) for match in matches]
    hint = (language or "").replace("_", "-").split("-")[0].lower()
    # Closely related languages can agree on a phrase. Accept ties only where
    # every candidate gives the same result.
    candidates = {_rewrite(text, matches, keys, code)
                  for code in _detect(text, matches, keys, hint) if code in PACKS}
    return candidates.pop() if len(candidates) == 1 else romanize(text, devanagari=False)


def _rewrite(text, matches, keys, code):
    words = _VOCABULARY[code]
    products = _PRODUCTS[code]
    out = []
    cursor = i = 0
    while i < len(matches):
        start = matches[i].start()
        out.append(text[cursor:start])
        for end in _spans(text, matches, i):
            key = tuple(keys[i:end])
            replacement = products.get(key) or words.get(key)
            # Roman 'do' is both a Punjabi number and the core give verb.
            if key == ("do",) and code == "pa":
                replacement = None
            if replacement is not None:
                out.append("dedo" if replacement == "de do" else replacement)
                cursor = matches[end - 1].end()
                i = end
                break
        else:
            word = matches[i][0]
            if code == "kn" and word.endswith("\u200cಗೆ"):
                word = word.removesuffix("\u200cಗೆ") + " ko"
            out.append(romanize(word, devanagari=False))
            cursor = matches[i].end()
            i += 1
    out.append(text[cursor:])
    return "".join(out)


def extra_aliases() -> dict[str, list[str]]:
    """Return each demo product's native and Roman spellings."""
    aliases = defaultdict(set)
    for pack in PACKS.values():
        for name, variants in pack.PRODUCTS.items():
            for variant in variants.split("|"):
                aliases[name].update((variant, romanize(variant, devanagari=False)))
    return {name: sorted(variants) for name, variants in aliases.items()}
