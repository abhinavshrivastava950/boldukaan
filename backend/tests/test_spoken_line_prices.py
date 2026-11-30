import pytest

from app.db import Database
from app.engine import Shop
from app.services import sales


@pytest.fixture
def shop():
    db = Database(":memory:")
    yield Shop(db)
    db.conn.close()


@pytest.mark.parametrize(("command", "name", "paise"), [
    ("20 rupaye ka dhaniya", "Dhaniya", 2000),
    ("50 ka paneer", "Paneer", 5000),
    ("२० रुपये का धनिया", "Dhaniya", 2000),
    ("५० का पनीर", "Paneer", 5000),
])
def test_unknown_amount_only_items_use_the_spoken_amount_without_a_price_question(shop, command, name, paise):
    result = shop.handle(command)
    assert result["intent"] == "add_items" and result["status"] == "done"
    [item] = result["state"]["bill"]["items"]
    assert (item["name"], item["line_paise"], item["quantity_known"]) == (name, paise, False)
    assert f"₹{paise // 100} ka {name}" in result["reply"]["text"]
    assert result["state"]["pending"] is None


def test_amount_only_line_survives_checkout_and_undo_without_inventing_stock(shop):
    added = shop.handle("50 ka paneer")
    pid = added["state"]["bill"]["items"][0]["product_id"]
    assert shop.handle("cash mein bill bana do")["status"] == "asked"
    saved = shop.handle("haan")
    assert saved["events"][0]["total_paise"] == 5000
    [bill] = sales.bills(shop.ctx, limit=1)
    assert bill["items"][0]["line_paise"] == 5000
    assert not bill["items"][0]["quantity_known"]
    assert shop.product(pid)["price_paise"] == 0 and shop.product(pid)["stock"] == 0
    restored = shop.handle("galat ho gaya")
    assert restored["state"]["bill"]["total_paise"] == 5000
    assert shop.handle("galat ho gaya")["state"]["bill"]["total_paise"] == 0
    question = shop.handle("ek kilo paneer")
    assert "kilo ka daam" in question["reply"]["text"]
    assert "1 kg = ₹300" in shop.handle("300 rupaye kilo")["reply"]["text"]
    assert shop.handle("haan")["state"]["bill"]["total_paise"] == 30000
    assert shop.product(pid)["price_paise"] == 30000


def test_known_amount_line_keeps_the_exact_amount_and_does_not_merge_into_a_weighed_line(shop):
    shop.handle("ek litre tel")
    priced = shop.handle("50 rupaye ka tel")
    bill = priced["state"]["bill"]
    assert [item["line_paise"] for item in bill["items"]] == [16500, 5000]
    assert bill["total_paise"] == 21500
    assert shop.handle("galat ho gaya")["state"]["bill"]["total_paise"] == 16500


def test_refunding_an_unweighed_line_returns_the_exact_cash_without_changing_stock(shop):
    pid = shop.handle("50 ka paneer")["state"]["bill"]["items"][0]["product_id"]
    shop.handle("cash mein bill bana do")
    shop.handle("haan")
    preview = shop.handle("paneer wapas aaya")
    assert preview["card"]["returned_paise"] == 5000
    saved = shop.handle("haan")
    assert saved["status"] == "done" and shop.product(pid)["stock"] == 0
    assert shop.handle("galat ho gaya")["status"] == "done"
    assert shop.product(pid)["stock"] == 0


def test_spoken_price_and_quantity_confirm_together_and_share_an_undo(shop):
    review = shop.handle("ek kilo aloo 30 rupaye")
    assert review["intent"] == "set_price" and review["status"] == "asked"
    assert "Aloo ₹30 ek kilo, 1 kg = ₹30 bill mein jodun?" in review["reply"]["text"]
    assert review["state"]["bill"]["items"] == []
    saved = shop.handle("haan")
    [aloo] = saved["state"]["bill"]["items"]
    assert (aloo["qty"], aloo["unit"], aloo["line_paise"]) == (1, "kg", 3000)
    assert shop.product(aloo["product_id"])["price_paise"] == 3000
    assert saved["undo_available"] is True
    assert shop.handle("galat ho gaya")["state"]["bill"]["items"] == []
    assert not any(product["name"] == "Aloo" for product in shop.products())


def test_inline_total_and_per_unit_price_are_distinct(shop):
    assert "2 kg = ₹60" in shop.handle("do kilo aloo 60 rupaye")["reply"]["text"]
    shop.handle("nahi")
    assert "2 kg = ₹60" in shop.handle("do kilo aloo 30 rupaye kilo")["reply"]["text"]
    assert shop.handle("haan")["state"]["bill"]["total_paise"] == 6000
