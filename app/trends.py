"""The long view: what changed over months, not days.

The rest of the snapshot covers the last weeks. This is where "you gained 1.8 kg since November"
and "you do 9 sets of biceps a week" come from. A month without data for something says None:
unknown isn't zero.
"""

import sqlite3
from calendar import monthrange
from collections import Counter
from datetime import date, timedelta

from app import plan, progress, zones
from app.week import RUN_TYPES, exercise_kind

MONTHS = 6
WEEKS = 6
MAX_LIFTS = 10


def _month_starts(today: date, count: int) -> list[date]:
    """The first day of this month and the ones before it, oldest first."""
    out = [today.replace(day=1)]
    while len(out) < count:
        out.append((out[-1] - timedelta(days=1)).replace(day=1))
    return out[::-1]


def _one(conn: sqlite3.Connection, sql: str, first: str, last: str, *more) -> float | None:
    return conn.execute(sql, (first, last, *more)).fetchone()[0]


def months(conn: sqlite3.Connection, today: date, count: int = MONTHS) -> list[dict]:
    """One line per month. Months with nothing in them are left out."""
    easy_top = zones.lthr(conn) * 0.8
    marks = ",".join("?" for _ in RUN_TYPES)
    out = []
    for start in _month_starts(today, count):
        end = min(start.replace(day=monthrange(start.year, start.month)[1]), today)
        a, b = start.isoformat(), end.isoformat()
        lifted = _one(conn, "SELECT COUNT(DISTINCT date) FROM strong_sets WHERE date BETWEEN ? AND ?", a, b)
        food = conn.execute("SELECT AVG(kcal), AVG(protein), COUNT(*) FROM (SELECT SUM(kcal) AS kcal, SUM(protein) AS protein "
                            "FROM food_entries WHERE date BETWEEN ? AND ? AND date < ? GROUP BY date)",
                            (a, b, today.isoformat())).fetchone()          # today isn't over yet
        row = {
            "bodyweight_kg": _one(conn, "SELECT ROUND(AVG(weight_kg), 1) FROM bodyweight WHERE date BETWEEN ? AND ?", a, b),
            "kcal": round(food[0]) if food[0] is not None else None,
            "protein_g": round(food[1]) if food[1] is not None else None,
            "food_days_logged": food[2],
            "sleep_h": _one(conn, "SELECT ROUND(AVG(sleep_s) / 3600.0, 1) FROM garmin_sleep WHERE sleep_s > 0 AND date BETWEEN ? AND ?", a, b),
            "nights_under_6h": _one(conn, "SELECT COUNT(*) FROM garmin_sleep WHERE sleep_s > 0 AND sleep_s < 21600 AND date BETWEEN ? AND ?", a, b),
            "hrv": _one(conn, "SELECT ROUND(AVG(last_night_avg)) FROM garmin_hrv WHERE date BETWEEN ? AND ?", a, b),
            # Only easy runs: metres per heartbeat of a tempo run can't be compared with them.
            "easy_run_m_per_beat": _one(
                conn, f"SELECT ROUND(AVG(avg_speed_mps * 60 / avg_hr), 2) FROM garmin_activities WHERE date BETWEEN ? AND ? "
                      f"AND avg_hr > 0 AND avg_hr <= ? AND type_key IN ({marks})", a, b, easy_top, *RUN_TYPES),
        }
        if not lifted and not any(row.values()):
            continue
        if row["sleep_h"] is None:
            row["nights_under_6h"] = None                 # no nights at all isn't zero short ones
        out.append({"month": f"{start:%Y-%m}", "days_so_far": (end - start).days + 1,
                    "lifting_days_per_week": round(lifted / ((end - start).days + 1) * 7, 1), **row})
    return out


def lifts_by_month(conn: sqlite3.Connection, today: date, count: int = MONTHS) -> list[dict]:
    """The best est. 1RM of each month, for the lifts you train now. Only sessions in the lift's
    usual spot of the workout, so a changed order doesn't look like progress."""
    since = _month_starts(today, count)[0]
    recent = (today - timedelta(days=42)).isoformat()
    out = []
    for ex in progress.exercises(conn):
        if ex["last"] < recent or len(out) == MAX_LIFTS:
            continue
        sessions = progress.best_sets(conn, ex["exercise"], since)
        if not sessions:
            continue
        spot = Counter(s["spot"] for s in sessions).most_common(1)[0][0]
        best: dict[str, float] = {}
        for s in sessions:
            if s["spot"] == spot:
                best[s["date"][:7]] = max(s["e1rm"], best.get(s["date"][:7], 0))
        if len(best) >= 2:                                   # one month isn't a trend
            out.append({"exercise": ex["exercise"], "spot": progress.SPOT_TEXT[spot], "best_e1rm": best})
    return out


def weekly_sets(conn: sqlite3.Connection, today: date, count: int = WEEKS) -> list[dict]:
    """Working sets per muscle group and week. Biceps counts curls only (they're in pull too)."""
    this_sunday = plan.week_start(today)
    out = []
    for n in range(count - 1, -1, -1):
        start = this_sunday - timedelta(weeks=n)
        sets: Counter = Counter()
        for r in conn.execute("SELECT exercise, COUNT(*) AS n FROM strong_sets WHERE set_order != 'W' AND date BETWEEN ? AND ? "
                              "GROUP BY exercise", (start.isoformat(), (start + timedelta(days=6)).isoformat())):
            kind = exercise_kind(r["exercise"])
            sets[kind or "other"] += r["n"]
            if kind == "pull" and "curl" in r["exercise"].lower():
                sets["biceps"] += r["n"]
        out.append({"week_start": start.isoformat(), "so_far": n == 0,
                    **{k: sets[k] for k in ("push", "pull", "biceps", "legs", "core")}})
    return out


def for_coach(conn: sqlite3.Connection, today: date) -> dict:
    return {"months": months(conn, today), "best_lifts_by_month": lifts_by_month(conn, today),
            "working_sets_per_week": weekly_sets(conn, today)}
