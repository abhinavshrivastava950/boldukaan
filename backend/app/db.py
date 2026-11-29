"""SQLite storage for one shop.

History is append-only: a mistake is fixed with a reversal entry, never by
editing or deleting the original record, so the khata can always be audited.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30))

SCHEMA = """
CREATE TABLE IF NOT EXISTS shop (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    name TEXT NOT NULL,
    owner TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    name_hi TEXT NOT NULL,
    aliases TEXT NOT NULL DEFAULT '[]',
    unit TEXT NOT NULL CHECK (unit IN ('kg', 'litre', 'packet', 'piece')),
    price REAL NOT NULL CHECK (price >= 0),
    stock REAL NOT NULL DEFAULT 0,
    reorder_level REAL NOT NULL DEFAULT 0,
    pack_size REAL,
    pack_unit TEXT
);
CREATE TABLE IF NOT EXISTS customers (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    name_hi TEXT NOT NULL,
    phone TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS bills (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER REFERENCES customers(id),
    status TEXT NOT NULL CHECK (status IN ('paid', 'udhaar', 'void')),
    pay_mode TEXT,
    total REAL NOT NULL,
    created_at TEXT NOT NULL,
    voided_at TEXT
);
CREATE TABLE IF NOT EXISTS bill_items (
    id INTEGER PRIMARY KEY,
    bill_id INTEGER NOT NULL REFERENCES bills(id),
    product_id INTEGER NOT NULL REFERENCES products(id),
    qty REAL NOT NULL CHECK (qty > 0),
    unit_price REAL NOT NULL,
    line_total REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS ledger (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    type TEXT NOT NULL CHECK (type IN ('credit', 'payment', 'reversal')),
    amount REAL NOT NULL CHECK (amount > 0),
    delta REAL NOT NULL,               -- signed effect on the balance
    bill_id INTEGER REFERENCES bills(id),
    note TEXT NOT NULL DEFAULT '',
    reverses_id INTEGER REFERENCES ledger(id),
    reversed INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS voice_log (
    id INTEGER PRIMARY KEY,
    at TEXT NOT NULL,
    heard TEXT NOT NULL,
    intent TEXT NOT NULL,
    confidence REAL NOT NULL,
    reply TEXT NOT NULL,
    status TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS kv (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ledger_customer ON ledger(customer_id);
CREATE INDEX IF NOT EXISTS bills_created ON bills(created_at);
"""

def now() -> datetime:
    return datetime.now(IST)


def iso(dt: datetime) -> str:
    return dt.astimezone(IST).isoformat(timespec="seconds")


def parse_iso(s: str) -> datetime:
    return datetime.fromisoformat(s)


def default_path() -> Path:
    env = os.environ.get("BOLDUKAAN_DB")
    if env:
        return Path(env)
    return Path(__file__).resolve().parents[2] / "data" / "boldukaan.db"


class Database:
    """A single SQLite connection guarded by a lock (one shop, one counter)."""

    def __init__(self, path: Path | str | None = None):
        from . import features

        features.load()

        self.path = Path(path) if path else default_path()
        if str(self.path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.path), check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA journal_mode = WAL") if str(self.path) != ":memory:" else None
        self.conn.executescript(SCHEMA)
        for feature in features.FEATURES:
            if feature.schema:
                self.conn.executescript(feature.schema)
        self.lock = threading.RLock()

    # -- helpers -------------------------------------------------------------
    def q(self, sql: str, args: tuple = ()) -> list[sqlite3.Row]:
        return self.conn.execute(sql, args).fetchall()

    def one(self, sql: str, args: tuple = ()) -> sqlite3.Row | None:
        return self.conn.execute(sql, args).fetchone()

    def run(self, sql: str, args: tuple = ()) -> int:
        cur = self.conn.execute(sql, args)
        return cur.lastrowid

    def transaction(self):
        return _Tx(self.conn)

    def is_empty(self) -> bool:
        return self.one("SELECT COUNT(*) AS n FROM shop")["n"] == 0

    def wipe(self) -> None:
        with self.transaction():
            self.conn.execute("PRAGMA defer_foreign_keys = ON")
            for row in self.q("SELECT name FROM sqlite_schema WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"):
                name = row["name"].replace('"', '""')
                self.conn.execute(f'DELETE FROM "{name}"')

    # -- key/value session state -----------------------------------------------
    def get_kv(self, key: str, default=None):
        row = self.one("SELECT value FROM kv WHERE key = ?", (key,))
        return json.loads(row["value"]) if row else default

    def set_kv(self, key: str, value) -> None:
        self.run(
            "INSERT INTO kv (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, json.dumps(value, ensure_ascii=False)),
        )


class _Tx:
    """BEGIN/COMMIT around a block; ROLLBACK if it raises."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def __enter__(self):
        if not self.conn.in_transaction:
            self.conn.execute("BEGIN IMMEDIATE")
            self.owner = True
        else:
            self.owner = False
        return self.conn

    def __exit__(self, exc_type, exc, tb):
        if self.owner:
            self.conn.execute("ROLLBACK" if exc_type else "COMMIT")
        return False
