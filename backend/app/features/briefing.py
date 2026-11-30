"""The shop's spoken morning briefing."""

from dataclasses import replace
from datetime import datetime, timedelta

from . import Feature
from .close_today import latest_close
from .galla import count_message, day_start, drawer_report
from .upi import received_entries
from .. import fmt
from ..db import IST
from ..services import credit, inventory
from ..services.write_review import OVERDUE_DAYS, oldest_due_days


_SPOKEN_LIMIT = 2
_TRIGGERS = {
    "aaj ka hisaab shuru", "subah ki report", "aaj kya karna hai",
    "आज का हिसाब शुरू", "सुबह की रिपोर्ट", "आज क्या करना है",
    "morning briefing", "morning report", "show my morning briefing",
}


def _overdue(ctx, at):
    dues = []
    for customer in credit.customer_rows(ctx):
        if customer["balance_paise"] <= 0:
            continue
        age = oldest_due_days(ctx, customer["id"], at)
        if age > OVERDUE_DAYS:
            dues.append({**customer, "age_days": age})
    return sorted(dues, key=lambda row: (-row["age_days"], -row["balance_paise"], row["id"]))


def _yesterday(ctx, at):
    end = day_start(at) - timedelta(seconds=1)
    day = end.date().isoformat()
    record = latest_close(ctx.db, ctx.shop_id, day)
    count = drawer_report(ctx.db, ctx.shop_id, end)["latest_count"]
    saved = record and record["kind"] in {"close", "correction"}
    return {
        "date": day,
        "status": "saved" if saved else "counted" if count else "missing",
        "estimated_paid_sales_paise": record["evidence"]["estimated_paid_sales_paise"] if saved else None,
        "difference_paise": count["difference_paise"] if count else None,
    }


def _speak_dues(dues):
    if not dues:
        return "Koi purana udhaar baaki nahi.", "कोई पुराना उधार बाकी नहीं।"
    lines, spoken = [], []
    for row in dues[:_SPOKEN_LIMIT]:
        age, due = row["age_days"], row["balance_paise"]
        lines.append(f"{row['name']} {fmt.money(due)} (sabse purana {age} din)")
        spoken.append(f"{row['name_hi'] or row['name']}, {fmt.money_say(due)}, सबसे पुराना {age} दिन")
    if other := len(dues) - len(lines):
        lines.append(f"{other} aur")
        spoken.append(f"{other} और")
    return "Purana udhaar " + ", ".join(lines) + ".", "पुराना उधार। " + "। ".join(spoken) + "।"


def _speak_stock(stock):
    if not stock:
        return "Stock kam nahi hai.", "स्टॉक कम नहीं है।"
    names = ", ".join(row["name"] for row in stock[:_SPOKEN_LIMIT])
    other = max(0, len(stock) - _SPOKEN_LIMIT)
    return (f"Stock kam: {names}" + (f" aur {other}." if other else "."),
            f"स्टॉक कम है। {names}" + (f" और {other}।" if other else "।"))


def _speak_yesterday(yesterday):
    if yesterday["status"] == "missing":
        return "Kal ka close darj nahi hai.", "कल का हिसाब दर्ज नहीं है।"
    paid = yesterday["estimated_paid_sales_paise"]
    difference = yesterday["difference_paise"]
    if paid is not None:
        return (f"Kal ki andaazi paid bikri {fmt.money(paid)}.",
                f"कल की अंदाज़ी भुगतान वाली बिक्री {fmt.money_say(paid)}।")
    if difference is not None:
        text, say = count_message(difference)
        return f"Kal ka galla: {text}", f"कल का गल्ला। {say}"
    return "Kal ka close darj hai.", "कल का हिसाब दर्ज है।"


class BriefingFeature(Feature):
    name = "briefing"
    priority = 25

    def detect(self, u):
        heard = " ".join(u.text.casefold().strip(" ?!.,।").split())
        if heard in _TRIGGERS:
            return replace(u.core, intent="briefing.morning", confidence=1, extra={"strong": True})
        return None

    def handle(self, ctx, p):
        from ..engine import Reply

        at = ctx.now()
        dues = _overdue(ctx, at)
        stock = inventory.low_stock(ctx)
        pending = [row["unclassified_paise"] for row in received_entries(
            ctx, datetime(1970, 1, 1, tzinfo=IST), at
        ) if row["unclassified_paise"] > 0]
        yesterday = _yesterday(ctx, at)
        amount = sum(pending)
        upi = (f"{len(pending)} UPI entries, {fmt.money(amount)} ka hisaab baaki.",
               f"{len(pending)} यूपीआई एंट्री, {fmt.money_say(amount)} का हिसाब बाकी।") if amount else (
                   "Koi UPI entry hisaab ke liye baaki nahi.", "कोई यूपीआई एंट्री हिसाब के लिए बाकी नहीं।")
        lines = [_speak_dues(dues), _speak_stock(stock), upi, _speak_yesterday(yesterday)]
        text, say = (" ".join(parts) for parts in zip(*lines))
        return Reply(text, say, card={
            "type": "briefing.morning", "overdue_dues": dues, "low_stock": stock,
            "unclassified_upi": {"count": len(pending), "amount_paise": amount},
            "yesterday_close": yesterday,
        })


FEATURE = BriefingFeature()
