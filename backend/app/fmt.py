"""How amounts and quantities are shown on screen and spoken aloud.

Screen text is Roman Hinglish ("2 kg Aata, ½ kg Cheeni"). Spoken text is
Devanagari, because hi-IN voices read Devanagari naturally ("दो किलो आटा,
आधा किलो चीनी") but stumble over Roman Hindi.
"""

from __future__ import annotations

UNIT_LABEL = {"kg": "kg", "litre": "litre", "packet": "packet", "piece": "piece"}
UNIT_SAY = {"kg": "किलो", "litre": "लीटर", "packet": "पैकेट", "piece": "पीस"}
FRACTION_GLYPH = {0.25: "¼", 0.5: "½", 0.75: "¾"}
SMALL_SAY = {1: "एक", 2: "दो", 3: "तीन", 4: "चार", 5: "पाँच", 6: "छह", 7: "सात",
             8: "आठ", 9: "नौ", 10: "दस"}


def money(x: float) -> str:
    """₹1,240 or ₹22.50 (Indian digit grouping)."""
    neg = x < 0
    x = abs(round(x, 2))
    whole = int(x)
    paise = round((x - whole) * 100)
    s = str(whole)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        s = ",".join(groups + [tail])
    out = f"₹{s}" + (f".{paise:02d}" if paise else "")
    return f"-{out}" if neg else out


def money_say(x: float) -> str:
    """Spoken amount, rounded to the rupee: "196 रुपये"."""
    r = int(round(abs(x)))
    return f"{r} रुपये"


def _num(x: float) -> str:
    return str(int(x)) if float(x).is_integer() else f"{x:.3f}".rstrip("0").rstrip(".")


def qty_label(qty: float, unit: str) -> str:
    """2 kg, ½ kg, 1½ kg, 250 g, 3 packet."""
    u = UNIT_LABEL.get(unit, unit)
    if unit == "kg" and qty < 1 and qty not in FRACTION_GLYPH:
        return f"{_num(qty * 1000)} g"
    if unit == "litre" and qty < 1 and qty not in FRACTION_GLYPH:
        return f"{_num(qty * 1000)} ml"
    whole = int(qty)
    frac = round(qty - whole, 2)
    if frac in FRACTION_GLYPH:
        return f"{whole if whole else ''}{FRACTION_GLYPH[frac]} {u}"
    return f"{_num(qty)} {u}"


def qty_say(qty: float, unit: str) -> str:
    """Spoken quantity in Hindi: आधा किलो, डेढ़ किलो, साढ़े तीन किलो, 250 ग्राम."""
    u = UNIT_SAY.get(unit, unit)
    special = {0.25: "पाव", 0.5: "आधा", 0.75: "पौन", 1.5: "डेढ़", 2.5: "ढाई"}
    if qty in special:
        return f"{special[qty]} {u}"
    if unit == "kg" and qty < 1:
        return f"{_num(qty * 1000)} ग्राम"
    if unit == "litre" and qty < 1:
        return f"{_num(qty * 1000)} एमएल"
    whole = int(qty)
    frac = round(qty - whole, 2)
    head = SMALL_SAY.get(whole, str(whole))
    if frac == 0.5:
        return f"साढ़े {head} {u}"
    if frac == 0.25:
        return f"सवा {head} {u}"
    if frac == 0.75:
        nxt = SMALL_SAY.get(whole + 1, str(whole + 1))
        return f"पौने {nxt} {u}"
    if frac == 0:
        return f"{head} {u}"
    return f"{_num(qty)} {u}"


def join_hi(parts: list[str]) -> str:
    if len(parts) <= 1:
        return "".join(parts)
    return ", ".join(parts[:-1]) + " और " + parts[-1]


def join_en(parts: list[str]) -> str:
    if len(parts) <= 1:
        return "".join(parts)
    return ", ".join(parts[:-1]) + " aur " + parts[-1]


def days_ago_text(days: int | None) -> str:
    if days is None:
        return ""
    if days <= 0:
        return "aaj"
    if days == 1:
        return "kal"
    return f"{days} din pehle"


def days_ago_say(days: int | None) -> str:
    if days is None:
        return ""
    if days <= 0:
        return "आज"
    if days == 1:
        return "कल"
    return f"{days} दिन पहले"
