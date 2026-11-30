from datetime import datetime

import pytest

from app.db import Database, IST, iso
from app.engine import Shop
from app.features import Ctx
from app.features.supplier_rates import ranked_rates
from app.services import inventory, shops


@pytest.fixture
def shop(monkeypatch):
    fixed = datetime(2026, 11, 30, 21, 30, tzinfo=IST)
    monkeypatch.setattr(Ctx, "now", lambda ctx: fixed)
    instance = Shop(Database(":memory:"))
    try:
        yield instance
    finally:
        instance.db.conn.close()


def voice(shop, phrase, language="hi-IN"):
    return shop.handle(phrase, "voice", language=language)


def rates(shop, phrase="Surf ka rate compare karo", language="hi-IN"):
    result = voice(shop, phrase, language)
    assert result["intent"] == "supplier_rates.compare"
    return result["card"]["rows"]


def test_purchase_and_quote_voice_read_back_then_rank_with_purchase_dates(shop):
    first = voice(shop, "Sharma ne Surf 95 mein diya")
    assert first["intent"] == "supplier_rates.record"
    assert first["status"] == "asked"
    assert "Sharma Traders se Surf, ₹95/packet" in first["reply"]["text"]
    assert "95 रुपये प्रति पैकेट" in first["reply"]["say"]
    assert shop.db.one("SELECT COUNT(*) AS n FROM supplier_rates")["n"] == 0
    shop.handle("haan")
    second = voice(shop, "Gupta ka Surf 92 hai")
    assert second["status"] == "asked"
    shop.handle("haan")

    expected = [
        ("Gupta Wholesale", 9200, None),
        ("Sharma Traders", 9500, "2026-11-30"),
    ]
    for phrase, language in [
        ("Surf sabse sasta kaun deta hai", "hi-IN"),
        ("Surf ka rate compare karo", "hi-IN"),
        ("सर्फ सबसे सस्ता कौन देता है", "hi-IN"),
        ("which supplier is cheapest for Surf", "en-IN"),
    ]:
        assert [(r["supplier"], r["rate_paise"], r["last_purchase_date"])
                for r in rates(shop, phrase, language)] == expected


@pytest.mark.parametrize(("phrase", "language"), [
    ("शर्मा ने सर्फ 95 में दिया", "hi-IN"),
    ("गुप्ता का सर्फ 92 है", "hi-IN"),
    ("Sharma sold Surf for 95 rupees", "en-IN"),
])
def test_record_phrases_prompt_and_cancel_without_writing(shop, phrase, language):
    before = shop.products()
    result = voice(shop, phrase, language)
    assert result["intent"] == "supplier_rates.record" and result["status"] == "asked"
    shop.handle("nahi")
    assert rates(shop) == []
    assert shop.products() == before


def test_supplier_bill_rate_beats_older_voice_rate_and_undo_restores_it(shop):
    voice(shop, "Sharma ne Surf 95 mein diya")
    shop.handle("haan")
    voice(shop, "Gupta ka Surf 92 hai")
    shop.handle("haan")
    bill = voice(shop, "Sharma se 12 Surf aaye, 780 ka bill")
    assert bill["intent"] == "stock.receive" and bill["card"]["amount_paise"] == 78000
    surf = next(p for p in shop.products() if p["name"] == "Surf")
    assert ranked_rates(shop.ctx, surf["id"])[0]["supplier"] == "Gupta Wholesale"
    shop.handle("haan")
    assert [(r["supplier"], r["rate_paise"]) for r in rates(shop)] == [
        ("Sharma Traders", 6500), ("Gupta Wholesale", 9200),
    ]
    voice(shop, "Sharma ka Surf 99.50 hai")
    shop.handle("haan")
    latest = rates(shop)[1]
    assert (latest["rate_paise"], latest["last_purchase_date"], latest["source"]) == (9950, "2026-11-30", "quote")
    shop.handle("undo")
    assert rates(shop)[0]["rate_paise"] == 6500
    shop.handle("undo")
    assert rates(shop)[0]["supplier"] == "Gupta Wholesale"
    assert rates(shop)[1]["rate_paise"] == 9500


def test_restock_uses_cheapest_supplier_and_rate_for_the_same_shop(shop):
    surf = next(p for p in shop.products() if p["name"] == "Surf")
    voice(shop, "Sharma se 2 Surf aaye, 190 ka bill")
    shop.handle("haan")
    voice(shop, "Gupta ka Surf 92 hai")
    shop.handle("haan")
    shop.db.run("UPDATE products SET stock = 1 WHERE shop_id = ? AND id = ?", (shop.shop_id, surf["id"]))
    result = voice(shop, "kal kya mangwana hai")
    groups = result["card"]["groups"]
    gupta = next(group for group in groups if group["supplier"] == "Gupta Wholesale")
    item = next(item for item in gupta["items"] if item["id"] == surf["id"])
    assert item["supplier_rate_paise"] == 9200
    assert any(group["supplier"] == "Gupta Wholesale" for group in result["state"]["features"]["stock"]["reorder"])

    other = shops.create(shop.db, "Other sample shop", "Other sample owner")
    other_shop = Shop(shop.db, shop_id=other)
    inventory.add_product(other_shop.ctx, name="Surf", name_hi="सर्फ", unit="packet", price_paise=6500)
    assert rates(other_shop, "which supplier is cheapest for Surf", "en-IN") == []
    assert ranked_rates(other_shop.ctx, surf["id"]) == []


def test_supplier_prefix_ambiguity_requires_the_full_name(shop):
    shop.db.run("INSERT INTO suppliers (shop_id, name, created_at) VALUES (?, ?, ?)",
                (shop.shop_id, "Sharma Supply", iso(shop.ctx.now())))
    reply = voice(shop, "Sharma ne Surf 95 mein diya")
    assert reply["status"] == "failed"
    assert "Poora naam" in reply["reply"]["text"]
    assert rates(shop) == []


@pytest.mark.parametrize("price", ("0", "-95"))
def test_invalid_rate_never_opens_a_write_or_adds_a_counter_item(shop, price):
    before = shop.state()["bill"]
    reply = voice(shop, f"Sharma ne Surf {price} mein diya")
    assert reply["status"] == "failed"
    assert reply["state"]["bill"] == before
    assert rates(shop) == []
