"""Problems the app spots by itself: rules, no AI, so it's free and always gives the same answer.

Today shows the most important one as a card. The coach only gets involved when you tap it: the
question is filled in, and you send it.

Every rule is a small function that returns a Problem or None. The limits are the named
numbers below; tests/test_problems.py shows what each one does.
"""

import json
import sqlite3
from dataclasses import asdict, dataclass
from datetime import date, timedelta

from app import accounts, db, notebook, plan, profile, progress, readiness, week

SHORT_NIGHT_H = 6.0            # under this is a short night
SHORT_NIGHTS = 2               # this many in a row, last night included
MISSED_SESSIONS = 2            # lifting days this week without the workout
BAD_DROP = 0.07                # est. 1RM this far below your last sessions: about 3 reps fewer
BAD_LIFTS = 2                  # and on this many lifts, and at least half of them
FLAT_KG = 0.1                  # two weeks of weigh-ins and no more than this gained
MIN_WEIGH_INS = 4              # per 7 days; fewer says nothing
MAX_LOSS = 0.025                # of your bodyweight in two weeks: faster than that isn't healthy
SNOOZE_DAYS = 7                # after "Not now" or asking the coach
MAIN_LIFTS = ("bench press (barbell)", "pull up", "curl")      # a stall here comes first


@dataclass
class Problem:
    key: str                   # what "Not now" silences; a new problem gets a new key
    title: str
    text: str
    question: str              # what gets filled in for the coach


def _list(words: list[str]) -> str:
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"


# --- the rules -------------------------------------------------------------------------------------

def short_nights(conn: sqlite3.Connection, today: date) -> Problem | None:
    nights = []
    while True:
        row = conn.execute("SELECT sleep_s FROM garmin_sleep WHERE date = ?",
                           ((today - timedelta(days=len(nights))).isoformat(),)).fetchone()
        if not row or not row["sleep_s"] or row["sleep_s"] / 3600 >= SHORT_NIGHT_H:
            break
        nights.append(row["sleep_s"] / 3600)
    if len(nights) < SHORT_NIGHTS:
        return None
    hours = _list([f"{h:.1f}" for h in reversed(nights[:4])])
    return Problem("short_nights", f"{len(nights)} short nights in a row",
                   f"You slept {hours} hours. " + ("Your body recovers while you sleep." if accounts.enabled() else "Muscle grows while you sleep."),
                   f"I slept under 6 hours {len(nights)} nights in a row. Should I change today or the rest of the week?")


def _not_done(conn: sqlite3.Connection, today: date, week_plan: plan.WeekPlan, days: list[dict]) -> list[int]:
    """Weekdays before today whose planned lifting session hasn't happened, on any day.

    Legs on Tuesday instead of Sunday counts as legs done, and the session planned for Tuesday
    is then the one that's still open. Days from before the last change to this week's plan
    don't count: that change was the answer to them."""
    row = conn.execute("SELECT saved_at FROM plans WHERE week_start = ? AND source IN ('coach', 'manual')",
                       (week_plan.week_start.isoformat(),)).fetchone()
    settled_before = row["saved_at"][:10] if row else ""
    past = range((today - week_plan.week_start).days)
    # Workouts that weren't what the plan said for their day: they may make up for another one.
    extra = [d["lifted"]["exercise_names"] for i, d in enumerate(days)
             if d["lifted"] and (d["status"] == "swapped" or not week_plan.days[i].lifts)]
    open_days = []
    for i in past:
        planned = week_plan.days[i]
        if not planned.lifts or days[i]["status"] not in ("missed", "skipped", "swapped") or days[i]["date"] < settled_before:
            continue
        names = {x.exercise.lower() for x in planned.lifts}
        made_up = next((e for e in extra if week.matches_plan(planned.title, names, e)), None)
        if made_up is not None:
            extra.remove(made_up)                    # one workout makes up for one session
        else:
            open_days.append(i)
    return open_days


def missed_sessions(conn: sqlite3.Connection, today: date) -> Problem | None:
    """Two sessions of this week that didn't happen, or the leg day with no other one coming.
    Not on Saturday: there's nothing left to move, and the review deals with it."""
    week_plan = plan.get_week(conn, today)
    now = (today - week_plan.week_start).days
    if now == 6:
        return None
    days = week.week_summary(conn, today, today)["days"]
    gone = _not_done(conn, today, week_plan, days)

    def is_legs(i: int) -> bool:
        return week.day_kind(week_plan.days[i].title) == "legs"

    # "One leg day a week, always" is my own rule, so only in my own app.
    legs_gone = not accounts.enabled() and any(is_legs(i) for i in gone) and not any(is_legs(i) for i in range(now, 7))
    if len(gone) < MISSED_SESSIONS and not legs_gone:
        return None
    names = _list([f"{week_plan.days[i].title} ({plan.WEEKDAYS[i]})" for i in gone])
    title = f"{len(gone)} workouts {'still open' if accounts.enabled() else 'missed'} this week" if len(gone) >= MISSED_SESSIONS else "No leg day this week"
    silent = any(days[i]["status"] == "missed" for i in gone)
    return Problem(f"missed:{week_plan.week_start}:{len(gone)}", title,
                   f"Still open: {names}. " + ("If you did train, add it." if silent else "There's time left to fit it in."),
                   f"I missed {names}. How do I save the week?")


def bad_session(conn: sqlite3.Connection, today: date) -> Problem | None:
    """Your last workout (today or yesterday) went clearly worse than the ones before, on most
    lifts. Only against sessions in the same spot of the workout, and not on a day that was
    meant to be easier."""
    last = conn.execute("SELECT MAX(date) FROM strong_sets WHERE date <= ?", (today.isoformat(),)).fetchone()[0]
    if not last or (today - date.fromisoformat(last)).days > 1:
        return None
    day = date.fromisoformat(last)
    if readiness.readiness(readiness.last_night(conn, day))["call"] in ("lighter", "rest"):
        return None                                                      # the app itself said to hold back
    week_plan = plan.get_week(conn, day)
    easier = {x.exercise for x in week_plan.days[(day - week_plan.week_start).days].lifts if x.effort != "failure"}
    compared, worse = 0, []
    for r in conn.execute("SELECT DISTINCT exercise FROM strong_sets WHERE date = ?", (last,)).fetchall():
        sessions = progress.best_sets(conn, r["exercise"], day - timedelta(days=42))
        now = next((s for s in sessions if s["date"] == last), None)
        if not now or r["exercise"] in easier:
            continue
        before = [s["e1rm"] for s in sessions if s["date"] < last and s["spot"] == now["spot"]][-3:]
        if len(before) < 2:
            continue
        compared += 1
        if now["e1rm"] < sum(before) / len(before) * (1 - BAD_DROP):
            worse.append(r["exercise"])
    if len(worse) < BAD_LIFTS or len(worse) * 2 < compared:
        return None
    when = "Today" if day == today else "Yesterday"
    return Problem(f"bad_session:{last}", f"{when}'s workout went badly",
                   f"{len(worse)} of {compared} lifts were well below your last sessions: {_list(worse[:3])}.",
                   f"{when}'s workout went badly: {_list(worse[:3])} dropped a lot. Why, and should I change anything?")


def experiment_due(conn: sqlite3.Connection, today: date) -> Problem | None:
    due = [n for n in notebook.active(conn) if n["kind"] == "experiment" and n["check_on"] <= today.isoformat()]
    if not due:
        return None
    n = due[0]
    return Problem(f"experiment:{n['id']}", "Did it work?", f"Time to check: {n['text']}",
                   f"Did this experiment work, and what now? {n['text']}")


def flat_weight(conn: sqlite3.Connection, today: date) -> Problem | None:
    """This week's average against the one two weeks ago."""
    if accounts.enabled():
        return _weight_off_target(conn, today)
    def week_ending(ago: int):
        return conn.execute("SELECT AVG(weight_kg) AS kg, COUNT(*) AS n FROM bodyweight WHERE date BETWEEN ? AND ?",
                            ((today - timedelta(days=ago + 6)).isoformat(), (today - timedelta(days=ago)).isoformat())).fetchone()
    now, before = week_ending(0), week_ending(14)
    if min(now["n"], before["n"]) < MIN_WEIGH_INS or now["kg"] - before["kg"] > FLAT_KG:
        return None
    change = now["kg"] - before["kg"]
    how = f"down {-change:.1f} kg" if change < -FLAT_KG else "flat"
    return Problem("flat_weight", "You're not gaining weight",
                   f"Your weekly average is {how} after 2 weeks: {now['kg']:.1f} kg. You can't get bigger like that.",
                   "My weight hasn't gone up for 2 weeks. What exactly should I add to my food?")


def _weight_off_target(conn: sqlite3.Connection, today: date) -> Problem | None:
    """The same for any goal: somebody who wants to gain or lose, and isn't. Said calmly."""
    p = profile.get(conn)
    wants = 1 if p.gain_min_kg_week >= 0.1 else -1 if p.gain_max_kg_week <= -0.1 else 0
    if not wants:
        return None

    def week_ending(ago: int):
        return conn.execute("SELECT AVG(weight_kg) AS kg, COUNT(*) AS n FROM bodyweight WHERE date BETWEEN ? AND ?",
                            ((today - timedelta(days=ago + 6)).isoformat(), (today - timedelta(days=ago)).isoformat())).fetchone()
    now, before = week_ending(0), week_ending(14)
    if min(now["n"], before["n"]) < 2:
        return None
    change = now["kg"] - before["kg"]
    if change / before["kg"] < -MAX_LOSS:
        return Problem("fast_loss", "Your weight is dropping fast", f"{-change:.1f} kg less than two weeks ago. Slower is healthier and easier to keep.",
                       "My weight is going down fast. What should I change?")
    if change * wants > FLAT_KG:
        return None
    return Problem("flat_weight", "Your weight isn't moving yet",
                   f"Your weekly average is {now['kg']:.1f} kg, about the same as two weeks ago or going the other way.",
                   "My weight isn't going where I want. What's one thing I could change?")


def stalled_lift(conn: sqlite3.Connection, today: date) -> Problem | None:
    """A lift that's stuck and that nobody is working on yet."""
    running = notebook.running_experiments(conn)
    stuck = [s for s in progress.stalled_lifts(conn, today) if s["exercise"] not in running]
    if not stuck:
        return None
    s = min(stuck, key=lambda x: not any(m in x["exercise"].lower() for m in MAIN_LIFTS))     # else the longest stall
    weeks = s["days_since_best"] // 7
    return Problem(f"stalled:{s['exercise']}", f"{s['exercise']} is stuck",
                   f"No better set and no extra reps for {weeks} weeks.",
                   f"My {s['exercise']} has been stuck for {weeks} weeks. What do we change?")


RULES = (short_nights, missed_sessions, bad_session, experiment_due, flat_weight, stalled_lift)      # most urgent first


# --- what the app shows ----------------------------------------------------------------------------------

def find(conn: sqlite3.Connection, today: date) -> list[Problem]:
    return [p for rule in RULES if (p := rule(conn, today))]


def _snoozed(conn: sqlite3.Connection) -> dict[str, str]:
    """key → the last day it stays quiet."""
    return json.loads(db.kv_get(conn, "problems_snoozed") or "{}")


def snooze(conn: sqlite3.Connection, key: str, today: date) -> None:
    keep = {k: until for k, until in _snoozed(conn).items() if until >= today.isoformat()}
    keep[key] = (today + timedelta(days=SNOOZE_DAYS - 1)).isoformat()
    db.kv_set(conn, "problems_snoozed", json.dumps(keep))


def for_today(conn: sqlite3.Connection, today: date) -> dict | None:
    """The one card on Today: the most urgent problem you haven't put away."""
    quiet = _snoozed(conn)
    return next((asdict(p) for p in find(conn, today) if quiet.get(p.key, "") < today.isoformat()), None)
