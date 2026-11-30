"""Private accountant CSVs for the selected shop."""

import csv
from datetime import datetime
from io import StringIO
import re
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Response

from . import Feature
from .close_today import latest_close
from .upi import received_entries
from ..api_context import require_khata
from ..db import IST, iso
from ..engine import Reply, Shop
from ..lang.parse import Parse
from ..services import credit, sales


router = APIRouter()
ExportKind = Literal["khata", "ledger", "sales", "upi", "closes"]
_FILES = {"khata": "Khata", "ledger": "Ledger", "sales": "Bikri", "upi": "UPI", "closes": "Saved closes"}
_START = datetime(2000, 1, 1, tzinfo=IST)


def _rupees(paise: int | None) -> str:
    if paise is None:
        return ""
    whole, change = divmod(abs(paise), 100)
    return f"{'-' if paise < 0 else ''}{whole}.{change:02d}"


def _ist(value: str | None) -> str:
    if not value:
        return ""
    timestamp = datetime.fromisoformat(value)
    return iso(timestamp if timestamp.tzinfo else timestamp.replace(tzinfo=IST))


def _text(value: str | None) -> str:
    value = value or ""
    # Text supplied by an owner or bank must stay text when opened in a spreadsheet.
    return "'" + value if value.startswith(("\t", "\r", "\n")) or value.lstrip().startswith(("=", "+", "-", "@")) else value


def _khata(ctx):
    yield ("customer_id", "name", "name_hi", "balance_inr", "last_activity_ist")
    for row in credit.customer_rows(ctx):
        yield (row["id"], _text(row["name"]), _text(row["name_hi"]), _rupees(row["balance_paise"]), _ist(row["last_activity"]))


def _ledger(ctx):
    yield ("entry_id", "customer_id", "customer", "entry_type", "mode", "amount_inr", "change_inr", "reference",
           "bill_id", "note", "reverses_id", "reversed", "created_at_ist")
    rows = ctx.db.q("""SELECT l.*, c.name FROM ledger l JOIN customers c ON c.shop_id = l.shop_id AND c.id = l.customer_id
        WHERE l.shop_id = ? ORDER BY l.created_at, l.id""", (ctx.shop_id,))
    for row in rows:
        yield (row["id"], row["customer_id"], _text(row["name"]), row["type"], row["pay_mode"],
               _rupees(row["amount_paise"]), _rupees(row["delta_paise"]), _text(row["ref"]), row["bill_id"],
               _text(row["note"]), row["reverses_id"], row["reversed"], _ist(row["created_at"]))


def _receipts(ctx):
    return received_entries(ctx, _START, ctx.now())


def _sales(ctx):
    yield ("source", "record_id", "bill_id", "created_at_ist", "total_inr", "cash_inr", "upi_inr", "udhaar_inr", "reference")
    rows = ctx.db.q("""SELECT b.id, b.created_at, b.total_paise,
            SUM(CASE WHEN p.mode = 'cash' THEN p.amount_paise ELSE 0 END) AS cash,
            SUM(CASE WHEN p.mode = 'upi' THEN p.amount_paise ELSE 0 END) AS upi,
            SUM(CASE WHEN p.mode = 'udhaar' THEN p.amount_paise ELSE 0 END) AS udhaar
        FROM bills b LEFT JOIN bill_payments p ON p.shop_id = b.shop_id AND p.bill_id = b.id
        WHERE b.shop_id = ? AND b.status = 'closed' GROUP BY b.id ORDER BY b.created_at, b.id""", (ctx.shop_id,))
    for row in rows:
        yield ("bill", row["id"], row["id"], _ist(row["created_at"]), _rupees(row["total_paise"]),
               _rupees(row["cash"]), _rupees(row["upi"]), _rupees(row["udhaar"]), "")
    for row in sales.payment_entries(ctx.db, ctx.shop_id, _START, ctx.now()):
        if "return_id" in row:
            amount = _rupees(row["amount_paise"])
            yield ("return", row["return_id"], row["bill_id"], _ist(row["created_at"]), amount,
                   amount if row["mode"] == "cash" else "0.00", "0.00", amount if row["mode"] == "udhaar" else "0.00", "")
    for row in _receipts(ctx):
        if row["classification_id"] and row["sale_paise"]:
            amount = _rupees(row["sale_paise"])
            yield ("upi_sale", row["receipt_id"], "", _ist(row["created_at"]), amount, "0.00", amount, "0.00", _text(row["reference"]))


def _upi(ctx):
    yield ("receipt_id", "created_at_ist", "reference", "payer", "amount_inr", "sale_inr", "old_udhaar_inr", "owner_inr",
           "unclassified_inr", "bill_id", "ledger_id", "classification_id")
    for row in _receipts(ctx):
        yield (row["receipt_id"], _ist(row["created_at"]), _text(row["reference"]), _text(row.get("payer")),
               _rupees(row["amount_paise"]), _rupees(row["sale_paise"]), _rupees(row["old_udhaar_paise"]),
               _rupees(row["owner_paise"]), _rupees(row["unclassified_paise"]), row["bill_id"], row["ledger_id"],
               row["classification_id"])


def _closes(ctx):
    yield ("business_date_ist", "close_id", "version", "saved_at_ist", "estimated_paid_sales_inr", "estimated_cash_inr",
           "upi_sale_inr", "upi_old_udhaar_inr", "upi_owner_inr", "upi_unclassified_inr", "udhaar_given_inr", "shortfall_inr")
    days = ctx.db.q("SELECT DISTINCT business_date FROM galla_close_records WHERE shop_id = ? ORDER BY business_date",
                    (ctx.shop_id,))
    fields = ("estimated_paid_sales_paise", "cash_paise", "sale_paise", "old_udhaar_paise", "owner_paise",
              "unclassified_paise", "udhaar_given_paise", "shortfall_paise")
    for day in days:
        record = latest_close(ctx.db, ctx.shop_id, day["business_date"])
        if record and record["kind"] in {"close", "correction"}:
            yield (record["business_date"], record["id"], record["kind"], _ist(record["created_at"]),
                   *(_rupees(record["evidence"].get(field)) for field in fields))


_ROWS = {"khata": _khata, "ledger": _ledger, "sales": _sales, "upi": _upi, "closes": _closes}


@router.get("/{kind}.csv", response_class=Response)
def download(kind: ExportKind, shop: Annotated[Shop, Depends(require_khata)]) -> Response:
    data = StringIO(newline="")
    data.write("\ufeff")
    with shop.db.lock, shop.db.transaction():
        csv.writer(data).writerows(_ROWS[kind](shop.ctx))
    return Response(data.getvalue(), media_type="text/csv", headers={
        "Content-Disposition": f'attachment; filename="boldukaan-{kind}.csv"',
        "Cache-Control": "no-store",
    })


class HisaabExport(Feature):
    name = "export"
    router = router
    priority = 20

    def detect(self, u):
        if re.fullmatch(r"(?:hisaab|hisab) ki file do|export karo|accountant ko bhejna hai|"
                        r"हिसाब की (?:फ़ाइल|फाइल) दो|एक्सपोर्ट करो|अकाउंटेंट को भेजना है|export accounts|download accounts",
                        u.text.strip(" .!?।"), re.I):
            return Parse("export.open", 1, u.text, extra={"strong": True})
        return None

    def handle(self, ctx, p):
        links = [{"label": label, "url": f"/api/export/{kind}.csv"} for kind, label in _FILES.items()]
        return Reply("Hisaab ki CSV files yahan hain. Jo chahiye download karein.",
                     "हिसाब की सीएसवी फ़ाइलें यहाँ हैं। जो चाहिए डाउनलोड करें।",
                     card={"type": "export.links", "links": links})


FEATURE = HisaabExport()
