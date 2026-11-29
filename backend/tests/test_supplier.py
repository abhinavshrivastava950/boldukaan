from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest

from app.db import Database
from app.features import supplier
from app.lang.normalize import tokenize
from app.lang.parse import Matcher, parse


@pytest.fixture
def ctx():
    # The current worktree still has the v1 core tables. Supply only the v2
    # columns the feature reads while exercising real SQLite transactions.
    db = Database(":memory:")
    db.conn.executescript("""
        DROP TABLE products;
        CREATE TABLE shops (id INTEGER PRIMARY KEY);
        INSERT INTO shops VALUES (1), (2);
        CREATE TABLE products (id INTEGER PRIMARY KEY, shop_id INTEGER, name TEXT, unit TEXT);
        INSERT INTO products VALUES (1, 1, 'Surf', 'packet'), (2, 2, 'Surf', 'packet');
    """)
    db.conn.executescript(supplier.SCHEMA)
    now = datetime(2026, 11, 29, 19, tzinfo=timezone(timedelta(hours=5, minutes=30)))
    yield SimpleNamespace(db=db, shop_id=1, now=lambda: now)
    db.conn.close()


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
    return SimpleNamespace(text=text, tokens=tokens, words=[t for t in tokens if not t.sep],
                           tags=core.tags, core=core, m=matcher, language="hi-IN")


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


class Counter:
    def __init__(self, ctx, matcher=None):
        self.ctx = ctx
        self.matcher = matcher or utterance("").m
        self.pending = None
        self.events = []
        self.undo = []

    def products(self):
        return list(self.matcher.products.values())

    def product(self, product_id):
        return next(product for product in self.products() if product["id"] == product_id)

    def ask(self, feature, kind, text, say, data, options=None):
        self.pending = {"feature_kind": kind, "data": data}
        return SimpleNamespace(status="asked", text=text, say=say, actions=options)

    def confirm(self, action, text, say, card=None):
        self.pending = {"action": action}
        return SimpleNamespace(status="asked", text=text, say=say, card=card)

    def emit(self, event, **data):
        self.events.append((event, data))

    def push_undo(self, entry):
        self.undo.append(entry)

    def send(self, text):
        u = utterance(text, self.matcher)
        pending, self.pending = self.pending, None
        if pending and "action" in pending:
            assert u.core.intent == "confirm"
            return supplier.confirmed(self.ctx, pending["action"])
        if pending:
            return supplier.answer(self.ctx, pending, u.core)
        return supplier.handle(self.ctx, supplier.detect(u))


def test_empty_shop_read_back_before_write_then_replace_close_and_undo(ctx):
    ctx.shop = counter = Counter(ctx)
    first = counter.send("Sharma Traders ne Surf ke das ke saath do free bole the. "
                         "₹960 ka bill hai, lekin das hi aaye.")
    assert "Naya supplier Sharma Traders" in first.text
    preview = counter.send("haan")
    assert "₹960" in preview.text
    assert preview.card["type"] == "supplier.review"
    assert "₹80" in preview.text and "₹96" in preview.text
    assert (preview.card["promised_qty"], preview.card["received_qty"], preview.card["pending_qty"]) == (12, 10, 2)
    assert supplier.list_suppliers(ctx) == []
    assert supplier.list_issues(ctx) == []
    action = counter.pending["action"]
    saved = counter.send("haan")
    assert saved.card["issue"]["pending_qty"] == 2
    assert supplier.confirmed(ctx, action).card == saved.card
    assert [event for event, _ in counter.events] == ["supplier_reported"]

    counter.send("bill number 432")
    counter.send("haan")
    counter.send("kal tak denge bola")
    counter.send("haan")
    draft = counter.send("Sharma ko message bhejo")
    message = parse_qs(urlsplit(draft.link["url"]).query)["text"][0]
    assert "2 packet baaki (ref: 432), 2026-11-30 tak" in message

    counter.send("Sharma ne ek packet de diya")
    assert counter.send("haan").card["issue"]["pending_qty"] == 1
    counter.send("Sharma ka hisaab clear")
    assert counter.send("haan").card["issue"]["status"] == "closed"
    supplier.undo(ctx, counter.undo.pop())
    supplier.undo(ctx, counter.undo.pop())
    assert counter.events[-1][0] == "supplier_replacement"
    assert counter.events[-1][1]["qty"] == -1
    assert supplier.list_issues(ctx)[0]["pending_qty"] == 2


def test_empty_product_catalog_asks_for_unit_and_accepts_free_text(ctx):
    ctx.shop = counter = Counter(ctx, Matcher([], []))
    ctx.db.run("DELETE FROM products")
    counter.send("Sharma Traders se 12 Surf aane the, 10 aaye")
    assert "Ginti kis mein" in counter.send("haan").text
    preview = counter.send("packet")
    assert preview.card["item"] == "Surf"
    assert preview.card["product_id"] is None
    assert counter.send("haan").card["issue"]["pending_qty"] == 2


def test_confirm_rolls_back_report_and_supplier_if_an_event_receiver_fails(ctx):
    ctx.shop = counter = Counter(ctx)
    counter.send("Sharma Traders se 12 Surf aane the, 10 aaye")
    counter.send("haan")

    def reject_event(event, **data):
        raise RuntimeError("receiver failed")

    counter.emit = reject_event
    with pytest.raises(RuntimeError, match="receiver failed"):
        counter.send("haan")
    assert supplier.list_suppliers(ctx) == []
    assert supplier.list_issues(ctx) == []


def test_flow_asks_which_supplier_and_missing_promised_quantity(ctx):
    ctx.shop = counter = Counter(ctx)
    report(ctx)
    report(ctx, "second", supplier_name="Sharma Wholesale")
    choice = counter.send("Sharma se Surf aane the, das aaye")
    assert "Kaun se Sharma?" in choice.text
    assert [option["send"] for option in choice.actions] == ["1", "2"]
    assert counter.send("2").text == "Kitne aane the?"
    preview = counter.send("barah")
    assert "Sharma Wholesale" in preview.text
    assert preview.card["pending_qty"] == 2
    assert len(supplier.list_issues(ctx)) == 2


def test_credit_reads_back_amount_after_owner_identifies_quantity(ctx):
    ctx.shop = counter = Counter(ctx)
    event, _ = report(ctx)
    assert "kitna samaan" in counter.send("Sharma ne 96 rupaye kam kar diye").text
    preview = counter.send("ek packet")
    assert "₹96" in preview.text
    assert supplier.get_issue(ctx, event["issue_id"])["credit_paise"] == 0
    assert counter.send("haan").card["issue"]["credit_paise"] == 9600


def test_seed_leaves_headline_sharma_follow_up_unambiguous(ctx):
    supplier.seed(ctx, ctx.now())
    supplier.seed(ctx, ctx.now())
    assert [entry["name"] for entry in supplier.list_suppliers(ctx)] == ["Gupta Wholesale", "Sharma Traders"]
    assert {entry["status"] for entry in supplier.list_issues(ctx)} == {"open", "resolved"}
    assert supplier.list_issues(ctx, open_only=True)[0]["supplier_name"] == "Gupta Wholesale"
