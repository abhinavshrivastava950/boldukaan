"""Interpret useful evidence left over after the command parser abstains."""

from dataclasses import replace

from .lang.navigation import navigation_view
from .lang.normalize import Token, tokenize
from .lang.parse import CustomerRef, Matcher, Parse, pretty_name


def _keys(phrase: str) -> set[str]:
    return {word.key for word in tokenize(phrase)}


_BALANCE = _keys("kitna kitne kitni baaki balance owe owes dues much कितना कितने कितनी बाकी बकाया")
_STOCK = _keys("stock inventory bacha bachi bache remaining left स्टॉक बचा बची बचे")
_DAY = _keys("hisaab summary total हिसाब सारांश")
_TODAY = _keys("aaj today आज")
_NAME_INTRO = _keys("arre are umm dekho अरे देखो")
_NAME_SUFFIX = _keys("khe खे")


def _mentioned_customer(words: list[Token], matcher: Matcher, stated_name: CustomerRef | None) -> CustomerRef | None:
    if stated_name:
        name = tokenize(stated_name.name_raw)
        if name and name[0].key in _NAME_INTRO:
            name = name[1:]
        if name and name[-1].key in _NAME_SUFFIX:
            name = name[:-1]
        raw = " ".join(token.raw for token in name)
        ids, span = matcher.spoken_customer(raw)
        return CustomerRef(ids, pretty_name(span), raw) if ids else None

    matches: dict[tuple[int, ...], CustomerRef] = {}
    i = 0
    while i < len(words):
        hit = matcher.customer_at(words, i)
        if hit is None:
            i += 1
            continue
        ids, size, confidence = hit
        span = words[i:i + size]
        matches.setdefault(tuple(ids), CustomerRef(ids, pretty_name(span), " ".join(t.raw for t in span), confidence))
        i += size
    return next(iter(matches.values())) if len(matches) == 1 else None


def infer(p: Parse, words: list[Token], matcher: Matcher) -> Parse:
    keys = {word.key for word in words}
    items = [item for item in p.items if item.product_id is not None and item.conf == 1]
    if p.customer is None and (p.amount is not None or keys & _BALANCE):
        if customer := _mentioned_customer(words, matcher, p.new_name):
            p = replace(p, customer=customer, new_name=None)
    if p.customer and keys & _BALANCE:
        return replace(p, intent="balance_query")
    if items and keys & (_STOCK | _BALANCE):
        return replace(p, intent="stock_query", product_ids=[item.product_id for item in items])
    if p.customer and p.amount is not None:
        return replace(p, extra=dict(p.extra, clarify_money=True))
    measured = [item for item in items if item.value is not None]
    if measured and p.intent == "unknown" and not p.tags & {"DENY", "REMOVE"}:
        return replace(p, intent="add_items", items=measured, extra=dict(p.extra, review_items=True))
    if p.amount is not None or p.customer or items or p.tags & {"WRITE", "PAY_VERB", "STRONG_PAY", "DENY"}:
        return p
    views = {navigation_view(words[i:i + length])
             for i in range(len(words)) for length in range(1, min(3, len(words) - i) + 1)}
    views.discard(None)
    if len(views) == 1:
        return replace(p, intent=f"nav.{views.pop()}")
    if not views and (keys & _DAY or (keys & _TODAY and (len(words) <= 3 or "SHOW" in p.tags))):
        return replace(p, intent="sales_today")
    return p
