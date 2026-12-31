"""The coach's notebook: what it remembers between conversations.

Every coach call is a brand new chat, so anything worth keeping has to be written down.
Four kinds of note:
  preference  what you asked for ("pull-ups first on Pull B"): goes into every plan
  injury      pain and limits ("back sore after handstand push-ups")
  decision    something you two agreed on ("no second leg day")
  experiment  a fix being tried on a lift, with a date to check whether it worked

The coach writes notes itself as part of an answer. You see each one right there with an
Undo, and all of them in Settings, where you can edit, remove or add your own.
"""

import json
import sqlite3
from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel

from app import db, progress

KINDS = ("preference", "injury", "decision", "experiment")
Kind = Literal["preference", "injury", "decision", "experiment"]
MAX_TEXT = 300
MAX_ACTIVE = 40                    # a notebook nobody can read through is useless
DEFAULT_EXPERIMENT_DAYS = 21       # when the coach forgets to give a check date
CHECK_EVERY_DAYS = 30              # ask "still right?" about the notes this often
_FIELDS = ("kind", "text", "exercise", "check_on", "status", "result", "ended_at")   # what Undo restores


class NoteError(ValueError):
    """Something's wrong with a note. The message is safe to show."""


class NoteUpdate(BaseModel):
    """One change the coach makes to the notebook."""
    action: Literal["add", "update", "end"]
    id: int | None = None                  # which note, for update and end
    kind: Kind = "preference"              # for add
    text: str = ""                         # for add and update
    exercise: str | None = None            # experiments: the exact name from Strong
    check_on: str | None = None            # experiments: the day to judge it, YYYY-MM-DD
    result: str | None = None              # for end: how it went


# --- reading ---------------------------------------------------------------------------------

def get(conn: sqlite3.Connection, note_id: int) -> dict:
    row = conn.execute("SELECT * FROM coach_notes WHERE id = ?", (note_id,)).fetchone()
    if not row:
        raise NoteError("That note doesn't exist any more.")
    return dict(row)


def active(conn: sqlite3.Connection) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT * FROM coach_notes WHERE status = 'active' ORDER BY id")]


def past_experiments(conn: sqlite3.Connection, limit: int = 10) -> list[dict]:
    return [dict(r) for r in conn.execute(
        "SELECT * FROM coach_notes WHERE status = 'ended' AND kind = 'experiment' "
        "ORDER BY ended_at DESC, id DESC LIMIT ?", (limit,))]


# --- writing ---------------------------------------------------------------------------------

def _clean(text: str) -> str:
    text = " ".join((text or "").split())
    if not text:
        raise NoteError("Write something first.")
    if len(text) > MAX_TEXT:
        raise NoteError(f"Keep a note under {MAX_TEXT} characters.")
    return text


def add(conn: sqlite3.Connection, kind: str, text: str, today: date, exercise: str | None = None,
        check_on: date | None = None, run_id: int | None = None) -> dict:
    """run_id = the coach answer that wrote it; None = you did."""
    if kind not in KINDS:
        raise NoteError("Unknown kind of note.")
    text = _clean(text)
    if len(active(conn)) >= MAX_ACTIVE:
        raise NoteError(f"The notebook is full ({MAX_ACTIVE} notes). Remove some first.")
    if kind == "experiment":
        if check_on is None or check_on <= today:
            check_on = today + timedelta(days=DEFAULT_EXPERIMENT_DAYS)
    else:
        exercise = check_on = None
    cur = conn.execute(
        "INSERT INTO coach_notes (kind, text, exercise, check_on, status, started_on, created_at, source, run_id, undo_json) "
        "VALUES (?, ?, ?, ?, 'active', ?, ?, ?, ?, ?)",
        (kind, text, exercise, check_on.isoformat() if check_on else None, today.isoformat(), db.now_iso(),
         "coach" if run_id else "you", run_id, json.dumps({"added": True})))
    conn.commit()
    return get(conn, cur.lastrowid)


def _change(conn: sqlite3.Connection, note_id: int, changes: dict, run_id: int | None) -> dict:
    """Change a note, remembering how it was so Undo can put it back."""
    before = get(conn, note_id)
    undo_json = json.dumps({k: before[k] for k in _FIELDS})
    sets = ", ".join(f"{k} = ?" for k in changes)          # keys come from this file, never from outside
    conn.execute(f"UPDATE coach_notes SET {sets}, run_id = ?, undo_json = ? WHERE id = ?",
                 (*changes.values(), run_id, undo_json, note_id))
    conn.commit()
    return get(conn, note_id)


def edit(conn: sqlite3.Connection, note_id: int, text: str, check_on: date | None = None,
         run_id: int | None = None) -> dict:
    note = get(conn, note_id)
    if note["status"] != "active":
        raise NoteError("That note was already removed.")
    changes = {"text": _clean(text)}
    if note["kind"] == "experiment" and check_on:
        changes["check_on"] = check_on.isoformat()
    return _change(conn, note_id, changes, run_id)


def end(conn: sqlite3.Connection, note_id: int, result: str | None = None, run_id: int | None = None) -> dict:
    """Notes are never really deleted: a finished experiment is something to learn from."""
    if get(conn, note_id)["status"] != "active":
        raise NoteError("That note was already removed.")
    return _change(conn, note_id, {"status": "ended", "result": result, "ended_at": db.now_iso()}, run_id)


def undo(conn: sqlite3.Connection, note_id: int) -> None:
    """Take back the last change to a note (one step)."""
    note = get(conn, note_id)
    if not note["undo_json"]:
        raise NoteError("There's nothing to undo on that note.")
    before = json.loads(note["undo_json"])
    if before.get("added"):
        conn.execute("DELETE FROM coach_notes WHERE id = ?", (note_id,))
    else:
        conn.execute(f"UPDATE coach_notes SET {', '.join(f'{k} = ?' for k in _FIELDS)}, undo_json = NULL WHERE id = ?",
                     (*(before[k] for k in _FIELDS), note_id))
    conn.commit()


def _day(text: str | None) -> date | None:
    """A date the coach wrote, or None if it isn't one (a typo must not cost you the answer)."""
    try:
        return date.fromisoformat((text or "")[:10])
    except ValueError:
        return None


def apply_updates(conn: sqlite3.Connection, updates: list[NoteUpdate], run_id: int, today: date) -> list[dict]:
    """Save what the coach wrote down in one answer. A bad line (an unknown id, an empty text)
    is skipped: it must never cost you the answer itself. Returns what to show under it."""
    noted = []
    for u in updates:
        text = " ".join(u.text.split())
        if len(text) > MAX_TEXT:
            text = text[:MAX_TEXT - 1] + "…"
        try:
            if u.action == "add":
                if any(n["text"].lower() == text.lower() for n in active(conn)):
                    continue                                       # it's already in there
                note = add(conn, u.kind, text, today, u.exercise, _day(u.check_on), run_id)
            elif u.id is None:
                continue
            elif u.action == "update":
                note = edit(conn, u.id, text, _day(u.check_on), run_id)
            else:
                note = end(conn, u.id, u.result, run_id)
        except NoteError:
            continue
        noted.append({"id": note["id"], "action": u.action, "kind": note["kind"], "text": note["text"],
                      "check_on": note["check_on"], "result": note["result"]})
    return noted


def still_undoable(conn: sqlite3.Connection, noted: list[dict], run_id: int) -> list[dict]:
    """Mark which notes under an answer can still be undone (nothing changed them since)."""
    out = []
    for n in noted:
        row = conn.execute("SELECT run_id, undo_json FROM coach_notes WHERE id = ?", (n["id"],)).fetchone()
        out.append({**n, "can_undo": bool(row and row["run_id"] == run_id and row["undo_json"]),
                    "undone": row is None or (row["run_id"] == run_id and not row["undo_json"])})
    return out


# --- "still right?" --------------------------------------------------------------------------

def mark_checked(conn: sqlite3.Connection, today: date) -> None:
    db.kv_set(conn, "notes_checked_on", today.isoformat())


def check_status(conn: sqlite3.Connection, today: date) -> dict:
    """When you last went over the notes, and whether it's time to do it again."""
    checked = db.kv_get(conn, "notes_checked_on")
    notes = active(conn)
    since = checked or min((n["started_on"] for n in notes), default=None)
    due = bool(notes and since and (today - date.fromisoformat(since)).days >= CHECK_EVERY_DAYS)
    return {"checked_on": checked, "due": due}


# --- what the coach sees -----------------------------------------------------------------------

def running_experiments(conn: sqlite3.Connection) -> dict[str, dict]:
    """Exercise → the experiment running on it."""
    return {n["exercise"]: {"id": n["id"], "text": n["text"], "check_on": n["check_on"]}
            for n in active(conn) if n["kind"] == "experiment" and n["exercise"]}


def _experiment_view(conn: sqlite3.Connection, note: dict, today: date) -> dict:
    """An experiment with its evidence: the lift's sessions before it started and since."""
    started = date.fromisoformat(note["started_on"])
    out = {"id": note["id"], "text": note["text"], "exercise": note["exercise"], "started": note["started_on"],
           "check_on": note["check_on"], "due": note["check_on"] <= today.isoformat()}
    row = conn.execute("SELECT plan_status FROM coach_runs WHERE id = ?", (note["run_id"],)).fetchone()
    if row and row["plan_status"]:
        out["its_plan_was"] = row["plan_status"]        # dismissed = it never really started
    if note["exercise"]:
        sessions = progress.best_sets(conn, note["exercise"], started - timedelta(days=42))
        out["before"] = [progress.session_line(s) for s in sessions if s["date"] < note["started_on"]][-4:]
        out["since"] = [progress.session_line(s) for s in sessions if s["date"] >= note["started_on"]]
    return out


def for_coach(conn: sqlite3.Connection, today: date) -> dict:
    notes = active(conn)
    return {
        "standing_notes": [{"id": n["id"], "kind": n["kind"], "text": n["text"], "since": n["started_on"]}
                           for n in notes if n["kind"] != "experiment"],
        "experiments_running": [_experiment_view(conn, n, today) for n in notes if n["kind"] == "experiment"],
        "past_experiments": [{"text": n["text"], "exercise": n["exercise"], "started": n["started_on"],
                              "ended": (n["ended_at"] or "")[:10], "result": n["result"]}
                             for n in past_experiments(conn)],
    }
