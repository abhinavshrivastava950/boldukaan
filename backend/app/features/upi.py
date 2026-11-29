"""Parse incoming UPI reports without recording a payment."""

from __future__ import annotations

from dataclasses import dataclass
import re
from unicodedata import category
from urllib.parse import urlencode

from ..lang.normalize import tokenize
from ..lang.numbers import read_number


_VPA = r"[a-z0-9][a-z0-9._-]{1,127}@[a-z0-9][a-z0-9.-]{0,62}[a-z0-9]"
_AMOUNT = r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+|[0-9]{1,2}(?:,[0-9]{2})+,[0-9]{3})(?:\.[0-9]{1,2})?"
_CURRENCY = r"(?:₹|\b(?:rs\.?|inr)\s*:?\s*)"
_MONEY = re.compile(rf"{_CURRENCY}\s*({_AMOUNT})(?![\d,]|\.\d)", re.I)
_INCOMING = re.compile(r"\b(?:credited|(?:you\s+)?received)\b", re.I)
_VOICE = re.compile(r"(?P<payer>.+?)\s+(?:ne|ने)\s+(?P<amount>.+?)\s+(?:upi|यूपीआई)\s+(?:kiye|kie|diye|किए|किये|दिए)[.!।]?", re.I)
_BALANCE = re.compile(
    rf"\b(?:available\s+(?:balance|bal)|avl\.?\s*(?:balance|bal)|(?:a/c|account)\s+balance|bal)"
    rf"\s*[:.]?\s*{_MONEY.pattern}", re.I,
)
_REFERENCE = re.compile(
    r"\b(?:upi\s+(?:ref(?:erence)?|txn(?:\s+id)?|transaction\s+id)|utr|rrn|ref(?:erence)?)"
    r"(?:\s+(?:no\.?|number|id)\b\.?)?\s*[:#-]?\s*([a-z0-9][a-z0-9-]{3,63})\b", re.I,
)
_PAYER_END = re.compile(
    r"\s+(?:using|via|on|into|towards|through|for|to)\s+|\s+[-–]\s+|[({\[;,]|"
    r"\s+\b(?:upi\s+(?:ref|txn|transaction)|utr|rrn|ref(?:erence)?)\b", re.I,
)


@dataclass(frozen=True)
class IncomingPayment:
    amount_paise: int
    payer: str | None = None
    vpa: str | None = None
    reference: str | None = None


def normalize_vpa(value: str) -> str | None:
    value = value.strip().lower()
    return value if re.fullmatch(_VPA, value) else None


def _rupees_to_paise(value: str) -> int | None:
    if not re.fullmatch(_AMOUNT, value):
        return None
    whole, _, fraction = value.replace(",", "").partition(".")
    if len(whole) > 17:
        return None
    paise = int(whole) * 100 + int(fraction.ljust(2, "0"))
    return paise if 0 < paise <= 2**63 - 1 else None


def upi_pay_url(vpa: str, payee: str, amount_paise: int | None = None, note: str = "") -> str:
    """Build the payment URI for an open amount or an exact integer-paise amount."""
    address = normalize_vpa(vpa)
    if address is None or (amount_paise is not None and amount_paise <= 0):
        raise ValueError("A valid UPI ID and positive amount are required")
    fields = {"pa": address, "pn": payee}
    if amount_paise is not None:
        rupees, paise = divmod(amount_paise, 100)
        fields["am"] = f"{rupees}.{paise:02d}"
    fields["cu"] = "INR"
    if note:
        fields["tn"] = note
    return "upi://pay?" + urlencode(fields)


def _payer_fields(value: str) -> tuple[str | None, str | None]:
    value = value.strip(" .:-")
    address = re.search(rf"(?<![\w@.-]){_VPA}(?![\w@-]|\.[\w.-])", value, re.I)
    vpa = normalize_vpa(address[0]) if address else None
    if address:
        value = value[:address.start()]
    name = _PAYER_END.split(value, maxsplit=1)[0].strip(" .:-()[]")
    if not name or not all(ch.isalpha() or ch in " .'-’" or category(ch).startswith("M") for ch in name):
        name = None
    return name, vpa


def parse_incoming_payment(text: str) -> IncomingPayment | None:
    """Recognize an inbound app notification, bank SMS or spoken UPI report."""
    text = text.strip()
    voice = _VOICE.fullmatch(text)
    if voice:
        value = re.sub(r"\s+(?:rupaye|rupees|rupye|रुपये|रुपए)$", "", voice["amount"], flags=re.I)
        currency_amount = _MONEY.fullmatch(value)
        if currency_amount:
            value = currency_amount[1]
        amount = _rupees_to_paise(value)
        if amount is None and all(
            ch.isalnum() or ch.isspace() or category(ch).startswith("M") for ch in value
        ):
            tokens = tokenize(value)
            number = read_number(tokens, 0)
            if number and number[1] == len(tokens):
                amount = _rupees_to_paise(str(number[0]))
        payer, vpa = _payer_fields(voice["payer"])
        return IncomingPayment(amount, payer, vpa) if amount and (payer or vpa) else None

    text = _BALANCE.sub(";", text)
    incoming = _INCOMING.search(text)
    amounts = list(_MONEY.finditer(text))
    if incoming is None or len(amounts) != 1:
        return None
    if re.search(r"\b(?:requested|request|collect|debited|failed|pending|reversed|refund(?:ed)?)\b", text, re.I):
        return None
    if not re.search(r"\b(?:upi|bhim|phonepe|paytm|gpay|google pay|you received)\b", text, re.I):
        return None
    amount = _rupees_to_paise(amounts[0][1])
    if amount is None:
        return None
    source = re.search(r"\b(?:from|by)\s+([^\n]+)", text[max(incoming.end(), amounts[0].end()):], re.I)
    payer, vpa = _payer_fields(source[1]) if source else (None, None)
    refs = {match[1].upper() for match in _REFERENCE.finditer(text) if any(ch.isdigit() for ch in match[1])}
    if len(refs) > 1:
        return None
    return IncomingPayment(amount, payer, vpa, next(iter(refs), None))
