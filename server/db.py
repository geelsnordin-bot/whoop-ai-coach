"""Storage: daily WHOOP metrics, workouts (with my own tags/notes), my rugby
schedule, coach plans and settings.

Two backends, same SQL:
- SQLite (default, a local file) for running on a laptop and for tests.
- PostgreSQL when DATABASE_URL is set, for hosting online (Render's disk is
  wiped on every restart, so a real database keeps my data and WHOOP login).

Write SQL with `?` or `:name` placeholders; they are translated for Postgres.
"""
import json
import os
import re
import sqlite3
from contextlib import contextmanager
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent

SCHEMA = """
CREATE TABLE IF NOT EXISTS days (
    date TEXT PRIMARY KEY,          -- YYYY-MM-DD (local day of the WHOOP cycle)
    recovery {REAL},                -- %
    hrv {REAL},                     -- ms (RMSSD)
    rhr {REAL},                     -- bpm
    strain {REAL},                  -- day strain 0-21
    sleep_hours {REAL},             -- hours actually asleep
    sleep_performance {REAL},       -- %
    source TEXT NOT NULL DEFAULT 'demo'
);
CREATE TABLE IF NOT EXISTS workouts (
    id TEXT PRIMARY KEY,
    date TEXT NOT NULL,
    start TEXT,
    end_time TEXT,
    sport_name TEXT,
    strain {REAL},
    avg_hr {REAL},
    max_hr {REAL},
    kilojoule {REAL},
    distance_m {REAL},
    tag TEXT,                       -- rugby | match | gym | cardio | other
    note TEXT,
    source TEXT NOT NULL DEFAULT 'demo'
);
CREATE INDEX IF NOT EXISTS workouts_date ON workouts(date);
CREATE TABLE IF NOT EXISTS day_notes (
    date TEXT PRIMARY KEY,
    note TEXT
);
CREATE TABLE IF NOT EXISTS schedule (
    weekday INTEGER PRIMARY KEY,    -- 0 = Monday ... 6 = Sunday
    activity TEXT NOT NULL          -- rugby | match | free | rest
);
CREATE TABLE IF NOT EXISTS plans (
    id {SERIAL},
    date TEXT NOT NULL,
    created_at TEXT NOT NULL,
    model TEXT,
    plan_json TEXT NOT NULL,
    rating INTEGER,                 -- 1 = useful, -1 = wrong
    feedback TEXT
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT
);
"""

DEFAULT_SCHEDULE = {0: "free", 1: "rugby", 2: "free", 3: "rugby", 4: "free", 5: "match", 6: "free"}


def database_url() -> str | None:
    return os.environ.get("DATABASE_URL") or None


def is_postgres() -> bool:
    return bool(database_url())


def db_path() -> str:
    return os.environ.get("DB_PATH") or str(APP_DIR / "data" / "coach.db")


_NAMED = re.compile(r"(?<![:\w]):([a-zA-Z_]\w*)")


def _to_pg(sql: str) -> str:
    return _NAMED.sub(r"%(\1)s", sql.replace("?", "%s"))


class _PgConn:
    """Gives a psycopg connection the small sqlite3 API this app uses."""

    def __init__(self, conn):
        self.conn = conn

    def execute(self, sql, params=()):
        return self.conn.execute(_to_pg(sql), params or None)

    def executemany(self, sql, seq):
        with self.conn.cursor() as cur:
            cur.executemany(_to_pg(sql), list(seq))

    def executescript(self, sql):
        self.conn.execute(sql)

    def commit(self):
        self.conn.commit()

    def close(self):
        self.conn.close()


def connect():
    if is_postgres():
        import psycopg
        from psycopg.rows import dict_row
        return _PgConn(psycopg.connect(database_url(), row_factory=dict_row))
    path = db_path()
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


@contextmanager
def session():
    conn = connect()
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    if is_postgres():
        schema = SCHEMA.format(REAL="DOUBLE PRECISION", SERIAL="SERIAL PRIMARY KEY")
    else:
        schema = SCHEMA.format(REAL="REAL", SERIAL="INTEGER PRIMARY KEY AUTOINCREMENT")
    with session() as c:
        c.executescript(schema)
        if c.execute("SELECT COUNT(*) AS n FROM schedule").fetchone()["n"] == 0:
            c.executemany("INSERT INTO schedule VALUES (?, ?)", DEFAULT_SCHEDULE.items())


def get_setting(key: str, default=None):
    with session() as c:
        row = c.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return json.loads(row["value"]) if row else default


def set_setting(key: str, value) -> None:
    with session() as c:
        c.execute(
            "INSERT INTO settings(key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, json.dumps(value)),
        )


def delete_setting(key: str) -> None:
    with session() as c:
        c.execute("DELETE FROM settings WHERE key = ?", (key,))


def rows(sql: str, params=()) -> list[dict]:
    with session() as c:
        return [dict(r) for r in c.execute(sql, params).fetchall()]


def get_schedule() -> dict[int, str]:
    return {r["weekday"]: r["activity"] for r in rows("SELECT * FROM schedule")}
