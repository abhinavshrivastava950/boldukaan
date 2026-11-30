"""Shop-scoped SQLite storage.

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

SCHEMA_VERSION = 2

LEDGER_SCHEMA = """
CREATE TABLE IF NOT EXISTS ledger (
    id INTEGER PRIMARY KEY,
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    customer_id INTEGER NOT NULL,
    type TEXT NOT NULL CHECK (type IN ('credit', 'opening', 'payment', 'reversal')),
    amount_paise INTEGER NOT NULL CHECK (typeof(amount_paise) = 'integer' AND amount_paise > 0),
    delta_paise INTEGER NOT NULL CHECK (typeof(delta_paise) = 'integer'),
    pay_mode TEXT CHECK (pay_mode IS NULL OR pay_mode IN ('cash', 'upi', 'udhaar')),
    ref TEXT,
    bill_id INTEGER,
    note TEXT NOT NULL DEFAULT '',
    reverses_id INTEGER,
    reversed INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    UNIQUE (shop_id, id),
    FOREIGN KEY (shop_id, customer_id) REFERENCES customers(shop_id, id),
    FOREIGN KEY (shop_id, bill_id) REFERENCES bills(shop_id, id),
    FOREIGN KEY (shop_id, reverses_id) REFERENCES ledger(shop_id, id)
);
"""

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS visitor_sessions (
    token_hash TEXT PRIMARY KEY,
    expires_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS shops (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    owner TEXT NOT NULL,
    slug TEXT NOT NULL UNIQUE,
    upi_id TEXT,
    upi_name TEXT,
    pin_hash TEXT,
    language TEXT NOT NULL DEFAULT 'hi-IN',
    is_demo INTEGER NOT NULL DEFAULT 0,
    visitor_session TEXT REFERENCES visitor_sessions(token_hash),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY,
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    name TEXT NOT NULL,
    name_hi TEXT NOT NULL,
    aliases TEXT NOT NULL DEFAULT '[]',
    unit TEXT NOT NULL CHECK (unit IN ('kg', 'litre', 'packet', 'piece')),
    price_paise INTEGER NOT NULL CHECK (typeof(price_paise) = 'integer' AND price_paise >= 0),
    cost_paise INTEGER CHECK (cost_paise IS NULL OR (typeof(cost_paise) = 'integer' AND cost_paise >= 0)),
    stock REAL NOT NULL DEFAULT 0,
    reorder_level REAL NOT NULL DEFAULT 0,
    pack_size REAL,
    pack_unit TEXT,
    archived INTEGER NOT NULL DEFAULT 0 CHECK (archived IN (0, 1)),
    unpriced INTEGER NOT NULL DEFAULT 0 CHECK (unpriced IN (0, 1)),
    UNIQUE (shop_id, id)
);
CREATE TABLE IF NOT EXISTS product_price_history (
    id INTEGER PRIMARY KEY,
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    product_id INTEGER NOT NULL,
    before_paise INTEGER,
    after_paise INTEGER,
    reverses_id INTEGER,
    created_at TEXT NOT NULL,
    UNIQUE (shop_id, id),
    UNIQUE (shop_id, reverses_id),
    FOREIGN KEY (shop_id, product_id) REFERENCES products(shop_id, id),
    FOREIGN KEY (shop_id, reverses_id) REFERENCES product_price_history(shop_id, id)
);
CREATE TABLE IF NOT EXISTS customers (
    id INTEGER PRIMARY KEY,
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    name TEXT NOT NULL,
    name_hi TEXT NOT NULL,
    phone TEXT,
    credit_limit_paise INTEGER CHECK (credit_limit_paise IS NULL OR (typeof(credit_limit_paise) = 'integer' AND credit_limit_paise >= 0)),
    public_token TEXT UNIQUE,
    created_at TEXT NOT NULL,
    UNIQUE (shop_id, id)
);
CREATE TABLE IF NOT EXISTS bills (
    id INTEGER PRIMARY KEY,
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    customer_id INTEGER,
    status TEXT NOT NULL CHECK (status IN ('closed', 'void')),
    total_paise INTEGER NOT NULL CHECK (typeof(total_paise) = 'integer' AND total_paise >= 0),
    label TEXT,
    created_at TEXT NOT NULL,
    voided_at TEXT,
    UNIQUE (shop_id, id),
    FOREIGN KEY (shop_id, customer_id) REFERENCES customers(shop_id, id)
);
CREATE TABLE IF NOT EXISTS bill_items (
    id INTEGER PRIMARY KEY,
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    bill_id INTEGER NOT NULL,
    product_id INTEGER NOT NULL,
    qty REAL NOT NULL CHECK (qty > 0),
    unit_price_paise INTEGER NOT NULL CHECK (typeof(unit_price_paise) = 'integer' AND unit_price_paise >= 0),
    line_paise INTEGER NOT NULL CHECK (typeof(line_paise) = 'integer' AND line_paise >= 0),
    quantity_known INTEGER NOT NULL DEFAULT 1 CHECK (quantity_known IN (0, 1)),
    FOREIGN KEY (shop_id, bill_id) REFERENCES bills(shop_id, id),
    FOREIGN KEY (shop_id, product_id) REFERENCES products(shop_id, id)
);
CREATE TABLE IF NOT EXISTS bill_payments (
    id INTEGER PRIMARY KEY,
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    bill_id INTEGER NOT NULL,
    mode TEXT NOT NULL CHECK (mode IN ('cash', 'upi', 'udhaar')),
    amount_paise INTEGER NOT NULL CHECK (typeof(amount_paise) = 'integer' AND amount_paise >= 0),
    ref TEXT,
    FOREIGN KEY (shop_id, bill_id) REFERENCES bills(shop_id, id)
);
""" + LEDGER_SCHEMA + """
CREATE TABLE IF NOT EXISTS counter_returns (
    id INTEGER PRIMARY KEY,
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    source_bill_id INTEGER,
    source_item_id INTEGER REFERENCES bill_items(id),
    product_id INTEGER NOT NULL,
    qty REAL NOT NULL CHECK (qty > 0),
    amount_paise INTEGER NOT NULL CHECK (amount_paise >= 0),
    stock_neutral INTEGER NOT NULL DEFAULT 0 CHECK (stock_neutral IN (0, 1)),
    mode TEXT NOT NULL CHECK (mode IN ('cash', 'udhaar', 'stock')),
    exchange_bill_id INTEGER,
    ledger_id INTEGER,
    created_at TEXT NOT NULL,
    reverses_id INTEGER,
    UNIQUE (shop_id, id),
    UNIQUE (shop_id, reverses_id),
    FOREIGN KEY (shop_id, source_bill_id) REFERENCES bills(shop_id, id),
    FOREIGN KEY (shop_id, exchange_bill_id) REFERENCES bills(shop_id, id),
    FOREIGN KEY (shop_id, product_id) REFERENCES products(shop_id, id),
    FOREIGN KEY (shop_id, ledger_id) REFERENCES ledger(shop_id, id),
    FOREIGN KEY (shop_id, reverses_id) REFERENCES counter_returns(shop_id, id)
);
CREATE INDEX IF NOT EXISTS counter_returns_source ON counter_returns(shop_id, source_item_id);
CREATE INDEX IF NOT EXISTS counter_returns_time ON counter_returns(shop_id, created_at);

CREATE TABLE IF NOT EXISTS stock_movements (
    id INTEGER PRIMARY KEY,
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    product_id INTEGER NOT NULL,
    type TEXT NOT NULL CHECK (type IN ('sale', 'stock_in', 'adjust', 'reversal')),
    qty REAL NOT NULL CHECK (qty != 0),
    ref_type TEXT,
    ref_id INTEGER,
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY (shop_id, product_id) REFERENCES products(shop_id, id)
);
CREATE TABLE IF NOT EXISTS voice_commands (
    id INTEGER PRIMARY KEY,
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    request_id TEXT,
    heard TEXT NOT NULL,
    source TEXT NOT NULL,
    language TEXT,
    intent TEXT NOT NULL,
    confidence REAL NOT NULL,
    status TEXT NOT NULL,
    reply TEXT NOT NULL,
    result_json TEXT,
    created_at TEXT NOT NULL,
    UNIQUE (shop_id, request_id)
);
CREATE TABLE IF NOT EXISTS kv (
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    key TEXT NOT NULL,
    value TEXT NOT NULL,
    PRIMARY KEY (shop_id, key)
);
CREATE TABLE IF NOT EXISTS rest_requests (
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    endpoint TEXT NOT NULL,
    request_id TEXT NOT NULL,
    status_code INTEGER NOT NULL,
    result_json TEXT NOT NULL,
    PRIMARY KEY (shop_id, endpoint, request_id)
);
CREATE TABLE IF NOT EXISTS pin_attempts (
    shop_id INTEGER NOT NULL REFERENCES shops(id),
    client TEXT NOT NULL,
    failures INTEGER NOT NULL,
    expires_at REAL NOT NULL,
    PRIMARY KEY (shop_id, client)
);
CREATE INDEX IF NOT EXISTS ledger_customer ON ledger(shop_id, customer_id);
CREATE INDEX IF NOT EXISTS bills_created ON bills(shop_id, created_at);
CREATE INDEX IF NOT EXISTS bill_items_bill ON bill_items(shop_id, bill_id);
CREATE INDEX IF NOT EXISTS bill_payments_bill ON bill_payments(shop_id, bill_id);
CREATE INDEX IF NOT EXISTS stock_movements_ref ON stock_movements(shop_id, ref_type, ref_id);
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
    """A single SQLite connection guarded by a lock."""

    def __init__(self, path: Path | str | None = None):
        from . import features

        features.load()

        self.path = Path(path) if path else default_path()
        if str(self.path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.path), check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        if str(self.path) != ":memory:":
            self.conn.execute("PRAGMA journal_mode = WAL")
        try:
            self._initialize([feature.schema for feature in features.FEATURES if feature.schema])
        finally:
            self.conn.execute("PRAGMA foreign_keys = ON")

    def _initialize(self, feature_schemas: list[str]) -> None:
        with self.transaction():
            tables = self._tables()
            version = self.one("SELECT value FROM meta WHERE key = 'schema_version'") if "meta" in tables else None
            version_number = int(version["value"]) if version else 0
            if version_number > SCHEMA_VERSION:
                raise ValueError(f"Unsupported database schema version {version_number}")
            if version_number < SCHEMA_VERSION and tables:
                for table in tables:
                    self.run(f"DROP TABLE {_identifier(table)}")
            self._apply_schema(SCHEMA)
            if not any(column["name"] == "visitor_session" for column in self.q("PRAGMA table_info(shops)")):
                self.run("ALTER TABLE shops ADD COLUMN visitor_session TEXT REFERENCES visitor_sessions(token_hash)")
            self.run("CREATE INDEX IF NOT EXISTS shops_by_visitor ON shops(visitor_session)")
            self.run("CREATE UNIQUE INDEX IF NOT EXISTS one_demo_per_visitor ON shops(visitor_session)"
                     " WHERE visitor_session IS NOT NULL AND is_demo = 1")
            self.run("CREATE INDEX IF NOT EXISTS visitor_expiry ON visitor_sessions(expires_at)")
            if not any(column["name"] == "archived" for column in self.q("PRAGMA table_info(products)")):
                self.run("ALTER TABLE products ADD COLUMN archived INTEGER NOT NULL DEFAULT 0 CHECK (archived IN (0, 1))")
            if not any(column["name"] == "ref" for column in self.q("PRAGMA table_info(ledger)")):
                self.run("ALTER TABLE ledger ADD COLUMN ref TEXT")
            self._migrate_ledger_opening()
            if not any(column["name"] == "unpriced" for column in self.q("PRAGMA table_info(products)")):
                self.run("ALTER TABLE products ADD COLUMN unpriced INTEGER NOT NULL DEFAULT 0 CHECK (unpriced IN (0, 1))")
            if not any(column["name"] == "quantity_known" for column in self.q("PRAGMA table_info(bill_items)")):
                self.run("ALTER TABLE bill_items ADD COLUMN quantity_known INTEGER NOT NULL DEFAULT 1"
                         " CHECK (quantity_known IN (0, 1))")
            if not any(column["name"] == "stock_neutral" for column in self.q("PRAGMA table_info(counter_returns)")):
                self.run("ALTER TABLE counter_returns ADD COLUMN stock_neutral INTEGER NOT NULL DEFAULT 0"
                         " CHECK (stock_neutral IN (0, 1))")
            for schema in feature_schemas:
                self._apply_schema(schema)
            self.run("INSERT OR REPLACE INTO meta (key, value) VALUES ('schema_version', ?)", (SCHEMA_VERSION,))

    def _migrate_ledger_opening(self) -> None:
        schema = self.one("SELECT sql FROM sqlite_schema WHERE type = 'table' AND name = 'ledger'")["sql"]
        if "'opening'" in schema:
            return
        # Rebuild the CHECK constraint with foreign keys off during startup.
        # Keep ledger IDs stable for reversals, receipts and returns.
        self._apply_schema(LEDGER_SCHEMA.replace("EXISTS ledger (", "EXISTS ledger_with_opening (", 1))
        self.run("""INSERT INTO ledger_with_opening
            (id, shop_id, customer_id, type, amount_paise, delta_paise, pay_mode, ref, bill_id,
             note, reverses_id, reversed, created_at)
            SELECT id, shop_id, customer_id,
                   CASE WHEN type = 'credit' AND bill_id IS NULL AND note = 'Purana hisaab (photo se)'
                        THEN 'opening' ELSE type END,
                   amount_paise, delta_paise, pay_mode, ref, bill_id, note, reverses_id, reversed, created_at
            FROM ledger""")
        self.run("DROP TABLE ledger")
        self.run("ALTER TABLE ledger_with_opening RENAME TO ledger")
        self.run("CREATE INDEX ledger_customer ON ledger(shop_id, customer_id)")

    def _apply_schema(self, schema: str) -> None:
        # executescript would commit the migration before executing statements.
        statement = ""
        for char in schema:
            statement += char
            if char == ";" and sqlite3.complete_statement(statement):
                self.run(statement)
                statement = ""
        if statement.strip():
            self.run(statement)

    def _tables(self) -> list[str]:
        return [row["name"] for row in self.q(
            "SELECT name FROM sqlite_schema WHERE type = 'table' AND name NOT GLOB 'sqlite_*'")]

    # -- helpers -------------------------------------------------------------
    def q(self, sql: str, args: tuple = ()) -> list[sqlite3.Row]:
        return self.conn.execute(sql, args).fetchall()

    def one(self, sql: str, args: tuple = ()) -> sqlite3.Row | None:
        return self.conn.execute(sql, args).fetchone()

    def run(self, sql: str, args: tuple = ()) -> int:
        cur = self.conn.execute(sql, args)
        return cur.lastrowid

    def transaction(self, *, savepoint: bool = False):
        return _Tx(self.conn, savepoint=savepoint)

    def is_empty(self) -> bool:
        return self.one("SELECT id FROM shops WHERE id = 1") is None

    def wipe(self, shop_id: int, *, preserve_shop_creates: bool = True) -> None:
        with self.transaction():
            self.run("PRAGMA defer_foreign_keys = ON")
            for table in self._tables():
                name = _identifier(table)
                columns = self.q(f"PRAGMA table_info({name})")
                if any(column["name"] == "shop_id" for column in columns):
                    if table == "rest_requests" and preserve_shop_creates:
                        # Shop creation retries use their demo row as the registry scope.
                        self.run("DELETE FROM rest_requests WHERE shop_id = ? AND endpoint != 'shops'", (shop_id,))
                    else:
                        self.run(f"DELETE FROM {name} WHERE shop_id = ?", (shop_id,))

    def get_kv(self, key: str, default=None, *, shop_id: int = 1):
        row = self.one("SELECT value FROM kv WHERE shop_id = ? AND key = ?", (shop_id, key))
        return json.loads(row["value"]) if row else default

    def set_kv(self, key: str, value, *, shop_id: int = 1) -> None:
        self.run(
            "INSERT INTO kv (shop_id, key, value) VALUES (?, ?, ?)"
            " ON CONFLICT(shop_id, key) DO UPDATE SET value = excluded.value",
            (shop_id, key, json.dumps(value, ensure_ascii=False)),
        )


def _identifier(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


class _Tx:
    """BEGIN/COMMIT around a block; ROLLBACK if it raises."""

    def __init__(self, conn: sqlite3.Connection, *, savepoint: bool = False):
        self.conn = conn
        self.savepoint = f"tx_{id(self)}" if savepoint else None

    def __enter__(self):
        self.owner = not self.conn.in_transaction
        if self.owner:
            self.conn.execute("BEGIN IMMEDIATE")
        elif self.savepoint:
            self.conn.execute(f"SAVEPOINT {self.savepoint}")
        return self.conn

    def __exit__(self, exc_type, exc, tb):
        if self.owner:
            if exc_type:
                self.conn.rollback()
            else:
                try:
                    self.conn.commit()
                except BaseException:
                    self.conn.rollback()
                    raise
        elif self.savepoint:
            if exc_type:
                self.conn.execute(f"ROLLBACK TO SAVEPOINT {self.savepoint}")
            self.conn.execute(f"RELEASE SAVEPOINT {self.savepoint}")
        return False
