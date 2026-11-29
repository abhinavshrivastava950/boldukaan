from datetime import datetime, timedelta

import pytest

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


@pytest.mark.parametrize(("phrase", "kind", "amount"), [
    ("galle mein 500 se shuru", "opening", 50000),
    ("aaj ka galla 500", "opening", 50000),
    ("galle se 200 doodh wale ko diye", "payout", 20000),
    ("galle mein 900 rupaye hai, hisaab milao", "count", 90000),
    ("galle mein 900 ya 950 rupaye hai", "count", None),
    ("गल्ले में शून्य रुपये हैं, हिसाब मिलाओ 0", "count", 0),
])
def test_drawer_parsing(phrase, kind, amount):
    assert galla.parse_drawer(tokenize(phrase)) == {"kind": kind, "amount_paise": amount}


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


def test_daily_summary_and_void_bill_trace(db):
    db.run("""INSERT INTO products (id,shop_id,name,name_hi,unit,price_paise,cost_paise,stock,reorder_level)
        VALUES (1,1,'Aata','आटा','kg',25000,10000,1,2), (2,2,'Tea','चाय','kg',20000,5000,0,2)""")
    db.run("INSERT INTO bills VALUES (1,1,1,'closed',50000,NULL,?,NULL)", (iso(EARLIER),))
    db.run("INSERT INTO bills VALUES (2,2,2,'closed',50000,NULL,?,NULL)", (iso(EARLIER),))
    db.run("""INSERT INTO bill_payments (shop_id,bill_id,mode,amount_paise)
        VALUES (1,1,'cash',20000),(1,1,'upi',15000),(1,1,'udhaar',15000),(2,2,'cash',50000)""")
    db.run("INSERT INTO bill_items VALUES (1,1,1,1,2,25000,50000)")
    db.run("INSERT INTO ledger (id,shop_id,customer_id,type,amount_paise,delta_paise,pay_mode,bill_id,created_at)"
           " VALUES (1,1,1,'credit',15000,15000,'udhaar',1,?)", (iso(EARLIER),))
    db.run("INSERT INTO ledger (id,shop_id,customer_id,type,amount_paise,delta_paise,pay_mode,created_at)"
           " VALUES (2,1,1,'payment',5000,-5000,'upi',?)", (iso(EARLIER),))
    db.run("""INSERT INTO stock_movements (shop_id,product_id,type,qty,ref_type,ref_id,created_at)
        VALUES (1,1,'sale',-2,'bill',1,?)""", (iso(EARLIER),))
    expense = expenses.record_expense(db, 1, EARLIER, "transport", 10000, "cash")
    report = insights.day_summary(db, 1, NOW)
    assert report["sales_paise"] == {"cash": 20000, "upi": 15000, "udhaar": 15000}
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


def test_unrelated_bill_item_exits_amount_follow_up(shop):
    assert shop.handle("galle se diye")["state"]["pending"]["kind"] == "feature"
    result = shop.handle("ek Maggi")
    assert result["state"]["pending"] is None
    assert result["state"]["bill"]["total_paise"] == 1400


@pytest.mark.parametrize("phrase", ["aaj ka hisaab", "din ka hisaab", "aaj ka poora hisaab"])
def test_day_summary_uses_its_feature_intent(shop, phrase):
    reply = shop.handle(phrase)
    assert reply["intent"] == reply["card"]["type"] == "insights.day"
    assert shop.handle("aaj kitni sale hui")["intent"] == "sales_today"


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
