from contextlib import closing
from datetime import datetime, timedelta

import pytest

from app import features
from app.db import Database, IST, iso
from app.engine import Shop
from app.features import close_today, galla
from app.services import credit, shops


NOW = datetime(2026, 11, 30, 19, tzinfo=IST)


@pytest.fixture
def shop():
    db = Database(":memory:")
    with closing(db.conn):
        yield Shop(db, shops.create(db, "Close test", "Demo owner"))


def test_close_draft_and_next_day_correction_preserve_original_evidence(shop):
    db, shop_id = shop.db, shop.shop_id
    day = NOW.date().isoformat()
    tomorrow = NOW + timedelta(days=1)
    draft = close_today.append_close(db, shop_id, NOW, day, "draft", {"missing": ["opening"]})
    original = {"paid_sales_paise": 416000, "unassigned_paise": 15000}
    close_id = close_today.append_close(db, shop_id, NOW, day, "close", original, previous=draft)
    revised = {"paid_sales_paise": 431000, "unassigned_paise": 0}
    revision = close_today.append_close(db, shop_id, tomorrow, day, "correction", revised, previous=close_id)

    history = close_today.close_history(db, shop_id, revision)
    assert [row["kind"] for row in history] == ["draft", "close", "correction"]
    assert [row["evidence"] for row in history] == [{"missing": ["opening"]}, original, revised]
    assert close_today.latest_close(db, shop_id, day)["id"] == revision
    assert close_today.latest_close(db, shop_id, tomorrow.date().isoformat()) is None
    assert close_today.close_history(db, shop_id + 1, revision) == []
    with pytest.raises(ValueError, match="after review"):
        close_today.append_close(db, shop_id, tomorrow, day, "correction", revised, previous=close_id)
    close_today.append_close(db, shop_id, tomorrow, day, "reversal", {}, previous=revision)
    assert close_today.latest_close(db, shop_id, day) is None
    assert close_today.close_history(db, shop_id, close_id)[1]["evidence"] == original


def test_owner_cash_and_supplier_refund_enter_drawer_without_becoming_sales(shop):
    db, shop_id = shop.db, shop.shop_id
    galla.register_cash(db, shop_id, NOW, "opening", 50000)
    owner = close_today.add_cash(db, shop_id, NOW, "owner_cash", 30000, "Owner top-up")
    refund = close_today.add_cash(db, shop_id, NOW, "supplier_refund", 5000, "Cash refund")
    with pytest.raises(ValueError, match="Invalid cash"):
        close_today.add_cash(db, shop_id, NOW, "owner_cash", -1)
    galla.register_cash(db, shop_id, NOW, "count", 185000)
    report = galla.drawer_report(db, shop_id, NOW)
    estimate = galla.sales_estimate(db, shop_id, NOW, drawer=report)
    assert report["expected_paise"] == 85000
    assert estimate["cash_paise"] == 100000
    assert estimate["lines"]["owner_cash"]["entries"][0]["id"] == owner
    assert estimate["lines"]["supplier_refund"]["entries"][0]["id"] == refund
    assert close_today.reverse_added_cash(db, shop_id, owner, NOW)
    assert close_today.reverse_added_cash(db, shop_id, owner, NOW) is None
    assert galla.drawer_report(db, shop_id, NOW)["expected_paise"] == 55000
    assert galla.sales_estimate(db, shop_id, NOW)["cash_paise"] == 100000


def receive(shop, amount, reference):
    assert shop.handle(f"You received ₹{amount}. UPI Ref: {reference}")["status"] == "done"
    return shop.db.one("SELECT id FROM upi_inbox WHERE shop_id = ? AND reference = ?",
                       (shop.shop_id, reference))["id"]


def approve(shop, result):
    assert result["status"] == "asked"
    confirmed = shop.handle("haan", pending_id=result["actions"][0].get("pending_id"))
    assert confirmed["status"] == "done"
    return confirmed


def test_no_bill_close_keeps_unassigned_upi_out_and_preserves_a_statement_correction(shop, monkeypatch):
    monkeypatch.setattr(features, "now", lambda: NOW)
    ramesh = credit.add_customer(shop.ctx, "Ramesh Kumar", "रमेश कुमार")
    credit.record(shop.ctx, ramesh, "credit", 50000, "Purana udhaar", at=NOW - timedelta(days=1))
    credit.record(shop.ctx, ramesh, "credit", 5000, "Aaj ka udhaar", at=NOW)
    known = receive(shop, 350, "DEMO3510")
    approve(shop, shop.handle(f"UPI classify {known} sale"))
    waiting = receive(shop, 150, "DEMO1510")
    proposal = shop.handle("Subah ₹500 the, doodh wale ko ₹260 diye, "
                           "Ramesh ne ₹150 purana udhaar cash diya, aur ab galle mein ₹4,200 hain")
    assert len(proposal["card"]["rows"]) == 4
    assert "₹4,160 estimated paid sales" in proposal["reply"]["text"]
    assert "₹150 UPI ka hisaab baaki" in proposal["reply"]["text"]
    assert "Maalik ne nakad rakhe" in proposal["reply"]["text"]
    assert shop.balance(ramesh) == 55000
    saved = approve(shop, proposal)["card"]
    assert saved["type"] == "galla.close_saved"
    evidence = saved["evidence"]
    assert evidence["cash_paise"] == 381000
    assert evidence["estimated_paid_sales_paise"] == 416000
    assert evidence["unclassified_paise"] == 15000
    assert evidence["udhaar_given_paise"] == 5000
    assert {row["reference"] for row in evidence["receipts"]} == {"DEMO3510", "DEMO1510"}
    assert shop.balance(ramesh) == 40000
    assert shop.state()["features"]["galla"]["today"]["bills_count"] == 0

    tomorrow = NOW + timedelta(hours=14)
    monkeypatch.setattr(features, "now", lambda: tomorrow)
    shop.handle(f"UPI classify {waiting} old_udhaar")
    approve(shop, shop.handle("Ramesh Kumar"))
    preview = shop.handle("kal ka close milao")["card"]
    assert preview["evidence"]["estimated_paid_sales_paise"] == 416000
    assert preview["evidence"]["unclassified_paise"] == 0
    shop.handle("nahi")
    approve(shop, shop.handle(f"UPI classify {waiting} sale"))
    sale = shop.handle("kal ka close milao")
    assert sale["card"]["evidence"]["estimated_paid_sales_paise"] == 431000
    shop.handle("nahi")
    shop.handle(f"UPI classify {waiting} split 3000 12000")
    approve(shop, shop.handle("Ramesh Kumar"))
    statement = f"timestamp,amount,reference\n{iso(NOW)},150,DEMO1510\n{iso(NOW)},350,DEMO3510"
    shop.db.run("INSERT INTO upi_statements (shop_id, digest, csv, created_at) VALUES (?, ?, ?, ?)",
                (shop.shop_id, "demo", statement, iso(tomorrow)))
    shop.db.run("INSERT INTO upi_statements (shop_id, digest, csv, created_at) VALUES (?, ?, ?, ?)",
                (shop.shop_id, "next", f"timestamp,amount,reference\n{iso(NOW)},25,DEMO2550", iso(tomorrow)))
    corrected = approve(shop, shop.handle("kal ka close milao"))["card"]
    assert corrected["business_date"] == NOW.date().isoformat()
    assert corrected["original"] == {key: val for key, val in saved.items()
                                      if key not in {"type", "original", "estimate", "close_id"}}
    assert corrected["evidence"]["estimated_paid_sales_paise"] == 419000
    assert corrected["evidence"]["unclassified_paise"] == 2500
    assert corrected["evidence"]["old_udhaar_paise"] == 12000
    receipts = corrected["evidence"]["receipts"]
    assert all(row["statement_match"] for row in receipts if row["source"] != "upi_statement")
    bank_only = next(row for row in receipts if row["source"] == "upi_statement")
    assert bank_only["unclassified_paise"] == 2500
    assert bank_only["statement_match"] is None
    assert corrected["evidence"]["statement_only"][0]["reference"] == "DEMO2550"
    assert shop.handle("kal ka close milao")["status"] == "done"


def test_opening_draft_resumes_after_upi_and_undo_includes_cash_adjustments(shop, monkeypatch):
    monkeypatch.setattr(features, "now", lambda: NOW)
    credit.add_customer(shop.ctx, "Ramesh Kumar", "रमेश कुमार")
    review = shop.handle("close today")
    assert review["reply"]["navigate"] == "galla"
    assert review["card"]["rows"][0]["kind"] == "opening"
    review = shop.handle("aaj galle mein 1850 hai")
    assert "Galle ki shuru ki rakam boliye" in review["reply"]["text"]
    assert [row["missing"] for row in review["card"]["row_meta"].values()] == [["amount_paise"], []]
    receipt = receive(shop, 150, "DEMO1590")
    shop.handle(f"UPI classify {receipt} old_udhaar")
    approve(shop, shop.handle("Ramesh Kumar"))
    resumed = shop.handle("close today")
    assert [row["amount_paise"] for row in resumed["card"]["rows"]] == [None, 185000]
    assert shop.handle("500")["card"]["ready"]
    assert shop.handle("maalik ne nakad rakhe 300")["card"]["rows"][-1]["kind"] == "owner_cash"
    refund = shop.handle("supplier se nakad wapas 50")
    assert refund["card"]["rows"][-1]["kind"] == "supplier_refund"
    saved = approve(shop, refund)["card"]
    assert saved["evidence"]["estimated_paid_sales_paise"] == 100000
    assert saved["evidence"]["questions"] == []
    assert shop.handle("galat ho gaya")["status"] == "done"
    assert not close_today.cash_additions(shop.db, shop.shop_id, galla.day_start(NOW), NOW)
    assert shop.state()["features"]["galla"]["close_today"]["record"] is None
    assert galla.drawer_report(shop.db, shop.shop_id, NOW)["latest_count"] is None


def test_bare_close_today_asks_one_plain_question_at_a_time(shop, monkeypatch):
    monkeypatch.setattr(features, "now", lambda: NOW)
    review = shop.handle("close today")
    text = review["reply"]["text"]
    assert "Entry 1" not in text
    assert text.startswith("Galle mein abhi kitne rupaye hain?")
    assert "shuru ki rakam" not in text
    assert "ek line mein boliye: 'subah 500 the" in text
    assert [meta["missing"] for meta in review["card"]["row_meta"].values()] == [["amount_paise"], ["amount_paise"]]
    counted = shop.handle("4200")
    assert [(row["kind"], row["amount_paise"]) for row in counted["card"]["rows"]] == [("opening", None), ("count", 420000)]
    assert counted["reply"]["text"].startswith("Galle ki shuru ki rakam boliye")
    opened = shop.handle("500")
    assert opened["card"]["ready"]
    assert [row["amount_paise"] for row in opened["card"]["rows"]] == [50000, 420000]
    assert shop.handle("haan")["status"] == "done"


def test_later_upi_decision_exposes_the_live_difference_and_readback(shop, monkeypatch):
    monkeypatch.setattr(features, "now", lambda: NOW)
    sale = receive(shop, 370, "DEMO1610")
    approve(shop, shop.handle(f"UPI classify {sale} sale"))
    pending = receive(shop, 350, "DEMO1620")
    closed = approve(shop, shop.handle("Subah 500 the aur ab galle mein 4200 hain"))
    before = closed["state"]["features"]["galla"]["today"]
    assert before["sales_paise"] == closed["card"]["evidence"]["estimated_paid_sales_paise"] == 407000
    assert before["cash_sales_paise"] == 370000 and before["upi_sales_paise"] == 37000
    assert before["unclassified_upi_paise"] == closed["card"]["evidence"]["unclassified_paise"] == 35000

    classified = approve(shop, shop.handle(f"UPI classify {pending} sale"))
    after = classified["state"]["features"]["galla"]["today"]
    view = shop.handle("close today")
    saved = view["card"]
    assert "₹4,420" in view["reply"]["text"] and "₹4,070" in view["reply"]["text"]
    assert saved["evidence"]["estimated_paid_sales_paise"] == 407000
    assert after["sales_paise"] == saved["update"]["evidence"]["estimated_paid_sales_paise"] == 442000
    assert after["unclassified_upi_paise"] == saved["update"]["evidence"]["unclassified_paise"] == 0
    assert saved["update"]["sales_delta_paise"] == 35000
    assert saved["update"]["unclassified_delta_paise"] == -35000
    assert view["state"]["features"]["galla"]["close_today"]["record"] == saved
    updated = approve(shop, shop.handle("close update karo"))
    edited = updated["card"]
    assert updated["state"]["features"]["galla"]["today"]["sales_paise"] == edited["evidence"]["estimated_paid_sales_paise"] == 442000
    assert "update" not in shop.state()["features"]["galla"]["close_today"]["record"]
    assert edited["original"]["id"] == saved["id"]


def test_close_reuses_a_recorded_payout_and_cash_repayment_once(shop, monkeypatch):
    monkeypatch.setattr(features, "now", lambda: NOW)
    ramesh = credit.add_customer(shop.ctx, "Ramesh Kumar", "रमेश कुमार")
    credit.record(shop.ctx, ramesh, "credit", 45000, "Purana udhaar", at=NOW - timedelta(days=1))
    approve(shop, shop.handle("aaj ka galla 500"))
    approve(shop, shop.handle("galle se 260 rupaye doodh wale ko diye"))
    approve(shop, shop.handle("Ramesh ne 150 rupaye cash diye"))
    review = shop.handle("Subah 500 the, doodh wale ko 260 diye, "
                         "Ramesh ne 150 purana udhaar cash diya, aur ab galle mein 4200 hain")
    assert review["card"]["ready"]
    assert [row["note"] for row in review["card"]["rows"][:3]] == ["Pehle se likha hai"] * 3
    assert review["reply"]["text"].lower().count("pehle se likha hai") == 3
    settled = approve(shop, review)
    assert shop.balance(ramesh) == 30000
    lines = settled["card"]["evidence"]["cash_lines"]
    assert [lines[key]["amount_paise"] for key in ("payouts", "cash_repayments")] == [26000, 15000]
    assert settled["card"]["evidence"]["estimated_paid_sales_paise"] == 381000
    assert shop.handle("galat ho gaya")["status"] == "done"
    assert shop.balance(ramesh) == 30000
    assert galla.drawer_report(shop.db, shop.shop_id, NOW)["lines"]["payouts"]["amount_paise"] == 26000


def test_payout_recorded_between_review_and_yes_is_read_back_again(shop, monkeypatch):
    monkeypatch.setattr(features, "now", lambda: NOW)
    first = shop.handle("Subah 500 the, doodh wale ko 260 diye, aur ab galle mein 4200 hain")
    galla.register_cash(shop.db, shop.shop_id, NOW, "payout", 26000, "Doodh wale ko")
    second = shop.handle("haan", pending_id=first["card"]["pending_id"])
    assert second["status"] == "asked"
    assert second["card"]["rows"][1]["note"] == "Pehle se likha hai"
    assert galla.drawer_report(shop.db, shop.shop_id, NOW)["latest_count"] is None
    assert approve(shop, second)["card"]["evidence"]["cash_lines"]["payouts"]["amount_paise"] == 26000


@pytest.mark.parametrize(("answer", "reason"), [
    ("kharcha", "expense"), ("घर ले गए", "withdrawal"),
    ("supplier ko diya", "supplier"), ("pata nahi", "unknown"),
])
def test_close_needs_a_shortfall_explanation_and_never_saves_negative_sales(shop, monkeypatch, answer, reason):
    monkeypatch.setattr(features, "now", lambda: NOW)
    review = shop.handle("Subah 500 the aur ab galle mein 300 hain")
    assert "₹200 kam hai" in review["reply"]["text"]
    assert review["card"]["estimate"]["estimated_paid_sales_paise"] is None
    assert shop.handle("haan")["status"] == "asked"
    assert shop.state()["features"]["galla"]["close_today"]["record"] is None
    readback = shop.handle(answer)
    assert readback["card"]["ready"]
    assert readback["card"]["estimate"]["cash_lines"]["cash_shortfall"]["entries"][0]["reason"] == reason
    saved = approve(shop, readback)["card"]
    assert saved["evidence"]["estimated_paid_sales_paise"] == 0
    shortfall = saved["evidence"]["cash_lines"]["cash_shortfall"]
    assert shortfall["amount_paise"] == 20000 and shortfall["entries"][0]["reason"] == reason


def test_single_count_also_asks_about_missing_cash(shop, monkeypatch):
    monkeypatch.setattr(features, "now", lambda: NOW)
    galla.register_cash(shop.db, shop.shop_id, NOW, "opening", 50000)
    review = shop.handle("aaj galle mein 300 hai")
    assert review["card"]["type"] == "galla.close_review"
    assert "₹200 kam hai" in review["reply"]["text"]
    assert galla.drawer_report(shop.db, shop.shop_id, NOW)["latest_count"] is None


@pytest.mark.parametrize(("command", "recipient", "amount"), [
    ("doodh wale ko 260 diye", "doodh wale", 26000),
    ("260 doodh wale ko diye", "doodh wale", 26000),
    ("doodh wale ko 260 rupaye diye", "doodh wale", 26000),
    ("doodhwale ko 260 diye", "doodhwale", 26000),
    ("sabzi wale ko 150 diye", "sabzi wale", 15000),
    ("260 rupaye doodh waale ko de diye", "doodh waale", 26000),
    ("doodh wala ko diya 260 rupaye", "doodh wala", 26000),
    ("दूधवाले को ₹260 दे दिए", "दूधवाले", 26000),
    ("chai wale ko 40 diye", "chai wale", 4000),
])
def test_spoken_vendor_payout_reads_back_and_never_adds_items(shop, monkeypatch, command, recipient, amount):
    monkeypatch.setattr(features, "now", lambda: NOW)
    draft = shop.handle(command)
    assert draft["intent"] == "galla.payout"
    assert draft["reply"]["text"] == f"Galle se ₹{amount // 100} {recipient} ko diye, likhun?"
    assert galla.drawer_report(shop.db, shop.shop_id, NOW)["lines"]["payouts"]["amount_paise"] == 0
    confirmed = approve(shop, draft)
    assert confirmed["state"]["bill"]["total_paise"] == 0
    assert not confirmed["state"]["bill"]["items"]
    assert confirmed["card"]["lines"]["payouts"]["amount_paise"] == amount


@pytest.mark.parametrize(("command", "category", "amount"), [
    ("kiraye ke 5000 diye", "kiraya", 500000),
    ("bijli ka bill 900 bhara", "bijli", 90000),
    ("rent 5000 cash diya", "kiraya", 500000),
    ("salary 3500 diye", "salary", 350000),
])
def test_spoken_operating_cost_is_an_expense(shop, monkeypatch, command, category, amount):
    monkeypatch.setattr(features, "now", lambda: NOW)
    draft = shop.handle(command)
    assert draft["intent"] == "expenses.record"
    if not draft["card"]:
        draft = shop.handle("nakad")
    assert draft["card"]["category"] == category
    assert draft["card"]["amount_paise"] == amount
    assert approve(shop, draft)["card"]["category"] == category
    assert not shop.customers()


@pytest.mark.parametrize("payout", ["doodhwale ko 260 diye", "doodh wala ko 260 diye"])
def test_vendor_name_variants_are_reused_by_the_close(shop, monkeypatch, payout):
    monkeypatch.setattr(features, "now", lambda: NOW)
    approve(shop, shop.handle(payout))
    draft = shop.handle("Subah 500 the, doodh wale ko 260 diye, ab galle mein 4200 hain")
    assert draft["card"]["rows"][1]["note"] == "Pehle se likha hai"
    saved = approve(shop, draft)
    assert saved["card"]["evidence"]["cash_lines"]["payouts"]["amount_paise"] == 26000


def test_a_milk_order_without_payment_wording_still_adds_items(shop):
    demo = Shop(shop.db)
    result = demo.handle("do packet doodh")
    assert result["intent"] == "add_items"


def test_yesterday_close_uses_yesterdays_books_and_survives_restart(shop, monkeypatch):
    monkeypatch.setattr(features, "now", lambda: NOW)
    yesterday = NOW - timedelta(days=1)
    galla.register_cash(shop.db, shop.shop_id, yesterday, "opening", 40000)
    galla.register_cash(shop.db, shop.shop_id, NOW, "opening", 90000)
    review = shop.handle("kal ka hisaab band karo")
    assert review["card"]["type"] == "galla.close_review"
    assert review["card"]["business_date"] == yesterday.date().isoformat()
    assert [row["kind"] for row in review["card"]["rows"]] == ["count"]
    assert review["state"]["features"]["galla"]["close_today"]["yesterday_draft"]
    reopened = Shop(shop.db, shop.shop_id)
    assert reopened.handle("kal ka hisaab band karo")["card"]["business_date"] == yesterday.date().isoformat()
    saved = approve(reopened, reopened.handle("1200"))["card"]
    assert saved["evidence"]["estimated_paid_sales_paise"] == 80000
    assert saved["business_date"] == yesterday.date().isoformat()
    assert galla.drawer_report(shop.db, shop.shop_id, NOW)["latest_count"] is None
    assert reopened.handle("galat ho gaya")["status"] == "done"
    assert galla.drawer_report(shop.db, shop.shop_id, galla.close_cutoff(saved["business_date"], NOW),
                               as_of=NOW)["latest_count"] is None
