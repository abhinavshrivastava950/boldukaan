from copy import deepcopy
from dataclasses import replace
from urllib.parse import unquote

import pytest

from app import features
from app.db import Database
from app.engine import Reply, Shop
from app.lang import lexicon
from app.lang.parse import Parse


class DemoFeature(features.Feature):
    name = "test"
    priority = 20
    concepts = {"TEST_PROBE": ["नमूना", "sample"]}
    schema = "CREATE TABLE IF NOT EXISTS test_log (shop_id INTEGER REFERENCES shops(id), delta INTEGER NOT NULL)"

    def seed(self, ctx, t0):
        ctx.db.run("INSERT INTO test_log VALUES (?, 1)", (ctx.shop_id,))

    def state(self, ctx):
        return {"count": ctx.db.one("SELECT SUM(delta) AS n FROM test_log WHERE shop_id = ?", (ctx.shop_id,))["n"]}

    def detect(self, u):
        if "TEST_PROBE" not in u.tags and u.text != "ek Maggi":
            return None
        return replace(u.core, intent="test.run", confidence=1, heard=u.text,
                       extra={"strong": len(u.words) > 1 and u.words[0].roman == "sample"})

    def handle(self, ctx, p):
        if "sawaal" in p.heard:
            return ctx.shop.ask(self.name, "amount", "Kitne?", "कितने?", {"min": 1})
        if "Sunil" in p.heard:
            return ctx.shop.resolve_customer(p, {"feature": self.name, "op": "run"})
        return ctx.shop.confirm({"feature": self.name, "op": "run"}, "Jodun?", "जोड़ूँ?",
                                card={"type": "test.confirm"})

    def answer(self, ctx, pending, p):
        assert pending["feature_kind"] == "amount"
        assert pending["data"] == {"min": 1}
        return Reply(f"Mila {p.heard}", f"मिला {p.heard}")

    def confirmed(self, ctx, action):
        entry_id = ctx.db.run("INSERT INTO test_log VALUES (?, 1)", (ctx.shop_id,))
        ctx.shop.push_undo({"feature": self.name, "label": "test"})
        ctx.shop.emit("test_written", entry_id=entry_id, customer_id=999, ref="demo-private-reference",
                      note="demo private note", amount_paise=50)
        return Reply("Jod diya.", "जोड़ दिया।", card={"type": "test.done"})

    def undo(self, ctx, entry):
        ctx.db.run("INSERT INTO test_log VALUES (?, -1)", (ctx.shop_id,))
        return Reply("Hata diya.", "हटा दिया।")

    def on_event(self, ctx, event, data):
        assert ctx.db.conn.in_transaction and event == "test_written"

    def confirm_notes(self, ctx, action):
        assert action["amount_paise"] == 30000
        return [("Zara dekh lein.", "ज़रा देख लें।")]

    def reminder_extras(self, ctx, customer, due_paise):
        assert due_paise == ctx.shop.balance(customer["id"])
        return {"text": "Namuna note", "links": ["https://example.com/demo"]}


@pytest.fixture
def shop(monkeypatch):
    features.load()
    monkeypatch.setattr(features, "FEATURES", [])
    monkeypatch.setattr(lexicon, "CONCEPT_KEYS", deepcopy(lexicon.CONCEPT_KEYS))
    monkeypatch.setattr(lexicon, "FUNCTION_KEYS", set(lexicon.FUNCTION_KEYS))
    features.register(DemoFeature())
    return Shop(Database(":memory:"))


def test_confirm_undo_and_reset(shop):
    result = shop.handle("नमूना")
    assert result["intent"] == "test.run"
    assert result["card"] == {"type": "test.confirm"}
    assert result["state"]["features"]["test"]["count"] == 1
    assert result["events"] == []
    confirmed = shop.handle("haan", request_id="test-confirm")
    assert confirmed["card"] == {"type": "test.done"}
    assert confirmed["events"] == [{"type": "test_written", "entry_id": 2}]
    assert shop.handle("haan", request_id="test-confirm") == confirmed
    assert shop.handle("help")["events"] == []
    assert shop.state()["features"]["test"]["count"] == 2
    shop.handle("galat ho gaya")
    assert [row["delta"] for row in shop.db.q("SELECT delta FROM test_log")] == [1, 1, -1]
    shop.reset()
    assert shop.state()["features"]["test"]["count"] == 1


def test_claim_strength_and_priority(shop):
    class Later(DemoFeature):
        name = "later"
        priority = 30

        def detect(self, u):
            return Parse("later.run", 1, u.text, extra={"strong": True})

    assert shop.handle("ek Maggi")["intent"] == "add_items"
    assert shop.handle("sample ek Maggi")["intent"] == "test.run"
    assert shop.handle("sample")["intent"] == "test.run"
    features.register(Later())
    assert shop.handle("sample")["intent"] == "test.run"


def test_feature_questions_and_customer_resolution(shop):
    assert shop.handle("sample sawaal")["state"]["pending"]["kind"] == "feature"
    assert shop.handle("bees")["reply"]["text"] == "Mila bees"
    assert shop.handle("sample Sunil")["state"]["pending"]["kind"] == "choose"
    result = shop.handle("Sunil Verma")
    assert result["state"]["pending"]["kind"] == "confirm"
    assert "Sunil Verma" in result["reply"]["text"]


def test_core_confirmation_and_reminder_hooks(shop):
    result = shop.handle("Sunil ko 300 udhaar likho")
    assert result["state"]["pending"]["kind"] == "choose"
    assert "Zara dekh lein." in shop.handle("Sunil Verma")["reply"]["text"]
    message = unquote(shop.handle("Ramesh ko reminder bhej do")["link"]["url"])
    assert "Namuna note\nhttps://example.com/demo" in message
