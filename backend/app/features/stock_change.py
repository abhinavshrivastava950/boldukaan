"""Read-only cash change calculator for two explicitly spoken amounts."""

from decimal import Decimal
from math import isfinite

from ..fmt import money, money_say
from ..lang.normalize import tokenize
from ..lang.numbers import read_number


def keys(text):
    return {token.key for token in tokenize(text)}


GAVE = keys("diye diya die gave given दिए दिये दिया")
CURRENCY = keys("rs rupaye rupees rupay inr रुपये रुपए")
BILL = keys("bill बिल")
BILL_LINK = keys("ka is का")


def amount(tokens, start):
    if not (parsed := read_number(tokens, start)):
        return None
    value, end = parsed
    if not isfinite(value) or value < 0:
        return None
    paise = Decimal(str(value)) * 100
    if paise >= 2**63 or paise != paise.to_integral_value():
        return None
    if end < len(tokens) and tokens[end].key in CURRENCY:
        end += 1
    return int(paise), end


def parse(tokens):
    """Require both amounts and their roles, with nothing left over."""
    if len(tokens) < 4:
        return None
    before = tokens[0].key in GAVE
    if not (given := amount(tokens, int(before))):
        return None
    received_paise, end = given
    if not before:
        if end >= len(tokens) or tokens[end].key not in GAVE:
            return None
        end += 1
    if end >= len(tokens) or tokens[end].key not in BILL:
        return None
    end += 1
    if end < len(tokens) and tokens[end].key in BILL_LINK:
        end += 1
    if (bill := amount(tokens, end)) and bill[1] == len(tokens):
        return {"received_paise": received_paise, "bill_paise": bill[0]}
    return None


def read_back(received_paise, bill_paise):
    balance = received_paise - bill_paise
    if balance > 0:
        message = (f"{money(balance)} wapas dijiye.", f"{money_say(balance)} वापस दीजिए।")
    elif balance < 0:
        message = (f"{money(-balance)} aur chahiye.", f"{money_say(-balance)} और चाहिए।")
    else:
        message = ("Poore paise mil gaye.", "पूरे पैसे मिल गए।")
    text = f"{money(received_paise)} diye, bill {money(bill_paise)}. {message[0]}"
    say = f"{money_say(received_paise)} दिए, बिल {money_say(bill_paise)}। {message[1]}"
    return text, say, {"type": "stock.change", "received_paise": received_paise, "bill_paise": bill_paise,
                      "change_paise": max(balance, 0), "short_paise": max(-balance, 0)}
