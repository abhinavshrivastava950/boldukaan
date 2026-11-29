import json

import pytest

from app import features
from app.db import Database
from app.engine import Shop


@pytest.fixture
def shop():
    return Shop(Database(":memory:"))


def test_named_and_numbered_bills_and_targeted_undo(shop):
    first = shop.handle("do Maggi")["state"]["active_bill"]["id"]
    result = shop.handle("agla customer")
    assert [bill["total_paise"] for bill in result["state"]["open_bills"]] == [2800, 0]
    assert shop.handle("Sunil ka bill")["state"]["pending"]["kind"] == "choose"
    assert shop.handle("Sunil Sharma")["state"]["active_bill"]["label"] == "Sunil Sharma"
    shop.handle("do kilo aata")
    assert shop.handle("aata teen kilo kar do")["state"]["bill"]["total_paise"] == 13500
    assert shop.handle("pehla bill")["state"]["active_bill"]["id"] == first
    assert shop.handle("Maggi do se ek kar do")["state"]["bill"]["total_paise"] == 1400
    assert shop.handle("ek Maggi aur")["state"]["bill"]["total_paise"] == 2800
    assert shop.handle("kitna hua")["reply"]["text"] == "Abhi total ₹28 hai."
    assert shop.handle("Sunil wala bill")["state"]["pending"]["kind"] == "choose"
    assert shop.handle("Sunil Sharma")["state"]["bill"]["total_paise"] == 13500
    result = shop.handle("galat ho gaya")
    assert result["state"]["active_bill"]["id"] == first
    assert [bill["total_paise"] for bill in result["state"]["open_bills"]] == [1400, 13500]
    assert not shop.handle("Ramesh wala bill")["ok"]


def test_split_readback_commits_once_and_voids_all_parts(shop):
    cid = next(c["id"] for c in shop.customers() if c["name"] == "Ramesh Kumar")
    aata = next(product for product in shop.products() if product["name"] == "Aata")
    balance = shop.balance(cid)
    shop.handle("Ramesh ka bill")
    first = shop.handle("paanch kilo aata")["state"]["active_bill"]["id"]
    shop.handle("naya bill")
    second = shop.handle("ek Maggi")["state"]["active_bill"]["id"]
    shop.handle("Ramesh wala bill")
    result = shop.handle("dedh sau UPI, baaki Ramesh ke khaate mein")
    assert result["status"] == "asked"
    assert result["events"] == []
    assert "₹150 UPI" in result["reply"]["text"]
    assert "₹75 Ramesh Kumar" in result["reply"]["text"]
    assert shop.balance(cid) == balance
    assert shop.product(aata["id"])["stock"] == aata["stock"]
    confirmed = shop.handle("haan", request_id="confirm-split")
    assert confirmed["state"]["active_bill"]["id"] == second
    assert shop.handle("haan", request_id="confirm-split") == confirmed
    assert shop.balance(cid) == balance + 7500
    assert shop.product(aata["id"])["stock"] == aata["stock"] - 5
    bill_id = shop.db.one("SELECT MAX(id) FROM bills WHERE shop_id = 1")[0]
    assert confirmed["card"] == {"type": "bill.closed", "bill_id": bill_id, "payment": "split"}
    assert [event["type"] for event in confirmed["events"]] == ["stock_changed", "credit_written", "bill_closed"]
    assert confirmed["events"][-1] == {
        "type": "bill_closed", "bill_id": bill_id, "status": "split", "total_paise": 22500,
        "payments": [{"mode": "upi", "amount_paise": 15000}, {"mode": "udhaar", "amount_paise": 7500}],
    }
    payments = shop.db.q("SELECT mode, amount_paise FROM bill_payments WHERE shop_id = 1 AND bill_id = ? ORDER BY id",
                         (bill_id,))
    assert [tuple(payment) for payment in payments] == [("upi", 15000), ("udhaar", 7500)]
    result = shop.handle("galat ho gaya")
    assert result["events"][-1] == {"type": "bill_voided", "bill_id": bill_id}
    assert result["state"]["active_bill"]["id"] == first
    assert [bill["total_paise"] for bill in result["state"]["open_bills"]] == [22500, 1400]
    assert shop.balance(cid) == balance
    assert shop.product(aata["id"])["stock"] == aata["stock"]
    ledger = shop.db.q("SELECT type, delta_paise FROM ledger WHERE shop_id = 1 AND bill_id = ? ORDER BY id", (bill_id,))
    assert [tuple(row) for row in ledger] == [("credit", 7500), ("reversal", -7500)]


def test_invalid_split_and_customer_choice_leave_all_records_untouched(shop):
    shop.handle("teen kilo aata")
    rows = shop.db.one("SELECT COUNT(*) FROM bills WHERE shop_id = 1")[0]
    assert shop.handle("200 cash baaki UPI")["status"] == "asked"
    assert shop.state()["pending"] is None
    assert shop.handle("100 cash 35 UPI 10")["status"] == "asked"
    assert shop.state()["pending"] is None
    assert not shop.handle("haan")["ok"]
    assert shop.handle("sau cash baaki UPI")["state"]["pending"]["kind"] == "confirm"
    shop.handle("nahi")
    result = shop.handle("aadha cash aadha udhaar")
    assert result["state"]["pending"]["kind"] == "name"
    result = shop.handle("Sunil")
    assert result["state"]["pending"]["kind"] == "choose"
    result = shop.handle("Sunil Verma")
    assert result["state"]["pending"]["kind"] == "confirm"
    assert "₹67.50 cash" in result["reply"]["text"]
    assert shop.db.one("SELECT COUNT(*) FROM bills WHERE shop_id = 1")[0] == rows


def test_line_warning_and_core_events_run_in_the_transaction(monkeypatch):
    class Observer(features.Feature):
        name = "observer"
        schema = "CREATE TABLE observer_event (shop_id INTEGER, name TEXT, payload TEXT)"

        def line_check(self, ctx, product, qty):
            assert ctx.db.conn.in_transaction
            if product["name"] == "Maggi":
                return (f"Maggi {qty:g} check karein.", "मैगी देख लीजिए।")

        def on_event(self, ctx, event, data):
            assert ctx.db.conn.in_transaction
            ctx.db.run("INSERT INTO observer_event VALUES (?, ?, ?)", (ctx.shop_id, event, json.dumps(data)))

    monkeypatch.setattr(features, "FEATURES", [Observer()])
    shop = Shop(Database(":memory:"))
    result = shop.handle("do Maggi aur ek Bread")
    assert "Phir bhi bill banaun?" in result["reply"]["text"]
    assert result["state"]["bill"]["items"] == []
    assert shop.handle("nahi")["state"]["bill"]["items"] == []
    assert shop.handle("do Maggi aur ek Bread")["status"] == "asked"
    assert shop.handle("haan")["state"]["bill"]["count"] == 2
    shop.handle("aadha cash aadha udhaar Ramesh ke khaate mein")
    shop.handle("haan")
    shop.handle("galat ho gaya")
    shop.handle("Ramesh ne 20 UPI se diye")
    shop.handle("haan")
    events = {}
    names = []
    for row in shop.db.q("SELECT name, payload FROM observer_event WHERE shop_id = 1 ORDER BY rowid"):
        names.append(row["name"])
        events.setdefault(row["name"], []).append(json.loads(row["payload"]))
    assert names == ["stock_changed", "stock_changed", "credit_written", "bill_closed",
                      "stock_changed", "stock_changed", "bill_voided", "payment_recorded"]
    closed = events["bill_closed"][0]
    voided = events["bill_voided"][0]
    assert closed["bill_id"] == voided["bill_id"]
    assert closed["ledger_id"] == events["credit_written"][0]["ledger_id"]
    assert closed["movement_ids"] == [event["movement_id"] for event in events["stock_changed"][:2]]
    assert voided["movement_ids"] == [event["movement_id"] for event in events["stock_changed"][2:]]
    assert all(event["bill_id"] == closed["bill_id"] for event in events["stock_changed"])
    assert shop.db.one("SELECT reverses_id FROM ledger WHERE shop_id = 1 AND id = ?",
                       (voided["ledger_ids"][0],))[0] == closed["ledger_id"]
