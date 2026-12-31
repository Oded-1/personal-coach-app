"""Tests for the coach's notebook (app/notebook.py) and its routes."""

from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import coach, db, notebook
from app.main import app
from app.notebook import NoteUpdate

TODAY = date(2026, 12, 31)


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setenv("COACH_DB", str(tmp_path / "test.db"))
    c = db.connect()
    yield c
    c.close()


def add_set(conn, day, exercise, weight, reps):
    conn.execute("INSERT INTO strong_sets (workout_start, date, workout_name, exercise, set_order, weight_kg, reps) "
                 "VALUES (?, ?, 'W', ?, '1', ?, ?)", (f"{day} 18:00:00", day, exercise, weight, reps))
    conn.commit()


def texts(conn):
    return [n["text"] for n in notebook.active(conn)]


def test_undo_takes_back_each_kind_of_change(conn):
    note = notebook.add(conn, "preference", "  Bench   first ", TODAY)
    assert note["text"] == "Bench first"
    notebook.edit(conn, note["id"], "Bench second")
    notebook.undo(conn, note["id"])
    assert texts(conn) == ["Bench first"]
    notebook.end(conn, note["id"])
    assert texts(conn) == []
    notebook.undo(conn, note["id"])
    assert texts(conn) == ["Bench first"]
    with pytest.raises(notebook.NoteError):       # one step back, not two
        notebook.undo(conn, note["id"])


def test_undoing_a_new_note_deletes_it(conn):
    notebook.undo(conn, notebook.add(conn, "injury", "Sore back", TODAY)["id"])
    assert conn.execute("SELECT COUNT(*) FROM coach_notes").fetchone()[0] == 0


@pytest.mark.parametrize("text", ["", "   ", "x" * 301])
def test_bad_text_is_rejected(conn, text):
    with pytest.raises(notebook.NoteError):
        notebook.add(conn, "preference", text, TODAY)


def test_a_bad_line_from_the_coach_costs_only_that_line(conn):
    noted = notebook.apply_updates(conn, [
        NoteUpdate(action="add", text="Bench first"),
        NoteUpdate(action="add", text="bench first"),              # already in there
        NoteUpdate(action="add", text=""),
        NoteUpdate(action="end", id=999),                          # no such note
        NoteUpdate(action="update", text="which one?"),            # no id
        NoteUpdate(action="add", text="y" * 400),                  # too long: cut, not lost
        NoteUpdate(action="add", kind="experiment", text="Try 5x5", check_on="in three weeks"),
    ], run_id=1, today=TODAY)
    assert [len(n["text"]) for n in noted] == [11, 300, 7]
    assert noted[2]["check_on"] == "2027-01-21"                    # not a date: three weeks


def test_undo_under_an_answer_stops_once_you_change_the_note(conn):
    noted = notebook.apply_updates(conn, [NoteUpdate(action="add", text="Bench first")], 7, TODAY)
    assert notebook.still_undoable(conn, noted, 7)[0]["can_undo"]
    notebook.edit(conn, noted[0]["id"], "Bench first, always")
    after = notebook.still_undoable(conn, noted, 7)[0]
    assert not after["can_undo"] and not after["undone"]


def test_an_experiment_comes_with_its_evidence(conn):
    for day, reps in (("2026-12-01", 8), ("2026-12-08", 8), ("2026-12-20", 9)):
        add_set(conn, day, "Chest Fly", 85, reps)
    notebook.add(conn, "experiment", "4x6-8", date(2026, 12, 10), "Chest Fly", TODAY)
    exp = notebook.for_coach(conn, TODAY)["experiments_running"][0]
    assert exp["due"] is True
    assert (len(exp["before"]), len(exp["since"])) == (2, 1)
    assert "85x9" in exp["since"][0]
    assert notebook.for_coach(conn, date(2026, 12, 30))["experiments_running"][0]["due"] is False


def test_a_stalled_lift_says_which_experiment_is_on_it(conn):
    for day in ("2026-11-25", "2026-12-08", "2026-12-22"):
        add_set(conn, day, "Chest Fly", 85, 8)
    assert coach._stalled(conn, TODAY)[0]["experiment"] is None
    notebook.add(conn, "experiment", "4x6-8", TODAY, "Chest Fly")
    assert coach._stalled(conn, TODAY)[0]["experiment"]["text"] == "4x6-8"


def test_the_monthly_check(conn):
    assert not notebook.check_status(conn, TODAY)["due"]           # an empty notebook never nags
    notebook.add(conn, "preference", "Bench first", date(2026, 12, 1))
    assert notebook.check_status(conn, TODAY)["due"]
    notebook.mark_checked(conn, TODAY)
    assert not notebook.check_status(conn, date(2027, 1, 29))["due"]
    assert notebook.check_status(conn, date(2027, 1, 30))["due"]


def test_routes(conn):
    client = TestClient(app)
    note = client.post("/api/notes", json={"text": "Bench first"}).json()["notes"][0]
    assert note["source"] == "you"
    assert client.post(f"/api/notes/{note['id']}", json={"text": "Dips first"}).json()["notes"][0]["text"] == "Dips first"
    assert client.post(f"/api/notes/{note['id']}/end").json()["notes"] == []
    assert client.post(f"/api/notes/{note['id']}/undo").json()["notes"][0]["text"] == "Dips first"
    assert client.post("/api/notes/checked").json()["due"] is False
    assert client.post("/api/notes", json={"text": " "}).status_code == 400
    assert client.post("/api/notes/99", json={"text": "x"}).status_code == 400
