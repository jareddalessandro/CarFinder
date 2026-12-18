"""SQLite store: listing history, VIN decode cache, API usage, scout results."""
import json
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS listings (
    vin         TEXT PRIMARY KEY,
    first_seen  TEXT NOT NULL,
    last_seen   TEXT NOT NULL,
    first_price INTEGER,
    last_price  INTEGER,
    min_price   INTEGER,
    data        TEXT
);
CREATE TABLE IF NOT EXISTS price_history (
    vin   TEXT NOT NULL,
    day   TEXT NOT NULL,
    price INTEGER NOT NULL,
    PRIMARY KEY (vin, day)
);
CREATE TABLE IF NOT EXISTS vin_decode (
    vin     TEXT PRIMARY KEY,
    fetched TEXT NOT NULL,
    data    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS api_usage (
    provider TEXT NOT NULL,
    day      TEXT NOT NULL,
    calls    INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (provider, day)
);
CREATE TABLE IF NOT EXISTS scout_runs (
    day  TEXT PRIMARY KEY,
    data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS kv (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


class DB:
    def __init__(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)

    def close(self):
        self.conn.commit()
        self.conn.close()

    # --- key/value -------------------------------------------------------
    def get_kv(self, key):
        row = self.conn.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
        return json.loads(row["value"]) if row else None

    def set_kv(self, key, value):
        self.conn.execute(
            "INSERT OR REPLACE INTO kv (key, value) VALUES (?, ?)", (key, json.dumps(value))
        )
        self.conn.commit()

    # --- API usage ---------------------------------------------------------
    def add_calls(self, provider, day, n=1):
        self.conn.execute(
            "INSERT INTO api_usage (provider, day, calls) VALUES (?, ?, ?) "
            "ON CONFLICT(provider, day) DO UPDATE SET calls = calls + excluded.calls",
            (provider, day, n),
        )
        self.conn.commit()

    def calls_since(self, provider, day):
        row = self.conn.execute(
            "SELECT COALESCE(SUM(calls), 0) AS n FROM api_usage WHERE provider=? AND day>=?",
            (provider, day),
        ).fetchone()
        return row["n"]

    # --- VIN decode cache --------------------------------------------------
    def get_decodes(self, vins):
        out = {}
        for vin in vins:
            row = self.conn.execute("SELECT data FROM vin_decode WHERE vin=?", (vin,)).fetchone()
            if row:
                out[vin] = json.loads(row["data"])
        return out

    def put_decode(self, vin, day, data):
        self.conn.execute(
            "INSERT OR REPLACE INTO vin_decode (vin, fetched, data) VALUES (?, ?, ?)",
            (vin, day, json.dumps(data)),
        )

    # --- listing history ---------------------------------------------------
    def get_listing(self, vin):
        return self.conn.execute("SELECT * FROM listings WHERE vin=?", (vin,)).fetchone()

    def upsert_listing(self, vin, day, price, data):
        row = self.get_listing(vin)
        blob = json.dumps(data)
        if row is None:
            self.conn.execute(
                "INSERT INTO listings (vin, first_seen, last_seen, first_price, last_price, "
                "min_price, data) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (vin, day, day, price, price, price, blob),
            )
        else:
            known = [p for p in (row["min_price"], price) if p is not None]
            min_price = min(known) if known else None
            self.conn.execute(
                "UPDATE listings SET last_seen=?, last_price=?, min_price=?, data=? WHERE vin=?",
                (day, price, min_price, blob, vin),
            )
        if price is not None:
            self.conn.execute(
                "INSERT OR REPLACE INTO price_history (vin, day, price) VALUES (?, ?, ?)",
                (vin, day, price),
            )

    def price_history(self, vin):
        rows = self.conn.execute(
            "SELECT day, price FROM price_history WHERE vin=? ORDER BY day", (vin,)
        ).fetchall()
        return [(r["day"], r["price"]) for r in rows]

    def commit(self):
        self.conn.commit()

    # --- scout -------------------------------------------------------------
    def last_scout(self):
        row = self.conn.execute(
            "SELECT day, data FROM scout_runs ORDER BY day DESC LIMIT 1"
        ).fetchone()
        return (row["day"], json.loads(row["data"])) if row else (None, None)

    def save_scout(self, day, data):
        self.conn.execute(
            "INSERT OR REPLACE INTO scout_runs (day, data) VALUES (?, ?)", (day, json.dumps(data))
        )
        self.conn.commit()
