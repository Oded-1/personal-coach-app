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

import re
import sqlite3
from datetime import date, timedelta

from app import bodyweight, db, food, plan, profile
from app.lifts import estimate_1rm
from app.week import exercise_kind, plan_started, recovery_trend, run_details, week_summary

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


# --- the Progress page with accounts on --------------------------------------------------------------
# Everything in one answer, in words a beginner knows: "you started with 25 kg × 12, now 37.5 kg × 10"
# instead of an estimated 1RM. The page only shows the parts that have something to say.

SHOW_WEEKS = 12
NEW_BEST_DAYS = 14
_HOLDS = re.compile(r"plank|wall sit|balance|hold\b|hang\b|carry|farmer|bear crawl|l[- ]sit", re.I)


def _kg(x: float) -> str:
    return f"{round(x, 2):g}"


def _set_text(s: dict, unit: str) -> str:
    """One set in words. Below 0 kg = the machine helps; a hold has seconds, or is only done ("times")."""
    kg = s["weight_kg"]
    amount = {"sec": f"{s['reps']} sec", "times": ""}.get(unit, f"{s['reps']}" if kg else f"{s['reps']} rep{'s' * (s['reps'] != 1)}")
    load = f"{_kg(kg)} kg" if kg > 0 else f"{_kg(-kg)} kg help" if kg < 0 else ""
    return " × ".join(x for x in (load, amount) if x) or "1 set"


def _sets_text(sets: list[dict], unit: str) -> str:
    """All sets of one session: "30 kg × 12, 11 · 27.5 kg × 12"."""
    if unit == "times" and not any(s["weight_kg"] for s in sets):
        return f"{len(sets)} set{'s' * (len(sets) != 1)}"
    groups: list[list[dict]] = []
    for s in sets:
        if groups and groups[-1][0]["weight_kg"] == s["weight_kg"]:
            groups[-1].append(s)
        else:
            groups.append([s])
    out = []
    for g in groups:
        if unit == "times":
            out.append(f"{len(g)} set{'s' * (len(g) != 1)} with {_set_text(g[0], unit)}")
        elif g[0]["weight_kg"]:
            head = _set_text(g[0], unit).removesuffix(" sec")
            out.append(", ".join([head, *(str(s["reps"]) for s in g[1:])]) + " sec" * (unit == "sec"))
        else:
            out.append(", ".join(str(s["reps"]) for s in g) + (" sec" if unit == "sec" else " reps"))
    return " · ".join(out)


def _better(a: dict, b: dict) -> bool:
    """Is session `a` a better one than `b`? By estimated max when both have one, so 40 kg × 3
    doesn't beat 37.5 kg × 12; otherwise more weight (or less help), then more reps."""
    if a["e1rm"] and b["e1rm"]:
        return a["e1rm"] > b["e1rm"]
    return (a["weight_kg"], a["reps"]) > (b["weight_kg"], b["reps"])


def _histories(conn: sqlite3.Connection, exercise: str | None = None) -> list[dict]:
    """Every exercise with its sessions, oldest first. A session = its heaviest set (most reps at
    that weight), its best estimated max if there is one, and all its sets. Unlike best_sets()
    nothing is left out: sets without weight and sets over 12 reps are progress too."""
    found: dict[str, dict] = {}
    for r in conn.execute(
        "SELECT date, workout_start, exercise, weight_kg, reps FROM strong_sets WHERE set_order != 'W' AND date >= ? "
        "AND (? IS NULL OR lower(exercise) = lower(?)) ORDER BY workout_start, id", (_floor(conn, None), exercise, exercise)
    ):
        h = found.setdefault(r["exercise"].lower(), {"sessions": {}})
        h["exercise"] = r["exercise"]                       # spelled like the last time
        h["sessions"].setdefault(r["workout_start"], {"date": r["date"], "sets": []})["sets"].append(
            {"weight_kg": r["weight_kg"], "reps": r["reps"]})
    from app import tracker                     # here: it imports this file
    for n in conn.execute("SELECT workout_start, exercise, note FROM strong_notes WHERE source = 'app' AND note LIKE 'Held %'"):
        # Seconds live in a note, the table has no column for them (tracker._hold_note).
        session = found.get((n["exercise"] or "").lower(), {"sessions": {}})["sessions"].get(n["workout_start"])
        for s, seconds in zip(session["sets"] if session else [], tracker._split_hold(n["note"])[0]):
            s["reps"], session["held"] = seconds, True
    out = []
    for h in found.values():
        sessions = list(h["sessions"].values())
        for s in sessions:
            top = max(s["sets"], key=lambda x: (x["weight_kg"], x["reps"]))
            guesses = [g for x in s["sets"] if (g := estimate_1rm(x["weight_kg"], x["reps"]))]
            s |= {"weight_kg": top["weight_kg"], "reps": top["reps"], "e1rm": round(max(guesses), 1) if guesses else None}
        # A hold is planned as "1 rep"; the time comes from the tracker, or typed as the reps.
        # A session without a time says nothing about longer or shorter, only that it was done.
        hold = _HOLDS.search(h["exercise"]) or any(s.get("held") for s in sessions)
        for s in sessions:
            s["unit"] = "reps" if not hold else "sec" if s.get("held") or s["reps"] >= 5 else "times"
            s["text"], s["sets_text"] = _set_text(s, s["unit"]), _sets_text(s["sets"], s["unit"])
        unit = "reps" if not hold else "sec" if any(s["unit"] == "sec" for s in sessions) else "times"
        if hold:
            for s in sessions:
                s["e1rm"] = None                            # seconds aren't reps
        out.append({"exercise": h["exercise"], "unit": unit, "sessions": sessions})
    return out


def _change(first: dict, now: dict, unit: str) -> tuple[str, str]:
    """(words, up / down / same) from the first session to the last one."""
    more = now["weight_kg"] - first["weight_kg"]
    if more:
        way = "up" if more > 0 else "down"
        if first["weight_kg"] < 0 and now["weight_kg"] < 0:
            return f"{_kg(abs(more))} kg {'less' if more > 0 else 'more'} help", way
        if first["weight_kg"] < 0:
            return "no more help", way
        return f"{'+' if more > 0 else '−'}{_kg(abs(more))} kg", way
    more = now["reps"] - first["reps"]
    if not more:
        return "same", "same"
    word = "sec" if unit == "sec" else "rep" if abs(more) == 1 else "reps"
    return f"{'+' if more > 0 else '−'}{abs(more)} {word}", "up" if more > 0 else "down"


def exercise_stories(conn: sqlite3.Connection, today: date) -> list[dict]:
    """One line per exercise: where it started, where it is now. Most-trained first, and what
    they haven't done for two months last."""
    stuck = {s["exercise"].lower(): s for s in stalled_lifts(conn, today)}
    fresh = (today - timedelta(days=NEW_BEST_DAYS - 1)).isoformat()
    out = []
    for h in _histories(conn):
        sessions, unit = h["sessions"], h["unit"]
        compare = [s for s in sessions if s["unit"] == unit]
        first, now = compare[0], compare[-1]
        row = {"exercise": h["exercise"], "times": len(sessions), "last": sessions[-1]["date"], "first": first["text"], "now": now["text"],
               "first_date": first["date"], "change": None, "way": None, "new_best": False, "stuck_weeks": None}
        if unit == "times" and not now["weight_kg"]:
            row |= {"first": now["sets_text"], "now": now["sets_text"]}
        elif len(compare) > 1:
            row["change"], row["way"] = _change(first, now, unit)
            best = first
            for s in compare[1:]:
                if _better(s, best):
                    best = s
            row["new_best"] = row["way"] == "up" and best is not first and best["date"] >= fresh
            if h["exercise"].lower() in stuck and not row["new_best"]:
                row["stuck_weeks"] = stuck[h["exercise"].lower()]["days_since_best"] // 7
        out.append(row)
    old = (today - timedelta(days=60)).isoformat()
    return sorted(sorted(out, key=lambda r: r["last"], reverse=True), key=lambda r: (r["last"] < old, -r["times"]))


def exercise_history(conn: sqlite3.Connection, exercise: str) -> dict | None:
    """Every session of one exercise, and the ways to draw it: weight, reps, estimated max.
    Only ways that say something: no weight chart for push-ups, no line that never moves
    when another one does."""
    found = _histories(conn, exercise)
    if not found:
        return None
    h = found[0]
    sessions, unit = h["sessions"], h["unit"]
    weights = [s["weight_kg"] for s in sessions]
    views = []
    if any(weights):
        helped = max(weights) <= 0 and min(weights) < 0
        views.append({"key": "weight", "name": "Help" if helped else "Weight", "unit": "kg",
                      "note": "Less help is better: you lift more of yourself." if helped else None,
                      "values": [-w if helped else w for w in weights]})
    if unit == "times":
        if not any(weights):
            views.append({"key": "sets", "name": "Sets", "unit": "sets", "note": None, "values": [len(s["sets"]) for s in sessions]})
    else:
        views.append({"key": "reps", "name": "Seconds" if unit == "sec" else "Reps", "unit": unit,
                      "note": "At your heaviest weight that day." if any(weights) else None, "values": [s["reps"] if s["unit"] == unit else None for s in sessions]})
    if sum(1 for s in sessions if s["e1rm"]) >= 2 and unit == "reps":
        views.append({"key": "max", "name": "Est. max", "unit": "kg", "note": None, "values": [s["e1rm"] for s in sessions]})
    start = views[0]["key"]
    if len(sessions) > 1 and len(set(views[0]["values"])) == 1 and len(views) > 1 and len(set(views[1]["values"])) > 1:
        start = views[1]["key"]                             # same weight every time, but more reps
    elif profile.get(conn).experience == "experienced" and views[-1]["key"] == "max":
        start = "max"
    return {"exercise": h["exercise"], "views": views, "start_with": start,
            "sessions": [{"date": s["date"], "text": s["text"], "sets": s["sets_text"]} for s in sessions]}


def training_weeks(conn: sqlite3.Connection, today: date, has_watch: bool) -> dict:
    """Workouts per week next to the plan, from the first workout or plan on (at most 12 weeks).

    A day counts as trained if something was logged or ticked off, whatever it was. Without a
    watch a planned walk or run only counts once it's ticked off: nobody has to report a walk. `planned` is None for a week without a plan (before they joined)."""
    started = plan_started(conn)
    joined = date.fromisoformat(started) if started else today
    first_day, total = conn.execute("SELECT MIN(date), COUNT(DISTINCT workout_start) FROM strong_sets WHERE date >= ?",
                                    (_floor(conn, None),)).fetchone()
    this_week = plan.week_start(today)
    start = plan.week_start(min(joined, date.fromisoformat(first_day) if first_day else joined))
    start = max(start, this_week - timedelta(weeks=SHOW_WEEKS - 1))
    weeks = []
    while start <= this_week:
        p, done, planned = plan.get_week(conn, start), 0, 0
        for i, d in enumerate(week_summary(conn, start, today)["days"]):
            trained = d["status"] in ("done", "swapped") or bool(d["lifted"] or d["runs"])
            counts = bool(p.days[i].lifts or (has_watch and p.days[i].runs))
            done += trained
            planned += (counts and (trained or date.fromisoformat(d["date"]) >= joined)) or (trained and bool(p.days[i].runs))
        weeks.append({"date": start.isoformat(), "done": done, "planned": planned or None})
        start += timedelta(weeks=1)
    return {"weeks": weeks, "total": total, "since": first_day, "next": _next_workout(conn, today)}


def _next_workout(conn: sqlite3.Connection, today: date) -> dict | None:
    for ahead in range(8):
        day = today + timedelta(days=ahead)
        p = plan.get_week(conn, day)
        d = p.days[(day - p.week_start).days]
        busy = ahead == 0 and (conn.execute("SELECT 1 FROM strong_sets WHERE date = ?", (day.isoformat(),)).fetchone()
                               or conn.execute("SELECT 1 FROM checkins WHERE date = ?", (day.isoformat(),)).fetchone())
        if d.lifts and not busy:
            return {"date": day.isoformat(), "title": d.title}
    return None


STEADY_KG = 0.15          # less than this in a week isn't a change


def weight_words(p: profile.Profile, change: float | None, latest_kg: float | None, today: date) -> str:
    """What this week's weight says, measured against their own goal. Never "eat more" to somebody
    who's losing weight on purpose, and no targets at all for somebody who's growing or pregnant."""
    if change is None:
        return "Weigh in a few mornings a week, before breakfast. One day says little, the average says a lot."
    moved = "About the same as last week." if abs(change) < STEADY_KG else f"{'Up' if change > 0 else 'Down'} {abs(change):.1f} kg from last week."
    years = profile.age(p, today)
    if years is not None and years < profile.GROWN_UP:
        return f"{moved} You're still growing, so going up over time is normal."
    if "pregnant" in p.health or profile.needs_doctor(p):
        return f"{moved} Single days jump around, so look at the weeks."
    low, high = p.gain_min_kg_week, p.gain_max_kg_week
    light = latest_kg and p.height_cm and latest_kg / (p.height_cm / 100) ** 2 < profile.UNDERWEIGHT_BMI
    if light and (high < 0 or change <= -STEADY_KG):
        return f"{moved} You're light for your height, so don't lose more. Talk to your doctor if it keeps going down."
    if high < 0:
        if change < low - 0.2:
            return f"{moved} That's faster than planned. Eat a little more, so you keep your muscles."
        if change <= high + 0.1:
            return f"{moved} That fits your plan."
        return f"{moved} Slower than planned. One week says little, so look at the next two."
    if low > 0:
        if change > high + 0.1:
            return f"{moved} That's faster than planned, so a little less food is enough."
        if change >= low - 0.05:
            return f"{moved} That fits your plan."
        return f"{moved} Building muscle takes a bit more food than this."
    return f"{moved} Single days jump around, so look at the weeks."


def _weight(conn: sqlite3.Connection, p: profile.Profile, today: date) -> dict:
    data = bodyweight.recent(conn, days=90, today=today)
    entries = data["entries"]
    in_days = [(today - date.fromisoformat(e["date"])).days for e in entries]
    # One weigh-in a week can be a kilo off by itself: no verdict from that.
    enough = sum(n < 7 for n in in_days) >= 2 and sum(7 <= n < 14 for n in in_days) >= 2
    long_term = None
    if entries and data["avg_7d"] is not None and in_days[-1] >= 27:
        begin = date.fromisoformat(entries[-1]["date"])
        early = [e["weight_kg"] for e in entries if (date.fromisoformat(e["date"]) - begin).days < 7]
        long_term = {"from_kg": round(sum(early) / len(early), 1), "to_kg": round(data["avg_7d"], 1), "since": entries[-1]["date"]}
    return {"entries": entries, "avg_7d": data["avg_7d"], "in_avg": sum(n < 7 for n in in_days), "long_term": long_term,
            "words": weight_words(p, data["change_7d"] if enough else None, entries[0]["weight_kg"] if entries else None, today)}


def overview(conn: sqlite3.Connection, today: date, has_watch: bool) -> dict:
    """The whole Progress page. Parts that have nothing to say yet are empty or None."""
    p = profile.get(conn)
    eaten = food.avg7(conn, today) if p.track_food else {"days_logged": 0}
    out = {"goal": p.goal_kind, "training": training_weeks(conn, today, has_watch), "exercises": exercise_stories(conn, today),
           "weight": _weight(conn, p, today), "food": {**eaten, "targets": food.targets(conn)} if eaten["days_logged"] else None,
           "runs": run_details(conn, today - timedelta(days=119), today),
           "recovery": recovery_trend(conn, today) if has_watch else None}
    out["first_workout"] = workout_summary(conn, date.fromisoformat(out["training"]["since"])) if out["training"]["total"] == 1 else None
    return out
