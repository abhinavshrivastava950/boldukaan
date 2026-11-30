from datetime import datetime, timedelta

import pytest

from app import features
from app.db import Database, IST
from app.engine import Shop
from app.features.galla import drawer_report
from app.features.staff import advance_total_paise


NOW = datetime(2026, 11, 29, 10, tzinfo=IST)


@pytest.fixture
def shop(monkeypatch):
    monkeypatch.setattr(features, "now", lambda: NOW)
    db = Database(":memory:")
    value = Shop(db)
    value.reset(mode="no_bills")
    yield value
    db.conn.close()


def approve(shop, result):
    assert result["status"] == "asked"
    saved = shop.handle("haan", pending_id=result["actions"][0].get("pending_id"))
    assert saved["status"] == "done"
    return saved


@pytest.mark.parametrize(("phrase", "intent", "status"), [
    ("Raju aaj aaya", "staff.attendance", "present"),
    ("Raju aaj chhutti pe hai", "staff.attendance", "leave"),
    ("Raju came today", "staff.attendance", "present"),
    ("Raju is off today", "staff.attendance", "leave"),
    ("Raju ko 500 advance diya", "staff.advance", None),
    ("Gave Raju 500 as advance", "staff.advance", None),
    ("Raju ki salary 9000 mahina", "staff.salary", None),
    ("Set Raju monthly salary to 9000", "staff.salary", None),
    ("Raju ka hisaab", "staff.summary", None),
    ("Show Raju account", "staff.summary", None),
    ("\u0930\u093e\u091c\u0942 \u0906\u091c \u0906\u092f\u093e", "staff.attendance", "present"),
    ("\u0930\u093e\u091c\u0942 \u0906\u091c \u091b\u0941\u091f\u094d\u091f\u0940 \u092a\u0930 \u0939\u0948", "staff.attendance", "leave"),
    ("\u0930\u093e\u091c\u0942 \u0915\u094b 500 \u090f\u0921\u0935\u093e\u0902\u0938 \u0926\u093f\u092f\u093e", "staff.advance", None),
    ("\u0930\u093e\u091c\u0942 \u0915\u0940 \u0924\u0928\u0916\u093c\u094d\u0935\u093e\u0939 9000 \u092e\u0939\u0940\u0928\u0947", "staff.salary", None),
    ("\u0930\u093e\u091c\u0942 \u0915\u093e \u0939\u093f\u0938\u093e\u092c", "staff.summary", None),
])
def test_staff_phrases_route_to_the_right_flow(shop, phrase, intent, status):
    if intent == "staff.summary" and phrase != "Show Raju account":
        approve(shop, shop.handle("Raju ko 500 advance diya"))
    result = shop.handle(phrase)
    assert result["intent"] == intent
    if status:
        assert result["status"] == "asked"
        assert result["card"]["status"] == status


def test_attendance_requires_readback_tracks_days_and_can_be_undone(shop, monkeypatch):
    asked = shop.handle("Raju aaj aaya")
    assert "Raju ko aaj hazir mark karun?" in asked["reply"]["text"]
    assert shop.state()["features"]["staff"]["employees"] == []
    approve(shop, asked)
    monkeypatch.setattr(features, "now", lambda: NOW + timedelta(days=1))
    approve(shop, shop.handle("Raju aaj chhutti pe hai"))
    [summary] = shop.state()["features"]["staff"]["employees"]
    assert (summary["days_present"], summary["days_leave"]) == (1, 1)
    shop.handle("galat ho gaya")
    [summary] = shop.state()["features"]["staff"]["employees"]
    assert (summary["days_present"], summary["days_leave"]) == (1, 0)


def test_salary_advance_and_summary_use_confirmed_entries(shop):
    salary = shop.handle("Raju ki salary 9000 mahina")
    assert "9,000" in salary["reply"]["text"]
    assert shop.state()["features"]["staff"]["employees"] == []
    approve(shop, salary)

    advance = shop.handle("Raju ko 500 advance diya")
    assert "500 cash advance" in advance["reply"]["text"]
    assert shop.state()["features"]["staff"]["employees"][0]["advances_paise"] == 0
    saved = approve(shop, advance)
    assert saved["card"]["type"] == "staff.advance"
    shop.handle("galat ho gaya")
    [reversed_advance] = shop.state()["features"]["staff"]["employees"]
    assert reversed_advance["advances_paise"] == 0
    assert drawer_report(shop.db, shop.shop_id, NOW)["lines"]["payouts"]["amount_paise"] == 0
    saved = approve(shop, shop.handle("Raju ko 500 advance diya"))

    report = drawer_report(shop.db, shop.shop_id, NOW)
    assert report["lines"]["payouts"]["amount_paise"] == 50000
    assert advance_total_paise(shop.ctx, "2026-11-01", "2026-12-01") == 50000
    assert advance_total_paise(shop.ctx, "2026-12-01", "2027-01-01") == 0
    assert "Staff advance" in report["lines"]["payouts"]["entries"][0]["note"]

    close = shop.handle("close today")
    assert close["card"]["estimate"]["lines"]["payouts"]["amount_paise"] == 50000
    summary = shop.handle("Raju ka hisaab")
    assert "1 din hazir" in summary["reply"]["text"] or "0 din hazir" in summary["reply"]["text"]
    assert "500" in summary["reply"]["text"]
    assert "8,500 baaki" in summary["reply"]["text"]



def test_salary_requires_confirmation_and_undo_restores_previous_salary(shop):
    approve(shop, shop.handle("Raju ki salary 9000 mahina"))
    correction = shop.handle("Raju ki salary 10000 mahina")
    assert "10,000" in correction["reply"]["text"]
    approve(shop, correction)
    assert shop.handle("Raju ka hisaab")["card"]["monthly_salary_paise"] == 1000000
    shop.handle("galat ho gaya")
    assert shop.handle("Raju ka hisaab")["card"]["monthly_salary_paise"] == 900000
