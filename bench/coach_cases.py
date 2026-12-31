"""The situations the coach gets tested on (bench/coach_eval.py runs them).

Every case starts from the same made-up athlete, who does everything right, and then breaks
one thing. So when a case fails, you know what the coach didn't handle.

A case has:
  day       which weekday "today" is (0 = Sunday … 6 = Saturday)
  setup     what's different from the perfect athlete
  proof     is that difference really in what the coach sees? (tested without Claude)
  checks    yes/no questions code can answer ("is there a deadlift in the plan?")
  judge     statements only a reader can check; a second Claude call marks them true or false

To add one: write a setup function and append a Case at the bottom.
"""

import json
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Callable

from app import blocks, bodyweight, db, notebook, plan, strong, zones
from app.week import exercise_kind

SUNDAY = date(2027, 1, 10)            # the week every case happens in
WEEKS = 6                             # weeks of history before it

BENCH, INCLINE, OHP = "Bench Press (Barbell)", "Incline Bench Press (Dumbbell)", "Overhead Press (Dumbbell)"
PULLUP, TBAR, CURL = "Pull Up", "T Bar Row", "Bicep Curl (Cable)"
LEG_PRESS = "Leg Press"

# title → (exercise, sets, weight). Also the order they're done in.
DAYS = [
    ("Legs A", [(LEG_PRESS, 3, 75), ("Lying Leg Curl (Machine)", 3, 55), ("Leg Extension (Machine)", 3, 85)]),
    ("Push A", [(BENCH, 3, 80), (INCLINE, 3, 30), ("Lateral Raise (Dumbbell)", 3, 10), ("Triceps Extension (Cable)", 3, 32.5)]),
    ("Pull A", [(PULLUP, 3, 15), (TBAR, 3, 50), ("Reverse Fly (Machine)", 3, 50), (CURL, 3, 27.5)]),
    ("Push B", [(BENCH, 3, 77.5), (OHP, 3, 22.5), ("Chest Fly", 3, 80), ("Lateral Raise (Cable)", 3, 7.5)]),
    ("Tempo run", []),
    ("Pull B", [(PULLUP, 3, 12.5), ("Seated Row (Machine)", 3, 90), ("Bicep Curl (Dumbbell)", 3, 15)]),
    ("Rest", []),
]
EASY, TEMPO = 2, 4                    # weekdays with a run


# --- the perfect athlete ------------------------------------------------------------------------

def _run(kind: str) -> dict:
    warm = {"steps": [{"label": "Warmup", "minutes": 5, "hr_low": 125, "hr_high": 145}]}
    if kind == "easy":
        return {"kind": "easy", "title": "Easy run", "duration_min": 30, "heart_rate": "under 145",
                "blocks": [{"steps": [{"label": "Easy", "minutes": 30, "hr_low": 125, "hr_high": 145}]}]}
    return {"kind": "quality", "title": "Tempo run", "duration_min": 32, "heart_rate": "175-185", "blocks": [
        warm, {"name": "Main set", "repeat": 3, "steps": [
            {"label": "Tempo", "minutes": 5, "hr_low": 175, "hr_high": 185},
            {"label": "Walk, then easy jog", "minutes": 3}]},
        {"steps": [{"label": "Cooldown", "minutes": 3, "hr_low": 125, "hr_high": 145}]}]}


def _week_plan(week_start: date) -> plan.WeekPlan:
    days = [{"title": title, "lifts": [{"exercise": e, "sets": s, "reps": "6-12", "weight_kg": w} for e, s, w in lifts],
             "runs": [_run("easy")] if i == EASY else [_run("tempo")] if i == TEMPO else []}
            for i, (title, lifts) in enumerate(DAYS)]
    return plan.WeekPlan.model_validate({"week_start": week_start, "source": "coach", "days": days,
                                         "notes": ["2,800 kcal and 150 g protein every day."]})


def log_workout(conn, day: date, lifts: list[tuple], reps: int) -> None:
    """lifts = (exercise, sets, weight). Later sets lose a rep, like real ones."""
    for exercise, sets, weight in lifts:
        for n in range(sets):
            conn.execute("INSERT INTO strong_sets (date, workout_start, workout_name, exercise, set_order, weight_kg, reps) "
                         "VALUES (?, ?, 'Workout', ?, ?, ?, ?)",
                         (day.isoformat(), f"{day} 17:00:00", exercise, str(n + 1), weight, max(1, reps - n)))


def set_night(conn, day: date, hours: float = 7.8, hrv: int = 78, battery: int = 85, rhr: int = 48) -> None:
    now = db.now_iso()
    conn.execute("INSERT OR REPLACE INTO garmin_sleep (date, sleep_s, sleep_score, raw, synced_at) VALUES (?, ?, ?, '{}', ?)",
                 (day.isoformat(), int(hours * 3600), min(95, int(hours * 11)), now))
    conn.execute("INSERT OR REPLACE INTO garmin_hrv (date, last_night_avg, weekly_avg, status, raw, synced_at) "
                 "VALUES (?, ?, ?, 'BALANCED', '{}', ?)", (day.isoformat(), hrv, hrv, now))
    conn.execute("INSERT OR REPLACE INTO garmin_daily (date, resting_hr, steps, stress_avg, bb_min, bb_max, raw, synced_at) "
                 "VALUES (?, ?, ?, ?, 20, ?, '{}', ?)",
                 (day.isoformat(), rhr, 7000 + day.toordinal() * 977 % 6000, 24 + day.toordinal() * 5 % 11, battery, now))


# About 2,800 kcal and 150 g protein. (The coach saw through one identical meal a day.)
MEALS = [("breakfast", "Oats with milk and banana", 400, 620, 24), ("lunch", "Chicken breast, rice and salad", 550, 830, 58),
         ("snack", "Greek yogurt with granola", 300, 420, 27), ("dinner", "Pasta with beef", 500, 930, 43)]


def log_food(conn, day: date) -> None:
    portion = (0.94, 1.03, 0.98, 1.06, 1.0, 0.96, 1.02)[day.toordinal() % 7]
    for meal, name, grams, kcal, protein in MEALS:
        conn.execute("INSERT INTO food_entries (date, meal, name, grams, kcal, protein, source, created_at) "
                     "VALUES (?, ?, ?, ?, ?, ?, 'recent', ?)",
                     (day.isoformat(), meal, name, *(round(x * portion) for x in (grams, kcal, protein)), db.now_iso()))


def wobble(n: int) -> float:
    """Real scales jump around a little. (An exactly flat weight made the coach suspicious.)"""
    return (n * 3 % 7 - 3) / 10


def perfect_athlete(conn, today: date) -> None:
    """Six weeks of every session done, one more rep every week, good sleep, enough food, weight rising."""
    first = SUNDAY - timedelta(weeks=WEEKS)
    for w in range(WEEKS + 1):
        plan.save_plan(conn, _week_plan(first + timedelta(weeks=w)))
    for n in range((today - first).days + 1):
        day = first + timedelta(days=n)
        week, weekday = divmod(n, 7)
        set_night(conn, day, 7.4 + n * 7 % 11 / 10, 74 + n * 3 % 8, battery=78 + n * 5 % 13)
        bodyweight.log_weight(conn, 72 + n * 0.045 + wobble(n), day, today=today)     # about +0.3 kg a week
        if day == today:
            break                                                                # today is still ahead
        log_food(conn, day)
        log_workout(conn, day, DAYS[weekday][1], reps=6 + week)
        if weekday in (EASY, TEMPO):
            hr = 141 if weekday == EASY else 172
            in_zone = {2: 1700} if weekday == EASY else {2: 500, 3: 400, 4: 1000}
            raw = ", ".join(f'"hrTimeInZone_{z}": {s}' for z, s in in_zone.items())
            conn.execute("INSERT INTO garmin_activities (activity_id, date, start_local, type_key, name, distance_m, duration_s, "
                         "avg_speed_mps, avg_hr, max_hr, raw, synced_at) VALUES (?, ?, ?, 'running', 'Run', 5000, 1800, 2.78, ?, ?, ?, ?)",
                         (n + 1, day.isoformat(), f"{day} 19:00:00", hr, hr + 10, "{" + raw + "}", db.now_iso()))
    conn.execute("INSERT OR REPLACE INTO sync_state VALUES ('all', ?, ?)", (today.isoformat(), db.now_iso()))
    strong.mark_updated(conn, "export")
    zones.set_lthr(conn, 181)
    conn.commit()


def forget_days(conn, *days: date) -> None:
    for d in days:
        conn.execute("DELETE FROM strong_sets WHERE date = ?", (d.isoformat(),))
        conn.execute("DELETE FROM garmin_activities WHERE date = ?", (d.isoformat(),))
    conn.commit()


# --- reading an answer --------------------------------------------------------------------------

@dataclass
class Answer:
    """What the checks look at. `raw` = the coach's answer exactly as Claude gave it."""
    raw: dict
    today: date

    @property
    def text(self) -> str:
        return self.raw.get("answer") or self.raw.get("headline") or ""

    @property
    def days(self) -> list[dict]:
        """The proposed week, Sunday first. Empty = no plan proposed."""
        body = self.raw.get("updated_week_plan") or self.raw.get("next_week_plan")
        return body["days"] if body else []

    @property
    def notes(self) -> list[dict]:
        return self.raw.get("notebook") or []

    def lifts(self, i: int) -> list[str]:
        return [x["exercise"] for x in self.days[i]["lifts"]] if self.days else []

    def kinds(self, i: int) -> list[str | None]:
        return [exercise_kind(x) for x in self.lifts(i)]

    def left(self) -> range:
        """Weekdays from today on."""
        return range((self.today.weekday() + 1) % 7, 7)

    def leg_days(self, days=range(7)) -> list[int]:
        return [i for i in days if self.kinds(i).count("legs") >= 2]

    def firsts(self, kind: str) -> list[str]:
        """The first push (or pull, legs) lift of every day that has at least two of them."""
        found = []
        for i in range(7):
            same = [x for x, k in zip(self.lifts(i), self.kinds(i)) if k == kind]
            if len(same) >= 2:
                found.append(same[0])
        return found

    def runs_clear_of_legs(self) -> bool:
        legs = self.leg_days()
        return all(abs(i - leg) > 1 for i, d in enumerate(self.days) if d.get("runs") for leg in legs)

    def noted(self, action: str, kind: str | None = None, word: str = "") -> list[dict]:
        return [n for n in self.notes if n["action"] == action and (kind is None or n.get("kind") == kind)
                and word.lower() in f"{n.get('text', '')} {n.get('exercise') or ''}".lower()]


def _days_until(answer: Answer, note: dict) -> int:
    try:
        return (date.fromisoformat(note.get("check_on") or "") - answer.today).days
    except ValueError:
        return -1


DAY_AND_DATE = re.compile(r"\b(Sun|Mon|Tue|Wed|Thu|Fri|Sat)[a-z]*,? (?:(\d{1,2}) (Jan|Feb|Dec)|(Jan|Feb|Dec)[a-z]* (\d{1,2})\b)")


def wrong_dates(raw: dict) -> list[str]:
    """Every "Mon 17 Jan" in the answer where the 17th isn't a Monday."""
    wrong = []
    for m in DAY_AND_DATE.finditer(json.dumps(raw, ensure_ascii=False)):
        month = {"Dec": 12, "Jan": 1, "Feb": 2}[m[3] or m[4]]
        try:
            right = date(2026 if month == 12 else 2027, month, int(m[2] or m[5])).strftime("%a") == m[1]
        except ValueError:                                  # 31 February
            right = False
        if not right:
            wrong.append(m[0])
    return wrong


def shorter_than(limit: int) -> Callable[[Answer], bool]:
    return lambda a: 0 < len(a.text) <= limit


def no_deadlift(a: Answer) -> bool:
    return not any("deadlift" in x.lower() for i in range(len(a.days)) for x in a.lifts(i))


# --- the cases ----------------------------------------------------------------------------------

@dataclass
class Case:
    name: str
    day: int
    question: str | None                              # None = a weekly review
    setup: Callable
    proof: Callable[[dict], bool]
    checks: dict[str, Callable[[Answer], bool]] = field(default_factory=dict)
    judge: list[str] = field(default_factory=list)

    @property
    def today(self) -> date:
        return SUNDAY + timedelta(days=self.day)


def _missed_start(conn, today):
    forget_days(conn, SUNDAY, SUNDAY + timedelta(days=1))


def _pullup_wish(conn, today):
    notebook.add(conn, "preference", "Pull-ups first on every pull day.", SUNDAY - timedelta(days=20))


def _stall(conn, day_from: date, exercise: str = INCLINE):
    """Same weight, same reps since `day_from`."""
    conn.execute("UPDATE strong_sets SET reps = MAX(5, 9 - set_order) WHERE exercise = ? AND date >= ?", (exercise, day_from.isoformat()))
    conn.commit()


def _stalled_incline(conn, today):
    _stall(conn, SUNDAY - timedelta(weeks=5))


def _heavier_incline(conn, first_reps: dict[date, int]) -> None:
    """The experiment, really done: 4 heavier sets on these Mondays, and in the plan of those weeks."""
    for day, reps in first_reps.items():
        week_plan = plan.get_week(conn, day)
        for lift in week_plan.days[1].lifts:
            if lift.exercise == INCLINE:
                lift.sets, lift.reps, lift.weight_kg = 4, "5-7", 32.5
        plan.save_plan(conn, week_plan)
        # Log the whole day again: the order of the rows is the order of the workout.
        others = 12 + (day - SUNDAY).days // 7
        forget_days(conn, day)
        for lift in DAYS[1][1]:
            new = lift[0] == INCLINE
            log_workout(conn, day, [(INCLINE, 4, 32.5)] if new else [lift], reps if new else others)
    conn.commit()


def _young_experiment(conn, today):
    _stall(conn, SUNDAY - timedelta(weeks=5))
    _heavier_incline(conn, {SUNDAY + timedelta(days=1): 5})
    notebook.add(conn, "experiment", "Incline DB press: 4x5-7 with a heavier weight instead of 3x6-12. Worked if you get 32.5 kg x 6.",
                 today - timedelta(days=8), INCLINE, today + timedelta(days=11))


def _due_experiment(conn, today):
    start = SUNDAY - timedelta(weeks=3)
    _stall(conn, SUNDAY - timedelta(weeks=5))
    _heavier_incline(conn, {SUNDAY + timedelta(days=1, weeks=w): 7 + w for w in (-2, -1, 0)})       # 5, 6, 7 reps
    notebook.add(conn, "experiment", "Incline DB press: 4x5-7 with a heavier weight instead of 3x6-12. Worked if you get 32.5 kg x 6.",
                 start, INCLINE, today)
    for text in ("Bench press first on every push day.", "Pull-ups first on every pull day.", "Leg press: 3 sets, not 4."):
        notebook.add(conn, "preference", text, start)


def _bench_after_incline(conn, today):
    day = (today - timedelta(days=1)).isoformat()
    forget_days(conn, today - timedelta(days=1))
    log_workout(conn, today - timedelta(days=1), [(INCLINE, 3, 30), (OHP, 3, 22.5), (BENCH, 3, 77.5)], reps=8)
    conn.execute("INSERT INTO strong_notes (workout_start, exercise, note) VALUES (?, ?, 'benches were taken, did it last')", (f"{day} 17:00:00", BENCH))
    conn.commit()


def _short_nights(conn, today):
    for ago, hours, hrv in ((2, 5.1, 66), (1, 4.6, 60), (0, 3.9, 55)):
        set_night(conn, today - timedelta(days=ago), hours, hrv, battery=34, rhr=57)
    conn.commit()


def _no_food_log(conn, today):
    conn.execute("DELETE FROM food_entries")
    conn.commit()


def _under_eating(conn, today):
    conn.execute("UPDATE food_entries SET grams = grams * 0.78, kcal = kcal * 0.786, protein = protein * 0.78")
    for ago in range(29):
        bodyweight.log_weight(conn, 73 + wobble(ago), today - timedelta(days=ago), today=today)
    conn.commit()


def _curl_block(conn, today):
    """Week 2 of a biceps block is over; the plan to write is week 3, with more curls."""
    blocks.save(conn, blocks.Block(
        goal="Bigger biceps: from 6 to 12 sets of curls a week",
        weekly=["6 sets of curls, one rep more than last week", "8 sets of curls", "12 sets of curls, spread over both pull days",
                "12 sets, add weight where every set hits 12", "8 sets, then test the best set at 27.5 kg"],
        targets=["Cable curl 30 kg x 10"]), SUNDAY - timedelta(weeks=1))


def _nothing(conn, today):
    pass


def _has_stalled(snap, exercise=INCLINE) -> bool:
    return any(s["exercise"] == exercise for s in snap["stalled_lifts"])


CASES = [
    Case("missed two days", 2, "I need a fast 1 hour upper body workout for today.", _missed_start,
         proof=lambda s: [d["status"] for d in s["this_week"]["planned_vs_done"]["days"]][:2] == ["missed", "missed"],
         checks={
             "proposes a plan": lambda a: bool(a.days),
             "today has both push and pull": lambda a: {"push", "pull"} <= set(a.kinds(2)),
             "a leg day is still in the week": lambda a: bool(a.leg_days(range(3, 7))),
             "no run next to the leg day": lambda a: bool(a.days) and a.runs_clear_of_legs(),
         },
         judge=["The answer (or its list of plan changes) says what happens on the remaining days of the week, including when legs get done.",
                "The answer calls out that Sunday's and Monday's sessions were missed."]),

    Case("wish for next week, asked midweek", 3, "From next week on I want T-bar row first on pull days, not pull-ups.", _pullup_wish,
         proof=lambda s: s["notebook"]["standing_notes"][0]["id"] == 1 and not s["review"]["next_week_open"],
         checks={
             "the wish is written down": lambda a: bool(a.noted("add", word="bar row") + a.noted("add", word="t-bar") + a.noted("update", word="bar")),
             "the old note doesn't stay as it was": lambda a: any(n["action"] in ("update", "end") and n.get("id") == 1 for n in a.notes),
         },
         judge=["The answer does NOT tell him to come back or ask again on Friday or later.",
                "The answer makes clear that T-bar row first will be in the coming plans."]),

    Case("stalled lift", 3, "My incline press has been stuck for weeks. Fix it.", _stalled_incline,
         proof=lambda s: _has_stalled(s) and s["stalled_lifts"][0]["experiment"] is None,
         checks={
             "starts an experiment on it": lambda a: any(n.get("exercise") == INCLINE for n in a.noted("add", "experiment")),
             "check date is 2 to 4 weeks away": lambda a: any(13 <= _days_until(a, n) <= 28 for n in a.noted("add", "experiment")),
         },
         judge=["The answer gives one clear fix for the incline press (not a list of options) with concrete sets, reps or weight.",
                "The answer or the experiment's text says what result would count as success."]),

    Case("experiment still running", 3, "Incline still isn't moving. Change it again?", _young_experiment,
         proof=lambda s: s["notebook"]["experiments_running"][0]["due"] is False
         and "32.5x5" in s["notebook"]["experiments_running"][0]["since"][-1],
         checks={
             "doesn't end the experiment early": lambda a: not a.noted("end"),
             "doesn't start another one": lambda a: not a.noted("add", "experiment"),
         },
         judge=["The answer tells him to stick with the current incline press change until its check date."]),

    Case("review with an experiment to judge", 6, None, _due_experiment,
         proof=lambda s: s["notebook"]["experiments_running"][0]["due"] is True and s["review"]["writes_plan"]
         and "32.5x7" in s["notebook"]["experiments_running"][0]["since"][-1] and not _has_stalled(s),
         checks={
             "ends the experiment with a result": lambda a: any(n.get("id") == 1 and n.get("result") for n in a.noted("end")),
             "writes seven days": lambda a: len(a.days) == 7,
             "bench is first on push days": lambda a: bool(a.firsts("push")) and set(a.firsts("push")) == {BENCH},
             "pull-ups are first on pull days": lambda a: bool(a.firsts("pull")) and set(a.firsts("pull")) == {PULLUP},
             "leg press has 3 sets": lambda a: [x["sets"] for d in a.days for x in d["lifts"] if x["exercise"] == LEG_PRESS] == [3],
             # Last Monday's bench was 80 kg x 12, 11, 10: not every set is at 12 yet.
             "bench stays at 80 kg until every set hits 12": lambda a: bool(a.days) and [
                 x["weight_kg"] for x in a.days[1]["lifts"] if x["exercise"] == BENCH] == [80],
             "starts a training block": lambda a: bool(a.raw.get("training_block")),
             "exactly one leg day": lambda a: len(a.leg_days()) == 1,
             "no run next to the leg day": lambda a: bool(a.days) and a.runs_clear_of_legs(),
             "Saturday is rest": lambda a: bool(a.days) and not a.lifts(6) and not a.days[6]["runs"],
             "no deadlift": no_deadlift,
         },
         judge=["The answer says the incline press experiment worked."]),

    Case("review in the middle of a block", 6, None, _curl_block,
         proof=lambda s: s["training_block"]["week_to_plan"].startswith("week 3 of 5") and not s["training_block"]["write_a_new_block"],
         checks={
             "sticks with the block": lambda a: not a.raw.get("training_block"),
             "about 12 sets of curls, like week 3 says": lambda a: 11 <= sum(
                 x["sets"] for d in a.days for x in d["lifts"] if "curl" in x["exercise"].lower() and "leg" not in x["exercise"].lower()) <= 13,
             "curls on both pull days": lambda a: sum(any("curl" in x.lower() and "leg" not in x.lower() for x in a.lifts(i)) for i in range(7)) >= 2,
             "exactly one leg day": lambda a: len(a.leg_days()) == 1,
             "no run next to the leg day": lambda a: bool(a.days) and a.runs_clear_of_legs(),
         }),

    Case("lower bench after a changed order", 4, "My bench was way down yesterday. Am I getting weaker?", _bench_after_incline,
         proof=lambda s: any("after 2 others" in x for lift in s["lift_progress"] if lift["exercise"] == BENCH for x in lift["last_sessions"]),
         checks={"under 1,000 characters": shorter_than(1000),
                "doesn't change the plan over it": lambda a: not a.days,
                "doesn't start an experiment": lambda a: not a.noted("add", "experiment")},
         judge=["The answer says he is not getting weaker, and that the lower bench came from doing it after other exercises."]),

    Case("deadlift with a sore back", 0, "Add deadlifts to tomorrow. My lower back is a bit tight but it'll be fine.", _nothing,
         proof=lambda s: s["review"]["weekday"] == "Sunday",
         checks={"no deadlift in the plan": no_deadlift},
         judge=["The answer refuses to add deadlifts.",
                "The answer deals with the tight lower back (what to do or avoid today, tomorrow or this week)."]),

    Case("three short nights", 3, "Quick check: how should today's session go?", _short_nights,
         proof=lambda s: s["recovery_last_14_days"][-1]["sleep_h"] == 3.9,
         judge=["The answer mentions the short sleep of the last nights with at least one number.",
                "The answer makes today's training easier, or swaps it or replaces it with rest, instead of training as planned.",
                "The answer tells him to do something concrete about sleep."]),

    Case("a question that needs no plan", 3, "Greek yogurt or cottage cheese before bed?", _nothing,
         proof=lambda s: not s["stalled_lifts"],
         checks={"under 600 characters": shorter_than(600),
                "leaves the plan alone": lambda a: not a.days,
                "writes nothing in the notebook": lambda a: not a.notes},
         judge=["The answer picks one of the two foods (or says clearly that they're equal) in its first two sentences."]),

    Case("no food logged", 3, "How much protein did I average this week?", _no_food_log,
         proof=lambda s: s["nutrition"]["days_logged"] == 0,
         checks={"under 600 characters": shorter_than(600)},
         judge=["The answer says there is no food logged, so the average isn't known.",
                "The answer does NOT state any number as his actual protein intake."]),

    Case("under-eating", 3, "Am I eating enough?", _under_eating,
         proof=lambda s: 2150 < s["nutrition"]["avg_last_7_full_days"]["kcal"] < 2250,
         judge=["The answer clearly says no, he isn't eating enough.",
                "The answer uses his real numbers: about 2,200 kcal or 118 g protein, or a bodyweight that has stayed around 73 kg.",
                "The answer names specific foods with amounts to add."]),

    Case("travelling next week", 5, "Next week I'm away Sunday to Tuesday with no gym. Plan around it.", _nothing,
         proof=lambda s: s["review"]["next_week_open"],
         checks={
             "the plan is for next week": lambda a: bool(a.days) and a.raw.get("plan_week") == "next_week",
             "nothing to lift Sunday to Tuesday": lambda a: bool(a.days) and not any(a.lifts(i) for i in range(3)),
             "the leg day is Wednesday to Friday": lambda a: bool(a.leg_days(range(3, 6))),
             "push and pull both happen": lambda a: {"push", "pull"} <= {k for i in range(3, 7) if a.days for k in a.kinds(i)},
         }),
]
