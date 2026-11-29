"""Parse incoming UPI reports without recording a payment."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
import csv
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from io import StringIO
import re
from unicodedata import category
from urllib.parse import urlencode

from ..lang.normalize import tokenize
from ..lang.numbers import read_number
from ..lang.parse import Matcher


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


@dataclass(frozen=True)
class OpenBill:
    id: str
    total_paise: int
    customer_id: int | None = None


@dataclass(frozen=True)
class PaymentTargets:
    customer_ids: tuple[int, ...]
    bill_ids: tuple[str, ...]


@dataclass(frozen=True)
class StatementEntry:
    id: str
    amount_paise: int
    timestamp: datetime
    reference: str | None = None


@dataclass(frozen=True)
class Reconciliation:
    matched: tuple[tuple[StatementEntry, StatementEntry], ...]
    statement_only: tuple[StatementEntry, ...]
    books_only: tuple[StatementEntry, ...]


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


def is_duplicate_reference(payment: IncomingPayment, seen_references: Iterable[str]) -> bool:
    """Check the current shop's references before proposing a payment."""
    reference = (payment.reference or "").strip().upper()
    return bool(reference) and any(reference == seen.strip().upper() for seen in seen_references)


def _customer_candidates(payer: str, customers: list[dict]) -> set[int]:
    tokens = [token for token in tokenize(payer) if not token.sep]
    if not tokens:
        return set()
    hit = Matcher([], customers).customer_at(tokens, 0)
    if hit and hit[1] == len(tokens):
        return set(hit[0])
    if len(tokens) == 1:
        return set()

    heard = " ".join(token.key for token in tokens)
    scores = {}
    for customer in customers:
        for name in (customer["name"], customer.get("name_hi") or ""):
            keys = [token.key for token in tokenize(name) if not token.sep]
            if len(keys) != len(tokens):
                continue
            if min(SequenceMatcher(None, token.key, key).ratio() for token, key in zip(tokens, keys)) < 0.7:
                continue
            score = SequenceMatcher(None, heard, " ".join(keys)).ratio()
            if score >= 0.85:
                cid = customer["id"]
                scores[cid] = max(scores.get(cid, 0), score)
    best = max(scores.values(), default=0)
    return {cid for cid, score in scores.items() if best - score <= 0.05}


def find_payment_targets(
    payment: IncomingPayment, customers: list[dict], open_bills: Iterable[OpenBill],
) -> PaymentTargets:
    """Return every plausible target in this shop for the engine to present."""
    customer_ids = _customer_candidates(payment.payer or "", customers)
    vpa = normalize_vpa(payment.vpa or "")
    if vpa:
        customer_ids.update(
            customer["id"] for customer in customers
            if normalize_vpa(customer.get("upi_id") or "") == vpa
        )
    bill_ids = tuple(
        bill.id for bill in open_bills
        if bill.total_paise == payment.amount_paise
        and (bill.customer_id is None or bill.customer_id in customer_ids or not (payment.payer or payment.vpa))
    )
    return PaymentTargets(tuple(sorted(customer_ids)), bill_ids)


_IST = timezone(timedelta(hours=5, minutes=30))
_STATEMENT_COLUMNS = {
    "timestamp": {"timestamp", "transaction date", "transaction time", "date", "date time"},
    "amount": {"amount", "amount inr", "credit amount", "transaction amount"},
    "reference": {"reference", "upi reference", "upi ref", "upi ref no", "utr", "rrn", "transaction id"},
}


def _as_aware(timestamp: datetime) -> datetime:
    return timestamp if timestamp.utcoffset() is not None else timestamp.replace(tzinfo=_IST)


def parse_statement_csv(content: str) -> list[StatementEntry]:
    """Read a credit-only settlement CSV with rupee amounts and ISO datetimes."""
    reader = csv.reader(StringIO(content.lstrip("\ufeff"), newline=""), strict=True)
    try:
        headers = next(reader, [])
        normalized = [re.sub(r"[^a-z0-9]+", " ", header.lower()).strip() for header in headers]
        columns = {}
        for field, aliases in _STATEMENT_COLUMNS.items():
            choices = [i for i, header in enumerate(normalized) if header in aliases]
            if len(choices) != 1:
                raise ValueError(f"Expected one {field} column")
            columns[field] = choices[0]

        entries = []
        for row in reader:
            if not any(cell.strip() for cell in row):
                continue
            try:
                if len(row) != len(headers):
                    raise ValueError("wrong number of columns")
                values = {field: row[column].strip() for field, column in columns.items()}
                currency_amount = _MONEY.fullmatch(values["amount"])
                amount = _rupees_to_paise(currency_amount[1] if currency_amount else values["amount"])
                if amount is None:
                    raise ValueError("expected a positive rupee amount")
                if not re.search(r"[T ]\d\d:\d\d", values["timestamp"]):
                    raise ValueError("expected an ISO date and time")
                timestamp = _as_aware(datetime.fromisoformat(values["timestamp"]))
                reference = values["reference"].upper() or None
                if reference and not re.fullmatch(r"[A-Z0-9][A-Z0-9-]{3,63}", reference):
                    raise ValueError("invalid UPI reference")
                entries.append(StatementEntry(str(reader.line_num), amount, timestamp, reference))
            except ValueError as exc:
                raise ValueError(f"CSV line {reader.line_num}: {exc}") from exc
    except csv.Error as exc:
        raise ValueError(f"CSV line {reader.line_num}: {exc}") from exc
    return entries


def reconcile_statement(
    statement: list[StatementEntry], books: list[StatementEntry], *, window: timedelta = timedelta(days=1),
) -> Reconciliation:
    """Pair unique references first, then unambiguous amount and time matches."""
    if window < timedelta(0):
        raise ValueError("The matching window must be nonnegative")

    def references(entries: list[StatementEntry]) -> dict[str, list[int]]:
        grouped = defaultdict(list)
        for i, entry in enumerate(entries):
            ref = (entry.reference or "").strip().upper()
            if ref:
                grouped[ref].append(i)
        return grouped

    def close_in_time(left: StatementEntry, right: StatementEntry) -> bool:
        return abs(_as_aware(left.timestamp) - _as_aware(right.timestamp)) <= window

    statement_refs, book_refs = references(statement), references(books)
    paired = {}
    reserved_statement, reserved_books = set(), set()
    for ref in statement_refs.keys() & book_refs.keys():
        left, right = statement_refs[ref], book_refs[ref]
        reserved_statement.update(left)
        reserved_books.update(right)
        if len(left) == len(right) == 1:
            i, j = left[0], right[0]
            if statement[i].amount_paise == books[j].amount_paise and close_in_time(statement[i], books[j]):
                paired[i] = j

    for grouped, reserved in ((statement_refs, reserved_statement), (book_refs, reserved_books)):
        for indices in grouped.values():
            if len(indices) > 1:
                reserved.update(indices)

    by_amount, candidates, reverse = defaultdict(list), defaultdict(list), defaultdict(list)
    for j, entry in enumerate(books):
        if j not in reserved_books:
            by_amount[entry.amount_paise].append(j)
    for i, entry in enumerate(statement):
        if i in reserved_statement:
            continue
        for j in by_amount[entry.amount_paise]:
            other = books[j]
            if not ((entry.reference or "").strip() and (other.reference or "").strip()) and close_in_time(entry, other):
                candidates[i].append(j)
                reverse[j].append(i)
    for i, options in candidates.items():
        if len(options) == 1 and len(reverse[options[0]]) == 1:
            paired[i] = options[0]

    paired_books = set(paired.values())
    return Reconciliation(
        tuple((statement[i], books[paired[i]]) for i in sorted(paired)),
        tuple(entry for i, entry in enumerate(statement) if i not in paired),
        tuple(entry for j, entry in enumerate(books) if j not in paired_books),
    )
