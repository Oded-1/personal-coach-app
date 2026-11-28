"""Tests for the Strong CSV import (app/strong.py).

They use a small made-up CSV (tests/fixtures/strong_sample.csv) instead of your
real export, so they're fast, always give the same answer, and don't put your
workout history on GitHub.

The sample has 8 sets in 2 workouts, chosen to hit every tricky case:
  - a warm-up set (W), a failure set (F)
  - TWO drop sets (D) in the same exercise: the reason there's no unique key
  - bodyweight sets (weight 0)
  - sets with and without RPE
"""

from pathlib import Path

import pytest

from app import db
from app.strong import import_sets, parse_strong_csv

# Path(__file__) is this test file, so this means "the fixtures folder next to me".
# Works no matter which folder you run pytest from.
SAMPLE = Path(__file__).parent / "fixtures" / "strong_sample.csv"


@pytest.fixture
def conn(tmp_path):
    """A brand-new, empty database for each test, in a temp folder pytest deletes
    afterwards. Your real data/coach.db is never touched."""
    c = db.connect(tmp_path / "test.db")
    yield c          # the test runs here
    c.close()        # cleanup after the test


@pytest.fixture
def sets():
    """The sample CSV, parsed. Any test that has a `sets` parameter gets this."""
    return parse_strong_csv(SAMPLE)


def count_rows(conn) -> int:
    return conn.execute("SELECT COUNT(*) FROM strong_sets").fetchone()[0]


# --- parse_strong_csv: CSV text → Python dicts ---------------------------------------

def test_parse_reads_every_set(sets):
    assert len(sets) == 8


def test_parse_turns_reps_text_into_whole_numbers(sets):
    # The CSV says "8.0"; we want the integer 8.
    assert sets[1]["reps"] == 8
    assert type(sets[1]["reps"]) is int


def test_parse_turns_weight_into_a_number(sets):
    assert sets[1]["weight_kg"] == 80.0
    assert type(sets[1]["weight_kg"]) is float


def test_parse_keeps_special_set_orders_as_text(sets):
    orders = [s["set_order"] for s in sets]
    assert orders == ["W", "1", "2", "D", "D", "1", "1", "F"]


def test_parse_empty_rpe_becomes_none(sets):
    assert sets[0]["rpe"] is None      # empty in the CSV


def test_parse_rpe_with_a_value_becomes_a_number(sets):
    assert sets[1]["rpe"] == 8.5


def test_parse_date_is_the_day_part_of_workout_start(sets):
    assert sets[0]["workout_start"] == "2026-01-05 18:00:00"
    assert sets[0]["date"] == "2026-01-05"


def test_parse_bodyweight_sets_have_weight_zero(sets):
    dips = [s for s in sets if s["exercise"] == "Triceps Dip"]
    assert dips[0]["weight_kg"] == 0.0


# --- import_sets: Python dicts → rows in the database -----------------------------

def test_import_saves_every_set(conn, sets):
    assert import_sets(conn, sets) == 8      # returns how many it saved
    assert count_rows(conn) == 8             # and they're really in the DB


def test_import_stores_the_right_values(conn, sets):
    import_sets(conn, sets)
    row = conn.execute(
        "SELECT exercise, set_order, weight_kg, reps, rpe FROM strong_sets WHERE rpe = 8.5"
    ).fetchone()
    assert tuple(row) == ("Bench Press (Barbell)", "1", 80.0, 8, 8.5)


def test_importing_twice_makes_no_duplicates(conn, sets):
    # The main promise: re-importing a fresh export is always safe.
    import_sets(conn, sets)
    import_sets(conn, sets)
    assert count_rows(conn) == 8


def test_both_drop_sets_are_kept(conn, sets):
    # Two sets share date + exercise + set order "D". If the import matched rows
    # on those, one would overwrite the other. Delete-and-replace keeps both.
    import_sets(conn, sets)
    drops = conn.execute("SELECT weight_kg FROM strong_sets WHERE set_order = 'D' ORDER BY weight_kg").fetchall()
    assert [r[0] for r in drops] == [50.0, 60.0]


def test_newest_import_replaces_the_old_one(conn, sets):
    # If you delete a set in Strong and re-export, it should disappear here too.
    import_sets(conn, sets)
    import_sets(conn, sets[:3])          # pretend the new export only has 3 sets
    assert count_rows(conn) == 3


def test_a_failed_import_keeps_the_old_data(tmp_path, sets):
    # The safety net: if the import crashes halfway (after DELETE, before commit),
    # the old sets must survive. That works because commit() happens only at the end.
    path = tmp_path / "test.db"
    conn = db.connect(path)
    import_sets(conn, sets)              # 8 good sets saved

    broken = sets + [{"exercise": "Oops"}]   # a set missing most of its fields
    with pytest.raises(Exception):           # "this line MUST raise an error"
        import_sets(conn, broken)
    conn.close()                             # like the program crashing: uncommitted changes are dropped

    conn = db.connect(path)                  # open the DB fresh
    assert count_rows(conn) == 8             # the old 8 sets are still there
    conn.close()
