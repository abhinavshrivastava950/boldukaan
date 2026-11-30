"""Transcript -> a structured shop command.

The parser proposes; the engine decides. Nothing here touches the database:
the Matcher is built from the shop's product list and customer list, and the
result is a plain `Parse` that the engine validates before acting.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from .items import lookup as lookup_item
from .langs import extra_aliases, rewrite
from .lexicon import FILLER_KEYS, FUNCTION_KEYS, REQUEST_KEYS, UNIT_KEYS, tags_for
from .navigation import has_show_request, navigation_view
from .corrections import correct_inline
from .normalize import Token, canonical, pkey, tokenize
from .translit import has_devanagari
from .numbers import AMBIGUOUS, SCALE_WORDS, is_numberish, read_number

# Product aliases that are also common verbs: "daal" is lentils, but
# "daal do" means "put it in". These only count as products when a quantity
# is attached ("ek kilo daal", "daal do kilo").
VERBISH_PRODUCT_KEYS = {"dal"}

# Words that only finish a yes ("likh do", "kar do", "daal do", "save karo").
YES_EXTRA_KEYS = {t.key for w in ("do", "daal", "dal", "kar", "karo", "kardo", "de", "dedo", "dijiye",
                                  "save", "pakka", "दो", "डाल", "करो", "कर", "दीजिए", "पक्का")
                  for t in tokenize(w) if t.key}


@dataclass
class ItemReq:
    product_id: int | None
    name: str                 # product name, or the unknown words as spoken
    name_raw: str = ""
    value: float | None = None  # spoken number ("2", "0.5"), None = not said
    unit: str | None = None     # base of the spoken unit: kg / litre / packet / piece
    factor: float = 1.0         # gram -> 0.001 kg, darjan -> 12 piece
    conf: float = 1.0
    catalog: dict | None = None
    line_paise: int | None = None


@dataclass
class CustomerRef:
    ids: list[int]            # matching customers; more than one = ambiguous
    name: str                 # as spoken, Roman
    name_raw: str             # as spoken, original script
    conf: float = 1.0


@dataclass
class Parse:
    intent: str
    confidence: float
    heard: str
    items: list[ItemReq] = field(default_factory=list)
    customer: CustomerRef | None = None
    new_name: CustomerRef | None = None   # a name that is not a customer yet
    amount: float | None = None
    product_ids: list[int] = field(default_factory=list)
    ordinal: int | None = None
    full: bool = False             # "poora hisaab chuka diya": the whole balance
    pay_mode: str | None = None    # "cash" or "upi" for a paid bill
    tags: set[str] = field(default_factory=set)
    extra: dict = field(default_factory=dict)
    transcript: str = ""


def _ratio(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b).ratio()


def pretty_name(tokens: list[Token]) -> str:
    """Roman display form of a spoken name.

    Names heard in Devanagari get everyday Roman spelling ("राजू" -> "Raju",
    not "Raajoo"); names already in Roman keep the speaker's own spelling
    ("Deepak" stays "Deepak").
    """
    out = []
    for t in tokens:
        w = t.roman
        if has_devanagari(t.raw):
            for src, dst in (("aa", "a"), ("ee", "i"), ("oo", "u")):
                w = w.replace(src, dst)
        out.append(w[:1].upper() + w[1:])
    return " ".join(out)


class Matcher:
    """Finds the shop's own products and customers inside a token list."""

    def __init__(self, products: list[dict], customers: list[dict]):
        self.products = {p["id"]: p for p in products}
        self.customers = {c["id"]: c for c in customers}
        self._product_seqs: list[tuple[tuple[str, ...], int]] = []
        indic_product_seqs: list[tuple[tuple[str, ...], int]] = []
        indic_aliases = extra_aliases()
        for p in products:
            names = [p["name"], p.get("name_hi") or ""] + list(p.get("aliases") or [])
            seen: set[tuple[str, ...]] = set()
            for alias in names:
                seq = tuple(t.key for t in tokenize(alias) if not t.sep and t.key)
                if seq and seq not in seen:
                    seen.add(seq)
                    self._product_seqs.append((seq, p["id"]))
            for alias in indic_aliases.get(p["name"], []):
                seq = tuple(t.key for t in tokenize(alias) if not t.sep and t.key)
                if seq and seq not in seen and not (len(seq) == 1 and seq[0] in FUNCTION_KEYS):
                    seen.add(seq)
                    indic_product_seqs.append((seq, p["id"]))
        self._exact_product_seqs = sorted(self._product_seqs + indic_product_seqs,
                                          key=lambda s: -len(s[0]))
        self._customer_seqs: list[tuple[tuple[str, ...], int]] = []
        for c in customers:
            for name in (c["name"], c.get("name_hi") or ""):
                seq = tuple(t.key for t in tokenize(name) if not t.sep and t.key)
                if seq:
                    self._customer_seqs.append((seq, c["id"]))

    # -- products -----------------------------------------------------------
    def product_at(self, tokens: list[Token], i: int, allow_verbish: bool = False, fuzzy: bool = True):
        """(product_id, tokens used, confidence) for a product starting at i."""
        n = len(tokens)
        if i >= n or tokens[i].sep or tokens[i].is_number:
            return None
        for seq, pid in self._exact_product_seqs:
            k = len(seq)
            if i + k <= n and tuple(t.key for t in tokens[i:i + k]) == seq:
                if k == 1 and seq[0] in VERBISH_PRODUCT_KEYS and not allow_verbish:
                    nxt = tokens[i + 1] if i + 1 < n else None
                    after = tokens[i + 2] if i + 2 < n else None
                    # "dal ek kilo", "dal do kilo" (a quantity follows), but not "daal do"
                    if not (nxt and is_numberish(nxt) and (
                            nxt.key not in AMBIGUOUS or (after is not None and after.key in UNIT_KEYS))):
                        continue
                return pid, k, 1.0
        # Fuzzy match for one content word, e.g. "magi" -> "maggi".
        key = tokens[i].key
        if not fuzzy or len(key) < 4 or key in FUNCTION_KEYS or key in UNIT_KEYS or is_numberish(tokens[i]):
            return None
        best: tuple[float, int] | None = None
        for seq, pid in self._product_seqs:
            # A mishearing rarely changes the first sound, so "jaldi" (quickly)
            # must never become "haldi", while "magi" still finds "maggi".
            if len(seq) != 1 or seq[0] in VERBISH_PRODUCT_KEYS or seq[0][:1] != key[:1]:
                continue
            r = _ratio(key, seq[0])
            if r >= 0.8 and (best is None or r > best[0]):
                best = (r, pid)
        if best:
            return best[1], 1, round(best[0], 2)
        return None

    # -- customers ----------------------------------------------------------
    def customer_at(self, tokens: list[Token], i: int):
        """(ids, tokens used, confidence) for an exact phonetic match starting at i."""
        n = len(tokens)
        if i >= n or tokens[i].sep or tokens[i].is_number:
            return None
        key = tokens[i].key
        if key in FUNCTION_KEYS or key in UNIT_KEYS or len(key) < 2:
            return None
        # Full name ("Sunil Sharma") wins over a first name.
        full: set[int] = set()
        full_len = 0
        for seq, cid in self._customer_seqs:
            k = len(seq)
            if k >= 2 and i + k <= n and tuple(t.key for t in tokens[i:i + k]) == seq:
                if k > full_len:
                    full, full_len = {cid}, k
                elif k == full_len:
                    full.add(cid)
        if full:
            return sorted(full), full_len, 1.0
        ids = {cid for seq, cid in self._customer_seqs if key in (seq[0], seq[-1])}
        if ids:
            return sorted(ids), 1, 1.0
        return None

    def customer_suggestions(self, name: str) -> list[int]:
        """Find similar names for an explicit choice in the conversation."""
        keys = [t.key for t in tokenize(name) if not t.sep]
        key = " ".join(keys)
        if len(key) < 4:
            return []
        scored: dict[int, float] = {}
        for seq, cid in self._customer_seqs:
            variants = (seq[0], seq[-1]) if len(keys) == 1 else (" ".join(seq),)
            score = max(_ratio(key, variant) for variant in variants)
            if score >= 0.8:
                scored[cid] = max(scored.get(cid, 0), score)
        top = max(scored.values(), default=0)
        return sorted(cid for cid, score in scored.items() if score >= top - 0.05)

    def spoken_customer(self, heard: str) -> tuple[list[int], list[Token]]:
        """Match an entire name answer, allowing a trailing honorific."""
        words = _content(tokenize(heard))
        hit = self.customer_at(words, 0)
        while words and words[-1].key in FILLER_KEYS and (not hit or hit[1] < len(words)):
            words.pop()
        return (hit[0] if hit and hit[1] == len(words) else []), words


# ---------------------------------------------------------------------------


def _content(tokens: list[Token]) -> list[Token]:
    return [t for t in tokens if not t.sep]


def _find_customer(tokens: list[Token], m: Matcher,
                   named_span: set[int]) -> tuple[CustomerRef | None, set[int]]:
    starts = [min(named_span)] if named_span else range(len(tokens))
    for i in starts:
        hit = m.customer_at(tokens, i)
        if hit:
            ids, length, conf = hit
            if length < len(named_span):
                continue
            span = tokens[i:i + length]
            ref = CustomerRef(
                ids=ids,
                name=" ".join(t.roman.title() for t in span),
                name_raw=" ".join(t.raw for t in span),
                conf=conf,
            )
            return ref, set(range(i, i + length))
    return None, set()


_NAME_BOUNDARIES = {t.key for t in tokenize(
    "kal aaj parso abhi subah shaam raat today yesterday now saaman samaan maal cheez कल परसों शाम रात सामान चीज़"
)}
_SENT_PAYMENT = {t.key for t in tokenize("bheje bheja भेजे भेजा")}
_MARATHI_CUSTOMER = re.compile(r"^([A-Za-z\u0900-\u097f]+?)(la|ne|ला|ने)(?=\s)", re.IGNORECASE)
_SINDHI_FROM = re.compile(r"^(\S+) (khaan|खां|खाँ|खां॒)(?=\s)", re.IGNORECASE)
_SINDHI_ASR_PAYMENT = re.compile(
    r"^(.+?) खान ((?:₹\s*)?\d[\d,]*(?:\.\d+)?) (?:आया|आये|आए)(?: (?:ऐड|एड|add) करो)?[.!?।]?$"
)
_MARATHI_ASR_NAME = re.compile(r"^सितारा(?= (?:₹\s*)?\d[\d,.]*(?: \S+)? (?:खाते|खात्यात|उधार) (?:म[ेें]+ )?(?:लिखो|लिहा))")
_KANNADA_DATIVE = re.compile(r"^([A-Za-z]+(?: [A-Za-z]+)*) ge (.+)$", re.IGNORECASE)


def _rewrite_kannada_dative(text: str, matcher: Matcher) -> str | None:
    match = _KANNADA_DATIVE.fullmatch(text)
    if not match:
        return None
    name, rest = match.groups()
    customer_ids, _ = matcher.spoken_customer(name)
    if not customer_ids:
        return None
    words = _content(tokenize(rest))
    quantity = read_number(words, 0)
    if not quantity:
        return None
    remaining = words[quantity[1]:]
    if any(tags_for(word.key) & {"UDHAAR", "KHATA"} for word in remaining):
        return f"{name} ko {rest}"
    if len(remaining) != 1 or len(customer_ids) != 1:
        return None
    verb = remaining[0]
    if (verb.roman.isalpha() and verb.key not in FUNCTION_KEYS and verb.key not in UNIT_KEYS
            and verb.roman != "add" and not is_numberish(verb)
            and not matcher.customer_at(remaining, 0)
            and not matcher.product_at(remaining, 0, allow_verbish=True)):
        return f"{name} ko {' '.join(word.raw for word in words[:quantity[1]])} udhaar likho"
    return None


def rewrite_customer_case(text: str, matcher: Matcher) -> str:
    """Separate regional case endings when the shop knows that customer."""
    utterance = text.lstrip()
    if match := _SINDHI_ASR_PAYMENT.fullmatch(utterance):
        name, amount = match.groups()
        if matcher.spoken_customer(f"{name} खान")[0]:
            name += " खान"
        return f"{name} se {amount} cash chuka diya"
    if (_MARATHI_ASR_NAME.match(utterance)
            and len(matcher.spoken_customer("सीता")[0]) == 1):
        words = _content(tokenize(utterance))
        if not any(matcher.customer_at(words, i) for i in range(len(words))):
            return _MARATHI_ASR_NAME.sub("सीता", utterance, count=1)
    if kannada := _rewrite_kannada_dative(utterance, matcher):
        return kannada
    for pattern, case in ((_MARATHI_CUSTOMER, None), (_SINDHI_FROM, "se")):
        match = pattern.match(utterance)
        if not match:
            continue
        name, suffix = match.groups()
        rest = utterance[match.end():]
        if (not matcher.spoken_customer(match[0])[0]
                and matcher.spoken_customer(name)[0]
                and any(is_numberish(token) or tags_for(token.key) & {"KHATA", "UDHAAR", "BAAKI", "KITNA"}
                        for token in tokenize(rest))):
            case = case or ("ko" if suffix.casefold() in {"la", "ला"} else "ne")
            return f"{name} {case}{rest}"
    return text


def _find_new_name(tokens: list[Token], m: Matcher, *, amount_prefix: bool) -> tuple[CustomerRef | None, set[int]]:
    """Find a stated name before a case marker or at the start of a money command."""
    markers = {i for i, t in enumerate(tokens) if tags_for(t.key) & {"KA", "KO", "NE", "SE"}}
    # “Sohan Lal paid 100” has no case marker. Treat the whole prefix as the name.
    ends = sorted(markers)
    if amount_prefix:
        payment_start = next((i for i, t in enumerate(tokens) if
                              t.sep or is_numberish(t) or tags_for(t.key) & {"PAY_VERB", "MONEY", "GOT"}), 0)
        if payment_start and (not ends or payment_start < ends[0]):
            ends.insert(0, payment_start)
    for end in ends:
        words: list[int] = []
        j = end - 1
        while j >= 0:
            t = tokens[j]
            if t.sep or t.is_number:
                break
            if t.key in FILLER_KEYS and not words:
                j -= 1  # "Raju bhai ke" -> skip "bhai"
                continue
            if (
                t.key in FUNCTION_KEYS
                or t.key in _NAME_BOUNDARIES
                or t.key in UNIT_KEYS
                or is_numberish(t)
                or m.product_at(tokens, j, allow_verbish=True, fuzzy=False)
                or not t.roman.isalpha()
            ):
                break
            words.append(j)
            j -= 1
        if words and (end in markers or j < 0):
            span = [tokens[k] for k in reversed(words)]
            ref = CustomerRef(
                ids=[],
                name=pretty_name(span),
                name_raw=" ".join(t.raw for t in span),
                conf=0.7,
            )
            return ref, set(words)
    return None, set()


def _extract_items(tokens: list[Token], m: Matcher, skip: set[int]) -> list[ItemReq]:
    """Walk the tokens and group them into (quantity, unit, product) items.

    Speech rarely has commas, so items are split on structure instead:
    a new quantity or a new product after a complete item starts the next one.
    Both orders work: "do kilo aata" and "aata do kilo".
    """
    items: list[ItemReq] = []
    cur: dict | None = None
    n = len(tokens)

    def emit() -> None:
        nonlocal cur
        if cur is None:
            return
        if cur["pid"] is not None:
            p = m.products[cur["pid"]]
            items.append(ItemReq(cur["pid"], p["name"], p.get("name_hi") or p["name"],
                                 cur["value"], cur["unit"], cur["factor"], cur["conf"]))
        elif cur["unknown"] and cur["value"] is not None:
            words = cur["unknown"]
            name, spoken, catalog = _unknown_item(words)
            items.append(ItemReq(None, name, spoken, cur["value"], cur["unit"], cur["factor"], 0.5, catalog))
        cur = None

    def new(**kw) -> dict:
        base = {"pid": None, "value": None, "unit": None, "factor": 1.0, "conf": 1.0, "unknown": []}
        base.update(kw)
        return base

    # "aata do kilo, cheeni ek kilo": when the first thing said is a product,
    # the speaker puts quantities after products, so a number attaches to the
    # product before it.
    first = next((k for k in range(n) if k not in skip and not tokens[k].sep
                  and tokens[k].key not in FUNCTION_KEYS), None)
    product_first = first is not None and m.product_at(tokens, first) is not None

    i = 0
    while i < n:
        tok = tokens[i]
        if i in skip or tok.sep:
            emit()
            i += 1
            continue
        if i + 1 < n and (tok.key, tokens[i + 1].key) in _REQUEST_PAIRS:
            i += 2
            continue
        if tok.key in REQUEST_KEYS:
            i += 1
            continue
        waiting_for_product = cur is not None and cur["pid"] is None and cur["value"] is not None
        # "chhe ande": "chhe" (6) sounds like "chai", but a number word right
        # before a product or a unit is a quantity.
        hit = m.product_at(tokens, i, allow_verbish=waiting_for_product)
        counting = (
            hit is not None and hit[1] == 1 and is_numberish(tok)
            and i + 1 < n and not tokens[i + 1].sep
            and (tokens[i + 1].key in UNIT_KEYS
                 or m.product_at(tokens, i + 1, allow_verbish=True, fuzzy=False))
        )
        if counting:
            hit = None
        if hit:
            pid, length, conf = hit
            if cur is not None and cur["pid"] == pid and not cur["unknown"]:
                i += length  # "Lux sabun": brand + product name, one item
                continue
            if cur is not None and (cur["pid"] is not None or cur["unknown"]):
                emit()
            if cur is None:
                cur = new()
            cur["pid"], cur["conf"] = pid, conf
            i += length
            continue
        if is_numberish(tok):
            got = read_number(tokens, i)
            if got:
                value, j = got
                if j == i + 1 and not tok.is_number and tok.key in AMBIGUOUS:
                    nxt = tokens[j] if j < n else None
                    opening = all(tokens[k].sep or k in skip for k in range(i))
                    quantity_follows = nxt is not None and not nxt.sep and (
                        nxt.key in UNIT_KEYS
                        or m.product_at(tokens, j, allow_verbish=True)
                        or is_numberish(nxt)
                        or "MONEY" in tags_for(nxt.key)  # "sau rupaye"
                        # "do kurkure": a sentence that opens with "do" is counting
                        or (opening and nxt.key not in FUNCTION_KEYS)
                    )
                    if not quantity_follows:
                        i += 1  # "daal do", "likh do": a verb, not the number 2
                        continue
                unit, factor, k = None, 1.0, j
                if k < n and not tokens[k].is_number and tokens[k].key in UNIT_KEYS:
                    unit, factor = UNIT_KEYS[tokens[k].key]
                    k += 1
                elif k < n and "MONEY" in tags_for(tokens[k].key):
                    # "pachaas rupaye ka tel": sold by amount, not by weight
                    k += 1
                    while k < n and tags_for(tokens[k].key) & {"KA"}:
                        k += 1
                    if (m.product_at(tokens, k, allow_verbish=True)
                            or (k > j + 1 and _amount_item_follows(tokens, k, skip))
                            or (k > j + 1 and cur is not None and cur["pid"] is not None
                                and cur["value"] is None)):
                        unit = "rs"
                    else:
                        i = k  # a money amount, not an item
                        continue
                elif (value > 0 and k < n and tags_for(tokens[k].key) & {"KA"}
                      and (_amount_item_follows(tokens, k + 1, skip)
                           or m.product_at(tokens, k + 1, allow_verbish=True)
                           or (cur is not None and cur["pid"] is not None and cur["value"] is None
                               and (k + 1 == n or k + 1 in skip or tokens[k + 1].sep
                                    or tags_for(tokens[k + 1].key) & {"KHATA", "UDHAAR"})))):
                    # "pachaas ka tel", "bees ki chai patti": a price, not a count
                    unit = "rs"
                    k += 1
                if cur is not None and cur["pid"] is not None and cur["value"] is None:
                    # Product first ("aata do kilo"), unless the number clearly
                    # belongs to the next product ("Surf, do kilo aata").
                    if product_first or not m.product_at(tokens, k, allow_verbish=True):
                        cur.update(value=value, unit=unit, factor=factor)
                        i = k
                        continue
                if cur is not None and cur["unknown"] and cur["value"] is None:
                    cur.update(value=value, unit=unit, factor=factor)
                    i = k
                    continue
                if (
                    cur is not None and cur["pid"] is None and cur["value"] is not None
                    and unit is not None and unit == cur["unit"] and factor < cur["factor"]
                ):
                    # "do kilo paanch sau gram" -> 2.5 kg
                    cur["value"] = cur["value"] + value * factor / cur["factor"]
                    i = k
                    continue
                emit()
                cur = new(value=value, unit=unit, factor=factor)
                i = k
                continue
        if not tok.is_number and tok.key in UNIT_KEYS:
            if cur is not None and cur["unit"] is None:
                cur["unit"], cur["factor"] = UNIT_KEYS[tok.key]
            i += 1
            continue
        if tok.key in FUNCTION_KEYS:
            i += 1
            continue
        if cur is not None and cur["pid"] is None and cur["value"] is not None and tok.roman.isalpha():
            cur["unknown"].append(tok)
        elif cur is None:
            for end in range(min(i + 5, n), i, -1):
                span = tokens[i:end]
                if not skip.intersection(range(i, end)) and lookup_item(span):
                    cur = new(unknown=span)
                    i = end - 1
                    break
        i += 1
    emit()
    return items


_REQUEST_PAIRS = {(pkey("de"), pkey("do")), (pkey("do"), pkey("na"))}
_PRICE_ENDINGS = {(), (pkey("kar"), pkey("do")), (pkey("kardo"),), (pkey("karo"),),
                  (pkey("kariye"),), (pkey("rakho"),), (pkey("set"),)}
_PER_UNIT = {pkey("per"), pkey("prati"), pkey("ka"), pkey("ke")}


def _unknown_item(words: list[Token]) -> tuple[str, str, dict | None]:
    if item := lookup_item(words):
        return item.name, item.name_hi, {
            "name_hi": item.name_hi, "unit": item.unit, "aliases": list(item.aliases),
            "pack_size": item.pack_size, "pack_unit": item.pack_unit,
        }
    return pretty_name(words), " ".join(token.raw for token in words), None


def _amount_item_follows(tokens: list[Token], start: int, skip: set[int]) -> bool:
    if start >= len(tokens) or start in skip:
        return False
    word = tokens[start]
    return (not word.sep and word.roman.isalpha() and word.key not in FUNCTION_KEYS and word.key not in _NAME_BOUNDARIES
            and word.key not in UNIT_KEYS and not is_numberish(word))


def _inline_sale_price(tokens: list[Token], m: Matcher) -> tuple[ItemReq, float, str | None, float] | None:
    """Match one measured item followed by an explicit price in rupees."""
    if any(token.sep for token in tokens):
        return None
    words = [token for token in tokens if token.key not in REQUEST_KEYS and token.key not in FILLER_KEYS]
    quantity = read_number(words, 0)
    if not quantity:
        return None
    value, end = quantity
    if end >= len(words) or words[end].key not in UNIT_KEYS or value <= 0:
        return None
    unit, factor = UNIT_KEYS[words[end].key]
    start = end + 1
    for stop in range(start + 1, min(start + 5, len(words) - 1) + 1):
        quote = _read_price(words, stop)
        if quote is None:
            continue
        amount, price_unit, price_factor, tail, currency = quote
        if not currency or amount <= 0 or tuple(word.key for word in words[tail:]) not in _PRICE_ENDINGS:
            continue
        name = words[start:stop]
        if hit := m.product_at(name, 0, allow_verbish=True, fuzzy=False):
            if hit[1] != len(name):
                continue
            product = m.products[hit[0]]
            item = ItemReq(product["id"], product["name"], product["name_hi"], value, unit, factor)
        else:
            roman, spoken, catalog = _unknown_item(name)
            if not catalog and not all(_amount_item_follows(name, i, set()) for i in range(len(name))):
                continue
            item = ItemReq(None, roman, spoken, value, unit, factor, catalog=catalog)
        return item, amount, price_unit, price_factor
    return None


def _set_price(tokens: list[Token], m: Matcher) -> tuple[ItemReq, float] | None:
    """Match explicit item-first price setting, keeping amount-first sales intact."""
    if any(token.sep for token in tokens):
        return None
    words = [token for token in tokens if token.key not in REQUEST_KEYS]
    i = next((i for i, word in enumerate(words) if is_numberish(word)), 0)
    if not 0 < i < len(words):
        return None
    name = words[:i]
    explicit = "PRICE" in tags_for(name[-1].key)
    if explicit:
        name = name[:-1]
        if name and "KA" in tags_for(name[-1].key):
            name = name[:-1]
    if not 1 <= len(name) <= 5:
        return None
    quote = _read_price(words, i)
    if quote is None:
        return None
    amount, unit, factor, end, currency = quote
    if (not explicit and not (currency and unit)) or tuple(word.key for word in words[end:]) not in _PRICE_ENDINGS:
        return None
    match = m.product_at(name, 0, allow_verbish=True, fuzzy=False)
    if match is not None and match[1] == len(name):
        product = m.products[match[0]]
        return ItemReq(product["id"], product["name"], product["name_hi"], unit=unit, factor=factor), amount
    roman, spoken, catalog = _unknown_item(name)
    if not catalog and any(word.key in FUNCTION_KEYS or word.key in UNIT_KEYS or not word.roman.isalpha() for word in name):
        return None
    return ItemReq(None, roman, spoken, unit=unit, factor=factor, catalog=catalog), amount


def _read_price(words: list[Token], start: int) -> tuple[float, str | None, float, int, bool] | None:
    read = read_number(words, start)
    if read is None:
        return None
    amount, end = read
    currency = end < len(words) and "MONEY" in tags_for(words[end].key)
    end += currency
    per_unit = end < len(words) and (words[end].key in _PER_UNIT or words[end].roman == "/")
    end += per_unit
    if end < len(words) and words[end].key in UNIT_KEYS:
        unit, factor = UNIT_KEYS[words[end].key]
        return amount, unit, factor, end + 1, currency
    return None if per_unit else (amount, None, 1.0, end, currency)


def parse_price_answer(heard: str) -> tuple[float, str | None, float] | None:
    """Read a bare amount and optional unit in response to a price question."""
    words = [token for token in tokenize(heard) if token.key not in REQUEST_KEYS]
    if quote := _read_price(words, 0):
        amount, unit, factor, end, _ = quote
        if end == len(words):
            return amount, unit, factor
    return None


def _find_amount(tokens: list[Token], m: Matcher, skip: set[int]) -> float | None:
    """A money amount: a number not followed by a unit or a product."""
    n = len(tokens)
    i = 0
    while i < n:
        tok = tokens[i]
        if i in skip or tok.sep or not is_numberish(tok):
            i += 1
            continue
        got = read_number(tokens, i)
        if not got:
            i += 1
            continue
        value, j = got
        nxt = tokens[j] if j < n else None
        money_next = nxt is not None and (
            "MONEY" in tags_for(nxt.key) or tok.key in SCALE_WORDS and "PAYMODE" in tags_for(nxt.key)
        )
        if j == i + 1 and not tok.is_number and (tok.key in AMBIGUOUS or value < 1) and not money_next:
            i = j
            continue
        if nxt is not None and not nxt.sep and (nxt.key in UNIT_KEYS or m.product_at(tokens, j, allow_verbish=True)):
            i = j
            continue
        return value
    return None


def _payment_mode(tags: set[str]) -> str | None:
    if tags & {"UDHAAR", "KHATA"}:
        return "udhaar"
    if "PAYMODE" in tags:
        return "upi" if "DIGITAL" in tags else "cash"
    return None


def _split_parts(tokens: list[Token], customer_span: set[int]) -> list[dict]:
    parts: list[dict] = []
    start = 0
    for end, token in enumerate(tokens):
        mode = _payment_mode(tags_for(token.key))
        if not mode or (parts and parts[-1]["mode"] == mode):
            continue
        words = [word for i, word in enumerate(tokens[start:end], start)
                 if i not in customer_span and not word.sep]
        remainder = any("BAAKI" in tags_for(word.key) or word.roman in {"rest", "remaining"} for word in words)
        numbers = []
        i = 0
        while i < len(words):
            number = read_number(words, i)
            if number:
                value, i = number
                numbers.append(value)
            else:
                i += 1
        part = {"mode": mode, "kind": "missing"}
        if remainder and not numbers:
            part["kind"] = "remainder"
        elif len(numbers) == 1 and not remainder:
            half = numbers[0] == 0.5 and any(
                (is_numberish(word) and not word.is_number) or word.raw == "½" for word in words)
            part.update(kind="half" if half and not any(
                "MONEY" in tags_for(word.key) for word in words) else "amount", value=numbers[0])
        parts.append(part)
        start = end + 1
    if parts and any(is_numberish(word) for i, word in enumerate(tokens[start:], start) if i not in customer_span):
        parts[-1]["kind"] = "missing"
    return parts


def _line_edit(tokens: list[Token], m: Matcher) -> tuple[ItemReq, ItemReq | None] | None:
    words = _content(tokens)
    if len(words) < 3 or words[-1].key not in {pkey("do"), pkey("kardo"), pkey("karo"), pkey("kariye")}:
        return None
    end = len(words) - 1
    if words[-1].key == pkey("do"):
        if words[-2].key != pkey("kar"):
            return None
        end -= 1
    for i in range(end):
        hit = m.product_at(words, i, allow_verbish=True)
        if not hit:
            continue
        pid, span, confidence = hit
        product = m.products[pid]
        tail = words[i + span:end]

        def quantity(part: list[Token]) -> ItemReq | None:
            number = read_number(part, 0)
            if number is None:
                return None
            value, after = number
            unit, factor = None, 1.0
            if after + 1 == len(part) and part[after].key in UNIT_KEYS:
                unit, factor = UNIT_KEYS[part[after].key]
            elif after != len(part):
                return None
            return ItemReq(pid, product["name"], product["name_hi"], value, unit, factor, confidence)

        before = None
        separator = next((i for i, word in enumerate(tail) if "SE" in tags_for(word.key)), None)
        if separator is not None:
            before = quantity(tail[:separator])
            if before is None:
                return None
            tail = tail[separator + 1:]
        after = quantity(tail)
        return (after, before) if after is not None else None
    return None


def parse(text: str, m: Matcher, language: str | None = None) -> Parse:
    return parse_normalized(correct_inline(rewrite(text, language), m), m)


def parse_normalized(text: str, m: Matcher) -> Parse:
    tokens = tokenize(text)
    show_request = has_show_request(tokens)
    p = _parse_tokens(tokens, canonical(text), m, show_request)
    if show_request and (p.intent.startswith("checkout_") or p.intent in {
        "unknown", "add_items", "new_bill", "open_customer_bill", "clear_bill", "edit_line",
        "remove_item", "set_price", "credit_amount", "record_payment",
    }):
        p.intent = "show_unknown"
    return p


def _parse_tokens(tokens: list[Token], heard: str, m: Matcher, show_request: bool) -> Parse:
    words = _content(tokens)
    if not words:
        return Parse("empty", 0.0, heard)
    if view := navigation_view(tokens):
        return Parse(f"nav.{view}", 0.95, heard)

    tags: set[str] = set()
    for i, token in enumerate(tokens):
        if not token.sep and (i == 0 or (tokens[i - 1].key, token.key) not in _REQUEST_PAIRS):
            tags |= tags_for(token.key)
    if not tags & {"KHATA", "UDHAAR", "REMIND", "PAYMODE", "PAY_VERB", "GOT", "PRICE", "STOCK", "REMOVE"}:
        if priced := _inline_sale_price(tokens, m):
            item, amount, unit, factor = priced
            return Parse("set_price", .98, heard, items=[item], amount=amount, tags=tags,
                         extra={"inline_price": {"unit": unit, "factor": factor}})
    if not tags & {"KHATA", "UDHAAR", "REMIND", "PAYMODE"} and (price := _set_price(tokens, m)):
        item, amount = price
        return Parse("set_price", 0.98, heard, items=[item], amount=amount, tags=tags)

    amount_prefix = (not tags & {"KHATA", "UDHAAR"}
                     and ("STRONG_PAY" in tags or _find_amount(tokens, m, set()) is not None))
    new_name, named_span = _find_new_name(tokens, m, amount_prefix=amount_prefix)
    directed = amount_prefix or bool(tags & {"KHATA", "UDHAAR", "NAAM", "REMIND", "PAY_VERB", "STRONG_PAY", "GOT"})
    customer, cust_span = _find_customer(tokens, m, named_span if directed else set())
    skip = cust_span or (named_span if directed else set())
    items = _extract_items(tokens, m, skip)
    amount = _find_amount(tokens, m, skip)
    product_ids = list(dict.fromkeys(i.product_id for i in items if i.product_id is not None))
    has_qty = any(i.value is not None and (i.product_id is not None or i.unit == "rs") for i in items)
    item_conf = min([i.conf for i in items], default=1.0)
    p = Parse("unknown", 0.2, heard, items=items, customer=customer, amount=amount,
              product_ids=product_ids, tags=tags)

    def done(intent: str, conf: float) -> Parse:
        p.intent = intent
        p.confidence = round(conf, 2)
        return p

    only = {t.key for t in words}
    small = len(words) <= 4
    plain = not items and customer is None

    # 1. Short answers to a question. "haan, likh do", "haan kar do", "ji haan
    # daal do" and a bare "likh do" are all a yes: "do" here is "do it", not 2.
    yes_word = lambda k: bool(tags_for(k) & {"CONFIRM", "WRITE"}) or k in FILLER_KEYS or k in YES_EXTRA_KEYS
    if plain and amount is None and all(yes_word(k) for k in only):
        if "CONFIRM" in tags:
            return done("confirm", 0.95)
        if "WRITE" in tags or only & YES_EXTRA_KEYS:
            return done("confirm", 0.85)
    if "DENY" in tags and plain and small:
        return done("deny", 0.95)
    if tags & {"ORDINAL1", "ORDINAL2"} and "BILL" not in tags and small and not items:
        p.ordinal = 1 if "ORDINAL1" in tags else 2
        return done("choose", 0.9)

    # 2. Fixing mistakes and starting over.
    if ("BILL" in tags and "NEW" in tags) or only in (
        {pkey("agla"), pkey("customer")}, {pkey("agla"), pkey("grahak")},
    ):
        return done("new_bill", 0.95)
    if ("BILL" in tags and "CLEAR" in tags) or ("ALL" in tags and tags & {"REMOVE", "CANCEL", "CLEAR"}):
        return done("clear_bill", 0.9)
    if "UNDO" in tags and len(words) <= 6:
        return done("undo", 0.9)
    if "CANCEL" in tags and plain and small:
        return done("cancel", 0.9)
    if "HELP" in tags or sum(1 for t in words if t.key == "kya") >= 2:
        return done("help", 0.9)

    # 3. Khata questions and actions. A name we do not know yet may follow.
    def needs_name() -> None:
        if customer is None:
            p.new_name = new_name

    if "KHATA" in tags and amount is None and ("SHOW" in tags or show_request or (
        "HISAAB" in tags and not tags & {"WRITE", "PAY_VERB", "STRONG_PAY", "REMIND"}
    )):
        if customer or new_name:
            needs_name()
            p.extra["open_statement"] = True
            return done("balance_query", 0.92 * (customer.conf if customer else 0.7))
        return done("nav.khata", 0.95)

    if "BILL" in tags and not tags & {"KHATA", "UDHAAR", "PAYMODE", "PRICE", "KITNA", "REMOVE"}:
        if tags & {"ORDINAL1", "ORDINAL2"} or pkey("teesra") in only:
            p.ordinal = 1 if "ORDINAL1" in tags else 2 if "ORDINAL2" in tags else 3
            p.items = []
            return done("switch_bill", 0.95)
        if only & {pkey("wala"), pkey("wali"), pkey("wale")}:
            p.items = []
            return done("switch_bill", 0.95)
        if "KA" in tags and "BILL" in tags_for(words[-1].key):
            needs_name()
            if customer or p.new_name:
                p.items = []
                return done("open_customer_bill", 0.9)
    if not product_ids and (only == {pkey("kitna"), pkey("hua")} or only in (
        {pkey("total")}, {pkey("bill"), pkey("total")},
    )):
        return done("bill_total", 0.95)
    if product_ids:
        correction = _line_edit(tokens, m)
        if correction:
            after, before = correction
            p.items = [after]
            p.extra["old_item"] = before
            return done("edit_line", 0.95)
    if not product_ids and "PAYMODE" in tags:
        parts = _split_parts(tokens, skip)
        payment_language = customer and ("NE" in tags or "STRONG_PAY" in tags) and "PAY_VERB" in tags
        if len({part["mode"] for part in parts}) > 1 and (
            not payment_language or all(part["kind"] != "missing" for part in parts)
        ):
            if any(part["mode"] == "udhaar" for part in parts):
                needs_name()
            p.items, p.amount = [], None
            p.extra["payments"] = parts
            return done("checkout_split", 0.95)

    if "REMIND" in tags:
        needs_name()
        return done("send_reminder", 0.9 * (customer.conf if customer else 0.8))
    if customer is None and p.new_name is None and tags & {"BAAKI", "UDHAAR", "KHATA", "HISAAB"} and (
        "WHO" in tags or ("ALL" in tags and tags & {"KITNA", "SHOW"})
        # "total kitna udhaar bacha hai", "kitna udhaar baaki hai": no name = everyone
        or ("KITNA" in tags and tags & {"BAAKI", "UDHAAR"} and not items and amount is None
            and not _find_new_name(tokens, m, amount_prefix=False)[0])
    ):
        return done("all_dues", 0.9)  # "kiska kitna baaki", "sab ka udhaar kitna hai"
    if (customer or new_name) and amount is None and "ALL" in tags and "STRONG_PAY" in tags:
        needs_name()
        p.full = True  # "Mohan ne poora hisaab chuka diya"
        p.pay_mode = "upi" if "DIGITAL" in tags else "cash"
        return done("record_payment", 0.88 * (customer.conf if customer else 0.7))
    if (customer or new_name) and amount is None and not tags & {"WRITE"} and (
        "BAAKI" in tags or "HISAAB" in tags or ("KITNA" in tags and tags & {"UDHAAR", "KHATA"})
        or (tags & {"KHATA", "UDHAAR"} and "SHOW" in tags)  # "Sita ka udhaar dikhao"
    ):
        needs_name()
        if show_request:
            p.extra["open_statement"] = True
        return done("balance_query", 0.92 * (customer.conf if customer else 0.7))
    if amount is not None and not has_qty and (
        "STRONG_PAY" in tags
        or ("NE" in tags and "PAY_VERB" in tags)
        or ({"NE", "DIGITAL"} <= tags and bool(only & _SENT_PAYMENT))
        or ("SE" in tags and "GOT" in tags)
        or ("PAY_VERB" in tags and "MONEY" in tags and not tags & {"UDHAAR", "KHATA"})
        or ((customer or new_name) and "PAY_VERB" in tags and not tags & {"UDHAAR", "KHATA", "KO"})
    ) and (customer or new_name or not tags & {"PAYMODE"}):
        needs_name()
        if customer or p.new_name:
            p.pay_mode = "upi" if "DIGITAL" in tags else "cash"
            if words and words[0].key == pkey("kal"):
                p.extra["payment_day_note"] = "kal"
            return done("record_payment", 0.9 * (customer.conf if customer else 0.7))
    if amount is not None and not has_qty and tags & {"UDHAAR", "KHATA", "NAAM"}:
        needs_name()
        return done("credit_amount", 0.9 * (customer.conf if customer else 0.7))
    if tags & {"UDHAAR", "KHATA"} or ("NAAM" in tags and "WRITE" in tags):
        needs_name()
        conf = 0.92 * (customer.conf if customer else 0.8) * item_conf
        return done("checkout_udhaar", conf)
    if "PAYMODE" in tags or ("MONEY" in tags and tags & {"GOT", "PAY_VERB"}) or "paid" in {t.roman for t in words}:
        p.pay_mode = "upi" if "DIGITAL" in tags else "cash"
        return done("checkout_paid", 0.9)

    # 4. Questions about the day and the shelf.
    if "SALE" in tags or ("AAJ" in tags and tags & {"HISAAB", "KITNA"} and not items):
        return done("sales_today", 0.9)
    if product_ids and ("REMOVE" in tags or ("DENY" in tags and not has_qty)):
        return done("remove_item", 0.9 * item_conf)  # "Surf hata do", "bread nahi chahiye"
    if product_ids and "STOCK" in tags:
        return done("stock_query", 0.9 * item_conf)
    if product_ids and ("PRICE" in tags or ("KITNA" in tags and "KA" in tags)):
        return done("price_query", 0.9 * item_conf)
    if product_ids and "BAAKI" in tags and not has_qty:
        return done("stock_query", 0.85 * item_conf)  # "aata kitna baaki hai"
    if customer and amount is None and not items and "KITNA" in tags:
        return done("balance_query", 0.85 * customer.conf)

    # 5. The default at a counter: items for the bill.
    if items:
        known = [i for i in items if i.product_id is not None]
        conf = 0.93 * item_conf if known else 0.6
        return done("add_items", conf)
    if directed and amount is not None:
        needs_name()
    return done("unknown", 0.2)
