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
