"""Bare view names and open/show phrases shared by the language packs."""

from .normalize import Token, pkey, tokenize

SCREENS = {
    "counter": ("Counter", "काउंटर", "home|होम|wapas|वापस|go back|go home"),
    "khata": ("Khata", "खाता", "khate|खाता|खाते"),
    "stock": ("Stock", "स्टॉक", "inventory|स्टॉक"),
    "requests": ("Requests", "ग्राहकों की माँग", "customer requests|रिक्वेस्ट"),
    "suppliers": ("Suppliers", "सप्लायर", "supplier|सप्लायर"),
    "galla": ("Galla", "गल्ला", "galle|cash drawer|गल्ला|गल्ले"),
    "upi": ("UPI", "यूपीआई", "यूपीआई|यू पी आई"),
    "online": ("Dukaan Online", "दुकान ऑनलाइन", "online|dukan online|दुकान ऑनलाइन"),
    "bills": ("Bills", "बिल", "bill history|aaj ke bill|aaj ke bills|आज के बिल|बिल हिस्ट्री"),
    "activity": ("Activity", "एक्टिविटी", "गतिविधि|एक्टिविटी"),
    "settings": ("Settings", "सेटिंग्स", "setting|सेटिंग|सेटिंग्स"),
    "tour": ("Demo", "डेमो", "demo|डेमो|the demo|demo chalao|demo shuru karo"),
}

_ALIASES = {
    tuple(token.key for token in tokenize(name)): view
    for view, (label, spoken, aliases) in SCREENS.items()
    for name in (view, label, spoken, *aliases.split("|"))
    if name != "बिल"
}
_WITH_VERB = _ALIASES | {
    tuple(token.key for token in tokenize("katha")): "khata",
    tuple(token.key for token in tokenize("upi inbox")): "upi",
    tuple(token.key for token in tokenize("online shop")): "online",
    tuple(token.key for token in tokenize("बिल")): "bills",
    tuple(token.key for token in tokenize("खाते का हिसाब")): "khata",
}
_OPEN = {pkey(token.roman) for phrase in (
    "show", "open", "dikhao", "dikhaiye", "dikhayein", "dikhaye", "kholo", "kholiye",
    "batao", "bataiye", "batayein", "दिखाओ", "दिखाएं", "दिखाएँ", "दिखाइए", "दिखाइये",
    "खोलो", "खोलिए", "खोलिये", "बताओ", "बताइए", "बताएं",
) for token in tokenize(phrase)}
_DEMO = {tokenize(word)[0].key for word in ("demo", "डेमो")}
_COURTESY = {token.key for token in tokenize("please plz kindly zara प्लीज प्लीज़ ज़रा जरा")}
_SECOND_PREFIX = {tuple(token.key for token in tokenize(phrase)) for phrase in (
    "60 second ka", "60 seconds ka", "second ka", "seconds ka", "सेकेंड्स का", "सेकंड्स का",
    "60 सेकेंड का", "60 सेकेंड्स का", "60 सेकंड का", "60 सेकंड्स का",
)}


def has_show_request(tokens: list[Token]) -> bool:
    return any(token.key in _OPEN for token in tokens if not token.sep)


def navigation_view(tokens: list[Token]) -> str | None:
    if not tokens or any(token.sep for token in tokens):
        return None
    words = tuple(token.key for token in tokens)
    while words and words[0] in _COURTESY:
        words = words[1:]
    while words and words[-1] in _COURTESY:
        words = words[:-1]
    if not words:
        return None
    if words in _ALIASES:
        return _ALIASES[words]
    if words[0] in _OPEN:
        rest = words[1:]
        if tokens[0].roman in {"show", "open"} and rest[:1] == (pkey("the"),):
            rest = rest[1:]
        return _WITH_VERB.get(rest)
    if words[-1] in _OPEN:
        if len(words) >= 3 and words[-2] in _DEMO and words[:-2] in _SECOND_PREFIX:
            return "tour"
        return _WITH_VERB.get(words[:-1])
    return None
