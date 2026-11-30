"""Parse, confirm and reconcile shop UPI payments."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable
import csv
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from difflib import SequenceMatcher
from io import BytesIO, StringIO
import hashlib
import json
import os
import re
from secrets import compare_digest
from typing import TYPE_CHECKING, Annotated, Literal
from unicodedata import category, normalize
from urllib.parse import urlencode

from fastapi import APIRouter, Header, HTTPException, Path as PathParam, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, ValidationError
import segno
from starlette.concurrency import run_in_threadpool

from . import Ctx, Feature, Utterance
from . import close_balances, upi_classification
from ..db import IST, iso
from ..fmt import money, money_say
from ..lang.normalize import canonical, tokenize
from ..lang.numbers import read_number
from ..lang.parse import Matcher, Parse, pretty_name
from ..services import credit, sales

if TYPE_CHECKING:
    from ..engine import Reply


_VPA = r"[a-z0-9][a-z0-9._-]{1,127}@[a-z0-9][a-z0-9.-]{0,62}[a-z0-9]"
_DEMO_VPA = "guptastore@upi"
DEMO_QR_TEXT = "BolDukaan sample QR. No payment."
_STATEMENT_MAX_BYTES = 1024 * 1024
_BULK_MAX_CHARS = 32_000
_BULK_MAX_MESSAGES = 100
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
_PAYER_PHONE = re.compile(r"(?<![\w@])(?:\+91[ -]*)?[6-9][0-9]{9}(?![\w@])")
_MESSAGE_DATE = re.compile(
    r"(?<![\w/-])(?P<date>\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/(?:\d{4}|\d{2})|"
    r"\d{1,2}[- ](?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[- ](?:\d{4}|\d{2})|"
    r"\d{1,2}-\d{1,2}-(?:\d{4}|\d{2}))"
    r"(?:(?:T|\s+(?:at\s+)?)(?P<time>\d{1,2}:\d{2}(?::\d{2})?)"
    r"(?:\s*(?P<period>[ap]m))?(?P<zone>Z|[+-]\d{2}:?\d{2}|\s+IST)?)?(?![\w:])", re.I,
)


@dataclass(frozen=True)
class IncomingPayment:
    amount_paise: int
    payer: str | None = None
    vpa: str | None = None
    reference: str | None = None
    phone: str | None = None
    occurred_at: str | None = None


@dataclass(frozen=True)
class OpenBill:
    id: str
    total_paise: int
    customer_id: int | None = None


@dataclass(frozen=True)
class PaymentTargets:
    customer_ids: tuple[int, ...]
    bill_ids: tuple[str, ...]
    exact_customer_ids: tuple[int, ...] = ()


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


def _normalize_phone(value: str) -> str | None:
    digits = re.sub(r"[^0-9]", "", value)
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    return digits if re.fullmatch(r"[6-9][0-9]{9}", digits) else None


def _payer_fields(value: str) -> tuple[str | None, str | None, str | None]:
    value = value.strip(" .:-")
    reference = _REFERENCE.search(value)
    identity = value[:reference.start()] if reference else value
    address = re.search(rf"(?<![\w@.-]){_VPA}(?![\w@-]|\.[\w.-])", identity, re.I)
    vpa = normalize_vpa(address[0]) if address else None
    mobile = _PAYER_PHONE.search(identity)
    phone = _normalize_phone(mobile[0]) if mobile else None
    value = identity[:min((m.start() for m in (address, mobile) if m), default=len(identity))]
    name = _PAYER_END.split(value, maxsplit=1)[0].strip(" .:-()[]")
    if not name or not all(ch.isalpha() or ch in " .'-’" or category(ch).startswith("M") for ch in name):
        name = None
    return name, vpa, phone


def _message_timestamp(text: str) -> str | None:
    dates = set()
    for match in _MESSAGE_DATE.finditer(text):
        parts = re.split(r"[/ -]", match["date"])
        if len(parts[0]) == 4:
            year, month, day = map(int, parts)
        else:
            day, month, year = parts
            month = int(month) if month.isdecimal() else (
                "jan feb mar apr may jun jul aug sep oct nov dec".split().index(month.lower()) + 1
            )
            day, year = int(day), int(year) + (2000 if len(year) == 2 else 0)
        hour, minute, second = map(int, ((match["time"] or "00:00") + ":00").split(":")[:3])
        if period := match["period"]:
            if not 1 <= hour <= 12:
                raise ValueError("invalid payment time")
            hour = hour % 12 + (12 if period.lower() == "pm" else 0)
        zone = (match["zone"] or "").strip().upper()
        clock = datetime(year, month, day, hour, minute, second)
        timestamp = datetime.fromisoformat(clock.isoformat() + zone) if zone not in {"", "IST"} else clock.replace(tzinfo=IST)
        dates.add(iso(timestamp))
    if len(dates) > 1:
        raise ValueError("multiple payment dates")
    return next(iter(dates), None)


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
        payer, vpa, phone = _payer_fields(voice["payer"])
        return IncomingPayment(amount, payer, vpa, phone=phone) if amount and (payer or vpa or phone) else None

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
    payer, vpa, phone = _payer_fields(source[1]) if source else (None, None, None)
    refs = {match[1].upper() for match in _REFERENCE.finditer(text) if any(ch.isdigit() for ch in match[1])}
    if len(refs) > 1:
        return None
    try:
        occurred_at = _message_timestamp(_REFERENCE.sub("", text))
    except ValueError:
        return None
    return IncomingPayment(amount, payer, vpa, next(iter(refs), None), phone, occurred_at)


def is_duplicate_reference(payment: IncomingPayment, seen_references: Iterable[str]) -> bool:
    """Check the current shop's references before proposing a payment."""
    reference = (payment.reference or "").strip().upper()
    return bool(reference) and any(reference == seen.strip().upper() for seen in seen_references)


def _parse_bulk(text: str) -> tuple[list[IncomingPayment], int]:
    """Split pasted notifications, retaining wrapped reference and balance lines."""
    messages = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        continuation = re.match(r"(?:\(?upi (?:ref|txn)|utr\b|rrn\b|ref\b|avl\.?\b|available bal|bal\b)", line, re.I)
        if messages and (continuation or re.match(r"(?:date\s*:\s*|on\s+)?\d{1,4}[-/ ]", line, re.I) and _MESSAGE_DATE.search(line)):
            messages[-1] += "\n" + line
        else:
            messages.append(line)
        if len(messages) > _BULK_MAX_MESSAGES:
            raise ValueError("At most 100 UPI messages per upload")
    payments = [payment for message in messages if (payment := parse_incoming_payment(message))]
    return payments, len(messages) - len(payments)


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
    name = _exact_name(payment.payer or "")
    vpa = normalize_vpa(payment.vpa or "")
    phone = _normalize_phone(payment.phone or "")
    exact = {customer["id"] for customer in customers
             if (name and name in {_exact_name(customer["name"]), _exact_name(customer.get("name_hi") or "")})
             or (vpa and vpa == normalize_vpa(customer.get("upi_id") or ""))
             or (phone and phone == _normalize_phone(customer.get("phone") or ""))}
    customer_ids = exact or _customer_candidates(payment.payer or "", customers)
    bill_ids = tuple(
        bill.id for bill in open_bills
        if bill.total_paise == payment.amount_paise
        and (bill.customer_id is None or bill.customer_id in customer_ids or not (payment.payer or payment.vpa or payment.phone))
    )
    return PaymentTargets(tuple(sorted(customer_ids)), bill_ids, tuple(sorted(exact)))


def _exact_name(name: str) -> str:
    return " ".join(normalize("NFC", name).casefold().split())


def _spoken_name(name: str) -> tuple[str, ...]:
    return tuple(token.key for token in tokenize(name) if not token.sep)


_STATEMENT_COLUMNS = {
    "timestamp": {"timestamp", "transaction date", "transaction time", "date", "date time"},
    "amount": {"amount", "amount inr", "credit amount", "transaction amount"},
    "reference": {"reference", "upi reference", "upi ref", "upi ref no", "utr", "rrn", "transaction id"},
}


def _as_aware(timestamp: datetime) -> datetime:
    return timestamp if timestamp.utcoffset() is not None else timestamp.replace(tzinfo=IST)


def _bank_statement_timestamp(value: str) -> datetime:
    for pattern in ("%d/%m/%Y", "%d-%m-%Y", "%d %b %Y"):
        try:
            return datetime.strptime(value, pattern).replace(tzinfo=IST)
        except ValueError:
            continue
    raise ValueError("expected a bank transaction date such as 29/11/2026")


def parse_statement_csv(content: str) -> list[StatementEntry]:
    """Read settlement CSVs or bank exports with separate debit and credit columns."""
    reader = csv.reader(StringIO(content.lstrip("\ufeff"), newline=""), strict=True)
    try:
        headers = next(reader, [])
        normalized = [re.sub(r"[^a-z0-9]+", " ", header.lower()).strip() for header in headers]
        columns = {}
        bank_columns = {"timestamp": {"txn date"}, "description": {"description"}, "amount": {"credit"}, "debit": {"debit"}}
        bank_export = all(aliases & set(normalized) for aliases in bank_columns.values())
        for field, aliases in (bank_columns if bank_export else _STATEMENT_COLUMNS).items():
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
                if bank_export:
                    match = re.match(r"UPI/CR/([0-9]{12})(?:/|$)", values["description"], re.I)
                    if not match or not values["amount"] or values["amount"] in {"-", "0", "0.00"}:
                        continue
                    if values["debit"] not in {"", "-", "0", "0.00"}:
                        raise ValueError("a UPI credit also has a debit amount")
                    values["reference"] = match[1]
                currency_amount = _MONEY.fullmatch(values["amount"])
                amount = _rupees_to_paise(currency_amount[1] if currency_amount else values["amount"])
                if amount is None:
                    raise ValueError("expected a positive rupee amount")
                if bank_export:
                    timestamp = _bank_statement_timestamp(values["timestamp"])
                else:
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
    reference_window: bool = True,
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
            if statement[i].amount_paise == books[j].amount_paise and (
                not reference_window or close_in_time(statement[i], books[j])
            ):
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


def shop_payment_details(ctx: Ctx) -> dict:
    return dict(ctx.db.one(
        "SELECT name, slug, upi_id, upi_name, is_demo FROM shops WHERE id = ?", (ctx.shop_id,),
    ))


def configured_vpa(value: str | None) -> str | None:
    vpa = normalize_vpa(value or "")
    return vpa if vpa != _DEMO_VPA else None


def qr_image(value: str) -> str:
    return segno.make_qr(value, error="M").svg_data_uri(scale=4, light="white", dark="black")


def qr_svg(value: str) -> Response:
    svg = BytesIO()
    segno.make_qr(value, error="M").save(svg, kind="svg", scale=4, light="white", dark="black")
    return Response(svg.getvalue(), media_type="image/svg+xml", headers={"Cache-Control": "no-store"})


def _bill_snapshot(ctx: Ctx, bill_id: str | None = None) -> dict | None:
    active, bills = ctx.shop.open_bill_state()
    return active if bill_id is None else next((bill for bill in bills if bill["id"] == bill_id), None)


def _inbox_entry(ctx: Ctx, inbox_id: int) -> dict | None:
    row = ctx.db.one("SELECT i.*, p.phone, d.occurred_at FROM upi_inbox i"
                     " LEFT JOIN upi_inbox_phones p ON p.shop_id = i.shop_id AND p.inbox_id = i.id"
                     " LEFT JOIN upi_inbox_dates d ON d.shop_id = i.shop_id AND d.inbox_id = i.id"
                     " WHERE i.shop_id = ? AND i.id = ?", (ctx.shop_id, inbox_id))
    return dict(row) if row else None


def _save_inbox(ctx: Ctx, payment: dict, at: datetime) -> int:
    inbox_id = ctx.db.run("INSERT INTO upi_inbox (shop_id, amount_paise, payer, vpa, reference, created_at)"
                          " VALUES (?, ?, ?, ?, ?, ?)",
                          (ctx.shop_id, payment["amount_paise"], payment["payer"], payment["vpa"],
                           payment["reference"], iso(at)))
    if phone := payment.get("phone"):
        ctx.db.run("INSERT INTO upi_inbox_phones (shop_id, inbox_id, phone) VALUES (?, ?, ?)",
                   (ctx.shop_id, inbox_id, phone))
    if occurred_at := payment.get("occurred_at"):
        ctx.db.run("INSERT INTO upi_inbox_dates (shop_id, inbox_id, occurred_at) VALUES (?, ?, ?)",
                   (ctx.shop_id, inbox_id, occurred_at))
    return inbox_id


def _completed_inbox(ctx: Ctx, inbox_id: int) -> bool:
    if close_balances.reserves_inbox(ctx, inbox_id):
        return True
    return ctx.db.one(
        "SELECT 1 FROM upi_inbox_matches m"
        " LEFT JOIN ledger l ON l.shop_id = m.shop_id AND l.id = m.ledger_id"
        " LEFT JOIN bills b ON b.shop_id = m.shop_id AND b.id = m.bill_id"
        " WHERE m.shop_id = ? AND m.inbox_id = ? AND (l.reversed = 0 OR b.status = 'closed')",
        (ctx.shop_id, inbox_id),
    ) is not None


_ACTIVE_BULK = """
    SELECT r.inbox_id, r.created_at, i.amount_paise, i.reference
    FROM upi_bulk_receipts r JOIN upi_inbox i ON i.shop_id = r.shop_id AND i.id = r.inbox_id
    WHERE r.shop_id = :shop AND NOT EXISTS (
        SELECT 1 FROM upi_bulk_reversals u WHERE u.shop_id = r.shop_id AND u.batch_id = r.batch_id
    )
"""


def _recorded_receipts(ctx: Ctx, start: datetime, end: datetime, *,
                       classified_at: datetime | None = None) -> list[dict]:
    """Trace UPI received within an inclusive IST range, classified as of the cutoff.

    A bank notification sets the receipt date even if it is matched on a later day.
    Use the namespaced receipt_id when combining multiple sources.
    """
    start, end = _as_aware(start), _as_aware(end)
    cutoff = max(end, _as_aware(classified_at)) if classified_at else end
    first, last, as_of = iso(start), iso(end), iso(cutoff)
    classifications = upi_classification.active_classifications(ctx, cutoff)
    args = {"shop": ctx.shop_id, "cutoff": as_of}
    inbox = ctx.db.q("""
        WITH bulk AS (
            SELECT r.inbox_id, MIN(CASE WHEN u.batch_id IS NULL THEN r.created_at END) AS accepted_at
            FROM upi_bulk_receipts r LEFT JOIN upi_bulk_reversals u
                ON u.shop_id = r.shop_id AND u.batch_id = r.batch_id AND u.created_at <= :cutoff
            WHERE r.shop_id = :shop AND r.created_at <= :cutoff GROUP BY r.inbox_id
        )
        SELECT i.*, s.entry_id AS statement_entry_id,
               COALESCE(d.occurred_at, bulk.accepted_at, i.created_at) AS received_at FROM upi_inbox i
        LEFT JOIN bulk ON bulk.inbox_id = i.id
        LEFT JOIN upi_inbox_dates d ON d.shop_id = i.shop_id AND d.inbox_id = i.id
        LEFT JOIN upi_statement_inbox s ON s.shop_id = i.shop_id AND s.inbox_id = i.id
        WHERE i.shop_id = :shop AND i.created_at <= :cutoff
          AND (bulk.inbox_id IS NULL OR bulk.accepted_at IS NOT NULL)
        ORDER BY received_at, i.id
    """, args)
    ledger = {row["id"]: row for row in credit.payment_entries(
        ctx.db, ctx.shop_id, datetime.min.replace(tzinfo=IST), cutoff, pay_mode="upi",
    )}
    allocation_payments = {}
    for posting in upi_classification.payment_postings(ctx):
        if payment := ledger.pop(posting["ledger_id"], None):
            allocation_payments[posting["classification_id"]] = payment
    bills = {row["id"]: row for row in sales.payment_entries(
        ctx.db, ctx.shop_id, datetime.min.replace(tzinfo=IST), cutoff, pay_mode="upi",
    )}
    by_bill = defaultdict(list)
    by_ref = defaultdict(list)
    for row in bills.values():
        by_bill[row["bill_id"]].append(row)
        if row["ref"]:
            by_ref[(row["ref"].upper(), row["amount_paise"])].append(("bill_payment", row))
    for row in ledger.values():
        if row["ref"]:
            by_ref[(row["ref"].upper(), row["amount_paise"])].append(("ledger", row))
    links = defaultdict(list)
    for row in ctx.db.q("SELECT inbox_id, bill_id, ledger_id FROM upi_inbox_matches WHERE shop_id = :shop ORDER BY id", args):
        if row["ledger_id"] in ledger:
            links[row["inbox_id"]].append(("ledger", ledger[row["ledger_id"]]))
        for payment in by_bill[row["bill_id"]]:
            links[row["inbox_id"]].append(("bill_payment", payment))

    used = set()
    receipts = []

    def trace(source, entry, at, reference, match=None):
        kind, booked = match or (None, {})
        amount = entry["amount_paise"]
        classified = classifications.get(entry["id"]) if source == "upi_inbox" and kind is None else None
        allocated_payment = allocation_payments.get(classified["id"], {}) if classified else {}
        sale = classified["sale_paise"] if classified else amount if kind == "bill_payment" else 0
        old_udhaar = classified["old_udhaar_paise"] if allocated_payment else amount if kind == "ledger" else 0
        owner = classified["owner_paise"] if classified else 0
        return {
            "id": entry["id"], "receipt_id": f"{source}:{entry['id']}", "source": source,
            "reference": reference, "ref": reference, "created_at": at, "amount_paise": entry["amount_paise"],
            "payer": entry["payer"] if source == "upi_inbox" else None,
            "matched": "khata" if kind == "ledger" or allocated_payment else "bill" if kind == "bill_payment" else "unassigned",
            "bill_id": booked.get("bill_id") if kind == "bill_payment" else None,
            "ledger_id": booked.get("id") if kind == "ledger" else allocated_payment.get("id"),
            "customer_id": (allocated_payment or booked).get("customer_id"),
            "matched_at": (allocated_payment or booked).get("created_at"),
            "classification_id": classified["id"] if classified else None,
            "sale_paise": sale, "old_udhaar_paise": old_udhaar, "owner_paise": owner,
            "unclassified_paise": amount - sale - old_udhaar - owner,
        }

    for row in inbox:
        reference = row["reference"]
        candidates = links[row["id"]] or by_ref[((reference or "").upper(), row["amount_paise"])]
        if len(candidates) > 1:
            candidates = [pair for pair in candidates
                          if pair[1]["amount_paise"] == row["amount_paise"]
                          and (pair[1]["ref"] or "").upper() == (reference or "").upper()]
        match = candidates[0] if len(candidates) == 1 else None
        if match:
            key = (match[0], match[1]["id"])
            if key in used:
                match = None
            else:
                used.add(key)
        if first <= row["received_at"] <= last:
            item = trace("upi_inbox", row, row["received_at"], reference, match)
            if row["statement_entry_id"]:
                receipt_id = f"statement:{row['statement_entry_id']}"
                item.update(id=receipt_id, receipt_id=receipt_id, source="upi_statement")
            receipts.append(item)
    for source, records in (("bill_payment", bills), ("ledger", ledger)):
        for row in records.values():
            if (source, row["id"]) not in used and first <= row["created_at"] <= last:
                receipts.append(trace(source, row, row["created_at"], row["ref"], (source, row)))
    return receipts


_UPI_EPOCH = datetime(2000, 1, 1, tzinfo=IST)


def received_entries(ctx: Ctx, start: datetime, end: datetime, *,
                     classified_at: datetime | None = None) -> list[dict]:
    """Trace bank credits once, including credits known only from a statement."""
    start, end = _as_aware(start), _as_aware(end)
    cutoff = max(end, _as_aware(classified_at)) if classified_at else end
    statements = _statement_entries(ctx, cutoff)
    if statements:
        recorded = _recorded_receipts(ctx, _UPI_EPOCH, cutoff)
        books = [row for row in recorded if row["source"] != "upi_statement"]
        allocations = {row["receipt_id"]: row for row in recorded if row["source"] == "upi_statement"}
        receipts = _include_statement_receipts(_reconcile_receipts(statements, books), books, allocations)
    else:
        receipts = _recorded_receipts(ctx, start, end, classified_at=classified_at)
    pending = close_balances.receipts(ctx.db, ctx.shop_id, start, end, "upi")
    by_inbox = {row["id"]: row for row in receipts if row["source"] == "upi_inbox"}
    for item in pending:
        if row := by_inbox.get(item["inbox_id"]):
            row.update(matched="khata", old_udhaar_paise=item["amount_paise"], unclassified_paise=0,
                       pending_balance_id=item["id"])
        else:
            receipts.append({
                "id": item["id"], "receipt_id": f"galla_pending_balance:{item['id']}", "source": "galla_pending_balance",
                "created_at": item["effective_at"], "amount_paise": item["amount_paise"], "payer": item["customer_name"],
                "reference": item["reference"], "ref": item["reference"], "matched": "khata",
                "ledger_id": None, "bill_id": None, "customer_id": None, "matched_at": None,
                "classification_id": None, "sale_paise": 0, "old_udhaar_paise": item["amount_paise"],
                "owner_paise": 0, "unclassified_paise": 0, "pending_balance_id": item["id"],
            })
    first, last = iso(start), iso(end)
    return sorted((row for row in receipts if first <= row["created_at"] <= last),
                  key=lambda row: (row["created_at"], row["source"], row["id"]))


def link_close_repayment(ctx: Ctx, inbox_id: int, ledger_id: int):
    """Link a reviewed old-udhaar payment to the existing inbox receipt."""
    if (_inbox_entry(ctx, inbox_id) is None or _completed_inbox(ctx, inbox_id)
            or inbox_id in upi_classification.active_classifications(ctx, ctx.now())):
        raise ValueError("UPI receipt is no longer available")
    FEATURE._link_match(ctx, inbox_id, ledger_id=ledger_id)


def daily_upi_entries(ctx: Ctx, start: datetime, end: datetime, *,
                      classified_at: datetime | None = None) -> list[dict]:
    return received_entries(ctx, start, end, classified_at=classified_at)


def upi_totals(ctx: Ctx, start: datetime, end: datetime, *,
               classified_at: datetime | None = None) -> dict[str, int]:
    counts = Counter()
    for row in received_entries(ctx, start, end, classified_at=classified_at):
        if row["matched"] == "khata":
            counts["khata"] += row["old_udhaar_paise"]
            counts["unassigned"] += row["amount_paise"] - row["old_udhaar_paise"]
        else:
            counts[row["matched"]] += row["amount_paise"]
    return {"received_paise": sum(counts.values()), "khata_paise": counts["khata"],
            "unassigned_paise": counts["unassigned"]}


def daily_upi_totals(ctx: Ctx, day: date) -> dict[str, int]:
    """Gross recorded receipts and their khata/unassigned components for one IST day."""
    start = datetime.combine(day, datetime.min.time(), IST)
    end = start + timedelta(days=1, seconds=-1)
    now = ctx.now()
    return upi_totals(ctx, start, min(end, now), classified_at=now)


def _receipt_day(entry: dict) -> tuple[str, str]:
    if at := entry.get("occurred_at"):
        day = datetime.fromisoformat(at).strftime("%d/%m/%Y")
        return f" {day} ke hisaab mein.", f" {day} के हिसाब में।"
    return "", ""


def _bulk_days(rows: list[dict]) -> tuple[str, str]:
    days = sorted({row["occurred_at"][:10] for row in rows if row.get("occurred_at")})
    dates = ", ".join(date.fromisoformat(day).strftime("%d/%m/%Y") for day in days)
    return (f" Tareekh wale payment {dates} ke hisaab mein.",
            f" तारीख वाले भुगतान {dates} के हिसाब में।") if days else ("", "")


def close_upi_summary(entries: list[dict]) -> dict[str, int]:
    """Classified UPI amounts for estimated paid sales and the open questions."""
    return {field: sum(entry.get(field, 0) for entry in entries)
            for field in ("sale_paise", "old_udhaar_paise", "owner_paise", "unclassified_paise")}


def _classification_amounts(action: dict) -> dict[str, int]:
    return {key: action.get(key, 0) for key in ("sale_paise", "old_udhaar_paise", "owner_paise")}


def _classifiable_receipt(ctx: Ctx, inbox_id: int | str) -> dict | None:
    if isinstance(inbox_id, str):
        return next((row for row in received_entries(ctx, _UPI_EPOCH, ctx.now())
                     if row["receipt_id"] == inbox_id and (row["matched"] == "unassigned" or row["classification_id"])), None)
    entry = _inbox_entry(ctx, inbox_id)
    if entry is None:
        return None
    return next((row for row in received_entries(ctx, datetime.fromisoformat(entry["occurred_at"] or entry["created_at"]), ctx.now())
                 if row["source"] == "upi_inbox" and row["id"] == inbox_id
                 and (row["matched"] == "unassigned" or row["classification_id"])), None)


_ALLOCATION_WORDS = {
    "aaj ki sale": "sale", "aaj ki bikri": "sale", "आज की सेल": "sale", "आज की बिक्री": "sale",
    "sale": "sale", "bikri": "sale", "बिक्री": "sale", "सेल": "sale",
    "purana udhaar": "old_udhaar", "purana udhar": "old_udhaar", "पुराना उधार": "old_udhaar",
}
_OWNER_WORDS = {"apna", "apna paisa", "bikri nahi", "bikri nahin", "apna paisa bikri nahi", "अपना", "अपना पैसा",
                "बिक्री नहीं", "owner transfer", "personal transfer"}
_ALLOCATION_LABEL = "|".join(_ALLOCATION_WORDS)
_RECEIPT_ID = r"(?:[1-9][0-9]{0,17}|statement:[1-9][0-9]{0,17}:[1-9][0-9]{0,8})"


def _parse_receipt_id(value: str) -> str | int:
    return int(value) if value.isdecimal() else value


def _classification_command(receipt_id: str | int, proposal: dict) -> str:
    kind = proposal["kind"]
    parts = f" {proposal.get('sale_paise', 0)} {proposal.get('old_udhaar_paise', 0)}" if kind == "split" else ""
    return f"UPI classify {receipt_id} {kind}{parts}"


def _spoken_allocation_paise(text: str) -> int | None:
    if re.search(r"[-−+]", text):
        return None
    amount = _MONEY.fullmatch(text.strip())
    direct = _rupees_to_paise(amount[1] if amount else text.strip())
    if direct is not None:
        return direct
    tokens = tokenize(text)
    if tokens and tokens[-1].roman in {"rupaye", "rupees", "rupye"}:
        tokens.pop()
    number = read_number(tokens, 0)
    return _rupees_to_paise(str(number[0])) if number and number[1] == len(tokens) else None


def _parse_classification(text: str) -> dict | None:
    if match := re.fullmatch(rf"upi classify ({_RECEIPT_ID}) (sale|old_udhaar|owner)", text):
        return {"inbox_id": _parse_receipt_id(match[1]), "kind": match[2]}
    if match := re.fullmatch(rf"upi classify ({_RECEIPT_ID}) split ([0-9]{{1,18}}) ([0-9]{{1,18}})", text):
        return {"inbox_id": _parse_receipt_id(match[1]), "kind": "split",
                "sale_paise": int(match[2]), "old_udhaar_paise": int(match[3])}
    text = " ".join(re.sub(r" (?:hai|है)$", "", text).replace("/", " ").split())
    target = {}
    if match := re.fullmatch(r"(?:upi|यूपीआई) #?(\d{1,18}) (.+)", text):
        target, text = {"inbox_id": int(match[1])}, match[2]
    elif match := re.fullmatch(r"(?:upi |यूपीआई )?(?:statement|स्टेटमेंट) (\d{1,18}) (\d{1,9}) (.+)", text):
        target, text = {"inbox_id": f"statement:{int(match[1])}:{int(match[2])}"}, match[3]
    elif match := re.fullmatch(r"(?:(?:yeh?|यह|ये) )?(.+?) (?:wala|waala|वाला)(?: (?:upi|यूपीआई))? (.+)", text):
        value, text = match.groups()
        amount = _spoken_allocation_paise(value)
        target = {"select_amount_paise": amount} if amount is not None else {"select_payer": value}
    elif match := re.fullmatch(r"(?:(?:upi )?(?:ref|utr|rrn)[: ]+)?([a-z0-9][a-z0-9-]{3,63}) (.+)", text):
        ref = match[1]
        if (len(ref) >= 8 and ref.isdecimal()) or (any(ch.isdigit() for ch in ref) and any(ch.isalpha() for ch in ref)):
            target, text = {"select_reference": ref.upper()}, match[2]
    if kind := _ALLOCATION_WORDS.get(text):
        if target or text not in {"sale", "bikri", "बिक्री", "सेल"}:
            return {**target, "kind": kind}
    if text in _OWNER_WORDS:
        return {**target, "kind": "owner"}
    if match := re.fullmatch(rf"(.+?) ({_ALLOCATION_LABEL})[, ]+(?:aur |और )?(.+?) ({_ALLOCATION_LABEL})", text):
        parts = {_ALLOCATION_WORDS[match[2]] + "_paise": _spoken_allocation_paise(match[1]),
                 _ALLOCATION_WORDS[match[4]] + "_paise": _spoken_allocation_paise(match[3])}
        return {**target, "kind": "split", **{key: value or 0 for key, value in parts.items()}}
    return None


_LATEST_RECEIPT = {
    "aakhri payment kitna aaya", "akhri payment kitna aaya", "aakhri upi payment kitna aaya",
    "आखिरी पेमेंट कितना आया", "आख़िरी पेमेंट कितना आया", "आखिरी यूपीआई पेमेंट कितना आया",
    "आखिरी भुगतान कितना आया", "what was the last upi payment", "how much was the last upi payment",
    "how much was the last payment", "last upi payment",
    "latest upi", "latest upi payment", "show latest upi", "व्हाट वास द लास्ट यूपीआई पेमेंट",
}
_RECEIPT_QUESTIONS = (
    r"(?P<payer>.+?) (?:keh raha hai|kah raha hai|keh rahi hai|kah rahi hai|कह रहा है|कह रही है) "
    r"(?:ki |कि )?(?P<amount>.+?) (?:bheje|bheja|bhej diye|भेजे|भेजा|भेज दिए)[, ]+"
    r"(?:aaya kya|aaye kya|mila kya|आया क्या|आए क्या|मिला क्या)",
    r"(?P<payer>.+?) says (?:they |he |she )?sent (?P<amount>.+?)[, ]+(?:did (?:it arrive|we get it|we receive it)|has it arrived)",
    r"(?:kya |क्या )?(?P<amount>.+?)(?: (?:ka|ke|का|के))? (?:upi|यूपीआई)(?: (?:payment|पेमेंट))? "
    r"(?:aaya|aaye|aaya kya|aaye kya|aaya hai|आया|आए|आया क्या|आए क्या|आया है)",
    r"(?:did (?:we|i|you) (?:receive|get)|have we received) (?P<amount>.+?)(?: (?:by|via|on|in))? upi(?: (?:payment|today))?",
    r"(?:did|has) (?:a |the )?(?P<amount>.+?) upi(?: payment)? (?:come in|arrive|arrived)",
    r"(?:did|has) (?P<payer>.+?)['’]s (?P<amount>.+?) (?:come(?: in)?|arrive|arrived)",
    r"डिड वे रिसीव (?:आईएस )?(?P<amount>.+?) (?:वा |वाया )?यूपीआई",
)


def _parse_receipt_question(text: str) -> dict | None:
    for pattern in _RECEIPT_QUESTIONS:
        if (match := re.fullmatch(pattern, text)) and (amount := _spoken_allocation_paise(match["amount"])):
            return {"amount_paise": amount, "payer": match.groupdict().get("payer")}
    return None


def _receipt_time(value: str, today: date) -> tuple[str, str]:
    stamp = datetime.fromisoformat(value).astimezone(IST)
    hour = stamp.hour
    suffix = ("subah", "सुबह") if hour < 12 else ("dopahar", "दोपहर") if hour < 16 else (
        ("shaam", "शाम") if hour < 20 else ("raat", "रात"))
    clock = f"{hour % 12 or 12}:{stamp.minute:02}"
    day = stamp.strftime("%d/%m/%Y") if stamp.date() != today else ""
    text, say = f"{suffix[0]} {clock} baje", f"{suffix[1]} {clock} बजे"
    return (f"{day} ko {text}", f"{day} को {say}") if day else (text, say)


def _describe_receipt(row: dict, today: date, customer_names: dict) -> tuple[str, str]:
    clock, clock_hi = _receipt_time(row["created_at"], today)
    amount = row["amount_paise"]
    text, say = f"{money(amount)} {clock}", f"{money_say(amount)} {clock_hi}"
    if payer := row.get("payer") or customer_names.get(row["customer_id"]):
        text += f", {payer} se"
        say += f", {payer} से"
    if reference := row["reference"]:
        text += f", ref {reference}"
        say += f", रेफ़रेंस {' '.join(reference)}"
    return text, say


def _known_bulk_refs(ctx: Ctx) -> set[str]:
    return {row["reference"] for row in ctx.db.q(f"""
        SELECT UPPER(l.ref) AS reference FROM ledger l
            WHERE l.shop_id = :shop AND l.type = 'payment' AND l.pay_mode = 'upi' AND l.ref IS NOT NULL AND l.reversed = 0
        UNION
        SELECT UPPER(p.ref) FROM bill_payments p JOIN bills b ON b.shop_id = p.shop_id AND b.id = p.bill_id
            WHERE p.shop_id = :shop AND p.mode = 'upi' AND p.ref IS NOT NULL AND b.status = 'closed'
        UNION SELECT UPPER(i.reference) FROM upi_inbox i WHERE i.shop_id = :shop AND i.reference IS NOT NULL
            AND (
                NOT EXISTS (SELECT 1 FROM upi_bulk_receipts r WHERE r.shop_id = i.shop_id AND r.inbox_id = i.id)
                OR i.id IN (SELECT inbox_id FROM ({_ACTIVE_BULK}))
            )
    """, {"shop": ctx.shop_id})}


def _statement_entries(ctx: Ctx, cutoff: datetime) -> list[StatementEntry]:
    rows = ctx.db.q("SELECT id, csv FROM upi_statements WHERE shop_id = ? AND created_at <= ? ORDER BY id",
                    (ctx.shop_id, iso(cutoff)))
    entries = []
    seen = Counter()
    for row in rows:
        counts = Counter()
        for entry in parse_statement_csv(row["csv"]):
            key = (entry.reference, entry.amount_paise, None if entry.reference else entry.timestamp)
            counts[key] += 1
            # Overlapping exports repeat rows. Retain multiplicity within a file
            # when there is no reference to identify individual transactions.
            if counts[key] <= seen[key] or entry.reference and counts[key] > 1:
                continue
            entries.append(StatementEntry(f"{row['id']}:{entry.id}", entry.amount_paise,
                                          entry.timestamp, entry.reference))
        seen |= counts
    return entries


def statement_reconciliation(ctx: Ctx, *, cutoff: datetime | None = None) -> Reconciliation:
    """Match every imported statement against the shop's receipts as of cutoff."""
    cutoff = cutoff or ctx.now()
    statement = _statement_entries(ctx, cutoff)
    receipts = [row for row in _recorded_receipts(ctx, _UPI_EPOCH, cutoff) if row["source"] != "upi_statement"]
    return _reconcile_receipts(statement, receipts)


def _reconcile_receipts(statement: list[StatementEntry], receipts: list[dict]) -> Reconciliation:
    books = [StatementEntry(row["receipt_id"], row["amount_paise"],
                            datetime.fromisoformat(row["created_at"]), row["reference"]) for row in receipts]
    return reconcile_statement(statement, books, reference_window=False)


def _classifiable_statement_entries(result: Reconciliation) -> list[StatementEntry]:
    evidence = (*result.statement_only, *result.books_only, *(entry for entry, _ in result.matched))
    refs = Counter(row.reference for row in evidence if row.reference)
    return [row for row in result.statement_only if not row.reference or refs[row.reference] == 1]


def _include_statement_receipts(result: Reconciliation, books: list[dict], allocations: dict[str, dict]) -> list[dict]:
    by_id = {row["receipt_id"]: row for row in books}
    allowed = {entry.id for entry in _classifiable_statement_entries(result)}
    for entry in result.statement_only:
        receipt_id = f"statement:{entry.id}"
        allocated = allocations.get(receipt_id)
        if allocated and (allocated["classification_id"] or allocated["matched"] != "unassigned"):
            by_id[receipt_id] = dict(allocated, reference=entry.reference, ref=entry.reference)
        elif entry.id in allowed:
            by_id[receipt_id] = _statement_trace(entry)
    for entry, book in result.matched:
        booked = by_id[book.id]
        receipt_id = f"statement:{entry.id}"
        allocated = allocations.get(receipt_id)
        if allocated and allocated["classification_id"] and booked["matched"] == "unassigned" and not booked["classification_id"]:
            del by_id[book.id]
            by_id[receipt_id] = dict(allocated, reference=entry.reference, ref=entry.reference, statement_match=True)
        else:
            by_id[book.id] = dict(booked, statement_match=True)
    return list(by_id.values())


def _statement_trace(entry: StatementEntry) -> dict:
    receipt_id = f"statement:{entry.id}"
    return {"id": receipt_id, "receipt_id": receipt_id, "source": "upi_statement", "reference": entry.reference,
            "ref": entry.reference, "created_at": iso(entry.timestamp), "amount_paise": entry.amount_paise,
            "matched": "unassigned", "bill_id": None, "ledger_id": None, "customer_id": None, "matched_at": None,
            "classification_id": None, "sale_paise": 0, "old_udhaar_paise": 0, "owner_paise": 0,
            "unclassified_paise": entry.amount_paise}


def _classification_inbox_id(ctx: Ctx, receipt: dict) -> int:
    if receipt["source"] != "upi_statement":
        return receipt["id"]
    entry_id = receipt["id"].removeprefix("statement:")
    link = ctx.db.one("SELECT inbox_id FROM upi_statement_inbox WHERE shop_id = ? AND entry_id = ?",
                      (ctx.shop_id, entry_id))
    if link:
        return link["inbox_id"]
    reference = receipt["reference"]
    if reference and ctx.db.one("SELECT 1 FROM upi_inbox WHERE shop_id = ? AND reference = ?",
                                (ctx.shop_id, reference)):
        reference = None  # An inactive inbox row can still reserve the reference.
    inbox_id = _save_inbox(ctx, {"amount_paise": receipt["amount_paise"], "payer": None, "vpa": None,
                                "reference": reference, "occurred_at": receipt["created_at"]}, ctx.now())
    ctx.db.run("INSERT INTO upi_statement_inbox VALUES (?, ?, ?)", (ctx.shop_id, entry_id, inbox_id))
    return inbox_id


def _reconciliation_card(ctx: Ctx) -> dict:
    result = statement_reconciliation(ctx)
    allowed = {entry.id for entry in _classifiable_statement_entries(result)}

    def entry_dict(entry: StatementEntry) -> dict:
        return {**asdict(entry), "timestamp": entry.timestamp.isoformat()}

    return {"type": "upi.reconciliation",
            "matched": [{"statement": entry_dict(left), "book": entry_dict(right)} for left, right in result.matched],
            "statement_only": [{**entry_dict(entry), "receipt_id": f"statement:{entry.id}", "classifiable": entry.id in allowed}
                               for entry in result.statement_only],
            "books_only": [entry_dict(entry) for entry in result.books_only]}


class _InboxBody(BaseModel):
    text: str = Field(min_length=1, max_length=500)


class _StatementBody(BaseModel):
    csv: str = Field(min_length=1, max_length=250_000)


class _BulkBody(BaseModel):
    text: str = Field(min_length=1, max_length=_BULK_MAX_CHARS)


class _ClassificationBody(BaseModel):
    kind: Literal["sale", "old_udhaar", "split", "owner"]
    sale_paise: int | None = Field(None, gt=0, lt=10**18, strict=True)
    old_udhaar_paise: int | None = Field(None, gt=0, lt=10**18, strict=True)


_router = APIRouter()


@_router.get("/qr.svg", response_class=Response)
def _qr_svg(request: Request, amount_paise: int = Query(gt=0, le=2**63 - 1), note: str = Query("Bill", max_length=100)):
    ctx = request.app.state.shop.ctx
    with ctx.db.lock:
        settings = shop_payment_details(ctx)
    vpa = configured_vpa(settings["upi_id"])
    if not vpa:
        return JSONResponse({"error": "upi id not set"}, status_code=404)
    uri = upi_pay_url(vpa, settings["upi_name"] or settings["name"], amount_paise, note)
    return qr_svg(uri)


@_router.get("/demo-qr.svg", response_class=Response)
def _demo_qr_svg():
    return qr_svg(DEMO_QR_TEXT)


@_router.post("/inbox")
def _post_inbox(request: Request, body: _InboxBody, idempotency_key: str | None = Header(None, max_length=64)):
    shop = request.app.state.shop
    payment = parse_incoming_payment(body.text)
    if payment is None:
        raise HTTPException(422, "UPI mein aaye paise ka message bhejiye")
    return shop.handle(body.text, "share", idempotency_key)


async def _bounded_json(request: Request, limit: int) -> bytearray:
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
        raise HTTPException(415, "Expected application/json")
    length = request.headers.get("content-length", "")
    if length.isascii() and length.isdecimal() and (len(length) > 10 or int(length) > limit):
        raise HTTPException(413, "Upload is too large")
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > limit:
            raise HTTPException(413, "Upload is too large")
        raw.extend(chunk)
    return raw


@_router.post("/statement")
async def _receive_statement(request: Request, idempotency_key: Annotated[str | None, Header(max_length=64)] = None):
    raw = await _bounded_json(request, _STATEMENT_MAX_BYTES)
    try:
        body = _StatementBody.model_validate_json(raw)
    except ValidationError as exc:
        raise HTTPException(422, "Expected JSON with a valid csv field") from exc
    return await run_in_threadpool(_post_statement, request, body, idempotency_key)


@_router.post("/bulk")
async def _receive_bulk(request: Request, idempotency_key: Annotated[str | None, Header(max_length=64)] = None):
    raw = await _bounded_json(request, 256 * 1024)
    try:
        body = _BulkBody.model_validate_json(raw)
        payments, unread = _parse_bulk(body.text)
    except ValidationError as exc:
        raise HTTPException(422, "Paste up to 32,000 characters of UPI messages") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return await run_in_threadpool(_stage_bulk, request.app.state.shop, body.text, payments, unread, idempotency_key)


@_router.get("/classifications")
def _classifications(request: Request, day: date | None = None):
    ctx = request.app.state.shop.ctx
    with ctx.db.lock:
        now = ctx.now()
        start = datetime.combine(day or now.date(), datetime.min.time(), IST)
        end = min(now, datetime.combine(start.date(), datetime.max.time(), IST))
        entries = received_entries(ctx, start, end, classified_at=now)
        return {"day": start.date().isoformat(), "entries": entries, **close_upi_summary(entries)}


@_router.post("/classifications/{inbox_id}")
def _propose_classification(request: Request, inbox_id: Annotated[str, PathParam(pattern=rf"^{_RECEIPT_ID}$")],
                            body: _ClassificationBody,
                            idempotency_key: Annotated[str | None, Header(max_length=64)] = None):
    parts = (body.sale_paise, body.old_udhaar_paise)
    if (body.kind == "split" and not all(parts)) or (body.kind != "split" and any(parts)):
        raise HTTPException(422, "Send both amounts only for a split")
    suffix = f" {body.sale_paise} {body.old_udhaar_paise}" if body.kind == "split" else ""
    key = "upi-classify:" + hashlib.sha256(idempotency_key.encode()).hexdigest()[:48] if idempotency_key else None
    return request.app.state.shop.handle(f"UPI classify {inbox_id} {body.kind}{suffix}", "button", key)


def _stage_bulk(shop, text: str, payments: list[IncomingPayment], unread: int, request_key: str | None) -> dict:
    ctx = shop.ctx
    digest = hashlib.sha256(text.strip().encode()).hexdigest()
    key = "upi-bulk:" + hashlib.sha256(request_key.encode()).hexdigest()[:48] if request_key else None
    with ctx.db.lock, ctx.db.transaction():
        if key and ctx.db.one("SELECT 1 FROM voice_commands WHERE shop_id = ? AND request_id = ?", (ctx.shop_id, key)):
            return shop.handle("UPI bulk review", "share", key)
        ctx.db.run("INSERT INTO upi_bulk_batches (shop_id, digest, parsed, unread) VALUES (?, ?, ?, ?)"
                   " ON CONFLICT (shop_id, digest) DO NOTHING",
                   (ctx.shop_id, digest, json.dumps([asdict(payment) for payment in payments]), unread))
        row = ctx.db.one("SELECT id FROM upi_bulk_batches WHERE shop_id = ? AND digest = ?", (ctx.shop_id, digest))
        return shop.handle(f"UPI bulk review {row['id']}", "share", key)


def _post_statement(request: Request, body: _StatementBody, idempotency_key: str | None = None):
    ctx = request.app.state.shop.ctx
    with ctx.db.lock, ctx.db.transaction():
        if idempotency_key is not None:
            prior = ctx.db.one(
                "SELECT 1 FROM upi_statement_requests r"
                " WHERE r.shop_id = ? AND r.request_key = ?", (ctx.shop_id, idempotency_key),
            )
            if prior is not None:
                return _reconciliation_card(ctx)
        try:
            parse_statement_csv(body.csv)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        digest = hashlib.sha256(body.csv.encode("utf-8")).hexdigest()
        ctx.db.run("INSERT INTO upi_statements (shop_id, digest, csv, created_at) VALUES (?, ?, ?, ?)"
                   " ON CONFLICT (shop_id, digest) DO NOTHING", (ctx.shop_id, digest, body.csv, iso(ctx.now())))
        if idempotency_key is not None:
            ctx.db.run("INSERT INTO upi_statement_requests (shop_id, request_key, digest) VALUES (?, ?, ?)",
                       (ctx.shop_id, idempotency_key, digest))
        return _reconciliation_card(ctx)


@_router.post("/webhook")
def _webhook(x_upi_webhook_secret: str = Header("")):
    secret = os.getenv("UPI_WEBHOOK_SECRET")
    if not secret:
        raise HTTPException(503, "key not set")
    if not compare_digest(secret.encode(), x_upi_webhook_secret.encode()):
        raise HTTPException(401, "invalid webhook secret")
    raise HTTPException(501, "payment provider not connected")


class UpiFeature(Feature):
    name = "upi"
    priority = 78  # Explicit bank-receipt questions precede stock's generic "aaya".
    router = _router
    schema = """
    CREATE TABLE IF NOT EXISTS upi_inbox (
        id INTEGER PRIMARY KEY,
        shop_id INTEGER NOT NULL REFERENCES shops(id),
        amount_paise INTEGER NOT NULL CHECK (amount_paise > 0),
        payer TEXT,
        vpa TEXT,
        reference TEXT,
        created_at TEXT NOT NULL,
        UNIQUE (shop_id, reference),
        UNIQUE (shop_id, id)
    );
    CREATE TABLE IF NOT EXISTS upi_inbox_matches (
        id INTEGER PRIMARY KEY,
        shop_id INTEGER NOT NULL REFERENCES shops(id),
        inbox_id INTEGER NOT NULL,
        ledger_id INTEGER,
        bill_id INTEGER,
        CHECK ((ledger_id IS NULL) != (bill_id IS NULL)),
        FOREIGN KEY (shop_id, inbox_id) REFERENCES upi_inbox(shop_id, id),
        FOREIGN KEY (shop_id, ledger_id) REFERENCES ledger(shop_id, id),
        FOREIGN KEY (shop_id, bill_id) REFERENCES bills(shop_id, id),
        UNIQUE (shop_id, ledger_id),
        UNIQUE (shop_id, bill_id)
    );
    CREATE TABLE IF NOT EXISTS upi_inbox_phones (
        shop_id INTEGER NOT NULL REFERENCES shops(id),
        inbox_id INTEGER NOT NULL,
        phone TEXT NOT NULL,
        PRIMARY KEY (shop_id, inbox_id),
        FOREIGN KEY (shop_id, inbox_id) REFERENCES upi_inbox(shop_id, id)
    );
    CREATE TABLE IF NOT EXISTS upi_inbox_dates (
        shop_id INTEGER NOT NULL REFERENCES shops(id),
        inbox_id INTEGER NOT NULL,
        occurred_at TEXT NOT NULL,
        PRIMARY KEY (shop_id, inbox_id),
        FOREIGN KEY (shop_id, inbox_id) REFERENCES upi_inbox(shop_id, id)
    );
    CREATE INDEX IF NOT EXISTS upi_matches_inbox ON upi_inbox_matches(shop_id, inbox_id);
    CREATE TABLE IF NOT EXISTS upi_statements (
        id INTEGER PRIMARY KEY,
        shop_id INTEGER NOT NULL REFERENCES shops(id),
        digest TEXT NOT NULL,
        csv TEXT NOT NULL,
        created_at TEXT NOT NULL,
        UNIQUE (shop_id, digest)
    );
    CREATE TABLE IF NOT EXISTS upi_statement_inbox (
        shop_id INTEGER NOT NULL,
        entry_id TEXT NOT NULL,
        inbox_id INTEGER NOT NULL,
        PRIMARY KEY (shop_id, entry_id),
        UNIQUE (shop_id, inbox_id),
        FOREIGN KEY (shop_id, inbox_id) REFERENCES upi_inbox(shop_id, id)
    );
    CREATE TABLE IF NOT EXISTS upi_statement_requests (
        shop_id INTEGER NOT NULL REFERENCES shops(id),
        request_key TEXT NOT NULL,
        digest TEXT NOT NULL,
        PRIMARY KEY (shop_id, request_key),
        FOREIGN KEY (shop_id, digest) REFERENCES upi_statements(shop_id, digest)
    );
    CREATE TABLE IF NOT EXISTS upi_bulk_batches (
        id INTEGER PRIMARY KEY,
        shop_id INTEGER NOT NULL REFERENCES shops(id),
        digest TEXT NOT NULL,
        parsed TEXT NOT NULL,
        unread INTEGER NOT NULL,
        UNIQUE (shop_id, digest),
        UNIQUE (shop_id, id)
    );
    CREATE TABLE IF NOT EXISTS upi_bulk_receipts (
        shop_id INTEGER NOT NULL REFERENCES shops(id),
        batch_id INTEGER NOT NULL,
        inbox_id INTEGER NOT NULL,
        created_at TEXT NOT NULL,
        PRIMARY KEY (shop_id, batch_id, inbox_id),
        FOREIGN KEY (shop_id, batch_id) REFERENCES upi_bulk_batches(shop_id, id),
        FOREIGN KEY (shop_id, inbox_id) REFERENCES upi_inbox(shop_id, id)
    );
    CREATE TABLE IF NOT EXISTS upi_bulk_reversals (
        shop_id INTEGER NOT NULL REFERENCES shops(id),
        batch_id INTEGER NOT NULL,
        created_at TEXT NOT NULL,
        PRIMARY KEY (shop_id, batch_id),
        FOREIGN KEY (shop_id, batch_id) REFERENCES upi_bulk_batches(shop_id, id)
    );
    """ + upi_classification.SCHEMA

    def detect(self, u: Utterance) -> Parse | None:
        text = canonical(u.text)
        spoken = " ".join(u.text.casefold().strip(" .!।?").split()).replace("यू पी आई", "यूपीआई")
        words = [token.roman for token in u.words]
        op, extra = None, {"strong": True}
        if classification := _parse_classification(spoken):
            op = "classify"
            extra.update(classification)
        elif question := (_parse_receipt_question(spoken)
                          or _parse_receipt_question(u.normalized.casefold().strip(" .!।?"))):
            op = "claim"
            extra.update(question)
        elif spoken in _LATEST_RECEIPT:
            op = "latest"
        elif match := re.fullmatch(r"upi bulk choose ([0-9]{1,18}) ([0-9]{1,3}) ([0-9]{1,18})", spoken):
            op = "bulk_choose"
            extra.update(zip(("batch_id", "row_id", "customer_id"), map(int, match.groups())))
        elif match := re.fullmatch(r"upi bulk review ([0-9]{1,18})", spoken):
            op, extra["batch_id"] = "bulk", int(match[1])
        elif (re.fullmatch(r"(?:aaj|आज) (?:upi|यूपीआई)(?: (?:se|से))? (?:kitna aaya|kitne aaye|कितना आया|कितने आए)", spoken)
              or spoken in {"how much upi came in today", "how much did we receive via upi today", "today's upi total",
                            "how much upi today", "हाउ मच डिड वे रिसीव वा यूपीआई टुडे",
                            "upi aaj", "upi kitna aaya", "aaj ka upi",
                            "यूपीआई आज", "यूपीआई कितना आया", "आज का यूपीआई"}):
            op = "today"
        elif match := re.fullmatch(r"(?:(?:mera|मेरी|मेरा|my)\s+)?(?:upi|यूपीआई)\s+(?:id|आईडी|आई डी)\s+(.+?)(?:\s+(?:hai|है|rakho|रखो))?", spoken):
            op = "id"
            extra["vpa"] = re.sub(r"\s+(?:at the rate|at|ऐट|एट)\s+", "@", match[1], flags=re.I)
        elif (text in {"qr dikhao", "qr kod dikhao", "upi qr dikhao", "upi se lena hai"}
              or words == ["kyu", "ar", "dikhao"]
              or spoken in {"क्यूआर दिखाओ", "क्यू आर दिखाओ", "क्यूआर कोड दिखाओ", "क्यू आर कोड दिखाओ",
                            "यूपीआई क्यूआर दिखाओ", "यूपीआई से लेना है"}):
            op = "qr"
        elif text in {"upi se aa gaye", "upi se aa gae", "upi se mil gaye"} or spoken in {"यूपीआई से आ गए", "यूपीआई से मिल गए"}:
            op = "paid"
        elif text in {"upi milao", "upi reconcile"} or spoken == "यूपीआई मिलाओ":
            op = "reconcile"
        elif match := re.fullmatch(r"(?:(?:show (?:the )?|open (?:the )?)?upi inbox|(?:शो (?:द )?)?यूपीआई इनबॉक्स)(?: (\d{1,18}))?", spoken):
            op = "inbox"
            if match[1]:
                extra["inbox_id"] = int(match[1])
        elif re.fullmatch(r"यूपीआई चुन \d{1,18}", spoken):
            op = "choose"
        elif message := re.match(r"(?:upi message|(?:यूपीआई|यू पी आई) (?:मैसेज|संदेश))\s+", u.text, re.I):
            payment = parse_incoming_payment(u.text[message.end():])
            op = "incoming" if payment else "unreadable"
            if payment:
                extra["payment"] = asdict(payment)
        elif payment := parse_incoming_payment(u.text):
            op, extra["payment"] = "incoming", asdict(payment)
        return Parse(f"upi.{op}", 1, u.text, extra=extra) if op else None

    def handle(self, ctx: Ctx, p: Parse) -> Reply | None:
        from ..engine import Reply

        op = p.intent.partition(".")[2]
        if op == "classify":
            return self._review_classification(ctx, p.extra)
        if op == "bulk":
            return self._review_bulk(ctx, p.extra["batch_id"])
        if op == "bulk_choose":
            return self._choose_bulk_customer(ctx, p.extra["batch_id"], p.extra["row_id"], p.extra["customer_id"])
        if op in {"claim", "latest"}:
            return self._receipt_answer(ctx, p.extra if op == "claim" else None)
        if op == "today":
            today = daily_upi_totals(ctx, ctx.now().date())
            total = today["received_paise"]
            if not total:
                return Reply("Aaj ka koi UPI payment abhi likha nahi hai. Paise aaye hon to SMS UPI inbox mein daliye.",
                             "आज का कोई यूपीआई भुगतान अभी लिखा नहीं है। पैसे आए हों तो एसएमएस यूपीआई इनबॉक्स में डालिए।",
                             card={"type": "upi.today", **today})
            return Reply(f"Aaj UPI se {money(total)} aaye.", f"आज यूपीआई से {money_say(total)} आए।",
                         card={"type": "upi.today", **today})
        if op == "id":
            vpa = configured_vpa(p.extra["vpa"])
            if not vpa:
                return Reply("Apni UPI ID batayiye.", "अपनी यूपीआई आईडी बताइए।", "warn", status="failed")
            return ctx.shop.confirm({"feature": self.name, "op": "id", "vpa": vpa},
                                    f"UPI ID {vpa} rakhun?", f"यूपीआई आईडी {vpa.replace('@', ' ऐट ')} रखूँ?")
        if op == "qr":
            bill = _bill_snapshot(ctx)
            settings = shop_payment_details(ctx)
            if not bill or not bill["total_paise"]:
                return self._empty_bill()
            vpa = configured_vpa(settings["upi_id"])
            if not vpa:
                if settings["is_demo"]:
                    return Reply("Yeh demo QR hai. Isse paise nahi jaate.", "यह डेमो क्यूआर है। इससे पैसे नहीं जाते।",
                                 card={"type": "upi.qr", "upi_url": None, "svg_url": "/api/upi/demo-qr.svg",
                                       "amount_paise": bill["total_paise"], "demo": True})
                return Reply("Pehle apni UPI ID batayiye.", "पहले अपनी यूपीआई आईडी बताइए।", "warn", status="failed")
            total = bill["total_paise"]
            note = f"Bill {bill['id']}"
            uri = upi_pay_url(vpa, settings["upi_name"] or settings["name"], total, note)
            params = urlencode({"amount_paise": total, "note": note})
            return Reply(f"{money(total)} ka UPI QR.", f"{money_say(total)} का यूपीआई क्यूआर।",
                         card={"type": "upi.qr", "upi_url": uri, "svg_url": f"/api/upi/qr.svg?{params}",
                               "amount_paise": total},
                         actions=[{"label": "UPI se aa gaye", "send": "UPI se aa gaye"}])
        if op == "paid":
            return self._confirm_bill(ctx)
        if op == "incoming":
            return self._receive(ctx, p.extra["payment"])
        if op == "unreadable":
            return Reply("UPI mein aaye paise ka message daliye.", "यूपीआई में आए पैसे का मैसेज डालिए।", "warn", status="failed")
        if op == "inbox":
            if "inbox_id" in p.extra:
                entry = _inbox_entry(ctx, p.extra["inbox_id"])
                if entry is not None:
                    return self._offer_match(ctx, entry)
                return Reply("Yeh UPI message nahi mila.", "यह यूपीआई मैसेज नहीं मिला।", "warn", status="failed")
            state = self.state(ctx)
            text, say = ("UPI inbox yahan hai.", "यूपीआई इनबॉक्स यहाँ है।") if state["inbox"] else (
                "UPI inbox khali hai. Paise aane ka SMS ya app notification daliye.",
                "यूपीआई इनबॉक्स खाली है। पैसे आने का एसएमएस या ऐप नोटिफ़िकेशन डालिए।",
            )
            return Reply(text, say, card={"type": "upi.inbox", **state})
        if op == "reconcile":
            row = ctx.db.one("SELECT 1 FROM upi_statements WHERE shop_id = ? LIMIT 1", (ctx.shop_id,))
            if not row:
                return Reply("Pehle UPI statement ki CSV daliye.", "पहले यूपीआई स्टेटमेंट की सीएसवी डालिए।",
                             card={"type": "upi.inbox", "needs_statement": True, **self.state(ctx)})
            card = _reconciliation_card(ctx)
            count = len(card["matched"])
            return Reply(f"{count} UPI payment mil gaye.", f"{count} यूपीआई भुगतान मिल गए।", card=card)
        return None

    def _receipt_answer(self, ctx: Ctx, claim: dict | None) -> Reply:
        from ..engine import Reply

        now = ctx.now()
        start = now.replace(hour=0, minute=0, second=0, microsecond=0) if claim else _UPI_EPOCH
        rows = received_entries(ctx, start, now)
        names = {customer["id"]: customer["name"] for customer in ctx.shop.customers()}
        if claim:
            amount = claim["amount_paise"]
            rows = [row for row in rows if row["amount_paise"] == amount]
            if not rows:
                return Reply(f"Nahi mila. Aaj {money(amount)} ka koi UPI nahi aaya.",
                             f"नहीं मिला। आज {money_say(amount)} का कोई यूपीआई नहीं आया।")
        elif not rows:
            return Reply("Abhi koi UPI payment nahi mila.", "अभी कोई यूपीआई भुगतान नहीं मिला।")
        else:
            rows = [row for row in rows if row["created_at"] == rows[-1]["created_at"]]
        details = [_describe_receipt(row, now.date(), names) for row in rows]
        if len(rows) > 1:
            text, say = zip(*details)
            return Reply(f"{len(rows)} UPI payments mile. " + "; ".join(text) + ".",
                         f"{len(rows)} यूपीआई भुगतान मिले। " + "। ".join(say) + "।")
        text, say = details[0]
        if claim and (payer := claim["payer"]):
            recorded_payer = rows[0].get("payer") or names.get(rows[0]["customer_id"], "")
            if _spoken_name(recorded_payer) != _spoken_name(payer):
                return Reply(f"{text} aaya. {payer.title()} ke naam se pakka nahi hua.",
                             f"{say} आया। {payer.title()} के नाम से पक्का नहीं हुआ।")
        intro, intro_hi = ("Haan,", "हाँ,") if claim else ("Aakhri UPI:", "आख़िरी यूपीआई:")
        return Reply(f"{intro} {text} aaya.", f"{intro_hi} {say} आया।")

    def _empty_bill(self) -> Reply:
        from ..engine import Reply

        return Reply("Bill khali hai. Pehle saamaan boliye.", "बिल खाली है। पहले सामान बोलिए।", "warn", status="failed")

    def _review_classification(self, ctx: Ctx, proposal: dict) -> Reply:
        from ..engine import Reply

        inbox_id = proposal.get("inbox_id")
        if inbox_id is None:
            now = ctx.now()
            ref = proposal.get("select_reference")
            amount = proposal.get("select_amount_paise")
            payer = _spoken_name(proposal.get("select_payer", ""))
            start = _UPI_EPOCH if ref else now.replace(hour=0, minute=0, second=0, microsecond=0)
            selected = ref or amount is not None or payer
            pending = [row for row in received_entries(ctx, start, now)
                       if row["source"] in {"upi_inbox", "upi_statement"}
                       and (row["matched"] == "unassigned" or row["classification_id"])
                       and (selected or row["unclassified_paise"])
                       and (not ref or (row["reference"] or "").upper() == ref)
                       and (amount is None or row["amount_paise"] == amount)
                       and (not payer or _spoken_name(row.get("payer") or "") == payer)]
            if selected and not pending:
                return Reply("Is pehchaan ka UPI payment nahi mila. Rakam ya reference phir boliye.",
                             "इस पहचान का यूपीआई भुगतान नहीं मिला। रकम या रेफ़रेंस फिर बोलिए।", "warn", status="failed")
            if len(pending) != 1:
                return Reply("UPI payment ka number boliye, ya galla mein payment chuniye.",
                             "यूपीआई भुगतान का नंबर बोलिए, या गल्ले में भुगतान चुनिए।", "ask", status="asked",
                             actions=[{"label": f"{money(row['amount_paise'])} · {row['reference'] or row['id']}",
                                       "send": _classification_command(row["id"], proposal)} for row in pending])
            inbox_id = pending[0]["id"]
        row = _classifiable_receipt(ctx, inbox_id)
        if row is None:
            return Reply("Yeh UPI payment nahi mila ya khate ya bill se juda hai.",
                         "यह यूपीआई भुगतान नहीं मिला या खाते या बिल से जुड़ा है।", "warn", status="failed")
        amount = row["amount_paise"]
        kind = proposal["kind"]
        sale = amount if kind == "sale" else proposal.get("sale_paise", 0)
        old = amount if kind == "old_udhaar" else proposal.get("old_udhaar_paise", 0)
        owner = amount if kind == "owner" else 0
        if sale + old + owner != amount or (kind == "split" and not (sale > 0 and old > 0)):
            return Reply(f"Dono rakam milkar {money(amount)} honi chahiye.",
                         f"दोनों रकम मिलकर {money_say(amount)} होनी चाहिए।", "warn", status="failed")
        action = {"feature": self.name, "op": "classify", "inbox_id": inbox_id,
                  "classification_id": row["classification_id"], "sale_paise": sale, "old_udhaar_paise": old,
                  "owner_paise": owner}
        if old:
            return self._ask_classification_customer(ctx, action)
        return self._confirm_classification(ctx, row, action)

    def _ask_classification_customer(self, ctx: Ctx, action: dict, choices=(), suggested_name=None) -> Reply:
        old = action["old_udhaar_paise"]
        customers = ctx.shop.customers()
        options = [{"label": customer["name"], "send": f"UPI khata {customer['id']}"}
                   for customer in customers if customer["id"] in choices]
        text = f"{money(old)} purana udhaar. Kiska khata? Naam boliye."
        say = f"{money_say(old)} पुराना उधार। किसका खाता? नाम बोलिए।"
        if options:
            names = " ya ".join(option["label"] for option in options)
            names_hi = " या ".join(customer["name_hi"] for customer in customers if customer["id"] in choices)
            text, say = f"Kaun se khate mein: {names}?", f"कौन से खाते में: {names_hi}?"
        if suggested_name:
            label = f"Naya khata {suggested_name}"
            options.append({"label": label, "send": f"UPI {label}"})
            text += f" Ya {label}?"
            say += f" या नया खाता {suggested_name}?"
        reply = ctx.shop.ask(self.name, "classification_customer", text, say,
                             {"proposal": action, "choices": list(choices)}, options)
        reply.card = {"type": "upi.classification", **_classification_amounts(action)}
        return reply

    def _confirm_classification(self, ctx: Ctx, row: dict, action: dict) -> Reply:
        sale, old, owner = _classification_amounts(action).values()
        receipt_id = action["inbox_id"]
        number = str(receipt_id).removeprefix("statement:").replace(":", " ")
        label, label_hi = (f"UPI #{number}", f"यूपीआई {number}") if isinstance(receipt_id, int) else (
            f"Statement {number}", f"स्टेटमेंट {number}")
        today = datetime.fromisoformat(row["created_at"]).date() == ctx.now().date()
        sale_label, sale_say = ("aaj ki bikri", "आज की बिक्री") if today else ("us din ki bikri", "उस दिन की बिक्री")
        labels, spoken = [], []
        name = None
        if sale:
            labels.append(f"{money(sale)} {sale_label}")
            spoken.append(f"{money_say(sale)} {sale_say}")
        if owner:
            labels.append(f"{money(owner)} apna paisa, bikri nahi")
            spoken.append(f"{money_say(owner)} अपना पैसा, बिक्री नहीं")
        tail, tail_hi = "", ""
        if old:
            if draft := action.get("upi_customer_draft"):
                name = draft["name"]
                labels.append(f"{name} ka naya khata kholkar {money(old)} advance jama")
                spoken.append(f"{draft['name_hi']} का नया खाता खोलकर {money_say(old)} एडवांस जमा")
            else:
                customer = ctx.shop.customer(action["customer_id"])
                name = customer["name"]
                labels.append(f"{money(old)} purane udhaar mein jama")
                spoken.append(f"{money_say(old)} पुराने उधार में जमा")
                if row["ledger_id"] and row["customer_id"] == customer["id"]:
                    # The current posting will be reversed before this replacement.
                    advance = old - max(0, ctx.shop.balance(customer["id"]) + row["old_udhaar_paise"])
                    if advance > 0:
                        tail = f" {money(advance)} advance jama hoga."
                        tail_hi = f" {money_say(advance)} एडवांस जमा होगा।"
                else:
                    action = dict(action, ledger_review=[{"type": "payment", "customer_id": customer["id"], "amount_paise": old}])
        text = f"{label}: {' aur '.join(labels)} likhun?{tail}"
        say = f"{label_hi}: {' और '.join(spoken)} लिखूँ?{tail_hi}"
        card = {"type": "upi.classification", "receipt": row, "customer_name": name, **_classification_amounts(action)}
        if action.get("customer_id"):
            return ctx.shop.resolve_customer(Parse("name", 1, ""), dict(action, text=text, say=say, card=card,
                                                                        ledger_type="payment", amount_paise=old))
        return ctx.shop.confirm(action, text, say, card=card)

    def _bulk_plan(self, ctx: Ctx, batch_id: int) -> dict | None:
        batch = ctx.db.one("SELECT parsed, unread FROM upi_bulk_batches WHERE shop_id = ? AND id = ?", (ctx.shop_id, batch_id))
        if batch is None:
            return None
        plan = {"rows": [], "unread": batch["unread"], "duplicates": 0, "conflicts": 0, "total_paise": 0}
        payments = json.loads(batch["parsed"])
        if ctx.db.one("SELECT 1 FROM upi_bulk_receipts WHERE shop_id = ? AND batch_id = ?", (ctx.shop_id, batch_id)):
            plan["duplicates"] = len(payments)
            return plan

        by_reference = defaultdict(set)
        for payment in payments:
            if ref := payment["reference"]:
                by_reference[ref].add(payment["amount_paise"])
        seen = _known_bulk_refs(ctx)
        customers = ctx.shop.customers()
        names = {customer["id"]: customer["name"] for customer in customers}
        selected = ctx.db.get_kv(f"upi.bulk.choices.{batch_id}", {}, shop_id=ctx.shop_id)
        for row_id, payment in enumerate(payments, 1):
            ref = payment["reference"]
            existing = ctx.db.one("SELECT id, amount_paise FROM upi_inbox WHERE shop_id = ? AND reference = ?",
                                  (ctx.shop_id, ref)) if ref else None
            if ref and (len(by_reference[ref]) > 1 or (existing and existing["amount_paise"] != payment["amount_paise"])):
                plan["conflicts"] += 1
                continue
            if ref and (ref in seen or (existing and _completed_inbox(ctx, existing["id"]))):
                plan["duplicates"] += 1
                continue
            if ref:
                seen.add(ref)
            targets = find_payment_targets(IncomingPayment(**payment), customers, [])
            candidates = targets.customer_ids
            picked = selected.get(str(row_id))
            chosen = picked is not None and (picked in candidates or picked == 0 and bool(candidates))
            automatic = targets.exact_customer_ids[0] if len(targets.exact_customer_ids) == 1 else None
            cid = (picked or None) if chosen else automatic
            needs_choice = bool(candidates) and cid is None and not chosen
            choices = ([{"id": cid, "label": f"{names[cid]}?"} for cid in candidates]
                       + [{"id": 0, "label": "Sirf UPI mein"}]) if needs_choice else []
            plan["rows"].append({**payment, "customer_id": cid, "customer": names.get(cid),
                                 "ambiguous": len(candidates) > 1, "row_id": row_id, "needs_choice": needs_choice,
                                 "choices": choices, "inbox_id": existing["id"] if existing else None})
            if not needs_choice:
                plan["total_paise"] += payment["amount_paise"]
        return plan

    def _choose_bulk_customer(self, ctx: Ctx, batch_id: int, row_id: int, customer_id: int) -> Reply:
        plan = self._bulk_plan(ctx, batch_id)
        if plan and any(row["row_id"] == row_id and any(choice["id"] == customer_id for choice in row["choices"])
                        for row in plan["rows"]):
            key = f"upi.bulk.choices.{batch_id}"
            selected = ctx.db.get_kv(key, {}, shop_id=ctx.shop_id)
            ctx.db.set_kv(key, {**selected, str(row_id): customer_id}, shop_id=ctx.shop_id)
        return self._review_bulk(ctx, batch_id)

    def _review_bulk(self, ctx: Ctx, batch_id: int, plan: dict | None = None) -> Reply:
        from ..engine import Reply

        if plan is None:
            plan = self._bulk_plan(ctx, batch_id)
        if plan is None:
            return Reply("UPI messages nahi mile.", "यूपीआई मैसेज नहीं मिले।", "warn", status="failed")
        card = {"type": "upi.bulk", "batch_id": batch_id, **plan}
        if not plan["rows"]:
            deferred = ctx.db.one("SELECT id FROM upi_bulk_batches WHERE shop_id = ? AND digest = ?",
                                  (ctx.shop_id, f"deferred:{batch_id}"))
            if deferred:
                return self._review_bulk(ctx, deferred["id"])
            return Reply("Koi naya UPI payment nahi mila.", "कोई नया यूपीआई भुगतान नहीं मिला।", card=card)
        ready = [row for row in plan["rows"] if not row["needs_choice"]]
        count = len(ready)
        if not ready:
            return Reply("Pehle khata chuniye, ya sirf UPI mein rakhiye.",
                         "पहले खाता चुनिए, या सिर्फ़ यूपीआई में रखिए।", "ask", status="asked", card=card)
        total = plan["total_paise"]
        matched = sum(row["customer_id"] is not None for row in ready)
        next_text = f"{matched} khate mein. Sab likhun?" if matched else "Sirf UPI hisaab mein likhun?"
        next_say = f"{matched} खाते में। सब लिखूँ?" if matched else "सिर्फ़ यूपीआई हिसाब में लिखूँ?"
        days, days_hi = _bulk_days(ready)
        return ctx.shop.confirm({"feature": self.name, "op": "bulk", "batch_id": batch_id, "plan": plan},
                                f"{count} UPI payment, kul {money(total)}.{days} {next_text}",
                                f"{count} यूपीआई भुगतान, कुल {money_say(total)}।{days_hi} {next_say}", card=card)

    def _confirm_bulk(self, ctx: Ctx, batch_id: int, reviewed: dict) -> Reply:
        from ..engine import Reply

        plan = self._bulk_plan(ctx, batch_id)
        if plan != reviewed:
            return self._review_bulk(ctx, batch_id, plan)
        at = ctx.now()
        held = []
        for row in plan["rows"]:
            if row["needs_choice"]:
                held.append({key: row.get(key) for key in ("amount_paise", "payer", "vpa", "reference", "phone", "occurred_at")})
                continue
            inbox_id = row["inbox_id"] or _save_inbox(ctx, row, at)
            ctx.db.run("INSERT INTO upi_bulk_receipts (shop_id, batch_id, inbox_id, created_at) VALUES (?, ?, ?, ?)",
                       (ctx.shop_id, batch_id, inbox_id, iso(at)))
            if cid := row["customer_id"]:
                ledger_id = credit.record(ctx, cid, "payment", row["amount_paise"], "UPI inbox jama",
                                          at=at, pay_mode="upi", ref=row["reference"])
                self._link_match(ctx, inbox_id, ledger_id=ledger_id)
        ctx.shop.push_undo({"feature": self.name, "op": "bulk", "batch_id": batch_id, "label": "UPI payments"})
        total = plan["total_paise"]
        days, days_hi = _bulk_days([row for row in plan["rows"] if not row["needs_choice"]])
        if held:
            deferred_id = ctx.db.run("INSERT INTO upi_bulk_batches (shop_id, digest, parsed, unread) VALUES (?, ?, ?, 0)",
                                     (ctx.shop_id, f"deferred:{batch_id}", json.dumps(held)))
            remaining = self._review_bulk(ctx, deferred_id)
            return Reply(f"{money(total)} likh liye.{days} Baaki ke khate chuniye.",
                         f"{money_say(total)} लिख लिए।{days_hi} बाकी के खाते चुनिए।", card=remaining.card)
        return Reply(f"{money(total)} UPI ke likh liye.{days}", f"{money_say(total)} यूपीआई के लिख लिए।{days_hi}",
                     card={"type": "upi.today", **daily_upi_totals(ctx, at.date())})

    def _confirm_bill(self, ctx: Ctx, inbox_id: int | None = None, bill_id: str | None = None) -> Reply:
        bill = _bill_snapshot(ctx, bill_id)
        if not bill or not bill["total_paise"]:
            from ..engine import Reply

            return Reply("Band karne ke liye koi bill nahi hai. UPI payment ka SMS inbox mein daliye.",
                         "बंद करने के लिए कोई बिल नहीं है। यूपीआई भुगतान का एसएमएस इनबॉक्स में डालिए।",
                         "warn", status="failed", card={"type": "upi.inbox", "no_bill": True, **self.state(ctx)})
        total, label = bill["total_paise"], bill["label"]
        label_hi = ctx.shop.customer(bill["customer_id"])["name_hi"] if bill["customer_id"] else f"बिल {bill['id'][1:]}"
        day, day_hi = _receipt_day(_inbox_entry(ctx, inbox_id) or {}) if inbox_id else ("", "")
        return ctx.shop.confirm({"feature": self.name, "op": "bill", "bill": bill, "inbox_id": inbox_id},
                                f"{money(total)} UPI se aaye.{day} {label} band karun?",
                                f"{money_say(total)} यूपीआई से आए।{day_hi} {label_hi} बंद करूँ?")

    def _receive(self, ctx: Ctx, payment: dict) -> Reply:
        from ..engine import Reply

        args = (ctx.shop_id, payment["reference"])
        if payment["reference"]:
            prior = ctx.db.one("SELECT * FROM upi_inbox WHERE shop_id = ? AND reference = ?", args)
            if prior is not None:
                if prior["amount_paise"] != payment["amount_paise"]:
                    return Reply("Ek hi UPI reference ki do rakam mili. Message phir dekhiye.",
                                 "एक ही यूपीआई रेफरेंस की दो रकम मिलीं। मैसेज फिर देखिए।", "warn", status="failed")
                return self._offer_match(ctx, _inbox_entry(ctx, prior["id"]))
            if ctx.db.one("SELECT id FROM bill_payments WHERE shop_id = ? AND UPPER(ref) = ?", args):
                return Reply("Yeh UPI message pehle aa chuka hai.", "यह यूपीआई मैसेज पहले आ चुका है।")
        inbox_id = _save_inbox(ctx, payment, ctx.now())
        return self._offer_match(ctx, dict(payment, id=inbox_id))

    def _offer_match(self, ctx: Ctx, entry: dict) -> Reply:
        from ..engine import Reply

        inbox_id, amount = entry["id"], entry["amount_paise"]
        if _completed_inbox(ctx, inbox_id):
            return Reply("Yeh UPI payment pehle likh diya hai.", "यह यूपीआई भुगतान पहले लिख दिया है।")
        if inbox_id in upi_classification.active_classifications(ctx, ctx.now()):
            return Reply("Yeh payment galle ke hisaab mein baant diya hai. Badalna ho to galla kholiye.",
                         "यह भुगतान गल्ले के हिसाब में बाँट दिया है। बदलना हो तो गल्ला खोलिए।")
        _, open_bills = ctx.shop.open_bill_state()
        bills = {bill["id"]: bill for bill in open_bills}
        customers = ctx.shop.customers()
        targets = find_payment_targets(
            IncomingPayment(amount, entry["payer"], entry["vpa"], entry["reference"], entry.get("phone")), customers,
            [OpenBill(bill["id"], bill["total_paise"], bill["customer_id"]) for bill in bills.values()],
        )
        name = entry["payer"] or entry["vpa"]
        from_name = f" {name} se." if name else "."
        from_name_hi = f" {ctx.shop.customer(targets.exact_customer_ids[0])['name_hi']} से।" if len(targets.exact_customer_ids) == 1 else "।"
        text = f"{money(amount)} UPI se aaye{from_name}"
        say = f"{money_say(amount)} यूपीआई से आए{from_name_hi}"
        day, day_hi = _receipt_day(entry)
        text += day
        say += day_hi
        needs_choice = bool(targets.customer_ids) and not targets.exact_customer_ids
        options = [("customer", cid, f"{ctx.shop.customer(cid)['name']}?" if needs_choice
                    else f"{ctx.shop.customer(cid)['name']} ka khata") for cid in targets.customer_ids]
        for bid in targets.bill_ids:
            bill = bills[bid]
            label = f"{bill['label']} ka bill" if bill["customer_id"] else bill["label"]
            options.append(("bill", bid, label))
        if not options:
            return Reply(f"{text} UPI hisaab mein hai. Koi khata ya bill nahi mila.",
                         f"{say} यूपीआई हिसाब में है। कोई खाता या बिल नहीं मिला।",
                         card={"type": "upi.inbox", **self.state(ctx)})
        if len(options) == 1 and not needs_choice:
            return self._select(ctx, entry, options[0])
        actions = [{"label": label, "send": f"UPI chun {i}"} for i, (_, _, label) in enumerate(options, 1)]
        return ctx.shop.ask(self.name, "target", f"{text} Kahan jama karun?", f"{say} कहाँ जमा करूँ?",
                            {"inbox_id": inbox_id, "options": options}, actions)

    def _select(self, ctx: Ctx, entry: dict, option) -> Reply:
        kind, target, _ = option
        if kind == "bill":
            bill = _bill_snapshot(ctx, target)
            if bill is None or bill["total_paise"] != entry["amount_paise"]:
                return self._offer_match(ctx, entry)
            return self._confirm_bill(ctx, entry["id"], target)
        customer = ctx.shop.customer(target)
        amount = entry["amount_paise"]
        advance = amount - max(0, ctx.shop.balance(target))
        tail = f" {money(advance)} advance jama hoga." if advance > 0 else ""
        tail_hi = f" {money_say(advance)} एडवांस जमा होगा।" if advance > 0 else ""
        day, day_hi = _receipt_day(entry)
        return ctx.shop.confirm({"feature": self.name, "op": "payment", "inbox_id": entry["id"],
                                 "customer_id": target, "amount_paise": amount},
                                f"{money(amount)} UPI se aaye, {customer['name']} ke khaate mein jama karun?{day}{tail}",
                                f"{money_say(amount)} यूपीआई से आए, {customer['name_hi']} के खाते में जमा करूँ?{day_hi}{tail_hi}")

    def still_relevant(self, ctx: Ctx, pending: dict) -> bool:
        if pending.get("feature_kind") == "classification_customer":
            action = pending["data"]["proposal"]
        else:
            action = pending.get("action") or pending.get("data", {})
        inbox_id = action.get("inbox_id")
        if inbox_id is None:
            return True
        if action.get("op") == "classify":
            receipt = _classifiable_receipt(ctx, inbox_id)
            return bool(receipt and receipt["classification_id"] == action["classification_id"])
        return (_inbox_entry(ctx, inbox_id) is not None and not _completed_inbox(ctx, inbox_id)
                and inbox_id not in upi_classification.active_classifications(ctx, ctx.now()))

    def answer(self, ctx: Ctx, pending: dict, p: Parse) -> Reply | None:
        data = pending["data"]
        if pending["feature_kind"] == "classification_customer":
            action = data["proposal"]
            heard = p.transcript or p.heard
            customers = ctx.shop.customers()
            match = re.fullmatch(r"upi khata (\d{1,18})", canonical(heard))
            new = re.fullmatch(r"(?:(?:upi|यूपीआई) )?(?:naya khata|नया खाता) (.+)", heard.strip(), re.I)
            matcher = Matcher([], customers)
            ids, words = matcher.spoken_customer(new[1] if new else heard)
            if match and int(match[1]) in data["choices"]:
                ids = [int(match[1])]
            draft = None
            if len(ids) != 1:
                if not ids and not new and p.intent not in {"unknown", "empty", "confirm", "add_items"}:
                    return None
                if not ids and p.intent != "confirm" and 1 <= len(words) <= 3 and all(token.roman.isalpha() for token in words):
                    name, name_hi = pretty_name(words), " ".join(token.raw for token in words)
                    if not new and (suggestions := matcher.customer_suggestions(name_hi)):
                        return self._ask_classification_customer(ctx, action, suggestions, name)
                    draft = {"name": name, "name_hi": name_hi}
                else:
                    return self._ask_classification_customer(ctx, action, ids or data["choices"])
            row = _classifiable_receipt(ctx, action["inbox_id"])
            if row is None or row["classification_id"] != action["classification_id"]:
                from ..engine import Reply

                return Reply("Payment ka hisaab badal gaya. Dobara chuniye.",
                             "भुगतान का हिसाब बदल गया। दोबारा चुनिए।", "warn", status="failed")
            next_action = dict(action, upi_customer_draft=draft) if draft else dict(action, customer_id=ids[0])
            return self._confirm_classification(ctx, row, next_action)
        entry = _inbox_entry(ctx, data["inbox_id"])
        if not entry:
            return None
        heard = " ".join(p.heard.strip(" .!।?").split())
        choice = (re.fullmatch(r"(?:upi chun )?(\d+)", canonical(heard))
                  or re.fullmatch(r"(?:यूपीआई|यू पी आई) चुन (\d+)", heard))
        if choice and 1 <= int(choice[1]) <= len(data["options"]):
            return self._select(ctx, entry, data["options"][int(choice[1]) - 1])
        if p.customer and len(p.customer.ids) == 1:
            cid = p.customer.ids[0]
            customer = ctx.shop.customer(cid)
            if _exact_name(p.customer.name_raw) not in {_exact_name(customer["name"]), _exact_name(customer["name_hi"])}:
                return self._offer_match(ctx, entry)
            words = set(canonical(p.heard).split())
            matches = []
            for option in data["options"]:
                kind, target, _ = option
                if kind == "customer" and target == cid and not words.intersection({"bill", "bil"}):
                    matches.append(option)
                if kind == "bill" and not words.intersection({"khata", "khaate", "khate"}):
                    bill = _bill_snapshot(ctx, target)
                    if bill and bill["customer_id"] == cid:
                        matches.append(option)
            if len(matches) == 1:
                return self._select(ctx, entry, matches[0])
            if matches:
                return self._offer_match(ctx, entry)
        if choice or p.intent == "confirm":
            return self._offer_match(ctx, entry)
        return None

    def confirmed(self, ctx: Ctx, action: dict) -> Reply:
        from ..engine import Reply, bill_closed_card

        op = action["op"]
        if op == "bulk":
            return self._confirm_bulk(ctx, action["batch_id"], action["plan"])
        if op == "classify":
            with ctx.db.lock, ctx.db.transaction(savepoint=True):
                inbox_id = action["inbox_id"]
                row = _classifiable_receipt(ctx, inbox_id)
                if row is None or row["classification_id"] != action["classification_id"]:
                    return Reply("Payment ka hisaab badal gaya. Dobara chuniye.",
                                 "भुगतान का हिसाब बदल गया। दोबारा चुनिए।", "warn", status="failed")
                amounts = _classification_amounts(action)
                customer_id = action.get("customer_id")
                if amounts["old_udhaar_paise"] and customer_id is None:
                    if not (draft := action.get("upi_customer_draft")):
                        return self._ask_classification_customer(ctx, action)
                    existing, _ = Matcher([], ctx.shop.customers()).spoken_customer(draft["name_hi"])
                    if existing:
                        return self._ask_classification_customer(ctx, dict(action, upi_customer_draft=None), existing)
                    customer_id = credit.add_customer(ctx, draft["name"], draft["name_hi"])
                prior_payment = None
                if row["ledger_id"]:
                    credit.reverse(ctx, row["ledger_id"], "UPI hisaab badla")
                    prior_payment = {"event_id": row["classification_id"], "customer_id": row["customer_id"],
                                     "amount_paise": row["old_udhaar_paise"], "reference": row["reference"]}
                inbox_id = _classification_inbox_id(ctx, row)
                event_id = upi_classification.append_classification(ctx, inbox_id, **amounts)
                ledger_id = None
                if old := amounts["old_udhaar_paise"]:
                    ledger_id = upi_classification.post_payment(ctx, event_id, customer_id, old, row["reference"])
                ctx.shop.push_undo({"feature": self.name, "op": op, "id": event_id, "label": "UPI hisaab",
                                    "prior_payment": prior_payment})
                ctx.shop.emit("upi_classified", inbox_id=inbox_id, classification_id=event_id,
                              ledger_id=ledger_id, **amounts)
                return Reply("UPI ka hisaab likh liya.", "यूपीआई का हिसाब लिख लिया।")
        if op == "id":
            old = shop_payment_details(ctx)
            ctx.db.run("UPDATE shops SET upi_id = ?, upi_name = COALESCE(upi_name, name) WHERE id = ?",
                       (action["vpa"], ctx.shop_id))
            ctx.shop.push_undo({"feature": self.name, "label": "UPI ID", "upi_id": old["upi_id"], "upi_name": old["upi_name"]})
            return Reply("UPI ID rakh li.", "यूपीआई आईडी रख ली।")

        inbox_id = action.get("inbox_id")
        entry = _inbox_entry(ctx, inbox_id) if inbox_id is not None else None
        if inbox_id is not None and (entry is None or _completed_inbox(ctx, inbox_id)):
            return Reply("Yeh UPI payment dobara nahi likha.", "यह यूपीआई भुगतान दोबारा नहीं लिखा।", "warn", status="failed")
        if inbox_id is not None and inbox_id in upi_classification.active_classifications(ctx, ctx.now()):
            return Reply("Yeh UPI payment galle ke hisaab mein pehle se hai.",
                         "यह यूपीआई भुगतान गल्ले के हिसाब में पहले से है।", "warn", status="failed")
        if op == "bill":
            bill = action["bill"]
            if _bill_snapshot(ctx, bill["id"]) != bill or (entry and entry["amount_paise"] != bill["total_paise"]):
                return Reply("Bill badal gaya. UPI rakam phir dekhiye.", "बिल बदल गया। यूपीआई रकम फिर देखिए।",
                             "warn", status="failed")
            if inbox_id is None:
                return ctx.shop.close_confirmed_paid_bill("upi", bill["id"], bill["total_paise"])
            payment = {"mode": "upi", "amount_paise": bill["total_paise"], "ref": entry["reference"]}
            bill_id = ctx.shop.close_bill(bill["id"], payments=[payment])
            if inbox_id is not None:
                self._link_match(ctx, inbox_id, bill_id=bill_id)
            total = bill["total_paise"]
            day, day_hi = _receipt_day(entry)
            return Reply(f"{money(total)} ka bill band.{day}", f"{money_say(total)} का बिल बंद।{day_hi}",
                         highlight={"type": "today"}, card=bill_closed_card(bill_id, [payment]))

        cid = action["customer_id"]
        amount = entry["amount_paise"]
        ledger_id = ctx.shop.record_confirmed_payment(cid, amount, "upi", "Paise jama", ref=entry["reference"])
        self._link_match(ctx, inbox_id, ledger_id=ledger_id)
        day, day_hi = _receipt_day(entry)
        return Reply(f"{money(amount)} jama kar liye.{day}", f"{money_say(amount)} जमा कर लिए।{day_hi}",
                     highlight={"type": "customer", "id": cid})

    def _link_match(self, ctx: Ctx, inbox_id: int, *, ledger_id: int | None = None, bill_id: int | None = None) -> None:
        ctx.db.run("INSERT INTO upi_inbox_matches (shop_id, inbox_id, ledger_id, bill_id) VALUES (?, ?, ?, ?)",
                   (ctx.shop_id, inbox_id, ledger_id, bill_id))
        ctx.shop.emit("upi_matched", inbox_id=inbox_id, ledger_id=ledger_id, bill_id=bill_id)

    def undo(self, ctx: Ctx, entry: dict) -> Reply:
        from ..engine import Reply

        if entry.get("op") == "classify":
            with ctx.db.lock, ctx.db.transaction(savepoint=True):
                if upi_classification.reverse_classification(ctx, entry["id"]):
                    for posting in upi_classification.payment_postings(ctx):
                        if posting["classification_id"] == entry["id"]:
                            credit.reverse(ctx, posting["ledger_id"], "UPI hisaab undo")
                    if prior := entry.get("prior_payment"):
                        upi_classification.post_payment(ctx, **prior)
                    ctx.shop.emit("upi_classification_reversed", classification_id=entry["id"])
                    return Reply("UPI ka pichhla hisaab palat diya.", "यूपीआई का पिछला हिसाब पलट दिया।")
                return super().undo(ctx, entry)
        if entry.get("op") == "bulk":
            batch_id = entry["batch_id"]
            rows = ctx.db.q(
                "SELECT l.id FROM upi_bulk_receipts r"
                " JOIN upi_inbox_matches m ON m.shop_id = r.shop_id AND m.inbox_id = r.inbox_id"
                " JOIN ledger l ON l.shop_id = m.shop_id AND l.id = m.ledger_id"
                " WHERE r.shop_id = ? AND r.batch_id = ? AND l.reversed = 0", (ctx.shop_id, batch_id),
            )
            for row in rows:
                credit.reverse(ctx, row["id"], "UPI batch undo")
            ctx.db.run("INSERT INTO upi_bulk_reversals (shop_id, batch_id, created_at) VALUES (?, ?, ?)",
                       (ctx.shop_id, batch_id, iso(ctx.now())))
            return Reply("UPI payments ki list palat di.", "यूपीआई भुगतान की सूची पलट दी।")
        ctx.db.run("UPDATE shops SET upi_id = ?, upi_name = ? WHERE id = ?",
                   (entry["upi_id"], entry["upi_name"], ctx.shop_id))
        return Reply("Pehli UPI ID wapas rakh di.", "पहली यूपीआई आईडी वापस रख दी।")

    def state(self, ctx: Ctx) -> dict:
        rows = ctx.db.q("SELECT i.* FROM upi_inbox i WHERE i.shop_id = ? AND NOT EXISTS ("
                        " SELECT 1 FROM upi_statement_inbox s WHERE s.shop_id = i.shop_id AND s.inbox_id = i.id)"
                        " ORDER BY i.id DESC LIMIT 30", (ctx.shop_id,))
        settings = shop_payment_details(ctx)
        vpa = configured_vpa(settings["upi_id"])
        at = ctx.now()
        classified = upi_classification.active_classifications(ctx, at)
        matched = ({book.id for _, book in statement_reconciliation(ctx, cutoff=at).matched}
                   if rows and ctx.db.one("SELECT 1 FROM upi_statements WHERE shop_id = ? LIMIT 1", (ctx.shop_id,)) else set())
        return {"configured": bool(vpa), "upi_id": vpa,
                "payee": settings["upi_name"] or settings["name"],
                "demo": bool(settings["is_demo"] and not vpa),
                "today": daily_upi_totals(ctx, at.date()),
                "inbox": [dict(row, matched=_completed_inbox(ctx, row["id"]),
                               statement_match=f"upi_inbox:{row['id']}" in matched,
                               classification_id=classified.get(row["id"], {}).get("id")) for row in rows]}


FEATURE = UpiFeature()
