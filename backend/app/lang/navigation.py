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
    "bills": ("Bills", "बिल", "bill history|बिल हिस्ट्री"),
    "activity": ("Activity", "एक्टिविटी", "गतिविधि|एक्टिविटी"),
    "settings": ("Settings", "सेटिंग्स", "setting|सेटिंग|सेटिंग्स"),
}

_ALIASES = {
    tuple(token.key for token in tokenize(name)): view
    for view, (label, spoken, aliases) in SCREENS.items()
    for name in (view, label, spoken, *aliases.split("|"))
    if name != "बिल"
}
_WITH_VERB = _ALIASES | {
    tuple(token.key for token in tokenize("बिल")): "bills",
    tuple(token.key for token in tokenize("खाते का हिसाब")): "khata",
}
_OPEN = {pkey(token.roman) for phrase in (
    "show", "open", "dikhao", "dikhaiye", "kholo", "kholiye",
    "दिखाओ", "दिखाइए", "दिखाएं", "दिखाएँ", "दिखाइये", "खोलो", "खोलिए", "खोलिये",
) for token in tokenize(phrase)}


def navigation_view(tokens: list[Token]) -> str | None:
    if not tokens or any(token.sep for token in tokens):
        return None
    words = tuple(token.key for token in tokens)
    if words in _ALIASES:
        return _ALIASES[words]
    if words[0] in _OPEN:
        return _WITH_VERB.get(words[1:])
    if words[-1] in _OPEN:
        return _WITH_VERB.get(words[:-1])
    return None
