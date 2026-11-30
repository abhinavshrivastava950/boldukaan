"""Review the decisions that carried over from yesterday's close."""

import re
from dataclasses import replace
from datetime import timedelta

from . import Feature
from . import close_today, galla, supplier
from .. import fmt
from ..lang.parse import Parse


TRIGGERS = {
    "kal ka baaki kaam", "kal ke faisle baaki", "pending kya hai",
    "what is pending from yesterday", "yesterday's pending decisions",
    "कल का बाकी काम", "कल के फैसले बाकी", "पेंडिंग क्या है",
}


def yesterday_followup(ctx):
    at = ctx.now()
    day = (galla.day_start(at).date() - timedelta(days=1)).isoformat()
    record = close_today.latest_close(ctx.db, ctx.shop_id, day)
    if not record or record["kind"] == "draft":
        return None
    card = galla.close_card(ctx, record)
    original = card["original"] or card
    saved = record["evidence"]
    update = galla.close_update(ctx, card, at)
    live = update["evidence"] if update else saved
    pending_receipts = {row["receipt_id"] for row in original["evidence"]["receipts"]
                        if row["unclassified_paise"] > 0}
    receipts = [row for row in live["receipts"]
                if row["receipt_id"] in pending_receipts and row["unclassified_paise"] > 0]
    issues = [issue for issue in supplier.list_issues(ctx, open_only=True)
              if issue["created_at"] <= original["created_at"] and issue["created_at"][:10] <= day]
    before = original["evidence"]["estimated_paid_sales_paise"]
    after = live["estimated_paid_sales_paise"]
    return {
        "type": "morning_followup.yesterday", "business_date": day,
        "original_close_id": original["id"], "latest_close_id": record["id"],
        "before_paise": before, "after_paise": after,
        "close_update_available": update is not None,
        "receipts": receipts, "supplier_issues": issues,
    }


class MorningFollowupFeature(Feature):
    name = "morning_followup"
    priority = 24

    def detect(self, u):
        heard = " ".join(u.text.casefold().strip(" ?!.,।").split())
        if heard in TRIGGERS:
            return replace(u.core, intent="morning_followup.yesterday", confidence=1, extra={"strong": True})
        match = re.fullmatch(r"yesterday supplier (received|remind) ([1-9][0-9]{0,17})", heard)
        if match:
            return Parse("morning_followup.supplier", 1, u.text, extra={
                "strong": True, "op": match[1], "issue_id": int(match[2]),
            })
        return None

    def state(self, ctx):
        return yesterday_followup(ctx)

    def handle(self, ctx, p):
        from ..engine import Reply

        card = yesterday_followup(ctx)
        if not card:
            return Reply("Kal ka close abhi darj nahi hai.", "कल का हिसाब अभी दर्ज नहीं है।")
        if p.intent == "morning_followup.supplier":
            issue = next((issue for issue in card["supplier_issues"] if issue["id"] == p.extra["issue_id"]), None)
            if not issue:
                return Reply("Yeh supplier note ab baaki nahi hai.", "यह सप्लायर नोट अब बाकी नहीं है।")
            if p.extra["op"] == "remind":
                link = supplier.follow_up(ctx, [issue])
                ctx.shop.emit("supplier_followed_up", issue_id=issue["id"],
                              supplier_id=issue["supplier_id"], channel="whatsapp")
                return Reply("WhatsApp draft taiyar hai.", "व्हाट्सऐप ड्राफ़्ट तैयार है।", link=link)
            return supplier.handle(ctx, Parse("supplier.replacement", 1, p.heard, extra={
                "supplier_id": issue["supplier_id"], "issue_id": issue["id"],
                "qty": issue["pending_qty"], "unit": issue["unit"],
            }))
        balances = [row for row in galla.FEATURE.state(ctx).get("pending_balances", ())
                    if row["close_date"] == card["business_date"]]
        card["pending_balances"] = balances
        count = len(card["receipts"]) + len(card["supplier_issues"]) + len(balances)
        text = f"Kal ke faisle baaki · {count}." if count else "Kal ke saare faisle ho gaye."
        say = f"कल के {count} फैसले बाकी हैं।" if count else "कल के सारे फैसले हो गए।"
        upi_paise = sum(row["unclassified_paise"] for row in card["receipts"])
        if upi_paise:
            text += f" {fmt.money(upi_paise)} UPI ka hisaab baaki."
            say += f" {fmt.money_say(upi_paise)} यूपीआई का हिसाब बाकी है।"
        for row in balances:
            name = row["customer_name"]
            text += f" {name} ne {fmt.money(row['collected_paise'])} jama kiye. Purana baaki batayein."
            say += f" {name} ने {fmt.money_say(row['collected_paise'])} जमा किए। पुराना बाकी बताइए।"
        for issue in card["supplier_issues"]:
            qty = f"{issue['pending_qty']:g}"
            text += f" {issue['supplier_name']} se {qty} {issue['unit']} {issue['item']} baaki."
            name_hi = issue["supplier_name_hi"] or issue["supplier_name"]
            qty_hi = fmt.qty_say(issue["pending_qty"], issue["unit"])
            say += f" {name_hi} से {qty_hi} {issue['item']} बाकी।"
        before, after = card["before_paise"], card["after_paise"]
        if before is not None and after is not None and before != after:
            text += f" Kal ka close: {fmt.money(before)} → {fmt.money(after)}."
            say += f" कल का हिसाब {fmt.money_say(before)} से {fmt.money_say(after)} हुआ।"
        return Reply(text, say, card=card)


FEATURE = MorningFollowupFeature()
