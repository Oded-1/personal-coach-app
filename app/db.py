"""SQLite storage. Plain sqlite3: no ORM, so the SQL you see is the SQL that runs.

The DB file holds personal health data and is gitignored (data/ and *.db).
"""

import hashlib
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from app import accounts

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = ROOT_DIR / "data" / "coach.db"

# Every Garmin table keeps the full `raw` JSON reply next to a few handy columns.
# Why: we never lose data, and later milestones can pull new fields out of `raw`
# without asking Garmin again.
SCHEMA = """
CREATE TABLE IF NOT EXISTS garmin_activities (
    activity_id   INTEGER PRIMARY KEY,
    date          TEXT NOT NULL,      -- local start date, YYYY-MM-DD
    start_local   TEXT,               -- local start date + time
    type_key      TEXT,               -- e.g. running, strength_training
    name          TEXT,
    distance_m    REAL,
    duration_s    REAL,
    avg_speed_mps REAL,               -- pace is derived from this when displayed
    avg_hr        REAL,
    max_hr        REAL,
    calories      REAL,
    raw           TEXT NOT NULL,
    synced_at     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_activities_date ON garmin_activities(date);

CREATE TABLE IF NOT EXISTS garmin_sleep (
    date          TEXT PRIMARY KEY,   -- the day you woke up (Garmin's calendarDate)
    sleep_s       INTEGER,
    deep_s        INTEGER,
    light_s       INTEGER,
    rem_s         INTEGER,
    awake_s       INTEGER,
    sleep_score   INTEGER,
    avg_hr        REAL,
    avg_stress    REAL,
    raw           TEXT NOT NULL,
    synced_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS garmin_hrv (
    date            TEXT PRIMARY KEY,
    last_night_avg  INTEGER,
    weekly_avg      INTEGER,
    status          TEXT,              -- e.g. BALANCED, UNBALANCED, LOW
    raw             TEXT NOT NULL,
    synced_at       TEXT NOT NULL
);

-- Daily summary already includes resting HR, stress and Body Battery,
-- so we don't call Garmin's separate stress / Body Battery endpoints.
CREATE TABLE IF NOT EXISTS garmin_daily (
    date            TEXT PRIMARY KEY,
    resting_hr      INTEGER,
    steps           INTEGER,
    stress_avg      INTEGER,
    stress_max      INTEGER,
    bb_min          INTEGER,
    bb_max          INTEGER,
    bb_charged      INTEGER,
    bb_drained      INTEGER,
    calories_total  REAL,
    raw             TEXT NOT NULL,
    synced_at       TEXT NOT NULL
);

-- Remembers how far each data type has been synced, so the next sync
-- only pulls what's new (plus a few days of overlap; see garmin.sync_window).
CREATE TABLE IF NOT EXISTS sync_state (
    source            TEXT PRIMARY KEY,
    last_synced_date  TEXT NOT NULL,
    last_run_at       TEXT NOT NULL
);

-- Small key/value store. Holds the short-lived Garmin access token so an app
-- restart doesn't need a new one. Lives in the gitignored DB, never in logs.
-- Phones/browsers that turned on notifications. `endpoint` is the push service URL
-- (Apple's, for an iPhone) that delivers to that one device; `keys` encrypt the message.
CREATE TABLE IF NOT EXISTS push_subs (
    endpoint    TEXT PRIMARY KEY,
    keys        TEXT NOT NULL,        -- JSON {"p256dh", "auth"}
    device      TEXT,                 -- e.g. "iPhone", just for showing in Settings
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS kv (
    key         TEXT PRIMARY KEY,
    value       TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);


CREATE TABLE IF NOT EXISTS strong_sets (
    id                  INTEGER PRIMARY KEY,   
    date                TEXT NOT NULL,
    workout_start       TEXT NOT NULL,
    workout_name        TEXT,
    exercise            TEXT NOT NULL,
    set_order           TEXT NOT NULL,
    weight_kg           REAL NOT NULL,
    reps                INTEGER NOT NULL,
    rpe                 REAL,
    source              TEXT NOT NULL DEFAULT 'strong'   -- strong / app (tracked here, app/tracker.py)
);
CREATE INDEX IF NOT EXISTS idx_strong_exercise ON strong_sets(exercise);
CREATE INDEX IF NOT EXISTS idx_strong_workout_start ON strong_sets(workout_start);

-- One weigh-in per day: date is the primary key, so logging again the same day
-- replaces that day's number (fixes typos, and keeps the trend line one point per day).
-- Notes from Strong: on one exercise ("did incline before bench, benches taken")
-- or on the whole workout (exercise NULL), e.g. "Feeling - 6". The coach reads them.
CREATE TABLE IF NOT EXISTS strong_notes (
    workout_start TEXT NOT NULL,
    exercise      TEXT,                -- NULL = a note on the whole workout
    note          TEXT NOT NULL,
    source        TEXT NOT NULL DEFAULT 'strong'
);
CREATE INDEX IF NOT EXISTS idx_strong_notes_start ON strong_notes(workout_start);

-- "Did I do today's workout?" One check-in per day, set from the Today/Week tabs.
CREATE TABLE IF NOT EXISTS checkins (
    date        TEXT PRIMARY KEY,
    status      TEXT NOT NULL,         -- done / skipped / swapped
    reason      TEXT,                  -- for skipped: tired / sick / no_time / sore / other
    note        TEXT,
    created_at  TEXT NOT NULL
);

-- One training plan per week, stored as a JSON document (see app/plan.py for
-- its shape). Keyed by the week's Sunday.
CREATE TABLE IF NOT EXISTS plans (
    week_start  TEXT PRIMARY KEY,   -- YYYY-MM-DD, always a Sunday
    source      TEXT NOT NULL,      -- seed / coach / manual
    plan_json   TEXT NOT NULL,
    saved_at    TEXT NOT NULL
);

-- Every coach call: weekly reviews and questions. The answer is stored as JSON,
-- and a proposed plan waits here until you Apply or Dismiss it.
CREATE TABLE IF NOT EXISTS coach_runs (
    id            INTEGER PRIMARY KEY,
    kind          TEXT NOT NULL,       -- review / ask
    created_at    TEXT NOT NULL,
    finished_at   TEXT,
    status        TEXT NOT NULL,       -- running / done / error
    question      TEXT,                -- for kind = ask
    response_json TEXT,                -- the coach's validated answer
    error         TEXT,
    plan_json     TEXT,                -- proposed plan (WeekPlan), if any
    plan_week     TEXT,                -- the Sunday that plan is for
    plan_status   TEXT                 -- proposed / applied / dismissed
);

-- The coach's notebook (app/notebook.py): what it remembers between conversations.
CREATE TABLE IF NOT EXISTS coach_notes (
    id          INTEGER PRIMARY KEY,
    kind        TEXT NOT NULL,         -- preference / injury / decision / experiment
    text        TEXT NOT NULL,
    exercise    TEXT,                  -- experiments: the lift it's about
    check_on    TEXT,                  -- experiments: the day to judge whether it worked
    status      TEXT NOT NULL,         -- active / ended
    result      TEXT,                  -- how it went, once ended
    started_on  TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    ended_at    TEXT,
    source      TEXT NOT NULL,         -- coach / you
    run_id      INTEGER,               -- the coach answer that last changed it (NULL = you did)
    undo_json   TEXT                   -- how it was before the last change, for Undo
);

-- Training blocks: 4-6 weeks with one goal (app/blocks.py). Keyed by the Sunday it starts.
CREATE TABLE IF NOT EXISTS training_blocks (
    start_week   TEXT PRIMARY KEY,
    goal         TEXT NOT NULL,
    weekly_json  TEXT NOT NULL,         -- JSON list: what each week is for (its length = the weeks)
    targets_json TEXT NOT NULL,         -- JSON list: how to tell it worked
    result       TEXT,                  -- how it went, once the next block starts
    run_id       INTEGER,               -- the review that wrote it
    created_at   TEXT NOT NULL
);

-- Tokens of every AI call (app/usage.py). Counts only, never what was asked or answered.
CREATE TABLE IF NOT EXISTS ai_usage (
    id            INTEGER PRIMARY KEY,
    created_at    TEXT NOT NULL,
    kind          TEXT NOT NULL,       -- ask / review / food / test
    model         TEXT NOT NULL,
    input_tokens  INTEGER NOT NULL,    -- full price
    cached_tokens INTEGER NOT NULL,    -- input the AI had already seen: much cheaper
    output_tokens INTEGER NOT NULL,    -- thinking included
    cost_usd      REAL,                -- at API prices; NULL = not reported (Gemini)
    seconds       REAL,
    version       TEXT NOT NULL        -- the commit that was running
);

CREATE TABLE IF NOT EXISTS bodyweight (
    date        TEXT PRIMARY KEY,   -- YYYY-MM-DD
    weight_kg   REAL NOT NULL,
    logged_at   TEXT NOT NULL       -- when you entered it (UTC)
);

-- Food tracking (docs/food.md). `foods` is the food database: Tzameret (Israel's national
-- nutrient table, imported once), Open Food Facts barcode hits, and foods typed in from a
-- label or by hand. All numbers are per 100 g.
CREATE TABLE IF NOT EXISTS foods (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,          -- shown name (Hebrew or English, as typed/imported)
    name_en     TEXT,                   -- English name when known (search matches both)
    brand       TEXT,
    barcode     TEXT UNIQUE,            -- EAN/UPC digits, NULL for generic foods
    source      TEXT NOT NULL,          -- tzameret / usda / off / label / custom
    source_ref  TEXT,                   -- tzameret code / USDA code / OFF code
    kcal        REAL NOT NULL,          -- all per 100 g
    protein     REAL NOT NULL,
    carbs       REAL NOT NULL,
    fat         REAL NOT NULL,
    serving_g   REAL,                   -- default portion (label serving, OFF serving, or last used)
    units       TEXT,                   -- JSON [{"name": "יחידה בינונית", "grams": 90}, ...] (Tzameret)
    created_at  TEXT NOT NULL
);
-- One row per (source, code): re-importing Tzameret updates rows instead of duplicating them.
CREATE UNIQUE INDEX IF NOT EXISTS idx_foods_source_ref ON foods(source, source_ref)
    WHERE source_ref IS NOT NULL;

-- What I ate. Name and macros are copied at log time, so editing or deleting a food
-- never rewrites history.
CREATE TABLE IF NOT EXISTS food_entries (
    id          INTEGER PRIMARY KEY,
    date        TEXT NOT NULL,          -- YYYY-MM-DD, local
    meal        TEXT NOT NULL,          -- breakfast / lunch / dinner / snack
    food_id     INTEGER,                -- NULL for quick-add or AI items with no DB match
    name        TEXT NOT NULL,
    grams       REAL,                   -- NULL for quick-add (kcal/protein only)
    kcal        REAL NOT NULL,          -- absolute values for this entry, not per 100 g
    protein     REAL NOT NULL,
    carbs       REAL NOT NULL DEFAULT 0,
    fat         REAL NOT NULL DEFAULT 0,
    source      TEXT NOT NULL,          -- recent / search / photo / barcode / label / quick / copy
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_food_entries_date ON food_entries(date);
CREATE INDEX IF NOT EXISTS idx_food_entries_food ON food_entries(food_id);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def db_path() -> Path:
    # With accounts on, every person has their own file, and "nobody" has none (it raises).
    if accounts.enabled():
        return accounts.current_db_path()
    # COACH_DB lets tests point at a temporary file instead of the real DB.
    return Path(os.getenv("COACH_DB", DEFAULT_DB_PATH))


def connect(path: Path | None = None) -> sqlite3.Connection:
    """Open the DB (creating the file and tables if needed)."""
    path = path or db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    # timeout: if another part of the app is writing (Garmin sync thread, coach, the 04:00
    # backup), wait up to 15 s for it instead of failing with "database is locked".
    conn = sqlite3.connect(path, timeout=15)
    conn.row_factory = sqlite3.Row  # rows behave like dicts: row["date"]
    # WAL ("write-ahead log"): writes go to a side file (coach.db-wal) first, so reading never
    # waits for a write. The setting is stored in the database file, so this is instant after
    # the first time.
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    _upgrade(conn)
    return conn


# Columns added after a table already existed in people's databases. CREATE TABLE IF NOT EXISTS
# leaves an old table alone, so these are added by hand. (table, column, how it's declared)
NEW_COLUMNS = (("strong_sets", "source", "TEXT NOT NULL DEFAULT 'strong'"),
               ("strong_notes", "source", "TEXT NOT NULL DEFAULT 'strong'"))


def _upgrade(conn: sqlite3.Connection) -> None:
    for table, column, declared in NEW_COLUMNS:
        if column not in {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}:
            try:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {declared}")
            except sqlite3.OperationalError as e:       # two requests at once: the other one did it
                if "duplicate column" not in str(e):
                    raise


# --- key/value ---------------------------------------------------------------

def kv_get(conn: sqlite3.Connection, key: str) -> str | None:
    row = conn.execute("SELECT value FROM kv WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else None


def kv_set(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO kv (key, value, updated_at) VALUES (?, ?, ?)",
        (key, value, now_iso()),
    )
    conn.commit()


def kv_delete(conn: sqlite3.Connection, key: str) -> None:
    conn.execute("DELETE FROM kv WHERE key = ?", (key,))
    conn.commit()


# --- sync state --------------------------------------------------------------

def get_last_synced(conn: sqlite3.Connection, source: str) -> str | None:
    row = conn.execute(
        "SELECT last_synced_date FROM sync_state WHERE source = ?", (source,)
    ).fetchone()
    return row["last_synced_date"] if row else None


def set_last_synced(conn: sqlite3.Connection, source: str, synced_date: str) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO sync_state (source, last_synced_date, last_run_at) VALUES (?, ?, ?)",
        (source, synced_date, now_iso()),
    )
    conn.commit()


# --- upserts -----------------------------------------------------------------
# INSERT OR REPLACE = "insert, or overwrite the row with the same primary key".
# That makes syncing the same days twice safe: no duplicates, newest data wins.

def upsert(conn: sqlite3.Connection, table: str, row: dict) -> None:
    cols = ", ".join(row)
    marks = ", ".join("?" for _ in row)
    conn.execute(f"INSERT OR REPLACE INTO {table} ({cols}) VALUES ({marks})", list(row.values()))


def merge(conn: sqlite3.Connection, table: str, key: str, row: dict) -> None:
    """Like upsert, but columns that aren't in `row` keep what they had. (Steps and resting heart
    rate can arrive in two messages: the second must not wipe the first.)"""
    cols, marks = ", ".join(row), ", ".join("?" for _ in row)
    keep = ", ".join(f"{c} = excluded.{c}" for c in row if c != key)
    conn.execute(f"INSERT INTO {table} ({cols}) VALUES ({marks}) ON CONFLICT({key}) DO UPDATE SET {keep}", list(row.values()))


def stable_id(text: str) -> int:
    """A whole number for an outside id that's text: always the same one, never the same as another."""
    return int(hashlib.sha256(text.encode()).hexdigest()[:15], 16)


def table_stats(conn: sqlite3.Connection) -> list[dict]:
    """Row count and date range per Garmin table, for the `status` command."""
    out = []
    for table in ("garmin_activities", "garmin_sleep", "garmin_hrv", "garmin_daily"):
        r = conn.execute(f"SELECT COUNT(*) AS n, MIN(date) AS first, MAX(date) AS last FROM {table}").fetchone()
        out.append({"table": table, "rows": r["n"], "first": r["first"], "last": r["last"]})
    return out
