"""Offline, dictionary-based normalization of shop-counter speech."""

import re
from collections import Counter, defaultdict
from unicodedata import decimal, normalize

from ..asr import normalize_recognizer_text
from ..english import rewrite_english
from ..indic import romanize, script
from ..lexicon import FUNCTION_KEYS, UNIT_KEYS, tags_for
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
_ACTIONS = {"de do", "please", "hatao", "undo", "remind", "chuka diya", "aaj ki bikri", "khata mein likho", "khatam"}
_YES_NO = {"haan", "nahi"}
_RS_PREFIX = re.compile(r"(?<!\w)(?:आईएस|आर\s*एस|rs\.?)\s*(?=\d)", re.IGNORECASE)
_ASR_DRAWER = re.compile(r"(?<!\w)(?:गले में|gale mein)(?=\s+(?:₹\s*)?\d)", re.IGNORECASE)
_ASR_CREDIT = re.compile(r"(?<!\w)उधर(?=\s+(?:लिख(?:ो|िए|ना)?|लिहा)(?:\s|[,.!?।]|$))|(?<=पुराना )उधर(?=\s)")
_MARATHI_CONTEXT = re.compile(r"खात्यात|खातं|उधारीवर|(?:उधार|उधर) लिहा|शिल्लक|(?:भरले|भरली|दिले)(?:\W|$)")
_MARATHI_NAME = re.compile(r"^((?:[\u0900-\u097f]+\s+)?[\u0900-\u097f]{2,}?)(ला|ने|चा|ची|चे)(?=\s)")
_MARATHI_CASE = {"ला": "ko", "ने": "ne", "चा": "ka", "ची": "ka", "चे": "ka"}


def _key(word):
    word = word.casefold().translate(_JOINERS)
    return re.sub(r"(aa|ee|ii|oo|uu)", lambda m: {"ee": "i", "oo": "u"}.get(m[0], m[0][0]), word)


def _spellings(word):
    yield tuple(_key(part) for part in word.split())
    if not word.isascii():
        yield tuple(_key(part) for part in romanize(word).split())


def _variant_keys(variants):
    return {key for spelling in variants.split("|") if spelling for key in _spellings(spelling)}


def _navigation_vocabulary(pack):
    verbs = _variant_keys(pack.NAVIGATION["show"] + "|" + pack.NAVIGATION["open"])
    shared_verbs = _variant_keys("show|open|dikhao|kholo|दिखाओ|खोलो")
    result = defaultdict(set)
    for view, (label, _, aliases) in SCREENS.items():
        command = "dukaan online" if view == "online" else view
        names = _variant_keys(pack.NAVIGATION.get(view, ""))
        shared_names = _variant_keys(f"{view}|{label}|{aliases}")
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
    if words and words[-1].casefold() in {"please", "plz", "प्लीज", "प्लीज़"}:
        words.pop()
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
_CLOSE_WORDS = {code: {key: replacement for replacement, variants in pack.CLOSE_WORDS.items()
                       for spelling in variants.split("|") for key in _spellings(spelling)}
                for code, pack in PACKS.items()}
_CLOSE_CURRENCY_KEYS = {
    code: _variant_keys(pack.WORDS["rupaye"]) for code, pack in PACKS.items()
}
_CLOSE_ANCHORS = defaultdict(list)
for _code, _words in _CLOSE_WORDS.items():
    for _key_tuple, _meaning in _words.items():
        if _meaning in {"subah", "doodh wale ko", "purana udhaar", "galle mein"}:
            _CLOSE_ANCHORS[_key_tuple].append((_code, _meaning))
_MAX_SPAN = max(map(len, (key for table in [*_VOCABULARY.values(), *_PRODUCTS.values(),
                                          *_ITEM_KEYS.values(), *_CLOSE_WORDS.values()]
                          for key in table)))
_MIXED_CODES = {"gu", "mwr", "sd"}
_MIXED_HOMOGRAPHS = _SHARED_ROMAN | {"ar", "ain", "ane", "ba", "te"}
_MIXED_COUNTER_CODES = {"kn", "mr", "sd"}
_SPOKEN_UNITS = {"kg", "gram", "litre", "ml", "packet", "dozen"}
_QUANTITY_SUFFIXES = _SPOKEN_UNITS | {"rupaye"}


def _mixed_vocabulary():
    proposals = defaultdict(set)
    eligible = set()
    for code in PACKS:
        entries = _VOCABULARY[code] | _PRODUCTS[code]
        if code in _MIXED_CODES:
            eligible.update(entries)
        else:
            eligible.update(key for key, replacement in entries.items() if replacement in _SPOKEN_UNITS)
        for key, replacement in entries.items():
            proposals[key].add(replacement)
            if code in _MIXED_COUNTER_CODES and key[0] not in _MIXED_HOMOGRAPHS and (
                replacement.isdecimal() and len(key[0]) >= 4
                or re.fullmatch(r"[2-9] sau", replacement)
                or replacement in {"sau", "haan", "nahi", "chuka diya"} and len(key[0]) >= 3
            ):
                eligible.add(key)
    return {key: next(iter(proposals[key])) for key in eligible if len(proposals[key]) == 1}


_MIXED_WORDS = _mixed_vocabulary()


def close_clause_joiners(language: str | None = None) -> tuple[str, ...]:
    """Return raw regional joiners for the clause parser to use before rewriting."""
    hint = (language or "").replace("_", "-").split("-")[0].lower()
    return tuple(sorted({normalize("NFC", word) for code, pack in PACKS.items() for word in pack.CLOSE_JOINERS.split("|")
                         if hint == code or not word.isascii() or len(word) >= 4}, key=lambda s: (-len(s), s)))


def _close_scope(text, matches, keys):
    anchors = defaultdict(set)
    for i in range(len(keys)):
        for end in _spans(text, matches, i):
            key = tuple(keys[i:end])
            for code, meaning in _CLOSE_ANCHORS.get(key, ()):
                anchors[code].add(meaning)
    return anchors


def _close_replacement(key, scope, last):
    candidates = set()
    for code, anchors in scope.items():
        if "subah" in anchors and key in _CLOSE_CURRENCY_KEYS[code]:
            candidates.add("rupaye")
        word = _CLOSE_WORDS[code].get(key)
        if word is None or (word == "hai" and not last):
            continue
        if word == "diye" and "doodh wale ko" not in anchors:
            continue
        if word == "ab" and "galle mein" not in anchors:
            continue
        candidates.add(word)
    return candidates.pop() if len(candidates) == 1 else None


def _close_customer(word, scope):
    # Marathi and Gujarati attach the subject marker to a name in their
    # native scripts. The final inherent vowel is often silent in Bengali names.
    for suffix, code in (("ने", "mr"), ("ે", "gu")):
        if "purana udhaar" in scope.get(code, ()) and len(word) > len(suffix) + 1 and word.endswith(suffix):
            return romanize(word.removesuffix(suffix), devanagari=False) + " ne"
    if "purana udhaar" in scope.get("bn", ()) and "ক" <= word[-1] <= "হ":
        return romanize(word + "্", devanagari=False)
    return None


def _in_pack(code, key):
    # Roman 'do' is also a Hindi give verb; the core parser uses context.
    if key == ("do",):
        return None
    return _PRODUCTS.get(code, {}).get(key) or _VOCABULARY.get(code, {}).get(key)


def _mixed_replacement(key, following):
    replacement = _MIXED_WORDS.get(key)
    if replacement is None or len(key) != 1:
        return replacement
    word = key[0]
    if pkey(romanize(word)) in _CORE_KEYS:
        # The phonetic key collapses Sindhi “adhai” (2½) into Hindi
        # “aadhe” (½). Prefer the exact spelling next to a unit or scale.
        if word in {"adhai", "अढाई", "अढ़ाई"} and replacement == "2.5":
            following_key = pkey(romanize(following))
            if following_key in UNIT_KEYS or following_key in SCALE_WORDS or (
                _MIXED_WORDS.get((following,)) in _QUANTITY_SUFFIXES
            ):
                return replacement
        return None
    if word not in _MIXED_HOMOGRAPHS:
        return replacement
    # Common homographs can be quantities when followed by a spoken unit or
    # currency word. Leave other readings to the main language and parser.
    unit_key = pkey(romanize(following))
    if replacement.isdecimal() and (
        unit_key in UNIT_KEYS or "MONEY" in tags_for(unit_key)
        or _MIXED_WORDS.get((following,)) in _QUANTITY_SUFFIXES
    ):
        return replacement
    return None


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
    text = normalize("NFC", text)
    # Digits are handled independently of the language and of adjacent words.
    text = "".join(str(decimal(ch, ch)) for ch in text)
    # Hindi recognizer repairs and Devanagari-written English first, then English repairs.
    text = normalize_recognizer_text(text, language)
    text = rewrite_english(text)
    if navigation := rewrite_navigation(text, language):
        return navigation
    text = _ASR_CREDIT.sub("उधार", _ASR_DRAWER.sub("galle mein", _RS_PREFIX.sub("₹", text)))
    hint = (language or "").replace("_", "-").split("-")[0].lower()
    if (hint == "mr" or _MARATHI_CONTEXT.search(text)) and re.search(r"\d|उधार|उधारी|खात|बाकी|शिल्लक", text):
        text = _MARATHI_NAME.sub(lambda match: f"{match[1]} {_MARATHI_CASE[match[2]]}", text)
    matches = list(_WORD.finditer(text))
    keys = [_key(match[0]) for match in matches]
    scripts = [{code for ch in match[0] if (code := script(ch)) and code != "mr"}
               for match in matches]
    close_scope = _close_scope(text, matches, keys)
    # Closely related languages can agree on a phrase. Accept ties only where
    # every candidate gives the same result.
    candidates = {_rewrite(text, matches, keys, scripts, code, close_scope)
                  for code in _detect(text, matches, keys, hint) if code in PACKS}
    return candidates.pop() if len(candidates) == 1 else _rewrite(text, matches, keys, scripts, None, close_scope)


def _rewrite(text, matches, keys, scripts, code, close_scope):
    out = []
    cursor = i = 0
    while i < len(matches):
        start = matches[i].start()
        out.append(text[cursor:start])
        for end in _spans(text, matches, i):
            key = tuple(keys[i:end])
            native = set().union(*scripts[i:end])
            if len(native) > 1:
                continue
            span_code = next(iter(native), code)
            following = keys[end] if end < len(keys) and text[matches[end - 1].end():matches[end].start()].isspace() else ""
            replacement = _close_replacement(key, close_scope, end == len(keys)) or _in_pack(span_code, key)
            if replacement is None and not native:
                replacement = _mixed_replacement(key, following)
            if replacement is not None:
                out.append("dedo" if replacement == "de do" else replacement)
                cursor = matches[end - 1].end()
                i = end
                break
        else:
            word = matches[i][0]
            if i == 0 and (customer := _close_customer(word, close_scope)):
                word = customer
            if (code == "kn" or "kn" in scripts[i]) and word.endswith("\u200cಗೆ"):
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
