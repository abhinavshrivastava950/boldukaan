import pytest

from app.db import Database
from app.engine import Shop
from app.services import credit


@pytest.fixture
def shop():
    db = Database(":memory:")
    yield Shop(db)
    db.conn.close()


@pytest.mark.parametrize(("spoken", "name", "amount"), [
    ("Raju ko 200 udhaar likho", "Raju", 20000),
    ("Raju se 200 lene hain", "Raju", 20000),
    ("Raju ko 200 ka saaman udhaar diya", "Raju", 20000),
    ("put 200 on Raju's account", "Raju", 20000),
    ("राजू का ₹200 चढ़ा दो", "Raju", 20000),
    ("Sunita owes 75 more", "Sunita", 7500),
    ("Sunil Gupta 200 udhaar likho", "Sunil Gupta", 20000),
    ("200 Sunil Gupta udhaar likho", "Sunil Gupta", 20000),
    ("Sohan Lal ka 200 chadha do", "Sohan Lal", 20000),
])
def test_new_customer_and_credit_share_one_confirm(shop, spoken, name, amount):
    before = {c["id"]: shop.balance(c["id"]) for c in shop.customers()}
    preview = shop.handle(spoken)
    assert preview["intent"] == "credit_amount"
    assert preview["reply"]["text"] == f"Naya khata {name}, ₹{amount // 100} udhaar likhun?"
    assert preview["events"] == []
    assert [c["id"] for c in shop.customers()] == list(before)
    saved = shop.handle("haan", request_id="confirm-udhaar")
    assert saved["status"] == "done" and saved["undo_available"]
    assert [event["type"] for event in saved["events"]] == ["credit_written"]
    [customer] = [c for c in shop.customers() if c["id"] not in before]
    assert customer["name"] == name and shop.balance(customer["id"]) == amount
    assert {cid: shop.balance(cid) for cid in before} == before
    replay = shop.handle("haan", request_id="confirm-udhaar")
    assert replay["events"] == saved["events"]
    assert len(credit.history(shop.ctx, customer["id"])) == 1


@pytest.mark.parametrize("spoken", ["Sunil ke upar 200", "put 200 on Sunil’s account", "सुनील को 200 उधार लिखो"])
def test_an_ambiguous_first_name_waits_for_a_choice_and_confirm(shop, spoken):
    preview = shop.handle(spoken)
    assert preview["state"]["pending"]["kind"] == "choose"
    assert [option["send"] for option in preview["actions"]] == ["Sunil Sharma", "Sunil Verma"]
    assert shop.handle("haan")["events"] == []
    picked = shop.handle("Sunil Verma")
    assert "Sunil Verma" in picked["reply"]["text"] and picked["events"] == []
    credit_event = shop.handle("haan")["events"][0]
    [verma] = [c for c in shop.customers() if c["name"] == "Sunil Verma"]
    assert credit.history(shop.ctx, verma["id"])[0]["id"] == credit_event["ledger_id"]


def test_cancel_leaves_no_new_account_or_credit(shop):
    shop.handle("Raju ke naam 200 likh do")
    assert shop.handle("nahi")["events"] == []
    assert all(c["name"] != "Raju" for c in shop.customers())


def test_existing_open_bill_is_unchanged_by_amount_only_credit(shop):
    bill = shop.handle("ek Maggi")["state"]["bill"]
    shop.handle("Raju ke naam 200 likh do")
    assert shop.handle("haan")["state"]["bill"] == bill


def test_account_created_during_review_requires_a_fresh_readback(shop):
    shop.handle("Raju ke naam 200 likh do")
    customer_id = credit.add_customer(shop.ctx, "Raju Sharma", "राजू शर्मा")
    renamed = shop.handle("haan")
    assert renamed["status"] == "asked" and "Raju Sharma" in renamed["reply"]["text"]
    assert shop.balance(customer_id) == 0 and renamed["events"] == []
    assert shop.handle("haan")["status"] == "done"
    assert shop.balance(customer_id) == 20000


def test_distinct_hindi_name_is_not_split_into_a_customer_and_case_suffix(shop):
    kam = credit.add_customer(shop.ctx, "Kam Mehta", "कम मेहता")
    result = shop.handle("Kamla 200 udhaar likho", language="hi-IN")
    assert result["reply"]["text"] == "Naya khata Kamla, ₹200 udhaar likhun?"
    shop.handle("haan")
    assert shop.balance(kam) == 0
