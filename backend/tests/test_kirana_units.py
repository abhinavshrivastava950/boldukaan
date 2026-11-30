import pytest

from app.db import Database
from app.engine import Shop
from app.services import inventory, shops


@pytest.fixture
def shop():
    db = Database(":memory:")
    yield Shop(db)
    db.conn.close()


@pytest.mark.parametrize(("speech", "name", "qty", "unit", "total_paise", "readback"), [
    ("1 kilo doodh", "Doodh", 2, "packet", 6000, "1 litre Doodh (2 packet)"),
    ("aadha kilo doodh", "Doodh", 1, "packet", 3000, "500 ml Doodh (1 packet)"),
    ("आधा किलो दूध", "Doodh", 1, "packet", 3000, "500 ml Doodh (1 packet)"),
    ("do kilo doodh", "Doodh", 4, "packet", 12000, "2 litre Doodh (4 packet)"),
    ("half kg milk", "Doodh", 1, "packet", 3000, "500 ml Doodh (1 packet)"),
    ("1 kg milk", "Doodh", 2, "packet", 6000, "1 litre Doodh (2 packet)"),
    ("500 मिली दूध", "Doodh", 1, "packet", 3000, "500 ml Doodh (1 packet)"),
    ("500ml milk", "Doodh", 1, "packet", 3000, "500 ml Doodh (1 packet)"),
    ("dedh kilo doodh", "Doodh", 3, "packet", 9000, "1½ litre Doodh (3 packet)"),
    ("dhai kilo doodh", "Doodh", 5, "packet", 15000, "2½ litre Doodh (5 packet)"),
    ("250 gram ghee", "Ghee", .25, "litre", 15000, "¼ litre Ghee"),
    ("250gm ghee", "Ghee", .25, "litre", 15000, "¼ litre Ghee"),
    ("250 g ghee", "Ghee", .25, "litre", 15000, "¼ litre Ghee"),
    ("२५० ग्राम घी", "Ghee", .25, "litre", 15000, "¼ litre Ghee"),
    ("dhai sau gram ghee", "Ghee", .25, "litre", 15000, "¼ litre Ghee"),
    ("ढाई सौ ग्राम घी", "Ghee", .25, "litre", 15000, "¼ litre Ghee"),
    ("1 kilo tel", "Sarson Tel", 1, "litre", 16500, "1 litre Sarson Tel"),
    ("1 litre aata", "Aata", 1, "kg", 4500, "1 kg Aata"),
    ("250 ml aata", "Aata", .25, "kg", 1125, "¼ kg Aata"),
    ("paav kilo ghee", "Ghee", .25, "litre", 15000, "¼ litre Ghee"),
    ("pauna kilo ghee", "Ghee", .75, "litre", 45000, "¾ litre Ghee"),
    ("sawa kilo ghee", "Ghee", 1.25, "litre", 75000, "1¼ litre Ghee"),
])
def test_spoken_measures_become_safe_sale_quantities(shop, speech, name, qty, unit, total_paise, readback):
    result = shop.handle(speech)
    assert result["status"] == "done"
    bill = result["state"]["bill"]
    [item] = bill["items"]
    assert (item["name"], item["qty"], item["unit"], bill["total_paise"]) == (name, qty, unit, total_paise)
    assert readback in result["reply"]["text"]
    if unit == "packet":
        assert "यानी" in result["reply"]["say"]


@pytest.mark.parametrize(("measure", "answer"), [
    ("250 ml doodh", "1 packet"),
    ("paav kilo doodh", "ek packet doodh"),
    ("pauna kilo doodh", "500 ml doodh"),
    ("sawa kilo doodh", "500 ml"),
])
def test_fractional_pack_requires_an_explicit_whole_quantity(shop, measure, answer):
    preview = shop.handle(f"ek Maggi, {measure}")
    assert preview["status"] == "asked"
    assert "Kitne poore packet chahiye?" in preview["reply"]["text"]
    assert "500 ml" in preview["reply"]["text"]
    assert preview["state"]["bill"]["items"] == []
    assert shop.handle("haan")["state"]["bill"]["items"] == []
    result = shop.handle(answer)
    assert result["status"] == "done"
    assert result["state"]["pending"] is None
    assert result["state"]["bill"]["total_paise"] == 4400
    assert "500 ml Doodh (1 packet)" in result["reply"]["text"]


def test_large_measured_line_keeps_the_bill_unchanged_until_confirmed(shop):
    preview = shop.handle("51 kilo doodh")
    assert preview["status"] == "asked"
    assert "51 litre Doodh (102 packet), ₹3,060" in preview["reply"]["text"]
    assert "Phir bhi bill banaun?" in preview["reply"]["text"]
    assert preview["state"]["bill"]["total_paise"] == 0
    assert shop.handle("nahi")["state"]["bill"]["total_paise"] == 0
    shop.handle("51 kilo doodh")
    saved = shop.handle("haan")
    assert (saved["state"]["bill"]["items"][0]["qty"], saved["state"]["bill"]["total_paise"]) == (102, 306000)


def test_large_guard_also_checks_the_existing_quantity_on_the_same_line(shop):
    shop.handle("30 litre tel")
    if shop.state()["pending"]:
        shop.handle("haan")  # The stock warning is separate from quantity sanity.
    preview = shop.handle("21 kilo tel")
    assert preview["status"] == "asked"
    assert "51 litre Sarson Tel" in preview["reply"]["text"]
    assert preview["state"]["bill"]["items"][0]["qty"] == 30


def test_credit_checkout_reads_back_the_pack_conversion(shop):
    preview = shop.handle("Ramesh ko 1 kilo doodh udhaar likho")
    assert preview["intent"] == "checkout_udhaar"
    assert preview["status"] == "asked"
    assert "1 litre Doodh (2 packet)" in preview["reply"]["text"]
    assert "₹60" in preview["reply"]["text"]
    saved = shop.handle("haan")
    assert any(event["type"] == "bill_closed" and event["total_paise"] == 6000 for event in saved["events"])


def test_unknown_milk_keeps_the_catalogue_sale_unit_when_asking_its_price(shop):
    empty = Shop(shop.db, shops.create(shop.db, "Empty shop", "Owner"))
    assert "litre ka daam" in empty.handle("1 kilo doodh")["reply"]["text"]
    assert "1 litre = ₹60" in empty.handle("60 rupaye litre")["reply"]["text"]
    saved = empty.handle("haan")
    [milk] = saved["state"]["bill"]["items"]
    assert (milk["unit"], milk["qty"], milk["line_paise"]) == ("litre", 1, 6000)


def test_dahi_sold_by_the_litre_uses_its_configured_sale_unit(shop):
    inventory.add_product(shop.ctx, name="Dahi", name_hi="दही", unit="litre", price_paise=9000, opening_stock=3)
    result = shop.handle("aadha kilo dahi")
    [dahi] = result["state"]["bill"]["items"]
    assert (dahi["unit"], dahi["qty"], dahi["line_paise"]) == ("litre", .5, 4500)
