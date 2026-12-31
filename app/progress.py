"""Lift progress: best set per session, and lifts that have stopped improving.

"Best set" = the set with the highest estimated 1RM (your estimate_1rm in
app/lifts.py), so a heavy 5 and a lighter 8 can be compared on one scale.
Warm-up sets (W) are ignored.

Everything here only counts sets from your "progress counts from" date on (Settings → Strong
workouts, kv `progress_from`). Older sets stay in the database, they just don't show up in
charts, PRs, stalled lifts or the coach's lift progress. No date set = all history.

Exercise order matters: going to failure, incline press after bench is weaker than incline
press done first. So every session knows its `spot`: "first" (no other lift for the same
muscles before it that day) or "later". Bests are compared within the same spot, otherwise
swapping two exercises looks like a PR one week and a bad day the next.
"""

import sqlite3
from datetime import date, timedelta

from app import db
from app.lifts import estimate_1rm
from app.week import exercise_kind

STALL_DAYS = 21        # no progress for 3+ weeks = stalled (CLAUDE.md rule)
LOOKBACK_DAYS = 90     # what counts as "recent" when looking for bests
MIN_SESSIONS = 3       # need at least this many sessions before calling anything stalled


def start_date(conn: sqlite3.Connection) -> date | None:
    """The first day progress counts from, or None for all history."""
    raw = db.kv_get(conn, "progress_from")
    return date.fromisoformat(raw) if raw else None


def set_start_date(conn: sqlite3.Connection, day: date | None) -> date | None:
    if day is None:
        conn.execute("DELETE FROM kv WHERE key = 'progress_from'")
    else:
        if day > date.today():
            raise ValueError("The start date can't be in the future.")
        db.kv_set(conn, "progress_from", day.isoformat())
    conn.commit()
    return day


def _floor(conn: sqlite3.Connection, since: date | None) -> str:
    """The later of `since` and the start date, as an ISO string for SQL."""
    days = [d for d in (since, start_date(conn)) if d]
    return max(days).isoformat() if days else "0000"


def exercises(conn: sqlite3.Connection) -> list[dict]:
    """Every exercise you've logged since the start date, most-trained first (for the picker)."""
    return [dict(r) for r in conn.execute(
        "SELECT exercise, COUNT(DISTINCT workout_start) AS sessions, MAX(date) AS last "
        "FROM strong_sets WHERE set_order != 'W' AND date >= ? GROUP BY exercise "
        "ORDER BY sessions DESC, last DESC", (_floor(conn, None),)
    )]


def _lifts_before(conn: sqlite3.Connection, exercise: str) -> dict[str, int]:
    """For every workout with this exercise: how many lifts for the same muscles (push, pull,
    legs…) came before it. Strong keeps the order you did them in, so the row ids do too."""
    kind = exercise_kind(exercise)
    before: dict[str, int] = {}
    seen: dict[str, int] = {}                # same-kind lifts so far in each workout
    for r in conn.execute(
        "SELECT workout_start, exercise FROM strong_sets WHERE workout_start IN "
        "(SELECT workout_start FROM strong_sets WHERE exercise = ?) "
        "GROUP BY workout_start, exercise ORDER BY workout_start, MIN(id)", (exercise,)
    ):
        start = r["workout_start"]
        if r["exercise"] == exercise:
            before[start] = seen.get(start, 0)
        elif exercise_kind(r["exercise"]) == kind:
            seen[start] = seen.get(start, 0) + 1
    return before


SPOT_TEXT = {"first": "done first", "later": "done after other lifts"}


def session_line(s: dict) -> str:
    """One session as a short line for the coach."""
    n = s["lifts_before"]
    order = f"after {n} other{'s' if n > 1 else ''}" if n else "done first"
    return f"{s['date']}: {s['weight_kg']:g}x{s['reps']} (e1RM {s['e1rm']}, {order})"


def best_sets(conn: sqlite3.Connection, exercise: str, since: date | None = None) -> list[dict]:
    """One point per session: the set with the best est. 1RM. Oldest first."""
    rows = conn.execute(
        "SELECT workout_start, date, weight_kg, reps FROM strong_sets "
        "WHERE exercise = ? AND set_order != 'W' AND date >= ? ORDER BY workout_start",
        (exercise, _floor(conn, since)),
    ).fetchall()
    before = _lifts_before(conn, exercise)
    best: dict[str, dict] = {}
    for r in rows:
        e1rm = estimate_1rm(r["weight_kg"], r["reps"])
        if e1rm is None:          # bodyweight-only or out-of-range reps: can't estimate
            continue
        current = best.get(r["workout_start"])
        if current is None or e1rm > current["e1rm"]:
            best[r["workout_start"]] = {"workout_start": r["workout_start"], "date": r["date"], "weight_kg": r["weight_kg"],
                                        "reps": r["reps"], "e1rm": round(e1rm, 1),
                                        "lifts_before": before[r["workout_start"]],
                                        "spot": "later" if before[r["workout_start"]] else "first"}
    return list(best.values())


def personal_records(conn: sqlite3.Connection, since: date, until: date | None = None) -> list[dict]:
    """New bests (est. 1RM) set between `since` and `until`, newest first.

    A session is a PR if its best set beats every earlier session of that exercise
    (everything since the start date, not just recent). An exercise's very first session isn't a PR:
    there's nothing to beat yet.

    A best for its spot counts too, marked `kind: "spot"`: your best bench done *after* other
    push lifts is real progress, even when your all-time best came from benching first.
    `order_changed` = an all-time best where the old one was done in the other spot, so part
    of the jump may just be the order.
    """
    until = until or date.max
    out = []
    for ex in exercises(conn):
        best = None
        in_spot: dict[str, dict] = {}                             # best so far per spot
        for s in best_sets(conn, ex["exercise"]):                 # since the start date, oldest first
            d = date.fromisoformat(s["date"])
            spot_best = in_spot.get(s["spot"])
            if spot_best is None or s["e1rm"] > spot_best["e1rm"]:
                in_spot[s["spot"]] = s
            if best is not None and s["e1rm"] > best["e1rm"]:
                kind, beaten = "best", best
            elif spot_best is not None and s["e1rm"] > spot_best["e1rm"]:
                kind, beaten = "spot", spot_best
            else:
                kind, beaten = None, None
            if kind and since <= d <= until:
                out.append({"kind": kind, "spot": s["spot"], "order_changed": beaten["spot"] != s["spot"],
                            "exercise": ex["exercise"], "date": s["date"], "set": f"{s['weight_kg']:g} kg × {s['reps']}",
                            "e1rm": s["e1rm"], "previous_e1rm": beaten["e1rm"],
                            "previous_set": f"{beaten['weight_kg']:g} kg × {beaten['reps']}", "previous_date": beaten["date"]})
            if best is None or s["e1rm"] > best["e1rm"]:
                best = s
    return sorted(out, key=lambda r: r["date"], reverse=True)


def workout_summary(conn: sqlite3.Connection, day: date, prs: list[dict] | None = None) -> dict | None:
    """What you did on `day` in Strong: each exercise's sets and best set, PRs, notes.
    Pass `prs` when you already have them (finding PRs walks through every exercise)."""
    rows = conn.execute(
        "SELECT workout_start, workout_name, exercise, set_order, weight_kg, reps FROM strong_sets "
        "WHERE date = ? ORDER BY workout_start, id", (day.isoformat(),)).fetchall()
    if not rows:
        return None
    if prs is None:
        prs = personal_records(conn, day, day)
    prs = {p["exercise"]: p for p in prs if p["date"] == day.isoformat()}
    exs: dict[str, dict] = {}
    for r in rows:
        e = exs.setdefault(r["exercise"], {"exercise": r["exercise"], "sets": []})
        tag = "" if r["set_order"].isdigit() else f" ({r['set_order']})"
        e["sets"].append(f"{r['weight_kg']:g}×{r['reps']}{tag}")
    for e in exs.values():
        e["pr"] = prs.get(e["exercise"])
    starts = sorted({r["workout_start"] for r in rows})
    notes = [{"exercise": n["exercise"], "note": n["note"]} for n in conn.execute(
        f"SELECT exercise, note FROM strong_notes WHERE workout_start IN ({','.join('?' for _ in starts)})", starts)]
    return {"date": day.isoformat(), "name": rows[0]["workout_name"], "set_count": len(rows),
            "exercises": list(exs.values()), "prs": list(prs.values()), "notes": notes}


def _reps_at_weight(conn: sqlite3.Connection, exercise: str, since: date) -> dict[tuple, int]:
    """Total reps per (workout, weight), warm-ups left out."""
    return {(r["workout_start"], r["weight_kg"]): r["reps"] for r in conn.execute(
        "SELECT workout_start, weight_kg, SUM(reps) AS reps FROM strong_sets "
        "WHERE exercise = ? AND set_order != 'W' AND date >= ? GROUP BY workout_start, weight_kg",
        (exercise, _floor(conn, since)))}


def stalled_lifts(conn: sqlite3.Connection, today: date) -> list[dict]:
    """Lifts you're still training whose best est. 1RM hasn't improved in STALL_DAYS+.

    For each exercise trained in the last 2 weeks: walk through the last 90 days of
    sessions in order and remember the date of the last progress. If that date is
    21+ days ago, the lift is stalled.

    Progress = a better top set, OR the same top set with more total reps at that weight.
    The second one matters because of double progression: going from 50×8, 6, 5 to
    50×8, 8, 7 is exactly the plan, even though the best set didn't change.

    Sessions are only compared with sessions in the same spot (see the top of this file). The
    first session in a new spot has nothing to be compared with, so it restarts the clock.
    """
    since = today - timedelta(days=LOOKBACK_DAYS)
    recent_cutoff = (today - timedelta(days=14)).isoformat()
    out = []
    for ex in exercises(conn):
        if ex["last"] < recent_cutoff:
            continue                                   # not training it right now
        sessions = best_sets(conn, ex["exercise"], since)
        if len(sessions) < MIN_SESSIONS:
            continue
        reps_at = _reps_at_weight(conn, ex["exercise"], since)
        top: dict[str, tuple] = {}                     # spot → (best e1RM, reps at that weight)
        improved = None                                # the last session that got better
        for s in sessions:
            result = (s["e1rm"], reps_at[(s["workout_start"], s["weight_kg"])])
            if s["spot"] not in top or result > top[s["spot"]]:     # tuples compare left to right
                top[s["spot"]] = result
                improved = s
        days_since = (today - date.fromisoformat(improved["date"])).days
        if days_since >= STALL_DAYS:
            last = [s for s in sessions if s["spot"] == improved["spot"]][-1]
            out.append({"exercise": ex["exercise"], "best_e1rm": improved["e1rm"], "best_date": improved["date"],
                        "days_since_best": days_since, "last_e1rm": last["e1rm"], "spot": improved["spot"],
                        "sessions": len(sessions)})
    return sorted(out, key=lambda x: -x["days_since_best"])
