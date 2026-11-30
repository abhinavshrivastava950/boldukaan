import pytest

from app.db import Database
from app.engine import Shop
from app.services import inventory, shops


@pytest.fixture
def shop():
    instance = Shop(Database(":memory:"))
    try:
        yield instance
    finally:
        instance.db.conn.close()


def named(shop, name):
    return next(p for p in shop.products() if p["name"] == name)


def test_received_stock_confirms_money_and_retries_once(shop):
    surf = named(shop, "Surf")
    review = shop.handle("Sharma se 12 Surf aaye, 780 ka bill")
    assert review["card"]["type"] == "stock.confirm"
    assert review["card"]["amount_paise"] == 78000
    assert "₹780" in review["reply"]["text"] and "780 रुपये" in review["reply"]["say"]
    assert named(shop, "Surf")["stock"] == surf["stock"]
    saved = shop.handle("haan", request_id="surf-arrival")
    assert shop.handle("haan", request_id="surf-arrival") == saved
    assert named(shop, "Surf")["stock"] == surf["stock"] + 12
    assert shop.db.one("SELECT COUNT(*) AS n FROM purchases WHERE supplier = 'Sharma'")["n"] == 1
    assert shop.handle("galat ho gaya")["ok"]
    assert named(shop, "Surf") == surf


def test_sack_weight_clarification_and_reuse(shop):
    flour = named(shop, "Aata")
    result = shop.handle("mandi se das bori aata aaya, bara sau ka")
    assert "Ek bori kitne kilo" in result["reply"]["text"]
    assert named(shop, "Aata")["pack_size"] is None
    review = shop.handle("paanch kilo")
    assert review["card"]["qty"] == 50
    shop.handle("haan")
    assert named(shop, "Aata")["stock"] == flour["stock"] + 50
    review = shop.handle("do bori aata aaye")
    assert review["card"]["qty"] == 10
    shop.handle("nahi")
    assert named(shop, "Aata")["stock"] == flour["stock"] + 50
    shop.handle("galat ho gaya")
    assert named(shop, "Aata") == flour


def test_damage_count_and_reorder_voice(shop):
    eggs = named(shop, "Ande")
    assert shop.handle("do ande toot gaye")["card"]["op"] == "damage"
    shop.handle("haan")
    assert named(shop, "Ande")["stock"] == eggs["stock"] - 2
    shop.handle("galat ho gaya")
    assert named(shop, "Ande")["stock"] == eggs["stock"]
    original = named(shop, "Aata")
    assert shop.handle("aata ka stock 3 kilo kar do")["card"]["op"] == "count"
    state = shop.handle("haan")["state"]["features"]["stock"]
    flour = next(item for item in state["products"] if item["name"] == "Aata")
    assert flour["stock"] == 3
    assert flour["price_paise"] == original["price_paise"]
    assert named(shop, "Aata")["stock"] == 3
    assert shop.handle("aata ka limit 3 kilo rakho")["card"]["op"] == "limit"
    shop.handle("haan")
    assert named(shop, "Aata")["reorder_level"] == 3
    groups = shop.handle("kal kya mangwana hai")["card"]["groups"]
    assert any(item["name"] == "Aata" for group in groups for item in group["items"])
    shop.handle("galat ho gaya")
    assert named(shop, "Aata")["reorder_level"] == original["reorder_level"]
    shop.handle("galat ho gaya")
    assert named(shop, "Aata") == original


def test_ambiguous_product_requires_selection(shop):
    bread = named(shop, "Bread")
    surf = named(shop, "Surf")
    shop.db.run("""UPDATE products SET aliases = '["bread","surf"]'
                   WHERE shop_id = ? AND id IN (?, ?)""", (shop.shop_id, bread["id"], surf["id"]))
    result = shop.handle("aaj 3 bread aaye")
    assert len(result["actions"]) == 2
    assert named(shop, "Bread")["stock"] == bread["stock"]
    assert named(shop, "Surf")["stock"] == surf["stock"]
    review = shop.handle(result["actions"][1]["send"])
    assert review["card"]["item"] == "Surf"
    shop.handle("haan")
    assert named(shop, "Surf")["stock"] == surf["stock"] + 3


def test_customer_request_uses_confirm_then_arrival_then_undo(shop):
    review = shop.handle("Sunil ko Maggi aate hi batana")
    assert len(review["actions"]) == 2
    chosen = shop.handle("Sunil Verma")
    assert chosen["card"]["customer"] == "Sunil Verma"
    shop.handle("haan")
    result = shop.handle("customers ke liye kya mangwana hai")
    assert any(r["customer_name"] == "Sunil Verma" for r in result["card"]["items"])
    shop.handle("aaj 20 Maggi aaye")
    received = shop.handle("haan")
    assert received["card"]["ready"][0]["customer_name"] == "Sunil Verma"
    assert received["link"]["url"].startswith("https://wa.me/")
    assert shop.handle("ready requests")["card"]["items"]
    shop.handle("galat ho gaya")
    assert shop.handle("ready requests")["card"]["items"] == []
    shop.handle("galat ho gaya")
    assert not any(r["customer_name"] == "Sunil Verma" for r in
                   shop.handle("customers ke liye kya mangwana hai")["card"]["items"])


def test_voice_reports_name_the_period(shop):
    today = shop.handle("aaj ka munafa")
    assert today["card"]["estimated"] and "Aaj" in today["reply"]["text"]
    assert "andaaza" in today["reply"]["text"]
    assert shop.handle("is hafte kitna kamaya")["card"]["period"] == "Is hafte"
    assert shop.handle("sabse zyada kya bik raha hai")["card"]["period"] == "Is hafte"
    trend = shop.handle("is hafte vs pichhle hafte")
    assert "Pichhle hafte" in trend["reply"]["text"]
    assert trend["card"]["previous_until"] == trend["card"]["from"]


def test_supplier_replacement_arrives_once(shop):
    product = named(shop, "Maggi")
    shop.handle("Ramesh ko Maggi aate hi batana")
    shop.handle("haan")
    event = {"event_id": 5, "product_id": product["id"], "qty": 2}
    with shop.db.transaction():
        shop.emit("supplier_replacement", **event)
        shop.emit("supplier_replacement", **event)
    assert named(shop, "Maggi")["stock"] == product["stock"] + 2
    assert shop.handle("ready requests")["card"]["items"][0]["customer_name"] == "Ramesh Kumar"
    with shop.db.transaction():
        shop.emit("supplier_replacement", event_id=6, product_id=product["id"], qty=-2, reverses_id=5)
    assert named(shop, "Maggi")["stock"] == product["stock"]
    assert shop.handle("ready requests")["card"]["items"] == []


def test_ready_requests_follow_record_api_stock_reversal(shop):
    product = named(shop, "Maggi")
    shop.handle("Ramesh ko Maggi aate hi batana")
    shop.handle("haan")
    with shop.db.transaction():
        arrival = inventory.move(shop.ctx, product["id"], "stock_in", 2)
    assert shop.state()["features"]["requests"]["ready"][0]["customer_name"] == "Ramesh Kumar"
    with shop.db.transaction():
        inventory.reverse(shop.ctx, arrival["id"])
    assert shop.state()["features"]["requests"]["ready"] == []
    assert shop.handle("customers ke liye kya mangwana hai")["card"]["items"][-1]["customer_name"] == "Ramesh Kumar"


def test_replacement_updates_stock_through_supplier_voice_flow(shop):
    product = named(shop, "Surf")
    preview = shop.handle("Sharma wale ne Surf ke das ke saath do free bole the. "
                          "₹960 ka bill hai, lekin das hi aaye.")
    assert preview["card"]["pending_qty"] == 2
    shop.handle("haan")
    shop.handle("Sharma ne ek packet de diya")
    assert shop.handle("haan")["card"]["issue"]["pending_qty"] == 1
    assert named(shop, "Surf")["stock"] == product["stock"] + 1
    shop.handle("galat ho gaya")
    assert named(shop, "Surf")["stock"] == product["stock"]


def test_reorder_uses_the_named_supplier_directory(shop):
    shop.handle("Gupta se 20 aata aaye")
    shop.handle("haan")
    shop.handle("aata ka stock 1 kilo kar do")
    shop.handle("haan")
    groups = shop.handle("kal kya mangwana hai")["card"]["groups"]
    gupta = next(group for group in groups if group["supplier"] == "Gupta Wholesale")
    assert [item["name"] for item in gupta["items"]] == ["Aata"]
    assert gupta["draft"].startswith("https://wa.me/")


def test_low_stock_billing_warns_before_adding(shop):
    shop.handle("aata ka stock ek kilo kar do")
    shop.handle("haan")
    result = shop.handle("do kilo aata")
    assert "Stock mein sirf 1 kg Aata hai." in result["reply"]["text"]
    assert result["reply"]["text"].count("bill banaun?") == 1
    assert result["state"]["bill"]["items"] == []
    assert shop.handle("nahi")["state"]["bill"]["items"] == []
    shop.handle("do kilo aata")
    assert shop.handle("haan")["state"]["bill"]["items"][0]["qty"] == 2


def test_low_stock_checks_the_full_bill_quantity(shop):
    shop.handle("aata ka stock do kilo kar do")
    shop.handle("haan")
    shop.handle("ek kilo aata")
    assert shop.handle("aur ek kilo aata")["status"] == "done"
    result = shop.handle("aur ek kilo aata")
    assert "Phir bhi bill banaun?" in result["reply"]["text"]
    assert result["state"]["bill"]["items"][0]["qty"] == 2
    assert shop.handle("haan")["state"]["bill"]["items"][0]["qty"] == 3


def test_uncounted_product_does_not_warn_after_the_first_sale(shop):
    blank = Shop(shop.db, shop_id=shops.create(shop.db, "Nayi Kirana", "Meena"))
    assert blank.handle("ek Parle-G")["state"]["pending"]["kind"] == "price"
    assert blank.handle("10 rupaye")["state"]["pending"]["kind"] == "confirm"
    assert blank.handle("haan")["status"] == "done"
    assert blank.handle("cash mil gaya")["status"] == "asked"
    assert blank.handle("haan")["status"] == "done"
    assert [row["type"] for row in blank.db.q(
        "SELECT type FROM stock_movements WHERE shop_id = ?", (blank.shop_id,)
    )] == ["sale"]

    second = blank.handle("ek Parle-G")
    assert second["status"] == "done" and second["reply"]["tone"] == "ok"
    assert "stock" not in second["reply"]["text"].lower()


def test_price_sanity_warns_on_itemized_udhaar_before_writing(shop):
    ramesh = next(c for c in shop.customers() if c["name"] == "Ramesh Kumar")
    before = shop.balance(ramesh["id"])
    assert shop.handle("1 packet tel 1500 rupaye udhaar")["state"]["pending"]["kind"] == "name"
    review = shop.handle("Ramesh")
    assert review["status"] == "asked"
    assert "Sarson Tel ka daam ₹165 hai, aapne ₹1,500 bola. Sahi hai?" in review["reply"]["text"]
    assert "1500 रुपये" in review["reply"]["say"]
    assert shop.balance(ramesh["id"]) == before
    assert shop.handle("haan")["status"] == "done"
    assert shop.balance(ramesh["id"]) == before + 16500


def test_corrected_rupees_worth_stays_amount_based_in_udhaar_bill(shop):
    ramesh = next(c for c in shop.customers() if c["name"] == "Ramesh Kumar")
    before = shop.balance(ramesh["id"])
    review = shop.handle("tel 1500 nahi 140 ka udhaar Ramesh ko")
    assert review["status"] == "asked"
    assert "₹140 Ramesh Kumar ke khaate mein likhun?" in review["reply"]["text"]
    assert "₹23,100" not in review["reply"]["text"]
    assert review["state"]["bill"]["total_paise"] == 14000
    assert shop.balance(ramesh["id"]) == before
    assert shop.handle("haan")["status"] == "done"
    assert shop.balance(ramesh["id"]) == before + 14000


def test_trailing_price_correction_keeps_the_packet_and_reads_back_the_corrected_quote(shop):
    phrase = "Pintu auto ko 1 packet tel 1500 rupaye udhaar likh do are ruko 140 ka hai"
    review = shop.handle(phrase)
    assert review["status"] == "asked"
    assert review["filtered"] == []
    assert "₹165 Pintu Auto ke khaate mein likhun?" in review["reply"]["text"]
    assert "Sarson Tel ka daam ₹165 hai, aapne ₹140 bola." in review["reply"]["text"]
    assert "₹1,500" not in review["reply"]["text"]
    item, = review["state"]["bill"]["items"]
    assert (item["name"], item["qty"]) == ("Sarson Tel", 1)
    assert all(c["name"] != "Pintu Auto" for c in shop.customers())


def test_price_sanity_survives_the_counted_stock_question(shop):
    shop.handle("aata ka stock 1 kilo kar do")
    shop.handle("haan")
    first = shop.handle("Ramesh ko do kilo aata 15 rupaye udhaar")
    assert "Phir bhi bill banaun?" in first["reply"]["text"]
    second = shop.handle("haan")
    assert second["status"] == "asked"
    assert "Aata ka daam ₹90 hai, aapne ₹15 bola." in second["reply"]["text"]


@pytest.mark.parametrize(("command", "warn"), [
    ("Ramesh ko ek Surf 65 rupaye udhaar", False),
    ("Ramesh ko ek Surf 80 rupaye udhaar", False),
    ("Ramesh ko 1500 rupaye udhaar", False),
    ("Ramesh ko ek Surf aur ek Maggi 1500 rupaye udhaar", True),
])
def test_price_sanity_compares_only_spoken_items(shop, command, warn):
    shop.handle("ek bread")
    review = shop.handle(command)
    assert review["status"] == "asked"
    assert ("aapne" in review["reply"]["text"]) == warn
    if warn:
        assert "In saamaanon ka daam ₹79" in review["reply"]["text"]


def test_voice_features_in_an_empty_shop(shop):
    blank = Shop(shop.db, shop_id=shops.create(shop.db, "Nayi Kirana", "Meena"))
    assert blank.products() == blank.customers() == []
    assert blank.state()["features"]["supplier"]["suppliers"] == []
    assert blank.state()["features"]["stock"] == {"products": [], "reorder": [], "purchases": []}
    assert blank.handle("aata kitna bacha hai")["intent"] == "stock.empty"
    assert "khaali" in blank.handle("kal kya mangwana hai")["reply"]["text"]
    for command, intent in (
        ("aaj 20 bread aaye", "stock.receive"),
        ("aata ka stock 3 kilo kar do", "stock.count"),
        ("aata ka limit 3 kilo rakho", "stock.limit"),
        ("do ande toot gaye", "stock.damage"),
    ):
        rejected = blank.handle(command)
        assert rejected["intent"] == intent
        assert rejected["state"]["pending"] is None
        assert rejected["status"] == "failed" and "bikri daam" in rejected["reply"]["text"]
    assert blank.state()["features"]["stock"]["purchases"] == []

    profit = blank.handle("aaj ka munafa")
    assert profit["card"]["sale_lines"] == 0
    assert "bikri nahi likhi" in profit["reply"]["text"]
    assert "bikri nahi" in blank.handle("sabse zyada kya bik raha hai")["reply"]["text"]
    assert "bikri abhi nahi likhi" in blank.handle("is hafte vs pichhle hafte")["reply"]["text"]

    purchase_list = blank.handle("customers ke liye kya mangwana hai")
    assert purchase_list["card"]["items"] == [] and "Meena ko aloo" in purchase_list["reply"]["text"]
    assert "saamaan nahi aaya" in blank.handle("ready requests")["reply"]["text"]
    request = blank.handle("Meena ko aloo aate hi batana")
    assert request["card"]["customer"] == "Meena"
    assert "Meena" in request["reply"]["say"] and "aloo" in request["reply"]["say"]
    assert blank.handle("haan")["status"] == "done"
    assert blank.products() == blank.customers() == []

    with blank.db.transaction():
        inventory.add_product(blank.ctx, name="Aloo", name_hi="आलू", unit="kg", price_paise=3000)
    assert blank.handle("aaj 5 kilo aloo aaye")["card"]["qty"] == 5
    received = blank.handle("haan")
    assert received["card"]["ready"][0]["customer_name"] == "Meena"
    assert received["link"]["url"].startswith("https://wa.me/")
    assert named(blank, "Aloo")["stock"] == 5
    assert blank.handle("galat ho gaya")["status"] == "done"
    assert named(blank, "Aloo")["stock"] == 0
    assert blank.state()["features"]["requests"]["open"][0]["customer_name"] == "Meena"
