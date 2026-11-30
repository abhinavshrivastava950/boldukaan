from datetime import timedelta

from app.db import Database
from app.engine import Shop
from app.features.galla import sales_estimate
from app.features.upi import _parse_bulk, _stage_bulk, daily_upi_entries, daily_upi_totals, received_entries, upi_totals
from app.fmt import money


def review(shop, text, key=None):
    payments, unread = _parse_bulk(text)
    return _stage_bulk(shop, text, payments, unread, key)


def test_bulk_reads_back_once_credits_unique_matches_and_undoes_the_whole_list():
    shop = Shop(Database(":memory:"))
    ramesh = next(c["id"] for c in shop.customers() if c["name"] == "Ramesh Kumar")
    balance = shop.balance(ramesh)
    text = "\n".join([
        "You received ₹150.25 from Ramesh Kumar",
        "UPI Ref No: DEMO0011",
        "PhonePe: You received ₹150.25 from Ramesh Kumar. UTR: DEMO0011",
        "You received ₹30 from Sunil. UPI Ref: DEMO0012",
        "You received ₹20 from Demo Payer. UPI Ref: DEMO0013",
        "You received ₹10 from Ramesh Kumar. UPI Ref: DEMO0014",
        "You received ₹25 from Ramesh Kumar. UPI Ref: DEMO0014",
        "You received a collect request for ₹200",
    ])
    first = review(shop, text, "same-key")
    assert first["status"] == "asked" and first["card"]["type"] == "upi.bulk"
    assert first["card"]["duplicates"] == 1 and first["card"]["conflicts"] == 2 and first["card"]["unread"] == 1
    assert [row["customer_id"] for row in first["card"]["rows"]] == [ramesh, None, None]
    assert [row["ambiguous"] for row in first["card"]["rows"]] == [False, True, False]
    assert shop.balance(ramesh) == balance and not shop.db.q("SELECT 1 FROM upi_inbox")
    assert review(shop, "You received ₹300 from Demo Payer", "same-key") == first
    assert len(shop.db.q("SELECT id FROM upi_bulk_batches")) == 1
    second = shop.handle("haan", request_id="bulk-confirm")
    assert second["status"] == "done" and shop.balance(ramesh) == balance - 15025
    assert shop.handle("haan", request_id="bulk-confirm") == second
    summary = {"received_paise": 17025, "khata_paise": 15025, "unassigned_paise": 2000}
    assert second["state"]["features"]["upi"]["today"] == summary
    assert shop.handle("आज यूपीआई से कितना आया")["card"] == {"type": "upi.today", **summary}
    assert [row["reference"] for row in review(shop, text)["card"]["rows"]] == ["DEMO0012"]
    assert review(shop, "Paytm: You received ₹30 from Sunil. UPI Ref: DEMO0012")["card"]["rows"][0]["needs_choice"]
    assert shop.handle("galat ho gaya")["status"] == "done"
    assert shop.balance(ramesh) == balance
    assert daily_upi_totals(shop.ctx, shop.ctx.now().date())["received_paise"] == 0
    assert len(shop.db.q("SELECT inbox_id FROM upi_bulk_receipts")) == 2


def test_bulk_fuzzy_row_is_held_until_explicit_choice_then_confirmed():
    shop = Shop(Database(":memory:"))
    ramesh = next(c["id"] for c in shop.customers() if c["name"] == "Ramesh Kumar")
    before = shop.balance(ramesh)
    text = ("You received ₹14 from Ramesh Kumar. UPI Ref: DEMO2011\n"
            "You received ₹21 from Ramesh Kumaar. UPI Ref: DEMO2012")
    preview = review(shop, text)["card"]
    suggestion = preview["rows"][1]
    assert suggestion["needs_choice"] and suggestion["customer_id"] is None
    assert suggestion["choices"][0] == {"id": ramesh, "label": "Ramesh Kumar?"}
    assert preview["total_paise"] == 1400
    saved = shop.handle("haan")
    assert shop.balance(ramesh) == before - 1400
    assert not shop.db.one("SELECT id FROM upi_inbox WHERE reference = 'DEMO2012'")
    assert saved["card"]["rows"][0]["needs_choice"]
    shop.handle("haan")
    assert shop.balance(ramesh) == before - 1400

    card = saved["card"]
    item = card["rows"][0]
    response = shop.handle(f"UPI bulk choose {card['batch_id']} {item['row_id']} {ramesh}")
    assert response["status"] == "asked" and response["card"]["total_paise"] == 2100
    assert shop.balance(ramesh) == before - 1400
    assert shop.handle("haan")["status"] == "done"
    assert shop.balance(ramesh) == before - 3500
    shop.handle("galat ho gaya")
    assert shop.balance(ramesh) == before - 1400


def test_daily_total_keeps_existing_payments_and_confirmation_dates_separate():
    shop = Shop(Database(":memory:"))
    ramesh = next(c["id"] for c in shop.customers() if c["name"] == "Ramesh Kumar")
    shop.record_confirmed_payment(ramesh, 7500, "upi", "Demo", ref="DEMO0050")
    shop.handle("ek Maggi")
    bill = shop.open_bill_state()[0]
    shop.close_confirmed_paid_bill("upi", bill["id"], bill["total_paise"], "DEMO0051")
    text = ("You received ₹75 from Ramesh Kumar. UPI Ref: DEMO0050\n"
            f"You received ₹{bill['total_paise'] / 100} from Demo Payer. UPI Ref: DEMO0051\n"
            "You received ₹11 from Demo Payer. UPI Ref: DEMO0052")
    assert review(shop, text)["card"]["duplicates"] == 2
    shop.handle("haan")
    day = shop.ctx.now().date()
    assert daily_upi_totals(shop.ctx, day) == {
        "received_paise": 8600 + bill["total_paise"], "khata_paise": 7500, "unassigned_paise": 1100,
    }
    assert daily_upi_totals(shop.ctx, day - timedelta(days=1))["received_paise"] == 0


def test_bulk_rechecks_matches_after_review_and_allows_cancel():
    shop = Shop(Database(":memory:"))
    ramesh = next(c["id"] for c in shop.customers() if c["name"] == "Ramesh Kumar")
    text = "You received ₹150 from Ramesh Kumar. UPI Ref: DEMO0015\nYou received ₹20 from Demo Payer. UPI Ref: DEMO0016"
    assert review(shop, text)["status"] == "asked"
    shop.record_confirmed_payment(ramesh, 15000, "upi", "Demo", ref="DEMO0015")
    refreshed = shop.handle("haan")
    assert refreshed["status"] == "asked" and len(refreshed["card"]["rows"]) == 1
    shop.handle("nahi")
    assert not shop.db.q("SELECT * FROM upi_bulk_receipts")


def test_single_and_bulk_receipts_share_range_trace_and_galla_totals():
    shop = Shop(Database(":memory:"))
    ramesh = next(c["id"] for c in shop.customers() if c["name"] == "Ramesh Kumar")
    single = "You received ₹80. UPI Ref: DEMO0100"
    assert shop.handle(single)["status"] == "done"
    review_result = review(shop, single + "\nYou received ₹20 from Ramesh Kumar. UPI Ref: DEMO0101")
    assert review_result["card"]["duplicates"] == 1
    assert shop.handle("haan")["status"] == "done"
    shop.record_confirmed_payment(ramesh, 3000, "upi", "Demo", ref="DEMO0102")

    end = shop.ctx.now()
    start = end.replace(hour=0, minute=0, second=0, microsecond=0)
    entries = received_entries(shop.ctx, start, end)
    assert entries == daily_upi_entries(shop.ctx, start, end)
    assert len({entry["receipt_id"] for entry in entries}) == 3
    matches = {row["ref"]: row for row in entries}
    assert matches["DEMO0100"]["matched"] == "unassigned"
    assert matches["DEMO0101"]["source"] == "upi_inbox" and matches["DEMO0101"]["ledger_id"]
    assert matches["DEMO0102"]["source"] == "ledger" and matches["DEMO0102"]["ledger_id"]
    expected = {"received_paise": 13000, "khata_paise": 5000, "unassigned_paise": 8000}
    assert upi_totals(shop.ctx, start, end) == shop.state()["features"]["upi"]["today"] == expected
    estimate = sales_estimate(shop.db, shop.shop_id, end)
    assert estimate["lines"]["upi_received"]["entries"] == entries
    assert estimate["lines"]["upi_received"]["amount_paise"] == expected["received_paise"]
    assert estimate["upi_paise"] == 0
    assert estimate["unclassified_upi_paise"] == 8000


def test_spoken_gross_matches_home_and_galla_without_recounting_a_linked_bill():
    shop = Shop(Database(":memory:"))
    shop.handle("ek Maggi")
    linked = shop.open_bill_state()[0]["total_paise"]
    notice = f"You received INR {linked // 100}.{linked % 100:02}. UPI Ref SYNC1234"
    assert shop.handle(notice)["status"] == "asked"
    assert shop.handle("haan")["status"] == "done"

    shop.handle("do Maggi")
    counter = shop.open_bill_state()[0]["total_paise"]
    assert shop.handle("UPI se aa gaye")["status"] == "asked"
    assert shop.handle("haan")["status"] == "done"
    assert shop.handle("You received Rs 151. UPI Ref SYNC1510")["status"] == "done"

    gross = linked + counter + 15100
    reply = shop.handle("aaj UPI kitna aaya", "voice")
    assert reply["reply"]["text"] == f"Aaj UPI se {money(gross)} aaye."
    assert reply["card"]["received_paise"] == gross
    assert reply["state"]["today"]["upi_received_paise"] == gross
    features = reply["state"]["features"]
    assert features["upi"]["today"]["received_paise"] == gross
    receipts = features["galla"]["sales_estimate"]["lines"]["upi_received"]
    assert receipts["amount_paise"] == gross
    assert len(receipts["entries"]) == 3
    assert sum(row["reference"] == "SYNC1234" for row in receipts["entries"]) == 1
