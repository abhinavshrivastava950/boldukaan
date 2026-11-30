"""Compute Dukaan Score from a shop's activity history in IST."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime, timedelta, timezone
import re
from typing import TYPE_CHECKING, Literal

from . import Ctx, Feature, Utterance
from ..lang.normalize import canonical
from ..lang.parse import CustomerRef, Parse

if TYPE_CHECKING:
    from ..engine import Reply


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


_LABELS = {
    "drawer_counted": "Galla milao",
    "upi_payment": "3 UPI payments likho",
    "reminder_repaid": "Reminder ke baad khata jama",
    "stock_updated": "Stock update karo",
    "supplier_followed_up": "Supplier se baaki saamaan puchho",
}


def _store_event(ctx: Ctx, kind: str, *, key: str | None = None, customer_id: int | None = None,
                 reverses_key: str | None = None) -> int:
    at = ctx.now().isoformat(timespec="microseconds")
    return ctx.db.run(
        "INSERT INTO score_events (shop_id, kind, event_key, customer_id, reverses_key, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (shop_id, event_key) DO NOTHING",
        (ctx.shop_id, kind, key, customer_id, reverses_key, at),
    )


def _activity_history(ctx: Ctx) -> Iterable[ScoreEvent]:
    args = (ctx.shop_id,)
    events = ctx.db.q("SELECT * FROM score_events WHERE shop_id = ? AND kind <> 'payment_time' ORDER BY id", args)
    for row in events:
        yield ScoreEvent(row["event_key"] or f"score:{row['id']}", datetime.fromisoformat(row["created_at"]),
                         row["kind"], row["customer_id"], row["reverses_key"])

    for row in ctx.db.q(
        "SELECT b.id, b.created_at FROM bills b WHERE b.shop_id = ? AND b.status = 'closed'"
        " AND EXISTS (SELECT 1 FROM bill_payments p WHERE p.shop_id = b.shop_id AND p.bill_id = b.id"
        " AND p.mode = 'upi' AND p.amount_paise > 0)", args,
    ):
        yield ScoreEvent(f"bill:{row['id']}", datetime.fromisoformat(row["created_at"]), "upi_payment")

    for row in ctx.db.q(
        "SELECT l.id, l.customer_id, l.pay_mode, COALESCE(s.created_at, l.created_at) AS created_at"
        " FROM ledger l LEFT JOIN score_events s ON s.shop_id = l.shop_id AND s.event_key = 'ledger:' || l.id"
        " WHERE l.shop_id = ? AND l.type = 'payment' AND l.reversed = 0"
        " AND COALESCE(l.pay_mode, 'cash') != 'udhaar' ORDER BY l.id", args,
    ):
        kind = "upi_repayment" if row["pay_mode"] == "upi" else "repayment"
        yield ScoreEvent(f"ledger:{row['id']}", datetime.fromisoformat(row["created_at"]), kind, row["customer_id"])

    for row in ctx.db.q(
        "SELECT s.id, s.created_at FROM stock_movements s WHERE s.shop_id = ? AND s.type IN ('stock_in', 'adjust')"
        " AND NOT EXISTS (SELECT 1 FROM stock_movements r WHERE r.shop_id = s.shop_id AND r.type = 'reversal'"
        " AND r.ref_type = 'stock_movement' AND r.ref_id = s.id)", args,
    ):
        yield ScoreEvent(f"stock:{row['id']}", datetime.fromisoformat(row["created_at"]), "stock_updated")


class ScoreFeature(Feature):
    name = "score"
    schema = """
    CREATE TABLE IF NOT EXISTS score_events (
        id INTEGER PRIMARY KEY,
        shop_id INTEGER NOT NULL REFERENCES shops(id),
        kind TEXT NOT NULL,
        event_key TEXT,
        customer_id INTEGER,
        reverses_key TEXT,
        created_at TEXT NOT NULL,
        UNIQUE (shop_id, event_key),
        FOREIGN KEY (shop_id, customer_id) REFERENCES customers(shop_id, id)
    );
    """

    def detect(self, u: Utterance) -> Parse | None:
        text = canonical(u.text)
        extra = {"strong": True}
        spoken = " ".join(u.text.casefold().strip(" .!।?").split())
        if (text in {"aaj ka score", "aaj ka dukaan score", "dukaan score", "dukan score"}
                or spoken in {"आज का स्कोर", "आज का दुकान स्कोर", "दुकान स्कोर"}):
            return Parse("score.show", 1, u.text, extra=extra)
        if (re.fullmatch(r"(?:.+ ko )?reminder bhej (?:diya|dia)", text)
                or re.fullmatch(r"(?:.+ को )?रिमाइंडर भेज दिया", spoken)):
            customer = u.core.customer
            if not customer and (hit := u.m.customer_at(u.words, 0)):
                ids, length, confidence = hit
                name = " ".join(word.raw for word in u.words[:length])
                customer = CustomerRef(ids, name, name, confidence)
            return replace(u.core, intent="score.reminder", customer=customer, extra=extra)
        return None

    def handle(self, ctx: Ctx, p: Parse) -> Reply:
        from ..engine import Reply

        op = p.intent.partition(".")[2]
        if op == "reminder":
            if p.customer is None or not p.customer.ids:
                if not ctx.shop.customers():
                    return Reply("Abhi koi khata nahi hai. Pehle grahak ka udhaar likhiye.",
                                 "अभी कोई खाता नहीं है। पहले ग्राहक का उधार लिखिए।", "warn", status="failed")
                return Reply("Kisko reminder bheja? Naam ke saath boliye.",
                             "किसको रिमाइंडर भेजा? नाम के साथ बोलिए।", "warn", status="failed")
            return ctx.shop.resolve_customer(p, {"feature": self.name, "op": "reminder"}, confirm=False)
        score = self.state(ctx)
        if not any(mission["progress"] for mission in score["today"]):
            return Reply("Aaj abhi koi kaam nahi juda. Galla gin kar shuru kar sakte hain.",
                         "आज अभी कोई काम नहीं जुड़ा। गल्ला गिनकर शुरू कर सकते हैं।",
                         card={"type": "score.summary", **score})
        return Reply(f"Aaj {score['today_points']} point. Is hafte {score['week_points']} point.",
                     f"आज {score['today_points']} पॉइंट। इस हफ़्ते {score['week_points']} पॉइंट।",
                     card={"type": "score.summary", **score})

    def confirmed(self, ctx: Ctx, action: dict) -> Reply:
        from ..engine import Reply

        uid = _store_event(ctx, "reminder_sent", customer_id=action["customer_id"])
        ctx.shop.push_undo({"feature": self.name, "label": "Dukaan Score", "id": uid})
        return Reply("Reminder bhejne ki entry likh li.", "रिमाइंडर भेजने की एंट्री लिख ली।")

    def undo(self, ctx: Ctx, entry: dict) -> Reply:
        from ..engine import Reply

        uid = entry["id"]
        _store_event(ctx, "reversal", key=f"undo:score:{uid}", reverses_key=f"score:{uid}")
        return Reply("Score ki pichhli entry palat di.", "स्कोर की पिछली एंट्री पलट दी।")

    def on_event(self, ctx: Ctx, event: str, data: dict) -> None:
        if event in {"payment_recorded", "upi_matched"} and data.get("ledger_id") is not None and data.get("pay_mode") != "udhaar":
            _store_event(ctx, "payment_time", key=f"ledger:{data['ledger_id']}")
        if event == "drawer_count_reversed":
            event = "drawer_counted"
        if event not in {"drawer_counted", "supplier_followed_up", "reminder_sent"}:
            return
        event_id = data.get("event_id", data.get("entry_id", data.get("count_id")))
        key = f"{event}:{event_id}" if event_id is not None else None
        if data.get("reverses_id") is not None:
            original = f"{event}:{data['reverses_id']}"
            _store_event(ctx, "reversal", key=f"undo:{original}", reverses_key=original)
        else:
            _store_event(ctx, event, key=key, customer_id=data.get("customer_id"))

    def state(self, ctx: Ctx) -> dict:
        score = calculate_score(_activity_history(ctx), today=ctx.now().date())
        return {**asdict(score), "week_start": score.week_start.isoformat(),
                "today": [{**asdict(mission), "label": _LABELS[mission.key]} for mission in score.today]}


FEATURE = ScoreFeature()
