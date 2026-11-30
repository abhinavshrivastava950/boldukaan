"""Feature contracts and the counter's ordered registry."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING

from ..db import now
from ..lang.lexicon import register_concepts
from ..lang.normalize import Token
from ..lang.parse import Matcher, Parse

if TYPE_CHECKING:
    from ..db import Database
    from ..engine import Reply, Shop


@dataclass
class Utterance:
    text: str
    tokens: list[Token]
    words: list[Token]
    tags: set[str]
    core: Parse
    m: Matcher
    language: str | None = None
    normalized: str = ""


@dataclass
class Ctx:
    shop: Shop
    db: Database
    shop_id: int

    def now(self) -> datetime:
        return now()


class Feature:
    name: str = ""
    schema: str = ""
    concepts: dict[str, list[str]] = {}
    priority: int = 100
    router = None

    def detect(self, u: Utterance) -> Parse | None:
        return None

    def handle(self, ctx: Ctx, p: Parse) -> Reply | None:
        return None

    def answer(self, ctx: Ctx, pending: dict, p: Parse) -> Reply | None:
        return None

    def still_relevant(self, ctx: Ctx, pending: dict) -> bool:
        """Check whether a suspended question still applies to the current records."""
        return True

    def confirmed(self, ctx: Ctx, action: dict) -> Reply:
        from ..engine import Reply

        return Reply("Ye kaam abhi nahi hota.", "यह काम अभी नहीं होता।", "warn", status="failed")

    def undo(self, ctx: Ctx, entry: dict) -> Reply:
        from ..engine import Reply

        return Reply("Hatane ke liye kuch nahi hai.", "हटाने के लिए कुछ नहीं है।", "warn", status="failed")

    def seed(self, ctx: Ctx, t0) -> None:
        pass

    def state(self, ctx: Ctx) -> dict | None:
        return None

    def on_event(self, ctx: Ctx, event: str, data: dict) -> None:
        pass

    def confirm_notes(self, ctx: Ctx, action: dict) -> list[tuple[str, str]]:
        return []

    def line_check(self, ctx: Ctx, product: dict, qty: float) -> tuple[str, str] | None:
        return None

    def reminder_extras(self, ctx: Ctx, customer: dict, due_paise: int) -> dict:
        return {}


FEATURES: list[Feature] = []


def register(feature: Feature) -> None:
    """Register an instance before creating the database and web app."""
    if not feature.name or "." in feature.name or get(feature.name):
        raise ValueError(f"Invalid or duplicate feature name: {feature.name!r}")
    register_concepts(feature.concepts)
    FEATURES.append(feature)
    FEATURES.sort(key=lambda item: item.priority)


def get(name: str) -> Feature | None:
    return next((feature for feature in FEATURES if feature.name == name), None)


# Built-in feature modules, one per line. Each module is
# backend/app/features/<name>.py and exposes FEATURE = <its Feature instance>.
BUILTIN: tuple[str, ...] = (
    "supplier",
    "supplier_rates",
    "upi",
    "online",
    "score",
    "stock",
    "requests",
    "orders",
    "returns",
    "galla",
    "expenses",
    "profit",
    "insights",
    "everyday_udhaar",
    "briefing",
    "morning_followup",
    "staff",
    "importer",
    "export",
)

_loaded = False


def load() -> None:
    """Import the built-in feature modules and register them (once per process)."""
    # Imports happen here, not at module level, so features can import the engine.
    global _loaded
    if _loaded:
        return
    _loaded = True
    from importlib import import_module

    for module in BUILTIN:
        register(import_module(f"{__name__}.{module}").FEATURE)
