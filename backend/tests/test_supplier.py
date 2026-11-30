from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest

from app.db import Database, iso
from app.engine import Shop
from app.features import Utterance, supplier
from app.lang.normalize import tokenize
from app.lang.parse import Matcher, parse


@pytest.fixture
def db():
    db = Database(":memory:")
    yield db
    db.conn.close()


@pytest.fixture
def ctx(db):
    now = datetime(2026, 11, 29, 19, tzinfo=timezone(timedelta(hours=5, minutes=30)))
    for shop_id in (1, 2):
        db.run("INSERT INTO shops (id, name, owner, slug, created_at) VALUES (?, ?, 'Owner', ?, ?)",
               (shop_id, f"Shop {shop_id}", f"shop-{shop_id}", iso(now)))
        db.run("""INSERT INTO products (id, shop_id, name, name_hi, unit, price_paise)
                  VALUES (?, ?, 'Surf', 'सर्फ', 'packet', 9600)""", (shop_id, shop_id))
    return SimpleNamespace(db=db, shop_id=1, now=lambda: now)


def report(ctx, request="report", **overrides):
    details = dict(supplier_name="Sharma Traders", product_id=1, promised_qty=12,
                   received_qty=10, total_paise=96000, reference="432",
                   promised_by="2026-11-28")
    return supplier.save_report(ctx, request, **(details | overrides))


def test_report_preview_partial_replacement_close_and_undo(ctx):
    assert supplier.list_suppliers(ctx) == []
    preview = supplier.report_details(ctx, product_id=1, promised_qty=12, received_qty=10)
    assert preview["shortage_qty"] == 2
    assert supplier.list_issues(ctx) == []
    event, created = report(ctx)
    assert created
    issue_id = event["issue_id"]
    issue = supplier.get_issue(ctx, issue_id)
    assert (issue["quoted_unit_paise"], issue["received_unit_paise"]) == (8000, 9600)
    assert issue["overdue"] and not issue["undated"]
    link = supplier.follow_up(ctx, [issue])
    message = parse_qs(urlsplit(link["url"]).query)["text"][0]
    assert "2 packet baaki (ref: 432)" in message

    replacement, _ = supplier.save_resolution(ctx, "replacement", issue_id, "replacement",
                                              qty=1, unit="packet")
    assert supplier.get_issue(ctx, issue_id)["pending_qty"] == 1
    close, _ = supplier.save_resolution(ctx, "close", issue_id, "close")
    assert supplier.get_issue(ctx, issue_id)["status"] == "closed"
    assert supplier.list_issues(ctx, open_only=True) == []
    with pytest.raises(supplier.SupplierError, match="issue"):
        supplier.save_resolution(ctx, "late", issue_id, "replacement", qty=1)

    reversal, _ = supplier.reverse_event(ctx, "undo-close", close["id"])
    assert reversal["reverses_id"] == close["id"]
    assert supplier.get_issue(ctx, issue_id)["status"] == "open"
    supplier.reverse_event(ctx, "undo-replacement", replacement["id"])
    assert supplier.get_issue(ctx, issue_id)["pending_qty"] == 2
    supplier.reverse_event(ctx, "undo-report", event["id"])
    assert supplier.get_issue(ctx, issue_id) is None
    assert ctx.db.one("SELECT count(*) AS n FROM supplier_events")["n"] == 6


def test_retry_and_double_resolution(ctx):
    event, _ = report(ctx)
    assert report(ctx) == (event, False)
    issue_id = event["issue_id"]
    with pytest.raises(supplier.SupplierError, match="quantity"):
        supplier.save_resolution(ctx, "ambiguous", issue_id, "credit", amount_paise=9600)
    credit, _ = supplier.save_resolution(ctx, "credit", issue_id, "credit", qty=1, amount_paise=9600)
    assert supplier.save_resolution(ctx, "credit", issue_id, "credit", qty=1,
                                    amount_paise=9600) == (credit, False)
    assert supplier.get_issue(ctx, issue_id)["credit_paise"] == 9600
    with pytest.raises(supplier.SupplierError, match="over_resolution"):
        supplier.save_resolution(ctx, "too-many", issue_id, "replacement", qty=2)
    supplier.save_resolution(ctx, "last", issue_id, "replacement", qty=1)
    assert supplier.get_issue(ctx, issue_id)["status"] == "resolved"
    assert supplier.get_issue(ctx, issue_id)["pending_qty"] == 0
    with pytest.raises(supplier.SupplierError, match="issue"):
        supplier.save_resolution(ctx, "again", issue_id, "refund", qty=1, amount_paise=9600)


@pytest.mark.parametrize("contact, recipient", [
    ("+1 (202) 555-0142", "/12025550142"),
    ("Office: +1 (202) 555-0142", "/"),
    ("+1 (202) 555-0142 ext 9", "/"),
    ("+1 (202) 555-0142 / alternate", "/"),
    (None, "/"),
])
def test_whatsapp_draft_formats_only_unambiguous_contacts_and_encodes_text(ctx, contact, recipient):
    event, _ = report(ctx, reference='DEMO & Sons "432"')
    issue = supplier.get_issue(ctx, event["issue_id"])
    ctx.db.run("UPDATE suppliers SET phone = ? WHERE shop_id = ? AND id = ?",
               (contact, ctx.shop_id, issue["supplier_id"]))

    url = urlsplit(supplier.follow_up(ctx, [issue])["url"])
    assert (url.scheme, url.netloc, url.path) == ("https", "wa.me", recipient)
    query = parse_qs(url.query)
    assert set(query) == {"text"}
    assert 'DEMO & Sons "432"' in query["text"][0]


def test_ambiguous_name_and_shop_scope(ctx):
    event, _ = report(ctx)
    report(ctx, "second", supplier_name="Sharma Wholesale")
    assert len(supplier.find_supplier(ctx, "Sharma")) == 2
    assert [row["name"] for row in supplier.find_supplier(ctx, "Sharma Traders")] == ["Sharma Traders"]
    other = SimpleNamespace(db=ctx.db, shop_id=2, now=ctx.now)
    assert supplier.find_supplier(other, "Sharma") == []
    assert supplier.get_issue(other, event["issue_id"]) is None
    assert supplier.supplier_phone(other, 1) is None
    with pytest.raises(supplier.SupplierError, match="item"):
        report(other)
    assert report(other, product_id=2)[1]


def test_invalid_report_unit_and_missing_quantity_roll_back(ctx):
    with pytest.raises(supplier.SupplierError, match="quantity"):
        report(ctx, received_qty=None)
    with pytest.raises(supplier.SupplierError, match="unit"):
        report(ctx, unit="kg")
    assert supplier.list_suppliers(ctx) == []


def test_shortage_only_and_reversible_reference_and_date(ctx):
    event, _ = supplier.save_report(ctx, "report", supplier_name="Gupta Wholesale",
                                   item="Aata", unit="kg", shortage_qty=5)
    issue_id = event["issue_id"]
    assert supplier.get_issue(ctx, issue_id)["undated"]
    correction, _ = supplier.save_correction(ctx, "details", issue_id, reference="432",
                                             promised_by="2026-11-30")
    issue = supplier.get_issue(ctx, issue_id)
    assert (issue["reference"], issue["promised_by"], issue["pending_qty"]) == ("432", "2026-11-30", 5)
    assert not issue["overdue"]
    supplier.reverse_event(ctx, "undo", correction["id"])
    assert supplier.get_issue(ctx, issue_id)["reference"] is None
    assert supplier.get_issue(ctx, issue_id)["undated"]


def utterance(text, matcher=None):
    matcher = matcher or Matcher([
        {"id": 1, "name": "Surf", "name_hi": "सर्फ", "unit": "packet"},
        {"id": 2, "name": "Aata", "name_hi": "आटा", "unit": "kg", "aliases": ["atta"]},
    ], [])
    tokens = tokenize(text)
    core = parse(text, matcher)
    return Utterance(text, tokens, [t for t in tokens if not t.sep], core.tags, core, matcher, "hi-IN")


@pytest.mark.parametrize("text", [
    "Sharma wale ne Surf ke das ke saath do free bole the. ₹960 ka bill hai, lekin das hi aaye.",
    "शर्मा वाले ने सर्फ के दस के साथ दो free बोले थे। ₹960 का बिल है, लेकिन दस ही आए।",
])
def test_detect_bonus_deal(text):
    parsed = supplier.detect(utterance(text))
    assert parsed.intent == "supplier.report"
    assert parsed.extra["product_id"] == 1
    assert (parsed.extra["promised_qty"], parsed.extra["received_qty"]) == (12, 10)
    assert parsed.extra["total_paise"] == 96000


@pytest.mark.parametrize(("text", "intent", "expected"), [
    ("Sharma se 12 Surf aane the, 10 aaye", "report",
     {"product_id": 1, "promised_qty": 12, "received_qty": 10}),
    ("Sharma se Surf aane the, das aaye", "report", {"promised_qty": None, "received_qty": 10}),
    ("Gupta wale ne 5 kilo aata kam bheja", "report", {"shortage_qty": 5, "unit": "kg"}),
    ("Gupta ne 5 kilo aata aane the, 250 gram aaye", "report",
     {"promised_qty": 5, "received_qty": 0.25, "unit": "kg"}),
    ("Gupta ne 5 kilo aata aane the, 2 packet aaye", "report", {"unit_conflict": True}),
    ("bill number 432", "correction", {"reference": "432"}),
    ("kal tak denge bola", "correction", {"due_in_days": 1}),
    ("Sharma ne ek packet de diya", "replacement", {"qty": 1, "unit": "packet"}),
    ("Sharma ne 96 rupaye kam kar diye", "credit", {"amount_paise": 9600}),
    ("Sharma ka hisaab clear", "close", {}),
    ("Sharma ko message bhejo", "follow_up", {}),
    ("Sharma se kya lena baaki hai?", "pending", {}),
    ("supplier pending", "pending", {}),
])
def test_detect_supplier_phrases(text, intent, expected):
    parsed = supplier.detect(utterance(text))
    assert parsed.intent == f"supplier.{intent}"
    assert parsed.extra["strong"]
    assert parsed.extra | expected == parsed.extra


@pytest.mark.parametrize("text", ["Ramesh ne 200 rupaye de diye", "galat ho gaya",
                                  "ek packet Surf", "Ramesh ko reminder bhej do"])
def test_detect_leaves_core_commands_alone(text):
    assert supplier.detect(utterance(text)) is None


def test_empty_shop_read_back_before_write_then_replace_close_and_undo(ctx, monkeypatch):
    shop = Shop(ctx.db, 2)
    events = []

    def record_event(event, **data):
        assert ctx.db.conn.in_transaction
        events.append((event, data))

    monkeypatch.setattr(shop, "emit", record_event)
    first = shop.handle("Sharma Traders ne Surf ke das ke saath do free bole the. "
                        "₹960 ka bill hai, lekin das hi aaye.")
    assert first["intent"] == "supplier.report"
    assert "Naya supplier Sharma Traders" in first["reply"]["text"]
    preview = shop.handle("haan")
    assert all(amount in preview["reply"]["text"] for amount in ("₹960", "₹80", "₹96"))
    card = preview["card"]
    assert card["type"] == "supplier.review"
    assert (card["promised_qty"], card["received_qty"], card["pending_qty"]) == (12, 10, 2)
    assert shop.state()["features"]["supplier"] == {"suppliers": [], "issues": []}
    saved = shop.handle("haan", request_id="confirm-note")
    assert saved["card"]["issue"]["pending_qty"] == 2
    assert shop.handle("haan", request_id="confirm-note") == saved
    assert [event for event, _ in events] == ["supplier_reported"]

    shop.handle("bill number 432")
    shop.handle("haan")
    shop.handle("kal tak denge bola")
    issue = shop.handle("haan")["card"]["issue"]
    assert issue["promised_by"] == (shop.ctx.now().date() + timedelta(days=1)).isoformat()
    draft = shop.handle("Sharma ko message bhejo")
    message = parse_qs(urlsplit(draft["link"]["url"]).query)["text"][0]
    assert f"2 packet baaki (ref: 432), {issue['promised_by']} tak" in message
    assert events[-1] == ("supplier_followed_up", {
        "issue_id": issue["id"], "supplier_id": issue["supplier_id"], "channel": "whatsapp",
    })
    button = f"supplier follow up {issue['supplier_id']}"
    assert shop.handle(button, source="button")["link"] == draft["link"]
    other = Shop(ctx.db)
    assert other.handle(button, source="button")["status"] == "failed"

    shop.handle("Sharma ne ek packet de diya")
    assert shop.handle("haan")["card"]["issue"]["pending_qty"] == 1
    assert events[-1][0] == "supplier_replacement"
    assert events[-1][1]["qty"] == 1
    assert events[-1][1]["product_id"] == 2
    shop.handle("Sharma ka hisaab clear")
    assert shop.handle("haan")["card"]["issue"]["status"] == "closed"
    shop.handle("galat ho gaya")
    shop.handle("galat ho gaya")
    assert events[-1][0] == "supplier_replacement"
    assert events[-1][1]["qty"] == -1
    assert shop.state()["features"]["supplier"]["issues"][0]["pending_qty"] == 2
    assert Shop(ctx.db).state()["features"]["supplier"] == {"suppliers": [], "issues": []}


def test_empty_product_catalog_asks_for_unit_and_accepts_free_text(ctx):
    ctx.db.run("DELETE FROM products WHERE shop_id = ?", (2,))
    shop = Shop(ctx.db, 2)
    shop.handle("Sharma Traders se 12 Surf aane the, 10 aaye")
    assert "Ginti kis mein" in shop.handle("haan")["reply"]["text"]
    preview = shop.handle("packet")["card"]
    assert preview["item"] == "Surf"
    assert preview["product_id"] is None
    assert shop.handle("haan")["card"]["issue"]["pending_qty"] == 2


def test_new_shop_supplier_empty_state_and_pending_command_are_guided():
    from app.services.shops import create

    db = Database(":memory:")
    try:
        Shop(db)
        shop_id = create(db, "Nayi Dukaan", "Owner")
        shop = Shop(db, shop_id)
        state = shop.state()
        assert shop.products() == []
        assert shop.customers() == []
        assert state["features"]["supplier"] == {"suppliers": [], "issues": []}

        reply = shop.handle("supplier pending")
        assert reply["intent"] == "supplier.pending"
        assert "Koi supplier ka baaki note nahi hai" in reply["reply"]["text"]
        assert "Sharma se 12 packet" in reply["reply"]["text"]
        assert "सप्लायर" in reply["reply"]["say"]

        shop.handle("Sharma Traders se 12 Surf aane the, 10 aaye")
        assert shop.handle("haan")["reply"]["text"] == "Ginti kis mein hai, packet, kilo ya piece?"
        assert shop.handle("packet")["card"]["type"] == "supplier.review"
        saved = shop.handle("haan")
        assert saved["card"]["type"] == "supplier.saved"
        assert saved["card"]["issue"]["pending_qty"] == 2
    finally:
        db.conn.close()


def test_whatsapp_draft_records_score_only_for_open_issues_and_replays_once(ctx):
    shop = Shop(ctx.db)
    first, _ = report(ctx)
    second, _ = report(ctx, "second", reference="433")
    closed, _ = report(ctx, "closed", reference="434")
    supplier.save_resolution(ctx, "close", closed["issue_id"], "close")

    assert shop.handle("Sharma se kya lena baaki hai?")["link"] is None
    assert shop.state()["features"]["score"]["today_points"] == 0
    draft = shop.handle("Sharma ko message bhejo", request_id="draft")
    assert {issue["id"] for issue in draft["card"]["issues"]} == {first["issue_id"], second["issue_id"]}
    assert draft["state"]["features"]["score"]["today_points"] == 20
    assert shop.handle("Sharma ko message bhejo", request_id="draft") == draft
    rows = ctx.db.q("SELECT kind FROM score_events WHERE shop_id = ?", (ctx.shop_id,))
    assert [row["kind"] for row in rows] == ["supplier_followed_up"] * 2


def test_confirm_rolls_back_report_and_supplier_if_an_event_receiver_fails(ctx, monkeypatch):
    shop = Shop(ctx.db)
    shop.handle("Sharma Traders se 12 Surf aane the, 10 aaye")
    shop.handle("haan")

    def reject_event(event, **data):
        raise RuntimeError("receiver failed")

    with monkeypatch.context() as patch:
        patch.setattr(shop, "emit", reject_event)
        with pytest.raises(RuntimeError, match="receiver failed"):
            shop.handle("haan", request_id="recoverable")
    assert supplier.list_suppliers(ctx) == []
    assert supplier.list_issues(ctx) == []
    assert shop.handle("haan", request_id="recoverable")["card"]["issue"]["pending_qty"] == 2


def test_flow_asks_which_supplier_and_missing_promised_quantity(ctx):
    shop = Shop(ctx.db)
    report(ctx)
    report(ctx, "second", supplier_name="Sharma Wholesale")
    choice = shop.handle("Sharma se Surf aane the, das aaye")
    assert "Kaun se Sharma?" in choice["reply"]["text"]
    assert [option["send"] for option in choice["actions"]] == ["1", "2"]
    assert shop.handle("2")["reply"]["text"] == "Kitne aane the?"
    preview = shop.handle("barah")
    assert "Sharma Wholesale" in preview["reply"]["text"]
    assert preview["card"]["pending_qty"] == 2
    assert len(supplier.list_issues(ctx)) == 2


def test_credit_reads_back_amount_after_owner_identifies_quantity(ctx):
    shop = Shop(ctx.db)
    event, _ = report(ctx)
    assert "kitna samaan" in shop.handle("Sharma ne 96 rupaye kam kar diye")["reply"]["text"]
    preview = shop.handle("ek packet")
    assert "₹96" in preview["reply"]["text"]
    assert supplier.get_issue(ctx, event["issue_id"])["credit_paise"] == 0
    assert shop.handle("haan")["card"]["issue"]["credit_paise"] == 9600


def test_demo_seed_reset_and_headline_shortfall(db):
    shop = Shop(db)
    seeded = shop.state()["features"]["supplier"]
    assert [entry["name"] for entry in seeded["suppliers"]] == ["Gupta Wholesale", "Sharma Traders"]
    assert {entry["status"] for entry in seeded["issues"]} == {"open", "resolved"}
    assert supplier.list_issues(shop.ctx, open_only=True)[0]["supplier_name"] == "Gupta Wholesale"
    preview = shop.handle("Sharma wale ne Surf ke das ke saath do free bole the. "
                          "₹960 ka bill hai, lekin das hi aaye.")
    assert preview["card"]["pending_qty"] == 2
    assert shop.handle("haan")["status"] == "done"
    shop.handle("Sharma ne ek packet de diya")
    assert shop.handle("haan")["card"]["issue"]["pending_qty"] == 1
    shop.reset()
    assert len(shop.state()["features"]["supplier"]["issues"]) == 2
    assert not db.q("PRAGMA foreign_key_check")


@pytest.mark.parametrize("phrase", [
    "Sharma wale ne 10 Surf diye, 12 bole the",
    "Sharma wale ne 10 packet Surf diye, 12 packet bole the",
    "शर्मा वाले ने दस सर्फ दिए, बारह बोले थे",
])
def test_delivery_then_promise_reviews_supplier_shortfall_without_adding_bill_items(db, phrase):
    shop = Shop(db)
    before = len(supplier.list_issues(shop.ctx))
    proposal = shop.handle(phrase, source="voice")
    assert proposal["intent"] == "supplier.report"
    assert proposal["status"] == "asked"
    assert proposal["card"]["type"] == "supplier.review"
    assert proposal["card"]["supplier_name"] == "Sharma Traders"
    assert proposal["card"]["item"] == "Surf"
    assert (proposal["card"]["received_qty"], proposal["card"]["promised_qty"],
            proposal["card"]["pending_qty"]) == (10, 12, 2)
    assert proposal["card"]["unit"] == "packet"
    assert proposal["card"]["total_paise"] is None
    assert "2 packet baaki" in proposal["reply"]["text"]
    assert not proposal["state"]["bill"]["items"]
    assert len(supplier.list_issues(shop.ctx)) == before

    saved = shop.handle("haan", source="voice")
    assert saved["card"]["type"] == "supplier.saved"
    assert saved["card"]["issue"]["pending_qty"] == 2
    assert not saved["state"]["bill"]["items"]


@pytest.mark.parametrize("phrase", [
    "Sharma Traders said 12 piece Lux, bill Rs 300, lekin das hi aaye.",
    "Sharma Traders ne 12 piece Lux bole the, Rs 300 ka bill, but only 10 came.",
])
def test_mixed_supplier_shortfall_with_invoice_takes_precedence_over_bill_commands(db, phrase):
    shop = Shop(db)
    before = shop.state()
    result = shop.handle(phrase, source="voice")
    assert result["intent"] == "supplier.report"
    assert result["status"] == "asked"
    card = result["card"]
    assert card["type"] == "supplier.review"
    assert card["supplier_name"] == "Sharma Traders"
    assert card["item"] == "Sabun"  # The seeded product is sold under the Lux alias.
    assert (card["promised_qty"], card["received_qty"], card["pending_qty"]) == (12, 10, 2)
    assert (card["unit"], card["total_paise"]) == ("piece", 30000)
    assert result["state"]["bills"] == before["bills"]
    assert result["state"]["bill"] == before["bill"]
    assert result["state"]["features"]["supplier"]["issues"] == before["features"]["supplier"]["issues"]

    saved = shop.handle("haan", source="voice")
    assert saved["card"]["type"] == "supplier.saved"
    assert saved["card"]["issue"]["pending_qty"] == 2
    assert saved["state"]["bills"] == before["bills"]
