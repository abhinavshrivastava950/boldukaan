from datetime import date, datetime

from app.db import Database, iso
from app.engine import Shop
from app.features.score import MissionProgress, ScoreEvent, calculate_score


def activity(event_id, kind, at, customer_id=None, reverses_id=None):
    return ScoreEvent(event_id, datetime.fromisoformat(at), kind, customer_id, reverses_id)


def test_daily_missions_cap_points_and_week_starts_monday_in_ist():
    sunday = "2026-11-29T18:29:00Z"
    monday = "2026-11-29T18:30:00Z"
    events = [
        activity("drawer:1", "drawer_counted", sunday),
        activity("reminder:1", "reminder_sent", sunday, 1),
        activity("drawer:2", "drawer_counted", monday),
        activity("bill:1", "upi_payment", monday),
        activity("bill:2", "upi_payment", monday),
        activity("ledger:1", "upi_repayment", monday, 1),
        activity("ledger:2", "upi_repayment", monday, 2),
        activity("stock:1", "stock_updated", monday),
        activity("supplier:1", "supplier_followed_up", monday),
    ]
    score = calculate_score(events, today=date(2026, 11, 30))
    assert score.today == (
        MissionProgress("drawer_counted", 1, 1, 20),
        MissionProgress("upi_payment", 3, 3, 20),
        MissionProgress("reminder_repaid", 1, 1, 20),
        MissionProgress("stock_updated", 1, 1, 20),
        MissionProgress("supplier_followed_up", 1, 1, 20),
    )
    assert (score.today_points, score.week_points, score.week_max_points) == (100, 100, 700)
    assert (score.week_start, score.current_streak, score.longest_streak) == (date(2026, 11, 30), 2, 2)


def test_retried_and_undone_payments_do_not_earn_points():
    at = "2026-11-30T10:00:00+05:30"
    bill = activity("bill:1", "upi_payment", at)
    events = [
        activity("reminder:1", "reminder_sent", at, 2),
        bill, bill,
        activity("bill:2", "upi_payment", at),
        activity("ledger:3", "upi_repayment", at, 2),
        activity("undo:1", "reversal", "2026-12-01T10:00:00+05:30", reverses_id="ledger:3"),
    ]
    before = calculate_score(events, today=date(2026, 11, 30))
    assert before.today_points == 40
    after = calculate_score(events, today=date(2026, 12, 1))
    assert after.week_points == 0
    assert after.current_streak == after.longest_streak == 0


def test_reminder_rewards_the_next_payment_from_that_customer_once():
    events = [
        activity("ledger:1", "repayment", "2026-11-28T10:00:00", 1),
        activity("reminder:1", "reminder_sent", "2026-11-28T11:00:00", 1),
        activity("reminder:2", "reminder_sent", "2026-11-29T11:00:00", 1),
        activity("ledger:2", "repayment", "2026-11-29T12:00:00", 2),
        activity("ledger:3", "repayment", "2026-11-30T10:00:00", 1),
        activity("ledger:4", "repayment", "2026-12-01T10:00:00", 1),
    ]
    assert calculate_score(events, today=date(2026, 11, 29)).week_points == 0
    assert calculate_score(events, today=date(2026, 11, 30)).today_points == 20
    next_day = calculate_score(events, today=date(2026, 12, 1))
    assert next_day.today_points == 0
    assert next_day.current_streak == 1
    assert calculate_score(events, today=date(2026, 12, 2)).current_streak == 0


def test_return_adjustment_does_not_reward_a_reminder():
    shop = Shop(Database(":memory:"))
    cid = shop.customers()[0]["id"]
    shop.emit("reminder_sent", customer_id=cid)
    at = iso(shop.ctx.now())
    shop.db.run("INSERT INTO ledger (shop_id, customer_id, type, amount_paise, delta_paise, pay_mode, note, created_at)"
                " VALUES (?, ?, 'payment', 100, -100, 'udhaar', 'Return adjustment', ?)", (shop.shop_id, cid, at))
    missions = {mission["key"]: mission for mission in shop.state()["features"]["score"]["today"]}
    assert missions["reminder_repaid"]["progress"] == 0
