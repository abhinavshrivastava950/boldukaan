import asyncio
import io
import json
from types import SimpleNamespace

import pytest
from fastapi import HTTPException, Request

from app import db as storage
from app.db import Database
from app.engine import Shop
from app.features import galla, importer
from app.services import credit


@pytest.fixture
def shop(tmp_path):
    return Shop(Database(tmp_path / "importer.db"))


def photo_request(content=b""):
    async def receive():
        return {"type": "http.request", "body": content, "more_body": False}
    return Request({"type": "http"}, receive)


def review(shop, *rows, selected_shop_id=None):
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(shop=shop)))
    return importer.prepare_review(request, importer.ReviewBatch(shop_id=selected_shop_id or shop.shop_id, rows=list(rows)))


def customer_id(shop, name):
    return next(customer["id"] for customer in shop.customers() if customer["name"] == name)


def test_photo_without_key_never_reads_image_or_calls_provider(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    async def unexpected_receive():
        pytest.fail("Upload should be ignored with no key.")

    request = Request({"type": "http"}, unexpected_receive)
    assert asyncio.run(importer.read_photo(request)) == {"ok": False, "error": "key not set"}


def test_parse_photo_rows_preserves_script_and_uncertain_cells():
    content = """[
        {"name": "  Ramesh   Kumar  ", "amount_rupees": 450.50},
        {"name": "सीता", "amount_rupees": "१,२००"},
        {"name": null, "amount_rupees": null},
        {"name": "Sunil", "amount_rupees": -150}
    ]"""
    assert importer.parse_photo_rows(content) == [
        {"name": "Ramesh Kumar", "amount_rupees": "450.50"},
        {"name": "सीता", "amount_rupees": "१,२००"},
        {"name": "", "amount_rupees": ""},
        {"name": "Sunil", "amount_rupees": ""},
    ]
    with pytest.raises(ValueError):
        importer.parse_photo_rows('{"rows": []}')


def test_photo_endpoint_uses_configured_model_and_only_returns_draft(shop, monkeypatch, frozen_clock):
    monkeypatch.setenv("OPENAI_API_KEY", "test-token")
    monkeypatch.setenv("OPENAI_MODEL", "test-vision")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://vision.invalid/v1/")
    sent = []

    def provider(request, timeout):
        sent.append((request.full_url, json.loads(request.data), timeout))
        results = [{"name": "Sita", "amount_rupees": 120}]
        reply = {"choices": [{"message": {"content": json.dumps(results)}}]}
        return io.BytesIO(json.dumps(reply).encode())

    monkeypatch.setattr(importer.urllib.request, "urlopen", provider)
    before = shop.state()
    with pytest.raises(HTTPException) as invalid:
        asyncio.run(importer.read_photo(photo_request(b"not-an-image")))
    assert invalid.value.status_code == 415
    assert not sent
    assert asyncio.run(importer.read_photo(photo_request(b"\xff\xd8\xffimage"))) == {
        "ok": True, "rows": [{"name": "Sita", "amount_rupees": "120"}],
    }
    url, payload, timeout = sent[0]
    assert url == "https://vision.invalid/v1/chat/completions"
    assert payload["model"] == "test-vision"
    assert payload["messages"][1]["content"][0]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert timeout == 30
    assert shop.state() == before


def test_review_confirm_idempotency_and_batch_undo(shop, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    start = shop.handle("पुरानी खाता डालनी है", "voice")
    assert start["intent"] == "importer.open"
    assert start["card"]["photo_enabled"] is False
    ramesh = customer_id(shop, "Ramesh Kumar")
    original_due = shop.balance(ramesh)
    rows = (
        dict(name="Ramesh", amount_rupees="450.50", customer_id=ramesh),
        dict(name="Sita", amount_rupees="१२०", customer_id=None),
    )
    result = review(shop, *rows)
    assert result["status"] == "asked"
    assert result["reply"]["card"]["total_paise"] == 57050
    assert "Ramesh Kumar ₹450.50" in result["reply"]["text"]
    assert "450 रुपये 50 पैसे" in result["reply"]["say"]
    assert shop.balance(ramesh) == original_due
    assert not any(c["name"] == "Sita" for c in shop.customers())
    assert result["reply"]["actions"] == review(shop, *rows)["reply"]["actions"]

    pending = result["reply"]["actions"][0]["pending_id"]
    committed = shop.handle("haan", "button", "confirm-import", pending_id=pending)
    assert committed["status"] == "done"
    sita = customer_id(shop, "Sita")
    assert shop.balance(ramesh) == original_due + 45050
    assert shop.balance(sita) == 12000
    assert shop.handle("haan", "button", "confirm-import", pending_id=pending) == committed
    openings = shop.db.q("SELECT id, type, amount_paise FROM ledger WHERE shop_id = ? AND note = ? ORDER BY id",
                         (shop.shop_id, importer.NOTE))
    assert [(row["type"], row["amount_paise"]) for row in openings] == [("opening", 45050), ("opening", 12000)]

    assert shop.handle("galat ho gaya", "voice")["status"] == "done"
    assert shop.balance(ramesh) == original_due
    assert shop.balance(sita) == 0
    reversals = shop.db.q("SELECT reverses_id FROM ledger WHERE shop_id = ? AND type = 'reversal' ORDER BY id",
                          (shop.shop_id,))
    assert [row["reverses_id"] for row in reversals] == [row["id"] for row in openings]


def test_opening_balance_is_excluded_from_todays_close_and_totals(shop):
    today = shop.ctx.now()
    ramesh = customer_id(shop, "Ramesh Kumar")
    previous = shop.balance(ramesh)
    given = galla.credit_given(shop.db, shop.shop_id, galla.day_start(today), today)
    result = review(shop, dict(name="Ramesh", amount_rupees="450", customer_id=ramesh))
    assert shop.handle("haan", pending_id=result["reply"]["actions"][0]["pending_id"])["status"] == "done"
    assert shop.balance(ramesh) == previous + 45000
    assert shop.state()["features"]["galla"]["today"]["udhaar_given_paise"] == given
    close = shop.handle("aaj ka hisaab band karo")
    assert close["card"]["estimate"]["udhaar_given_paise"] == given

    new_customer = credit.add_customer(shop.ctx, "New khata", "नया खाता")
    opening_id = credit.record_opening(shop.ctx, new_customer, 45000, "Close opening")
    assert credit.record_opening(shop.ctx, new_customer, 0, "Zero opening") is None
    credit.record(shop.ctx, new_customer, "payment", 15000, "Cash received")
    assert shop.balance(new_customer) == 30000
    assert credit.reverse(shop.ctx, opening_id, "Undo opening")
    assert shop.balance(new_customer) == -15000
    assert credit.period_totals(shop.ctx, storage.iso(galla.day_start(today)))["udhaar_given"] == given


def test_migrate_legacy_import_rows_in_place_and_keep_reversal_links(tmp_path, monkeypatch):
    db_path = tmp_path / "old-shop.db"
    with monkeypatch.context() as patches:
        patches.setattr(storage, "SCHEMA", storage.SCHEMA.replace("'credit', 'opening',", "'credit',", 1))
        patches.setattr(Database, "_migrate_ledger_opening", lambda self: None)
        old_db = Database(db_path)
        old_shop = Shop(old_db)
        ramesh = customer_id(old_shop, "Ramesh Kumar")
        active = credit.record(old_shop.ctx, ramesh, "credit", 45000, importer.NOTE)
        obsolete = credit.record(old_shop.ctx, ramesh, "credit", 10000, importer.NOTE)
        reversal = credit.reverse(old_shop.ctx, obsolete, "Imported twice")
        fresh = credit.record(old_shop.ctx, ramesh, "credit", 1000, "Fresh credit")
        before = old_shop.balance(ramesh)
        old_db.conn.close()

    db = Database(db_path)
    migrated = Shop(db)
    assert migrated.balance(ramesh) == before
    assert not db.q("PRAGMA foreign_key_check")
    rows = {row["id"]: row for row in credit.history(migrated.ctx, ramesh)}
    assert rows[active]["type"] == rows[obsolete]["type"] == "opening"
    assert rows[fresh]["type"] == "credit"
    assert rows[reversal]["type"] == "reversal"
    assert rows[reversal]["reverses_id"] == obsolete
    assert any(row["name"] == "ledger_customer" for row in db.q("PRAGMA index_list(ledger)"))
    db.conn.close()


def test_review_rejects_unknown_duplicate_and_ambiguous_matches(shop):
    ramesh = customer_id(shop, "Ramesh Kumar")
    amount = dict(name="Ramesh Kumar", amount_rupees="450", customer_id=ramesh)
    for rows in [
        [dict(amount, customer_id=9999)],
        [dict(amount, customer_id=None)],
        [amount, amount],
        [dict(amount, amount_rupees="3.1415")],
    ]:
        with pytest.raises(HTTPException) as rejected:
            review(shop, *rows)
        assert rejected.value.status_code == 422
        assert shop.state()["pending"] is None


def test_stale_read_back_cannot_confirm_replacement_and_voice_can(shop):
    ramesh = customer_id(shop, "Ramesh Kumar")
    due = shop.balance(ramesh)
    first = review(shop, dict(name="Ramesh", amount_rupees="100", customer_id=ramesh))
    old_id = first["reply"]["actions"][0]["pending_id"]
    assert shop.handle("nahi", "button", pending_id=old_id)["status"] == "done"
    second = review(shop, dict(name="Ramesh", amount_rupees="200", customer_id=ramesh))
    stale = shop.handle("haan", "button", pending_id=old_id)
    assert stale["status"] == "failed"
    assert stale["state"]["pending"] == second["state"]["pending"]
    assert shop.balance(ramesh) == due
    assert shop.handle("haan", "voice")["status"] == "done"
    assert shop.balance(ramesh) == due + 20000


def test_changed_accounts_need_a_fresh_review(shop):
    ramesh = customer_id(shop, "Ramesh Kumar")
    due = shop.balance(ramesh)
    review(shop, dict(name="Ramesh", amount_rupees="100", customer_id=ramesh),
           dict(name="Sita", amount_rupees="120", customer_id=None))
    sita = credit.add_customer(shop.ctx, "Sita", "सीता")
    assert shop.handle("haan", "voice")["status"] == "failed"
    assert shop.balance(ramesh) == due
    assert shop.balance(sita) == 0


def test_review_stays_with_original_shop_and_requires_unlock_to_confirm(shop):
    ramesh = customer_id(shop, "Ramesh Kumar")
    due = shop.balance(ramesh)
    row = dict(name="Ramesh", amount_rupees="100", customer_id=ramesh)
    with pytest.raises(HTTPException) as changed:
        review(shop, row, selected_shop_id=99)
    assert changed.value.status_code == 409
    result = review(shop, row)
    protected_shop = Shop(shop.db, shop.shop_id, khata_unlocked=False)
    locked = protected_shop.handle("purani khata daalni hai")
    assert locked["status"] == "failed"
    assert locked["card"] is None
    pending_id = result["reply"]["actions"][0]["pending_id"]
    assert protected_shop.handle("haan", "button", pending_id=pending_id)["status"] == "failed"
    assert shop.balance(ramesh) == due
