"""Track a workout in the app itself, for people who don't use Strong.

The phone keeps the workout while it's going on (static/track.js, so bad signal in the gym
loses nothing) and sends all of it here on Finish. It's saved in the same table as Strong's
workouts, marked source = 'app', so progress, PRs and the coach read both the same way, and a
Strong import (which replaces everything from Strong) leaves it alone.
"""

import re
import sqlite3
from datetime import date, datetime, timedelta

from pydantic import BaseModel, Field

from app import exercises, plan, profile, progress


class TrackError(ValueError):
    """str(e) is fit to show."""


class TrackedSet(BaseModel):
    weight_kg: float = Field(ge=-200, le=1000)          # below 0 = helped by a machine or band
    reps: int = Field(ge=1, le=1000)
    warmup: bool = False
    seconds: int | None = Field(default=None, ge=1, le=3600)      # a plank: held this long (reps = 1)


class TrackedExercise(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    sets: list[TrackedSet] = Field(max_length=30)
    note: str = Field(default="", max_length=300)


class Workout(BaseModel):
    started_at: datetime                                # local time on the phone
    name: str = Field(min_length=1, max_length=80)
    exercises: list[TrackedExercise] = Field(max_length=40)
    note: str = Field(default="", max_length=500)


# The table has no column for time, so a hold's seconds are kept as the note on that exercise.
# The coach and "what you did" read them there without knowing anything about it.
_HELD = re.compile(r"^Held ([\d, ]+) seconds\.? ?")


def _hold_note(sets: list[TrackedSet], note: str) -> str:
    held = [str(s.seconds) for s in sets if s.seconds]
    return f"Held {', '.join(held)} seconds. {note}".strip() if held else note


def _split_hold(note: str) -> tuple[list[int], str]:
    m = _HELD.match(note)
    return ([int(n) for n in m[1].split(",")], note[m.end():]) if m else ([], note)


def last_sets(conn: sqlite3.Connection, exercise: str, limit: int = 10) -> list[dict]:
    """The working sets from the last time, to fill in ("last time: 20 kg × 10")."""
    row = conn.execute("SELECT MAX(workout_start) AS s FROM strong_sets WHERE lower(exercise) = lower(?)", (exercise,)).fetchone()
    if not row["s"]:
        return []
    sets = [{"weight_kg": r["weight_kg"], "reps": r["reps"]} for r in conn.execute(
        "SELECT weight_kg, reps FROM strong_sets WHERE workout_start = ? AND lower(exercise) = lower(?) AND set_order != 'W' "
        "ORDER BY id LIMIT ?", (row["s"], exercise, limit))]
    note = conn.execute("SELECT note FROM strong_notes WHERE workout_start = ? AND lower(exercise) = lower(?) AND source = 'app'",
                        (row["s"], exercise)).fetchone()
    for s, seconds in zip(sets, _split_hold(note["note"])[0] if note else []):
        s["seconds"] = seconds
    return sets


def _first_number(reps: str) -> int | None:
    digits = "".join(c if c.isdigit() else " " for c in reps).split()
    return int(digits[0]) if digits else None


def details(conn: sqlite3.Connection, name: str, equipment: str | None = None) -> dict:
    return {"name": name, "last": last_sets(conn, name), "swaps": exercises.alternatives(name, equipment), "load": exercises.load_of(name)}


def start_view(conn: sqlite3.Connection, today: date) -> dict:
    """What the Track sheet needs: today's plan with last time's numbers, and the exercise list.
    Everything at once, so the rest works without a connection."""
    p = profile.get(conn)
    day = plan.today_view(conn, today)["day"]
    planned = []
    for lift in day["lifts"]:
        d = details(conn, lift["exercise"], p.equipment)
        planned.append({**d, "sets": lift["sets"], "reps": lift["reps"], "weight_kg": lift["weight_kg"],
                        "hold": exercises.hold_seconds(lift["exercise"], lift["reps"], lift["notes"]),
                        "notes": lift["notes"], "first_reps": _first_number(lift["reps"])})
    known = exercises.known(conn, p.equipment)
    for e in known:
        e["last"] = last_sets(conn, e["name"]) if e["mine"] else []
        e["swaps"] = exercises.alternatives(e["name"], p.equipment)
        e["load"], e["hold"] = exercises.load_of(e["name"]), exercises.hold_seconds(e["name"])
    return {"title": day["title"], "focus": day["focus"], "planned": planned, "known": known}


def save(conn: sqlite3.Connection, w: Workout, now: datetime | None = None) -> dict:
    """Save a finished workout. Sending the same one twice (bad signal, tapped again) replaces it."""
    now = now or datetime.now()
    start = w.started_at.replace(tzinfo=None, microsecond=0)
    if start > now + timedelta(hours=14) or start < now - timedelta(days=60):      # 14 h: another time zone
        raise TrackError("The date of this workout isn't right.")
    done = [e for e in w.exercises if e.sets]
    if not done:
        raise TrackError("Tick at least one set first.")
    key = start.strftime("%Y-%m-%d %H:%M:%S")
    other = conn.execute("SELECT 1 FROM strong_sets WHERE workout_start = ? AND source != 'app' LIMIT 1", (key,)).fetchone()
    if other:
        raise TrackError("There's already a workout from Strong at that time.")
    conn.execute("DELETE FROM strong_sets WHERE workout_start = ? AND source = 'app'", (key,))
    conn.execute("DELETE FROM strong_notes WHERE workout_start = ? AND source = 'app'", (key,))
    name = " ".join(w.name.split())
    first = not conn.execute("SELECT 1 FROM strong_sets WHERE workout_start != ? LIMIT 1", (key,)).fetchone()
    n_sets = 0
    for e in done:
        exercise = " ".join(e.name.split())
        n = 0
        for s in e.sets:
            n += not s.warmup
            conn.execute("INSERT INTO strong_sets (date, workout_start, workout_name, exercise, set_order, weight_kg, reps, source) "
                         "VALUES (?, ?, ?, ?, ?, ?, ?, 'app')",
                         (key[:10], key, name, exercise, "W" if s.warmup else str(n), s.weight_kg, s.reps))
            n_sets += 1
        if note := _hold_note(e.sets, e.note.strip()):
            conn.execute("INSERT INTO strong_notes (workout_start, exercise, note, source) VALUES (?, ?, ?, 'app')",
                         (key, exercise, note))
    if w.note.strip():
        conn.execute("INSERT INTO strong_notes (workout_start, exercise, note, source) VALUES (?, NULL, ?, 'app')", (key, w.note.strip()))
    conn.commit()
    day = date.fromisoformat(key[:10])
    summary = progress.workout_summary(conn, day) or {}
    return {"workout_start": key, "date": key[:10], "name": name, "sets": n_sets, "exercises": len(done), "first": first,
            "volume_kg": round(sum(s.weight_kg * s.reps for e in done for s in e.sets if s.weight_kg > 0 and not s.warmup)),
            "prs": summary.get("prs", [])}


def tracked(conn: sqlite3.Connection, day: date) -> list[dict]:
    """Workouts tracked here on a day, for editing or deleting."""
    out: dict[str, dict] = {}
    for r in conn.execute("SELECT * FROM strong_sets WHERE date = ? AND source = 'app' ORDER BY workout_start, id", (day.isoformat(),)):
        w = out.setdefault(r["workout_start"], {"workout_start": r["workout_start"], "name": r["workout_name"], "exercises": {}, "note": ""})
        w["exercises"].setdefault(r["exercise"], {"name": r["exercise"], "sets": [], "note": ""})["sets"].append(
            {"weight_kg": r["weight_kg"], "reps": r["reps"], "warmup": r["set_order"] == "W"})
    for start, w in out.items():
        for n in conn.execute("SELECT exercise, note FROM strong_notes WHERE workout_start = ? AND source = 'app'", (start,)):
            if n["exercise"] is None:
                w["note"] = n["note"]
            elif n["exercise"] in w["exercises"]:
                e = w["exercises"][n["exercise"]]
                held, e["note"] = _split_hold(n["note"])
                for s, seconds in zip(e["sets"], held):
                    s["seconds"] = seconds
    return [{**w, "exercises": list(w["exercises"].values())} for w in out.values()]


def delete(conn: sqlite3.Connection, workout_start: str) -> bool:
    n = conn.execute("DELETE FROM strong_sets WHERE workout_start = ? AND source = 'app'", (workout_start,)).rowcount
    conn.execute("DELETE FROM strong_notes WHERE workout_start = ? AND source = 'app'", (workout_start,))
    conn.commit()
    return n > 0
