"""Live counter totals and dashboard records."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..db import iso
from . import credit, inventory, sales

if TYPE_CHECKING:
    from ..features import Ctx


def today(ctx: Ctx) -> dict:
    start = iso(ctx.now().replace(hour=0, minute=0, second=0, microsecond=0))
    sold = sales.summary(ctx, start)
    payments = sold["payments_paise"]
    return {"sales_total_paise": sold["sales_total_paise"], "cash_total_paise": payments["cash"],
            "upi_total_paise": payments["upi"],
            "bills_count": sold["bills_count"],
            **{f"{key}_paise": value for key, value in credit.period_totals(ctx, start).items()}}


def activity(ctx: Ctx) -> list[dict]:
    return [dict(row) for row in ctx.db.q(
        "SELECT id, created_at AS at, heard, source, language, intent, confidence, reply, status"
        " FROM voice_commands WHERE shop_id = ? ORDER BY id DESC LIMIT 15", (ctx.shop_id,))]


def dashboard(ctx: Ctx, *, khata_unlocked: bool) -> dict:
    totals = today(ctx)
    count = ctx.db.one("SELECT COUNT(*) FROM products WHERE shop_id = ? AND archived = 0", (ctx.shop_id,))[0]
    result = {"today": totals, "product_count": count, "low_stock": inventory.low_stock(ctx),
              "khata_locked": not khata_unlocked}
    if khata_unlocked:
        outstanding = sum(max(0, row["balance_paise"]) for row in credit.customer_rows(ctx))
        result.update(total_outstanding_paise=outstanding, recent_activity=activity(ctx))
    else:
        totals.pop("udhaar_given_paise")
        totals.pop("collected_paise")
    return result
