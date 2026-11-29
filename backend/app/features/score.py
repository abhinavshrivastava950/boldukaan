"""Compute Dukaan Score from a shop's activity history in IST."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Literal


_IST = timezone(timedelta(hours=5, minutes=30))
_DAY = timedelta(days=1)
_MISSIONS = (
    ("drawer_counted", 1),
    ("upi_payment", 3),
    ("reminder_repaid", 1),
    ("stock_updated", 1),
    ("supplier_followed_up", 1),
)
_POINTS_PER_MISSION = 20


@dataclass(frozen=True)
class ScoreEvent:
    """A committed shop activity with a stable ID, or an undo of that activity.

    Use one ID per bill or khata payment, and use upi_repayment for a UPI
    khata payment so it can also qualify as a reminder repayment.
    """

    id: str
    at: datetime
    kind: Literal[
        "drawer_counted", "upi_payment", "reminder_sent", "repayment",
        "upi_repayment", "stock_updated", "supplier_followed_up", "reversal",
    ]
    customer_id: int | None = None
    reverses_id: str | None = None


@dataclass(frozen=True)
class MissionProgress:
    key: str
    progress: int
    target: int
    points: int


@dataclass(frozen=True)
class DukaanScore:
    today: tuple[MissionProgress, ...]
    today_points: int
    week_start: date
    week_points: int
    week_max_points: int
    current_streak: int
    longest_streak: int


def _local_time(at: datetime) -> datetime:
    return at.replace(tzinfo=_IST) if at.utcoffset() is None else at.astimezone(_IST)


def _mission_progress(counts: Counter[str]) -> tuple[MissionProgress, ...]:
    return tuple(
        MissionProgress(key, min(counts[key], target), target, _POINTS_PER_MISSION if counts[key] >= target else 0)
        for key, target in _MISSIONS
    )


def calculate_score(events: Iterable[ScoreEvent], *, today: date) -> DukaanScore:
    """Award 20 points per completed mission per day, up to 700 per Monday-based week.

    A streak day has at least one completed mission. Yesterday's streak remains
    current while today's missions are open. Pass events in commit order when
    multiple activities share a timestamp.
    """
    activities: dict[str, ScoreEvent] = {}
    for event in events:
        if _local_time(event.at).date() <= today:
            activities.setdefault(event.id, event)
    reversed_ids = {event.reverses_id for event in activities.values() if event.kind == "reversal"}
    counts: dict[date, Counter[str]] = defaultdict(Counter)
    waiting_for_payment: set[int] = set()

    for event in sorted(activities.values(), key=lambda event: _local_time(event.at)):
        if event.id in reversed_ids or event.kind == "reversal":
            continue
        day = _local_time(event.at).date()
        customer_id = event.customer_id
        kind = event.kind
        if kind == "reminder_sent" and customer_id is not None:
            waiting_for_payment.add(customer_id)
        if kind in {"repayment", "upi_repayment"} and customer_id in waiting_for_payment:
            waiting_for_payment.remove(customer_id)
            counts[day]["reminder_repaid"] += 1
        if kind == "upi_repayment":
            kind = "upi_payment"
        counts[day][kind] += 1

    day_points = {day: sum(mission.points for mission in _mission_progress(tally)) for day, tally in counts.items()}
    completed_days = sorted(day for day, points in day_points.items() if points)
    longest = streak = 0
    previous = None
    for day in completed_days:
        streak = streak + 1 if previous is not None and day - previous == _DAY else 1
        longest = max(longest, streak)
        previous = day

    week_start = today - timedelta(days=today.weekday())
    return DukaanScore(
        today=_mission_progress(counts[today]),
        today_points=day_points.get(today, 0),
        week_start=week_start,
        week_points=sum(points for day, points in day_points.items() if day >= week_start),
        week_max_points=7 * len(_MISSIONS) * _POINTS_PER_MISSION,
        current_streak=streak if previous in {today, today - _DAY} else 0,
        longest_streak=longest,
    )
