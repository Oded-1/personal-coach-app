"""Tracking and the week, for people without Strong or a watch (accounts on)."""

import re
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from app import checkins, db, exercises, plan, tracker, week
from tests.test_beta_features import beta, conn  # noqa: F401  (accounts on, a person with an empty database)

THU = date(2026, 12, 31)
NOW = datetime(2026, 12, 31, 19)
WALK = {"kind": "easy", "title": "Easy walk", "duration_min": 30, "heart_rate": "easy, you can talk"}
LIFT = {"exercise": "Leg Press", "sets": 2, "reps": "10-12"}


def plan_week(conn, **days):
    plan.save_plan(conn, plan.WeekPlan(week_start="2026-12-27", source="coach", days=[
        {"title": "Rest", **days.get(d, {})} for d in plan.WEEKDAYS]))


def joined(conn, day):
    conn.execute("INSERT INTO coach_runs (kind, status, plan_status, created_at) VALUES ('first', 'done', 'applied', ?)", (f"{day}T10:00:00",))


def activity(conn, day, kind, minutes):
    conn.execute("INSERT INTO garmin_activities (activity_id, date, start_local, type_key, distance_m, duration_s, raw, synced_at) "
                 "VALUES (?, ?, ?, ?, 3000, ?, '{}', '')", (minutes, day, f"{day} 08:00:00", kind, minutes * 60))


@pytest.mark.parametrize("name, reps, notes, want", [
    ("Plank", "1", "Hold 20 seconds.", 20), ("Plank", "1", "20-30 sec, breathe", 20), ("Side Plank", "", "", 20), ("Odd Hold", "1", "Hold 15s", 15),
    ("Dead Bug", "8", "Hold 2 seconds at the bottom", None), ("Leg Press", "10-12", "", None), ("Plank", "10", "", None)])
def test_which_exercises_are_held(name, reps, notes, want):
    assert exercises.hold_seconds(name, reps, notes) == want


def test_which_exercises_need_a_weight():
    assert [exercises.load_of(n) for n in ("Leg Press", "Goblet Squat (Dumbbell)", "Glute Bridge (Bodyweight)", "Plank", "Pull Up", "My own thing")] \
        == ["weight", "weight", "body", "body", "either", "either"]


def test_a_hold_keeps_its_seconds(conn):
    def send(note=""):
        return tracker.save(conn, tracker.Workout(started_at=NOW, name="Full body", exercises=[
            {"name": "Plank", "note": note, "sets": [{"weight_kg": 0, "reps": 1, "seconds": 20}, {"weight_kg": 0, "reps": 1, "seconds": 25}]}]), NOW)
    assert send("Easy.")["first"]
    e = tracker.tracked(conn, THU)[0]["exercises"][0]
    assert ([s["seconds"] for s in e["sets"]], e["note"]) == ([20, 25], "Easy.")
    send(e["note"])                                              # changed and saved again: the note doesn't grow
    assert conn.execute("SELECT note FROM strong_notes").fetchone()[0] == "Held 20, 25 seconds. Easy."
    assert [s["seconds"] for s in tracker.last_sets(conn, "plank")] == [20, 25]


def test_only_the_first_workout_is_the_first(conn):
    w = tracker.Workout(started_at=NOW - timedelta(days=1), name="A", exercises=[{"name": "Leg Press", "sets": [{"weight_kg": 40, "reps": 10}]}])
    assert tracker.save(conn, w, NOW)["first"]
    r = tracker.save(conn, w.model_copy(update={"started_at": NOW}), NOW)
    assert not r["first"] and r["prs"] == []


def test_days_before_somebody_joined_are_not_missed(conn):
    plan_week(conn, Monday={"title": "A", "lifts": [LIFT]}, Tuesday={"title": "Easy walk", "runs": [WALK]}, Wednesday={"title": "B", "lifts": [LIFT]})
    joined(conn, "2026-12-30")
    s = week.week_summary(conn, THU, THU)
    assert [d["status"] for d in s["days"]] == ["before", "before", "before", "missed", "rest", "rest", "rest"]
    assert s["lifts"] == {"done": 0, "planned": 1} and s["runs"] == {"done": 0, "planned": 0}
    assert s["first_day"] == "2026-12-30"


def test_a_walk_can_be_ticked_off_without_a_watch(conn):
    plan_week(conn, Thursday={"title": "Easy walk", "runs": [WALK]})
    assert week.week_summary(conn, THU, THU)["runs"] == {"done": 0, "planned": 1}
    checkins.set_checkin(conn, THU, "done", today=THU)
    s = week.week_summary(conn, THU, THU)
    assert s["runs"] == {"done": 1, "planned": 1} and s["days"][4]["status"] == "done" and s["lifts"]["done"] == 0


@pytest.mark.parametrize("minutes, planned, done", [(28, WALK, 1), (9, WALK, 0), (28, None, 0)])
def test_a_walk_from_the_watch_counts_when_one_was_planned(conn, minutes, planned, done):
    plan_week(conn, Wednesday={"title": "Easy walk" if planned else "Rest", "runs": [planned] if planned else []})
    activity(conn, "2026-12-30", "walking", minutes)
    s = week.week_summary(conn, THU, THU)
    assert s["runs"]["done"] == done and len(s["days"][3]["runs"]) == done


TAB_PAGES = ["index", "food", "progress", "coach", "settings", "plan"]


@pytest.mark.parametrize("page", TAB_PAGES)
def test_a_workout_can_be_continued_from_every_page(page):
    """The card above the tab bar lives in track.js, so each page loads it, and nothing in the page's
    scripts may reuse one of its names: that would stop the whole script."""
    static = Path(__file__).parent.parent / "static"
    html = (static / f"{page}.html").read_text(encoding="utf-8")
    scripts = re.findall(r'<script src="/static/([\w-]+\.js)"', html)
    assert "/static/track.css" in html and "mascot.js" in scripts
    assert scripts.index("track.js") < len(scripts) - 1                 # before the page's own script
    seen: dict[str, str] = {}
    for script in scripts:
        for name in re.findall(r"^(?:async )?(?:const|let|function) +([\w$]+)", (static / script).read_text(encoding="utf-8"), re.M):
            assert name not in seen, f"{name} is in both {seen[name]} and {script}"
            seen[name] = script
