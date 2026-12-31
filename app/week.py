"""This week, planned vs done.

Lifting comes from Strong (only as fresh as your last upload); runs come from Garmin;
check-ins ("did it" / "skipped, sick") come from you.

A planned lifting day counts as done if that day's Strong workout matches the plan:
it shares an exercise with it, or most of its exercises train the same muscles (a
Seated Leg Press workout on a Leg Press day is still leg day). A different workout
that day is "swapped". A check-in fills the gap before Strong is uploaded.
"""

import json
import re
import sqlite3
from datetime import date, datetime, timedelta

from app import accounts, checkins, plan, zones

RUN_TYPES = ("running", "treadmill_running", "trail_running", "track_running", "indoor_running")
# What the watches call a walk. Counts only when a walk was planned, and only one at least half
# as long as planned: watches also log the walk to the bus.
WALK_TYPES = ("walking", "walk", "casual_walking", "speed_walking", "power_walking", "outdoor_walk", "indoor_walk", "treadmill_walk", "hiking", "hike")

# Rough muscle group from an exercise name. Order matters: "Leg Raise" is abs, not legs;
# "Leg Press" is legs, not push; "Reverse Fly" is back (pull), not chest (push).
_KIND_WORDS = [
    ("core", ("crunch", "leg raise", "plank", "sit up", "ab wheel", "russian twist")),
    ("legs", ("leg ", "squat", "lunge", "calf", "hip ", "glute", "hamstring", "quad", "step up", "abductor", "adductor")),
    ("pull", ("reverse fly", "rear delt", "face pull")),
    ("push", ("bench", "press", "fly", "flye", "dip", "triceps", "tricep", "lateral raise", "push up", "pushup", "chest")),
    ("pull", ("pull", "row", "curl", "lat ", "chin", "shrug", "biceps", "bicep")),
]


def exercise_kind(name: str) -> str | None:
    n = f"{name.lower()} "
    for kind, words in _KIND_WORDS:
        if any(w in n for w in words):
            return kind
    return None


def day_kind(title: str) -> str | None:
    t = title.lower()
    for kind in ("legs", "push", "pull"):
        if t.startswith(kind):
            return kind
    return "upper" if t.startswith("upper") else None


def matches_plan(planned_title: str, planned_names: set[str], logged_names: list[str]) -> bool:
    """Is the logged workout the planned session? Shared exercise, or mostly the same muscles."""
    logged = {n.lower() for n in logged_names}
    if planned_names & logged:
        return True
    kind = day_kind(planned_title)
    kinds = [exercise_kind(n) for n in logged_names]
    known = [k for k in kinds if k]
    if not kind or not known:
        return False
    if kind == "upper":
        return sum(k in ("push", "pull") for k in known) / len(known) >= 0.5
    return sum(k == kind for k in known) / len(known) >= 0.5


def _started_from_plan(conn: sqlite3.Connection, iso: str, planned_title: str) -> bool:
    """Tracked in the app with "Use this workout": it's the planned one, even if every machine
    was taken and all of it got swapped. (static/track.js names it after the plan's short title.)"""
    names = [r[0] for r in conn.execute("SELECT DISTINCT workout_name FROM strong_sets WHERE date = ? AND source = 'app'", (iso,))]
    return any(n and n != "Workout" and planned_title.lower().startswith(n.lower()) for n in names)


def pace(avg_speed_mps: float | None) -> str | None:
    """Meters per second → "5:29" min/km."""
    if not avg_speed_mps:
        return None
    sec = round(1000 / avg_speed_mps)
    return f"{sec // 60}:{sec % 60:02d}"


def plan_started(conn: sqlite3.Connection) -> str | None:
    """With accounts: the day somebody got their first plan. Days before it weren't rest days
    and weren't missed, they just weren't there yet."""
    if not accounts.enabled():
        return None
    row = conn.execute("SELECT MIN(created_at) FROM coach_runs WHERE kind = 'first' AND plan_status = 'applied'").fetchone()
    return datetime.fromisoformat(row[0]).astimezone().date().isoformat() if row[0] else None    # saved in UTC


def _first_day(conn: sqlite3.Connection, started: str | None) -> str | None:
    """The first day there's anything to see (an import or a watch can go back before the plan)."""
    return min((d for d in (started, conn.execute("SELECT MIN(date) FROM strong_sets").fetchone()[0],
                            conn.execute("SELECT MIN(date) FROM garmin_activities").fetchone()[0]) if d), default=None)


def _planned_walks(conn: sqlite3.Connection, p: plan.WeekPlan, day: date, runs: list[dict]) -> list[dict]:
    """The walks from the watch that match the walks planned for `day`."""
    planned = [r for r in p.days[(day - p.week_start).days].runs if "walk" in r.title.lower()][len(runs):]
    if not planned:
        return []
    marks = ",".join("?" for _ in WALK_TYPES)
    rows = conn.execute(f"SELECT distance_m, duration_s, avg_hr FROM garmin_activities WHERE date = ? AND lower(type_key) IN ({marks}) "
                        "ORDER BY duration_s DESC", (day.isoformat(), *WALK_TYPES)).fetchall()
    return [{"km": round((r["distance_m"] or 0) / 1000, 2), "minutes": round((r["duration_s"] or 0) / 60), "pace": None,
             "avg_hr": round(r["avg_hr"]) if r["avg_hr"] else None, "walk": True}
            for r, want in zip(rows, planned) if (r["duration_s"] or 0) / 60 >= want.duration_min / 2]


def week_summary(conn: sqlite3.Connection, day: date, today: date) -> dict:
    """`day` picks the week (any date inside it); `today` decides what's past or upcoming.
    They're separate so viewing last week still marks its days done/missed correctly."""
    p = plan.get_week(conn, day)
    first, last = p.week_start.isoformat(), (p.week_start + timedelta(days=6)).isoformat()

    lifted = {
        r["date"]: {"sets": r["sets"], "exercises": r["exercises"], "names": []}
        for r in conn.execute(
            "SELECT date, COUNT(*) AS sets, COUNT(DISTINCT exercise) AS exercises "
            "FROM strong_sets WHERE date BETWEEN ? AND ? GROUP BY date", (first, last))
    }
    for r in conn.execute("SELECT DISTINCT date, exercise FROM strong_sets WHERE date BETWEEN ? AND ?",
                          (first, last)):
        lifted[r["date"]]["names"].append(r["exercise"])
    marks = ",".join("?" for _ in RUN_TYPES)
    runs: dict[str, list] = {}
    for r in conn.execute(
        f"SELECT date, distance_m, duration_s, avg_speed_mps, avg_hr FROM garmin_activities "
        f"WHERE date BETWEEN ? AND ? AND type_key IN ({marks}) ORDER BY start_local",
        (first, last, *RUN_TYPES),
    ):
        runs.setdefault(r["date"], []).append({
            "km": round((r["distance_m"] or 0) / 1000, 2),
            "minutes": round((r["duration_s"] or 0) / 60),
            "pace": pace(r["avg_speed_mps"]),
            "avg_hr": round(r["avg_hr"]) if r["avg_hr"] else None,
        })

    checks = checkins.between(conn, p.week_start, p.week_start + timedelta(days=6))
    started = plan_started(conn)
    if accounts.enabled():
        for i in range(7):
            day = p.date_of(i)
            if walks := _planned_walks(conn, p, day, runs.get(day.isoformat(), [])):
                runs.setdefault(day.isoformat(), []).extend(walks)

    days, lifts_planned, lifts_done, runs_planned, runs_done = [], 0, 0, 0, 0
    for i, d in enumerate(p.days):
        day = p.date_of(i)
        iso = day.isoformat()
        planned_lift = bool(d.lifts)
        did_lift = iso in lifted
        check = checks.get(iso)
        # A workout only counts as the planned one if it matches it: bench + fly on a
        # Legs day is a different workout, not Legs done.
        planned_names = {lift.exercise.lower() for lift in d.lifts}
        is_match = did_lift and (matches_plan(d.title, planned_names, lifted[iso]["names"])
                                 or _started_from_plan(conn, iso, d.title))

        if planned_lift and did_lift and not is_match:
            status = "swapped"            # trained, but not the planned session
        elif did_lift or (runs.get(iso) and not planned_lift):
            status = "done"
        elif check and check["status"] in ("done", "swapped", "skipped"):
            status = check["status"]      # you said so; Strong may not be uploaded yet
        elif started and iso < started:
            status = "before"
        elif not planned_lift and not d.runs:
            status = "rest"
        elif day > today:
            status = "upcoming"
        elif day == today:
            status = "today"
        else:
            status = "missed"

        if status == "before":
            planned_lift = False
        if planned_lift:
            lifts_planned += 1
            lifts_done += bool(is_match or (not did_lift and check and check["status"] == "done"))
        n_runs = len(runs.get(iso, []))
        if accounts.enabled() and check and check["status"] == "done":
            n_runs = max(n_runs, len(d.runs))      # no watch needed: "I did it" is enough
        runs_planned += 0 if status == "before" else len(d.runs)
        runs_done += n_runs

        days.append({
            "date": iso,
            "weekday": plan.WEEKDAYS[i],
            "title": d.title,
            "status": status,
            "checkin": check,
            "marked_only": bool(check and check["status"] == "done" and not did_lift and planned_lift),
            "lifted": ({k: lifted[iso][k] for k in ("sets", "exercises")} | {"exercise_names": lifted[iso]["names"]})
                      if did_lift else None,
            "runs": runs.get(iso, []),
            "runs_planned": len(d.runs),
            # Run-only day: Garmin marks it done when the watch syncs, so no check-in buttons.
            "run_only": bool(d.runs) and not planned_lift,
        })

    last_strong = conn.execute("SELECT MAX(date) FROM strong_sets").fetchone()[0]
    # If a past lifting day this week looks missed but Strong's newest workout is older
    # than that day, the workout may just not be uploaded yet.
    maybe_not_uploaded = any(
        d["status"] == "missed" and (last_strong is None or last_strong < d["date"]) for d in days
    )
    return {
        "week_start": first,
        **({"first_day": _first_day(conn, started)} if accounts.enabled() else {}),
        "days": days,
        "lifts": {"done": lifts_done, "planned": lifts_planned},
        "runs": {"done": runs_done, "planned": runs_planned},
        "last_strong_workout": last_strong,
        "maybe_not_uploaded": maybe_not_uploaded,
    }


def _hr_cap(run) -> int | None:
    """The highest bpm the plan allows for a run (from its steps, or its HR text)."""
    highs = [s.hr_high for b in run.blocks for s in b.steps if s.hr_high]
    if highs:
        return max(highs)
    nums = [int(n) for n in re.findall(r"\b(\d{2,3})\b", run.heart_rate) if 60 <= int(n) <= 230]
    return max(nums) if nums else None


def run_details(conn: sqlite3.Connection, since: date, today: date) -> list[dict]:
    """Every run since `since`, analysed: zones, cadence, efficiency, and vs the plan.

    - zones_pct: share of the run's time in Garmin's heart-rate zones 1-5 (% of LTHR).
    - avg_hr_zone: which of those zones the average HR is in (app/zones.py).
    - m_per_beat: metres covered per heartbeat (speed ÷ heart rate). At the same effort,
      a rising number means your aerobic fitness is improving.
    - planned / hr_cap / too_hard: what the plan said that day. An easy run whose average
      HR is over its cap was not easy.
    """
    marks = ",".join("?" for _ in RUN_TYPES)
    out = []
    threshold = zones.lthr(conn)
    for r in conn.execute(
        f"SELECT activity_id, date, type_key, distance_m, duration_s, avg_speed_mps, avg_hr, max_hr, raw "
        f"FROM garmin_activities WHERE date >= ? AND date <= ? AND type_key IN ({marks}) ORDER BY start_local",
        (since.isoformat(), today.isoformat(), *RUN_TYPES),
    ):
        raw = json.loads(r["raw"])
        in_zone = [raw.get(f"hrTimeInZone_{z}") or 0 for z in range(1, 6)]
        total = sum(in_zone)
        run_day = date.fromisoformat(r["date"])
        p = plan.get_week(conn, run_day)
        planned_runs = p.days[(run_day - p.week_start).days].runs
        planned = planned_runs[0] if planned_runs else None
        cap = _hr_cap(planned) if planned else None
        m_per_beat = (round(r["avg_speed_mps"] * 60 / r["avg_hr"], 2)
                      if r["avg_speed_mps"] and r["avg_hr"] else None)
        out.append({
            "date": r["date"],
            "type": r["type_key"],
            "km": round((r["distance_m"] or 0) / 1000, 2),
            "minutes": round((r["duration_s"] or 0) / 60),
            "pace": pace(r["avg_speed_mps"]),
            "avg_hr": round(r["avg_hr"]) if r["avg_hr"] else None,
            "avg_hr_zone": zones.zone_of(r["avg_hr"], threshold) if r["avg_hr"] else None,
            "max_hr": round(r["max_hr"]) if r["max_hr"] else None,
            "zones_pct": [round(z / total * 100) for z in in_zone] if total else None,
            "cadence": round(raw["averageRunningCadenceInStepsPerMinute"]) if raw.get("averageRunningCadenceInStepsPerMinute") else None,
            "aerobic_effect": raw.get("aerobicTrainingEffect"),
            "anaerobic_effect": raw.get("anaerobicTrainingEffect"),
            "m_per_beat": m_per_beat,
            "planned": planned.kind if planned else None,
            "hr_cap": cap,
            "too_hard": bool(planned and planned.kind == "easy" and cap and r["avg_hr"] and r["avg_hr"] > cap),
        })
    return out


def recovery_trend(conn: sqlite3.Connection, today: date, days: int = 30) -> dict:
    """Night-by-night sleep, HRV and resting HR for the Progress charts."""
    since = (today - timedelta(days=days - 1)).isoformat()
    sleep = [{"date": r["date"], "value": round(r["sleep_s"] / 3600, 2), "score": r["sleep_score"]}
             for r in conn.execute("SELECT date, sleep_s, sleep_score FROM garmin_sleep "
                                   "WHERE date >= ? AND sleep_s > 0 ORDER BY date", (since,))]
    hrv = [{"date": r["date"], "value": r["last_night_avg"], "status": r["status"]}
           for r in conn.execute("SELECT date, last_night_avg, status FROM garmin_hrv "
                                 "WHERE date >= ? AND last_night_avg IS NOT NULL ORDER BY date", (since,))]
    rhr = [{"date": r["date"], "value": r["resting_hr"]}
           for r in conn.execute("SELECT date, resting_hr FROM garmin_daily "
                                 "WHERE date >= ? AND resting_hr IS NOT NULL ORDER BY date", (since,))]
    return {"sleep": sleep, "hrv": hrv, "rhr": rhr}
