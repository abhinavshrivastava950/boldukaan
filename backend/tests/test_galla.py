from datetime import datetime, timedelta

import pytest

from app import features
from app.db import Database, IST, iso
from app.engine import Shop
from app.features import expenses, galla, insights
from app.lang.normalize import tokenize
from app.services import credit, sales


NOW = datetime(2026, 11, 29, 19, tzinfo=IST)
EARLIER = NOW - timedelta(hours=1)

@pytest.fixture
def db():
    db = Database(":memory:")
    db.run("""INSERT INTO shops (id,name,owner,slug,created_at)
        VALUES (1,'Shop','Owner','one',?), (2,'Other','Owner','two',?)""", (iso(NOW), iso(NOW)))
    db.run("""INSERT INTO customers (id,shop_id,name,name_hi,created_at)
        VALUES (1,1,'Demo','डेमो',?), (2,2,'Other','दूसरा',?)""", (iso(NOW), iso(NOW)))
    yield db
    db.conn.close()


@pytest.mark.parametrize(("phrase", "category", "amount"), [
    ("bijli ka bill dedh hazaar", "bijli", 150000),
    ("auto ka kiraya do sau", "transport", 20000),
    ("chai nashta saath rupaye", "chai_nashta", 6000),
    ("सफ़ाई 25 रुपये नकद", "safai", 2500),
    ("recharge das rupaye pachaas paise", "recharge", 1050),
    ("recharge 50 paise", "recharge", 50),
])
def test_expense_parsing(phrase, category, amount):
    action = expenses.parse_expense(tokenize(phrase))
    assert action["category"] == category
    assert action["amount_paise"] == amount


def test_expense_ambiguities_and_undo(db):
    action = expenses.parse_expense(tokenize("bijli 300 ya 400 cash aur upi"))
    assert action == {"category": "bijli", "amount_paise": None, "pay_mode": None}
    assert expenses.payment_mode(tokenize("UPI se bhara")) == "upi"
    with pytest.raises(ValueError):
        expenses.record_expense(db, 1, EARLIER, "bijli", 40000, action["pay_mode"])
    assert expenses.expense_entries(db, 1, EARLIER, NOW) == []
    entry_id = expenses.record_expense(db, 1, EARLIER, "bijli", 40000, "cash")
    assert expenses.reverse_expense(db, 2, entry_id, NOW) is None
    assert expenses.reverse_expense(db, 1, entry_id, NOW)
    assert expenses.reverse_expense(db, 1, entry_id, NOW) is None
    assert expenses.expense_entries(db, 1, EARLIER, EARLIER)[0]["id"] == entry_id
    assert expenses.expense_entries(db, 1, EARLIER, NOW) == []
    assert db.one("SELECT count(*) AS n FROM expenses")["n"] == 2


@pytest.mark.parametrize(("phrase", "kind", "amount", "recipient"), [
    ("galle mein 500 se shuru", "opening", 50000, None),
    ("aaj ka galla 500", "opening", 50000, None),
    ("galle se 200 doodh wale ko diye", "payout", 20000, "doodh wale"),
    ("galle mein 900 rupaye hai, hisaab milao", "count", 90000, None),
    ("galle mein 900 ya 950 rupaye hai", "count", None, None),
    ("गल्ले में शून्य रुपये हैं, हिसाब मिलाओ 0", "count", 0, None),
])
def test_drawer_parsing(phrase, kind, amount, recipient):
    expected = {"kind": kind, "amount_paise": amount}
    if recipient is not None:
        expected["recipient"] = recipient
    assert galla.parse_drawer(tokenize(phrase)) == expected


def test_drawer_reconciliation_traces_and_undo(db):
    opening = galla.register_cash(db, 1, EARLIER, "opening", 50000)
    assert galla.register_cash(db, 1, NOW, "opening", 100) is None
    assert galla.register_cash(db, 2, EARLIER, "opening", 100)
    assert galla.register_cash(db, 1, NOW + timedelta(days=1), "opening", 100)
    payout = galla.register_cash(db, 1, EARLIER, "payout", 20000, "Doodh wale ko")
    expense = expenses.record_expense(db, 1, EARLIER, "chai_nashta", 5000, "cash")
    expenses.record_expense(db, 1, EARLIER, "bijli", 8000, "upi")
    with pytest.raises(ValueError):
        galla.register_cash(db, 1, NOW, "count", None)
    db.run("INSERT INTO bills VALUES (1,1,NULL,'closed',70000,NULL,?,NULL)", (iso(EARLIER),))
    db.run("INSERT INTO bill_payments VALUES (1,1,1,'cash',60000,NULL), (2,1,1,'upi',10000,NULL)")
    db.run("INSERT INTO ledger (id,shop_id,customer_id,type,amount_paise,delta_paise,pay_mode,created_at)"
           " VALUES (1,1,1,'payment',10000,-10000,'cash',?)",
           (iso(EARLIER),))
    db.run("INSERT INTO ledger (id,shop_id,customer_id,type,amount_paise,delta_paise,pay_mode,created_at)"
           " VALUES (2,1,1,'payment',1000,-1000,'upi',?)",
           (iso(EARLIER),))
    count = galla.register_cash(db, 1, NOW, "count", 90000)
    report = galla.drawer_report(db, 1, NOW)
    assert report["expected_paise"] == 95000
    assert report["latest_count"]["difference_paise"] == -5000
    assert report["lines"]["opening"]["entries"][0]["id"] == opening
    assert report["lines"]["cash_sales"]["entries"][0]["bill_id"] == 1
    assert report["lines"]["cash_repayments"]["entries"][0]["id"] == 1
    assert [(r["source"], r["id"]) for r in report["lines"]["payouts"]["entries"]] == [
        ("drawer", payout), ("expense", expense)]
    assert [row["id"] for row in credit.payment_entries(db, 1, EARLIER, NOW, pay_mode="upi")] == [2]
    assert credit.payment_entries(db, 2, EARLIER, NOW, pay_mode="cash") == []
    db.run("INSERT INTO ledger (shop_id,customer_id,type,amount_paise,delta_paise,pay_mode,reverses_id,created_at)"
           " VALUES (1,1,'reversal',10000,10000,'cash',1,?)", (iso(NOW + timedelta(seconds=1)),))
    assert [row["id"] for row in credit.payment_entries(db, 1, EARLIER, NOW, pay_mode="cash")] == [1]
    assert credit.payment_entries(db, 1, EARLIER, NOW + timedelta(seconds=1), pay_mode="cash") == []
    assert galla.reverse_cash(db, 2, payout, NOW) is None
    assert galla.reverse_cash(db, 1, payout, NOW)
    assert galla.drawer_report(db, 1, NOW)["expected_paise"] == 115000
    assert galla.drawer_report(db, 1, NOW)["latest_count"]["expected_paise"] == 95000
    assert galla.reverse_cash(db, 1, count, NOW)
    assert galla.drawer_report(db, 1, NOW)["latest_count"] is None
    assert galla.reverse_cash(db, 1, opening, NOW)
    assert galla.register_cash(db, 1, NOW, "opening", 40000)
    assert galla.reverse_cash(db, 1, opening, NOW) is None


def test_no_bill_close_traces_cash_and_upi_and_rolls_up_the_week(db, monkeypatch):
    monkeypatch.setattr(features, "now", lambda: NOW)
    shop = Shop(db, 2)
    yesterday = NOW - timedelta(days=1)
    galla.register_cash(db, 2, yesterday - timedelta(hours=1), "opening", 10000)
    galla.register_cash(db, 2, yesterday, "count", 40000)

    for phrase in ("galle mein 500 se shuru", "bijli 200 rupaye cash", "galle se 300 supplier ko diye",
                   "Other ko 800 udhaar likho", "Other ne 100 rupaye nakad diye", "Other ne UPI se 200 rupaye diye"):
        assert shop.handle(phrase)["status"] == "asked", phrase
        assert shop.handle("haan")["status"] == "done", phrase
    assert shop.handle("You received ₹1,700.00. UPI Ref: DEMO3001")["status"] == "done"
    assert shop.handle("You received ₹300.00 from Other. UPI Ref: DEMO3002")["status"] == "asked"
    assert shop.handle("haan")["status"] == "done"
    assert shop.handle("You received ₹1,700.00. UPI Ref: DEMO3001")["status"] == "done"
    db.run("""INSERT INTO upi_inbox (shop_id,amount_paise,reference,created_at)
        VALUES (1,990000,'OTHER-SHOP',?)""", (iso(NOW),))

    review = shop.handle("aaj galle mein 4,200 hai")
    assert review["state"]["pending"]["kind"] == "confirm"
    assert "andaazi bikri ₹4,100" in review["reply"]["text"]
    assert review["state"]["features"]["galla"]["latest_count"] is None
    assert review["state"]["features"]["galla"]["today"]["basis"] == "bills"
    closed = shop.handle("haan")
    assert closed["state"]["features"]["galla"]["today"] == {
        "basis": "count", "sales_paise": 410000, "cash_sales_paise": 410000,
        "upi_sales_paise": 0, "unclassified_upi_paise": 170000,
        "udhaar_given_paise": 80000, "collected_paise": 60000,
        "expenses_paise": 20000, "counted_cash_paise": 420000, "expected_cash_paise": None,
        "bills_count": 0, "estimate": True, "updated_at": iso(NOW),
    }
    saved = closed["card"]
    assert saved["type"] == "galla.count" and saved["show_estimate"]
    estimate = saved["sales_estimate"]
    assert estimate["estimated"]
    assert (estimate["cash_paise"], estimate["upi_paise"], estimate["total_paise"]) == (410000, 0, 410000)
    lines = estimate["lines"]
    assert {line: value["amount_paise"] for line, value in lines.items()} == {
        "counted": 420000, "opening": 50000, "payouts": 50000,
        "cash_repayments": 10000, "upi_received": 220000, "upi_repayments": 50000, "upi_sales": 0,
    }
    assert shop.state()["features"]["upi"]["today"] == {
        "received_paise": lines["upi_received"]["amount_paise"],
        "khata_paise": lines["upi_repayments"]["amount_paise"],
        "unassigned_paise": 170000,
    }
    assert lines["counted"]["entries"][0]["id"] == saved["latest_count"]["id"]
    assert {row["source"] for row in lines["payouts"]["entries"]} == {"expense", "drawer"}
    assert {row["reference"] for row in lines["upi_received"]["entries"] if row["source"] == "upi_inbox"} == {
        "DEMO3001", "DEMO3002",
    }
    assert all(row["customer_id"] == 2 for row in lines["upi_repayments"]["entries"])
    today = shop.handle("aaj ki bikri kitni hui")
    assert today["intent"] == "insights.sales"
    assert "₹4,100" in today["reply"]["text"]
    assert today["card"]["bill_count"] == 0 and today["card"]["sales_estimate"] == estimate
    assert shop.handle("din ka hisaab")["card"]["sales_estimate"] == estimate

    week = shop.handle("hafte ka hisaab")["card"]
    assert week["type"] == "insights.week"
    assert len(week["days"]) == 7 and week["closed_days"] == 2
    assert week["estimated_total_paise"] == 440000
    assert week["days"][-2]["sales_estimate"]["total_paise"] == 30000
    assert week["days"][-1]["udhaar_given_paise"] == 80000
    assert week["days"][-1]["collected_paise"] == 60000
    assert week["days"][0]["sales_estimate"]["total_paise"] is None
    assert shop.handle("galat ho gaya")["status"] == "done"
    assert shop.handle("aaj ki bikri kitni hui")["card"]["sales_estimate"]["total_paise"] is None


def test_home_today_uses_billed_payments_without_a_drawer_count(db, monkeypatch):
    monkeypatch.setattr(features, "now", lambda: NOW)
    shop = Shop(db, 2)
    db.run("INSERT INTO bills VALUES (1,2,2,'closed',10000,NULL,?,NULL)", (iso(NOW),))
    db.run("""INSERT INTO bill_payments (shop_id,bill_id,mode,amount_paise)
        VALUES (2,1,'cash',6000),(2,1,'upi',2500),(2,1,'udhaar',1500)""")
    credit.record(shop.ctx, 2, "credit", 1500, "Demo bill", bill_id=1, at=NOW)
    credit.record(shop.ctx, 2, "credit", 2500, "Demo udhaar", at=NOW)
    credit.record(shop.ctx, 2, "payment", 1200, "Demo cash", at=NOW, pay_mode="cash")
    credit.record(shop.ctx, 2, "payment", 600, "Demo UPI", at=NOW, pay_mode="upi")
    galla.register_cash(db, 2, NOW, "opening", 45000)
    galla.register_cash(db, 2, NOW, "payout", 500)
    expenses.record_expense(db, 2, NOW, "safai", 450, "upi")
    payment = shop.handle("You received ₹50.00. UPI Ref: DEMO-HOME1")
    assert payment["status"] == "done"

    state = payment["state"]
    assert state["features"]["galla"]["today"] == {
        "basis": "bills", "sales_paise": 10000, "cash_sales_paise": 6000, "upi_sales_paise": 2500,
        "unclassified_upi_paise": 5000,
        "udhaar_given_paise": 4000, "collected_paise": 1800, "expenses_paise": 450,
        "counted_cash_paise": None, "expected_cash_paise": 51700, "bills_count": 1,
        "estimate": False, "updated_at": iso(NOW),
    }
    assert state["features"]["upi"]["today"] == {"received_paise": 8100, "khata_paise": 600,
                                                 "unassigned_paise": 5000}


def test_no_bill_estimate_needs_an_opening_but_accepts_a_recorded_zero(db):
    galla.register_cash(db, 1, NOW, "count", 420000)
    assert galla.sales_estimate(db, 1, NOW)["total_paise"] is None
    galla.register_cash(db, 1, NOW, "opening", 0)
    # The earlier count retains its own snapshot. Count again after recording the float.
    assert galla.sales_estimate(db, 1, NOW)["total_paise"] is None
    galla.register_cash(db, 1, NOW, "count", 420000)
    assert galla.sales_estimate(db, 1, NOW)["total_paise"] == 420000


def test_weekly_estimate_uses_receipt_day_for_late_upi_khata_matches(db):
    yesterday = NOW - timedelta(days=1)
    db.run("""INSERT INTO upi_inbox (shop_id,amount_paise,reference,created_at)
        VALUES (2,30000,'DEMO-LATE1',?)""", (iso(yesterday),))
    shop = Shop(db, 2)
    credit.record(shop.ctx, 2, "payment", 30000, "Demo jama", at=NOW, pay_mode="upi", ref="DEMO-LATE1")
    days = insights.weekly_sales(db, 2, NOW)["days"]
    receipt_day = days[-2]["sales_estimate"]
    assert receipt_day["lines"]["upi_received"]["amount_paise"] == 30000
    assert receipt_day["lines"]["upi_repayments"]["amount_paise"] == 30000
    assert receipt_day["upi_paise"] == days[-1]["sales_estimate"]["upi_paise"] == 0
    assert days[-1]["collected_paise"] == 30000


def test_bill_matched_upi_receipt_contributes_only_once(db):
    db.run("INSERT INTO bills VALUES (1,2,NULL,'closed',24000,NULL,?,NULL)", (iso(NOW),))
    db.run("""INSERT INTO bill_payments (shop_id,bill_id,mode,amount_paise,ref)
        VALUES (2,1,'upi',24000,'DEMO-BILL1')""")
    inbox_id = db.run("""INSERT INTO upi_inbox (shop_id,amount_paise,reference,created_at)
        VALUES (2,24000,'DEMO-BILL1',?)""", (iso(NOW),))
    db.run("INSERT INTO upi_inbox_matches (shop_id,inbox_id,bill_id) VALUES (2,?,1)", (inbox_id,))
    estimate = galla.sales_estimate(db, 2, NOW)
    assert estimate["upi_paise"] == 24000
    assert [row["id"] for row in estimate["lines"]["upi_received"]["entries"]] == [inbox_id]


def test_daily_summary_and_void_bill_trace(db):
    db.run("""INSERT INTO products (id,shop_id,name,name_hi,unit,price_paise,cost_paise,stock,reorder_level)
        VALUES (1,1,'Aata','आटा','kg',25000,10000,1,2), (2,2,'Tea','चाय','kg',20000,5000,0,2)""")
    db.run("INSERT INTO bills VALUES (1,1,1,'closed',50000,NULL,?,NULL)", (iso(EARLIER),))
    db.run("INSERT INTO bills VALUES (2,2,2,'closed',50000,NULL,?,NULL)", (iso(EARLIER),))
    db.run("""INSERT INTO bill_payments (shop_id,bill_id,mode,amount_paise)
        VALUES (1,1,'cash',20000),(1,1,'upi',15000),(1,1,'udhaar',15000),(2,2,'cash',50000)""")
    db.run("INSERT INTO bill_items (id, shop_id, bill_id, product_id, qty, unit_price_paise, line_paise)"
           " VALUES (1,1,1,1,2,25000,50000)")
    db.run("INSERT INTO ledger (id,shop_id,customer_id,type,amount_paise,delta_paise,pay_mode,bill_id,created_at)"
           " VALUES (1,1,1,'credit',15000,15000,'udhaar',1,?)", (iso(EARLIER),))
    db.run("INSERT INTO ledger (id,shop_id,customer_id,type,amount_paise,delta_paise,pay_mode,created_at)"
           " VALUES (2,1,1,'payment',5000,-5000,'upi',?)", (iso(EARLIER),))
    db.run("""INSERT INTO stock_movements (shop_id,product_id,type,qty,ref_type,ref_id,created_at)
        VALUES (1,1,'sale',-2,'bill',1,?)""", (iso(EARLIER),))
    expense = expenses.record_expense(db, 1, EARLIER, "transport", 10000, "cash")
    report = insights.day_summary(db, 1, NOW)
    assert report["sales_paise"] == {"cash": 20000, "upi": 15000, "udhaar": 15000}
    booked = sales.payments_by_mode(db, 1, EARLIER, NOW)
    assert booked == {
        "cash_paise": 20000, "upi_paise": 15000, "udhaar_paise": 15000,
        "entries": [{"bill_id": 1, "mode": mode, "amount_paise": amount, "created_at": iso(EARLIER)}
                    for mode, amount in (("cash", 20000), ("udhaar", 15000), ("upi", 15000))],
    }
    assert report["total_sales_paise"] == 50000
    assert report["bill_ids"] == [1]
    assert report["collected_paise"] == 5000
    assert report["gross_profit_paise"] == 30000 and report["net_profit_paise"] == 20000
    assert report["top_items"][0]["name"] == "Aata"
    assert [row["id"] for row in report["low_stock"]] == [1]
    assert report["drawer"]["expected_paise"] == 10000
    assert "आज शाम 7 बजे तक" in insights.summary_message(report, NOW)[1]
    assert insights.bill_trace(db, 2, 1) is None
    assert insights.latest_bill_id(db, 1, 1) == 1
    assert [bill["id"] for bill in insights.bill_by_total(db, 1, EARLIER, NOW, 50000)] == [1]

    assert expenses.reverse_expense(db, 1, expense, NOW)
    db.run("UPDATE products SET cost_paise = NULL WHERE id = 1")
    assert insights.day_summary(db, 1, NOW)["gross_profit_paise"] is None
    db.run("UPDATE bills SET status = 'void', voided_at = ? WHERE id = 1", (iso(NOW),))
    db.run("INSERT INTO ledger (id,shop_id,customer_id,type,amount_paise,delta_paise,reverses_id,created_at)"
           " VALUES (3,1,1,'reversal',15000,-15000,1,?)", (iso(NOW),))
    db.run("""INSERT INTO stock_movements (shop_id,product_id,type,qty,ref_type,ref_id,created_at)
        VALUES (1,1,'reversal',2,'bill',1,?)""", (iso(NOW),))
    trace = insights.bill_trace(db, 1, 1)
    assert trace["bill"]["status"] == "void"
    assert trace["lines"][0]["line_paise"] == 50000
    assert [payment["mode"] for payment in trace["payments"]] == ["cash", "udhaar", "upi"]
    assert [row["type"] for row in trace["ledger"]] == ["credit", "reversal"]
    assert [row["qty"] for row in trace["stock"]] == [-2, 2]
    assert insights.day_summary(db, 1, NOW)["total_sales_paise"] == 0
    assert insights.day_summary(db, 1, EARLIER)["total_sales_paise"] == 50000
    assert [row["amount_paise"] for row in sales.payment_entries(db, 1, EARLIER, EARLIER, pay_mode="upi")] == [15000]
    assert sales.payment_entries(db, 1, EARLIER, NOW, pay_mode="upi") == []
    assert sales.payments_by_mode(db, 1, EARLIER, EARLIER) == {
        "cash_paise": 0, "upi_paise": 0, "udhaar_paise": 0, "entries": [],
    }
    assert sales.payment_entries(db, 2, EARLIER, EARLIER, pay_mode="upi") == []


def test_aged_dues_fifo_and_payment_reversal(db):
    for days in (70, 60, 30):
        db.run("""INSERT INTO ledger (shop_id,customer_id,type,amount_paise,delta_paise,created_at)
            VALUES (1,1,'credit',10000,10000,?)""", (iso(NOW - timedelta(days=days)),))
    payment = db.run("""INSERT INTO ledger (shop_id,customer_id,type,amount_paise,delta_paise,created_at)
        VALUES (1,1,'payment',12000,-12000,?)""", (iso(EARLIER),))
    assert insights.aged_dues(db, 1, NOW)[0]["buckets_paise"] == {"0_30": 10000, "31_60": 8000, "61_plus": 0}
    db.run("""INSERT INTO ledger (shop_id,customer_id,type,amount_paise,delta_paise,reverses_id,created_at)
        VALUES (1,1,'reversal',12000,12000,?,?)""", (payment, iso(NOW)))
    assert insights.aged_dues(db, 1, NOW)[0]["buckets_paise"] == {"0_30": 10000, "31_60": 10000, "61_plus": 10000}
    assert insights.aged_dues(db, 2, NOW) == []


def test_khata_settings_are_scoped_and_reversible(db):
    assert insights.credit_projection(None, 200000, 1) == (200000, 200001)
    assert insights.credit_projection(300000, 200000, 100000) is None
    assert insights.phone_number("+91 ९० ०० ०० ०० ०१") == "9000000001"
    assert insights.phone_number("nine zero zero zero zero zero zero zero zero one") == "9000000001"
    assert insights.phone_number("9000000001 or 9000000002") is None
    with pytest.raises(ValueError, match="Customer"):
        insights.change_setting(db, 2, 1, EARLIER, "limit", 500000)
    first = insights.change_setting(db, 1, 1, EARLIER, "limit", 500000)
    second = insights.change_setting(db, 1, 1, EARLIER, "limit", 600000)
    assert insights.reverse_setting(db, 1, first, NOW) is None
    assert insights.reverse_setting(db, 1, second, NOW)
    assert db.one("SELECT credit_limit_paise FROM customers WHERE id = 1")[0] == 500000
    assert insights.reverse_setting(db, 1, first, NOW)
    assert db.one("SELECT credit_limit_paise FROM customers WHERE id = 1")[0] is None
    assert db.one("SELECT count(*) FROM khata_settings")[0] == 4


@pytest.fixture
def shop():
    db = Database(":memory:")
    try:
        yield Shop(db)
    finally:
        db.conn.close()


def test_expense_voice_confirm_undo_and_retry(shop):
    before = shop.state()["features"]["expenses"]["total_paise"]
    assert "Nakad ya UPI" in shop.handle("bijli ka bill dedh hazaar")["reply"]["text"]
    assert "₹1,500" in shop.handle("UPI se bhara")["reply"]["text"]
    assert shop.state()["features"]["expenses"]["total_paise"] == before
    result = shop.handle("haan", request_id="expense-confirm")
    assert result["card"]["pay_mode"] == "upi"
    assert shop.handle("haan", request_id="expense-confirm") == result
    assert shop.state()["features"]["expenses"]["total_paise"] == before + 150000
    shop.handle("galat ho gaya")
    assert shop.state()["features"]["expenses"]["total_paise"] == before


def test_drawer_voice_ambiguous_count_and_undo(shop):
    assert shop.handle("aaj ka galla 500")["ok"] is False
    assert shop.handle("galle mein 900 ya 950 rupaye hai")["state"]["pending"]["kind"] == "feature"
    result = shop.handle("900 rupaye")
    assert result["state"]["pending"]["kind"] == "confirm"
    assert result["card"]["counted_paise"] == 90000
    assert result["state"]["features"]["galla"]["latest_count"] is None
    assert shop.handle("haan")["state"]["features"]["galla"]["latest_count"]["amount_paise"] == 90000
    assert shop.handle("galat ho gaya")["state"]["features"]["galla"]["latest_count"] is None


def test_unrelated_bill_item_resumes_amount_follow_up(shop):
    assert shop.handle("galle se diye")["state"]["pending"]["kind"] == "feature"
    result = shop.handle("ek Maggi")
    assert result["state"]["pending"]["prompt"] == "Kitne rupaye?"
    assert "Aur pehle wala sawaal" in result["reply"]["text"]
    assert result["state"]["bill"]["total_paise"] == 1400


@pytest.mark.parametrize("phrase", ["aaj ka hisaab", "din ka hisaab", "aaj ka poora hisaab"])
def test_day_summary_uses_its_feature_intent(shop, phrase):
    reply = shop.handle(phrase)
    assert reply["intent"] == reply["card"]["type"] == "insights.day"
    assert shop.handle("aaj kitni sale hui")["intent"] == "sales_today"


def _summary_bill(shop, at, amount):
    bill = shop.db.run("INSERT INTO bills (shop_id, status, total_paise, created_at) VALUES (?, 'closed', ?, ?)",
                       (shop.shop_id, amount, iso(at)))
    shop.db.run("INSERT INTO bill_payments (shop_id, bill_id, mode, amount_paise) VALUES (?, ?, 'cash', ?)",
                (shop.shop_id, bill, amount))
    return bill


def test_kal_ka_hisaab_uses_yesterdays_ist_window(db, monkeypatch):
    monkeypatch.setattr(features, "now", lambda: NOW)
    shop = Shop(db, 2)
    yesterday = NOW - timedelta(days=1)
    old_bill = _summary_bill(shop, yesterday, 24000)
    _summary_bill(shop, NOW, 30000)
    shop.handle("You received Rs 125 on 28/11/2026. UPI Ref YEST0125")
    reply = shop.handle("kal ka hisaab", "voice")
    card = reply["card"]
    assert reply["intent"] == "insights.day" and card["yesterday"]
    assert card["start"] == "2026-11-28T00:00:00+05:30" and card["end"] == "2026-11-28T23:59:59+05:30"
    assert card["bill_ids"] == [old_bill]
    assert card["total_sales_paise"] == 24000 and card["upi_received_paise"] == 12500
    assert reply["reply"]["text"].startswith("Kal ka hisaab")


def test_is_hafte_kitna_bika_reads_the_weekly_billed_total(db, monkeypatch):
    monkeypatch.setattr(features, "now", lambda: NOW)
    shop = Shop(db, 2)
    _summary_bill(shop, NOW, 24000)
    _summary_bill(shop, NOW - timedelta(days=6), 12500)
    _summary_bill(shop, NOW - timedelta(days=7), 90000)
    reply = shop.handle("is hafte kitna bika", "voice")
    assert reply["intent"] == reply["card"]["type"] == "insights.week"
    assert len(reply["card"]["days"]) == 7
    assert "₹365" in reply["reply"]["text"]


@pytest.mark.parametrize("phrase", ["kisko kitna dena hai", "kisse kitna lena hai"])
def test_dues_phrases_read_the_top_five_with_ages(db, monkeypatch, phrase):
    monkeypatch.setattr(features, "now", lambda: NOW)
    shop = Shop(db, 2)
    for rank in range(1, 7):
        customer = credit.add_customer(shop.ctx, f"Account {rank}", f"खाता {rank}")
        credit.record(shop.ctx, customer, "credit", (7 - rank) * 10000, "Old udhaar",
                      at=NOW - timedelta(days=rank * 12))
    reply = shop.handle(phrase, "voice")
    assert reply["intent"] == reply["card"]["type"] == "insights.dues"
    customers = reply["card"]["customers"]
    assert [(row["name"], row["oldest_days"]) for row in customers] == [(f"Account {rank}", rank * 12) for rank in range(1, 6)]
    assert "Account 5 ₹200, sabse purana 60 din" in reply["reply"]["text"]
    assert "Account 6" not in reply["reply"]["text"]


def test_unitless_product_limit_stays_with_stock(shop):
    result = shop.handle("Maggi ka limit 3 rakho")
    assert result["intent"] == "stock.limit"
    assert result["card"]["op"] == "limit"


def test_insights_voice_limit_phone_reminder_and_links(shop):
    assert shop.handle("kisse paise lene hain")["card"]["type"] == "insights.dues"
    latest = shop.handle("Ramesh ki aakhiri sale dikhao")["card"]
    assert latest["type"] == "insights.bill"
    assert shop.handle("रमेश की आखिरी सेल दिखाओ")["card"] == latest
    assert shop.handle(f"bill number {latest['bill']['id']} dikhao")["card"] == latest
    assert shop.handle("Sunil ki limit paanch hazaar kar do")["state"]["pending"]["kind"] == "choose"
    assert "₹5,000" in shop.handle("Sunil Verma")["reply"]["text"]
    shop.handle("nahi")
    warning = shop.handle("Ramesh ko 3000 udhaar likho")
    assert "₹2,000" in warning["reply"]["text"] and "Phir bhi likhun" in warning["reply"]["text"]
    shop.handle("nahi")
    shop.handle("Ramesh ki limit paanch hazaar kar do")
    shop.handle("haan")
    assert "Phir bhi likhun" not in shop.handle("Ramesh ko 3000 udhaar likho")["reply"]["text"]
    shop.handle("nahi")
    before = shop.handle("Ramesh ko reminder bhej do")["link"]
    assert shop.handle("Ramesh ka number 900")["state"]["pending"]["kind"] == "feature"
    result = shop.handle("90 00 00 00 01")
    assert "90 00 00 00 01" in result["reply"]["text"]
    shop.handle("haan")
    assert shop.handle("Ramesh ko reminder bhej do")["link"]["url"].startswith("https://wa.me/919000000001?")
    shop.handle("galat ho gaya")
    assert shop.handle("Ramesh ko reminder bhej do")["link"] == before


def test_bill_total_voice_asks_when_two_bills_match(shop):
    yesterday = galla.day_start(shop.ctx.now()) - timedelta(hours=8)
    ids = [shop.db.run("""INSERT INTO bills (shop_id,status,total_paise,created_at)
        VALUES (1,'closed',50000,?)""", (iso(yesterday),)) for _ in range(2)]
    result = shop.handle("kal ka 500 wala bill")
    assert result["card"] is None
    assert [action["send"] for action in result["actions"]] == [f"bill number {i} dikhao" for i in reversed(ids)]
    selected = shop.handle(result["actions"][1]["send"])
    assert selected["card"]["bill"]["id"] == ids[0]


def test_split_checkout_updates_drawer_and_traces_undo(shop):
    shop.handle("Ramesh ki limit 1 rupaye kar do")
    shop.handle("haan")
    shop.handle("Ramesh ka bill")
    shop.handle("do kilo aata")
    original = shop.state()["features"]["galla"]["expected_paise"]
    prompt = shop.handle("aadha cash aadha udhaar Ramesh ke khaate mein")
    assert "Phir bhi likhun" in prompt["reply"]["text"]
    assert prompt["state"]["features"]["galla"]["expected_paise"] == original
    confirmed = shop.handle("haan")
    assert confirmed["state"]["features"]["galla"]["expected_paise"] == original + 4500
    assert shop.handle("galat ho gaya")["state"]["features"]["galla"]["expected_paise"] == original
    trace = shop.handle("Ramesh ki aakhiri sale dikhao")["card"]
    assert trace["bill"]["status"] == "void"
    assert [(part["mode"], part["amount_paise"]) for part in trace["payments"]] == [("cash", 4500), ("udhaar", 4500)]
    assert [entry["type"] for entry in trace["ledger"]] == ["credit", "reversal"]
    assert [entry["type"] for entry in trace["stock"]] == ["sale", "reversal"]
