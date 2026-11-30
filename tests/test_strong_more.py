"""Tests for Strong notes, single shared workouts (text) and auto-import.

Fixtures are made up (they go on GitHub): tests/fixtures/strong_shared_workout.txt
copies the exact format of a workout shared from Strong as text, and
strong_sample_with_notes.csv is the sample export with the two note columns.
"""

import os
import time
from pathlib import Path

import pytest

from app import db, strong

FIX = Path(__file__).parent / "fixtures"
SHARED = (FIX / "strong_shared_workout.txt").read_text()


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "test.db")
    yield c
    c.close()


def count(conn, table):
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


# --- one shared workout (text) ---------------------------------------------------------------

def test_text_reads_name_and_start_time():
    p = strong.parse_strong_text(SHARED)
    assert (p["workout_name"], p["workout_start"]) == ("Pull", "2026-01-06 19:05:00")


def test_text_reads_every_set():
    p = strong.parse_strong_text(SHARED)
    assert len(p["sets"]) == 8
    assert {s["exercise"] for s in p["sets"]} == {"Pull Up", "T Bar Row", "Hammer Curl (Dumbbell)"}


def test_added_weight_and_bodyweight_reps():
    sets = [s for s in strong.parse_strong_text(SHARED)["sets"] if s["exercise"] == "Pull Up"]
    assert [(s["weight_kg"], s["reps"]) for s in sets] == [(10.0, 8), (10.0, 7), (0.0, 10)]


def test_tags_become_strong_set_orders():
    orders = [s["set_order"] for s in strong.parse_strong_text(SHARED)["sets"]]
    assert orders == ["1", "2", "F", "W", "2", "D", "1", "2"]


def test_pounds_are_converted_to_kg():
    curl = [s for s in strong.parse_strong_text(SHARED)["sets"] if s["exercise"].startswith("Hammer")][0]
    assert curl["weight_kg"] == pytest.approx(15.88, abs=0.01)     # 35 lb


def test_notes_attach_to_their_exercise_and_the_link_is_ignored():
    p = strong.parse_strong_text(SHARED)
    assert p["notes"] == [{"workout_start": "2026-01-06 19:05:00", "exercise": "T Bar Row",
                           "note": "Machine was busy, used the landmine instead"}]
    assert not any("strong.app" in s["exercise"] for s in p["sets"])


def test_unreadable_set_lines_are_reported_not_dropped_silently():
    text = SHARED.replace("Set 2: 35 lb × 9", "Set 2: 1.5 km | 10:00")
    assert strong.parse_strong_text(text)["problems"] == ['Hammer Curl (Dumbbell): couldn\'t read "Set 2: 1.5 km | 10:00"']


@pytest.mark.parametrize("text, message", [
    ("hello", "too short"),
    ("Push\nyesterday evening\nBench\nSet 1: 80 kg × 5", "date line"),
    ("Push\nMonday, November 30, 2026 at 6:14 PM\nBench press was great", "No sets"),
])
def test_text_that_isnt_a_workout_gives_a_clear_error(text, message):
    with pytest.raises(strong.StrongTextError, match=message):
        strong.parse_strong_text(text)


def test_adding_the_same_workout_twice_replaces_it(conn):
    strong.import_workout(conn, strong.parse_strong_text(SHARED))
    r = strong.import_workout(conn, strong.parse_strong_text(SHARED))
    assert r["replaced"] is True
    assert count(conn, "strong_sets") == 8
    assert count(conn, "strong_notes") == 1


def test_shared_workout_replaces_the_same_workout_from_the_csv(conn):
    # The CSV has seconds (19:05:42); the shared text only minutes (19:05). Same workout.
    sets = strong.parse_strong_text(SHARED)["sets"]
    csv_like = [{**s, "workout_start": "2026-01-06 19:05:42"} for s in sets[:3]]
    strong.import_sets(conn, csv_like)
    strong.import_workout(conn, strong.parse_strong_text(SHARED))
    assert count(conn, "strong_sets") == 8
    assert conn.execute("SELECT COUNT(DISTINCT workout_start) FROM strong_sets").fetchone()[0] == 1


def test_csv_detection():
    assert strong.looks_like_csv((FIX / "strong_sample.csv").read_text())
    assert not strong.looks_like_csv(SHARED)


# --- notes in the CSV export --------------------------------------------------------------------

def test_csv_notes_are_read_once_each_with_real_line_breaks():
    notes = strong.parse_strong_notes(FIX / "strong_sample_with_notes.csv")
    assert {"workout_start": "2026-01-05 18:00:00", "exercise": None, "note": "Length 1:05 \nFeeling - 7"} in notes
    assert {"workout_start": "2026-01-05 18:00:00", "exercise": "Bench Press (Barbell)",
            "note": "Benches taken, did incline first"} in notes
    assert len(notes) == 2                      # the workout note repeats on every row; kept once


def test_export_without_note_columns_has_no_notes():
    assert strong.csv_has_notes(FIX / "strong_sample.csv") is False
    assert strong.parse_strong_notes(FIX / "strong_sample.csv") == []


def test_importing_an_export_with_notes_replaces_the_notes(conn):
    strong.import_csv_file(conn, FIX / "strong_sample_with_notes.csv")
    strong.import_csv_file(conn, FIX / "strong_sample_with_notes.csv")
    assert count(conn, "strong_notes") == 2


def test_an_old_export_without_notes_keeps_existing_notes(conn):
    strong.import_csv_file(conn, FIX / "strong_sample_with_notes.csv")
    strong.import_csv_file(conn, FIX / "strong_sample.csv")          # no note columns
    assert count(conn, "strong_notes") == 2


# --- noticing new exports ---------------------------------------------------------------------------

def test_a_newer_export_copied_into_data_is_imported(conn, tmp_path):
    (tmp_path / "strong_workouts.csv").write_bytes((FIX / "strong_sample.csv").read_bytes())
    assert strong.maybe_autoimport(conn, tmp_path)["sets"] == 8
    assert strong.maybe_autoimport(conn, tmp_path) is None            # nothing new the second time


def test_an_export_already_imported_is_left_alone(conn, tmp_path):
    path = tmp_path / "strong_workouts.csv"
    path.write_bytes((FIX / "strong_sample.csv").read_bytes())
    strong.remember_file(conn, path)                                   # e.g. the upload button did it
    assert strong.maybe_autoimport(conn, tmp_path) is None


def test_a_changed_export_is_imported_again(conn, tmp_path):
    path = tmp_path / "strong_workouts.csv"
    path.write_bytes((FIX / "strong_sample.csv").read_bytes())
    strong.maybe_autoimport(conn, tmp_path)
    later = time.time() + 60
    os.utime(path, (later, later))                                     # you copied a newer export in
    assert strong.maybe_autoimport(conn, tmp_path) is not None


def test_newest_download_is_found(tmp_path, monkeypatch):
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    monkeypatch.setattr(strong, "DOWNLOADS", downloads)
    (downloads / "strong_workouts.csv").write_text("x")
    newer = downloads / "strong_workouts 3.csv"
    newer.write_text("y")
    os.utime(newer, (time.time() + 60, time.time() + 60))
    (downloads / "something_else.csv").write_text("z")
    assert strong.newest_download().name == "strong_workouts 3.csv"
