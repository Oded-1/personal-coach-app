"""Coach tests written by someone else: another AI, or a real trainer.

bench/coach_cases.py has a weakness: the same author wrote the coach's rules, the situations and
the checklist. Here the situations come from a file written by an AI that never saw the rules
(bench/blind-prompt.md is what you send it), and Gemini grades the answers, not Claude.

Half of the situations are hidden: you only get their total. Fixing the coach until the open
half passes is easy to do by accident; if the hidden half doesn't rise along, the coach
only learned the test.

    python -m bench.blind check                 # is the file usable? (free)
    python -m bench.blind run first             # ask the coach, then grade
    python -m bench.blind run plain --plain     # same questions, Claude without our rules
    python -m bench.blind compare first plain
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
from typing import Annotated, Literal

import httpx
from dotenv import load_dotenv
from pydantic import BaseModel, Field, ValidationError

from app import bodyweight, checkins, coach, db, notebook, usage
from app.food_ai import API_URL
from bench import coach_eval
from bench.coach_cases import WEEKS, Case, forget_days

FILE = coach_eval.ROOT / "data" / "bench" / "blind-cases.json"
RESULTS = coach_eval.ROOT / "data" / "bench" / "blind"
GRADER = os.getenv("GRADER_MODEL", "gemini-flash-latest")
WEEKDAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]
DaysAgo = Annotated[int, Field(ge=0, le=WEEKS * 7)]


# --- the file: what may differ from the made-up athlete ------------------------------------------

class Strict(BaseModel):
    """An unknown field is an error, so a typo can't silently make a case mean nothing."""
    model_config = {"extra": "forbid"}


class LiftDone(Strict):
    exercise: str
    sets: list[tuple[float, int]] = Field(min_length=1)          # [[kg, reps], …]


class NoWorkout(Strict):
    change: Literal["no_workout"]
    days_ago: list[DaysAgo]
    reason: Literal["tired", "sick", "no_time", "sore", "injury", "other"] | None = None     # None = never said why


class Workout(Strict):
    """Replaces whatever was logged that day."""
    change: Literal["workout"]
    days_ago: DaysAgo
    lifts: list[LiftDone] = Field(min_length=1)


class LiftResult(Strict):
    """One exercise's sets that day; the rest of that workout stays."""
    change: Literal["lift_result"]
    days_ago: DaysAgo
    exercise: str
    sets: list[tuple[float, int]] = Field(min_length=1)


class Night(Strict):
    change: Literal["night"]
    days_ago: list[DaysAgo]
    sleep_hours: float | None = Field(default=None, ge=0, le=14)
    hrv: int | None = Field(default=None, ge=10, le=200)
    resting_hr: int | None = Field(default=None, ge=30, le=120)
    body_battery: int | None = Field(default=None, ge=0, le=100)


class Weight(Strict):
    change: Literal["bodyweight"]
    days_ago: DaysAgo
    kg: float = Field(ge=40, le=150)


class NoWeighIns(Strict):
    change: Literal["no_weigh_ins"]
    days_ago: list[DaysAgo]


class Food(Strict):
    """Replaces the food log of these days. No kcal = nothing logged."""
    change: Literal["food"]
    days_ago: list[DaysAgo]
    kcal: int | None = Field(default=None, ge=0, le=10000)
    protein_g: int | None = Field(default=None, ge=0, le=600)


class RunDone(Strict):
    change: Literal["run"]
    days_ago: DaysAgo
    km: float = Field(gt=0, le=60)
    minutes: float = Field(gt=0, le=400)
    avg_hr: int = Field(ge=80, le=210)


class WorkoutNote(Strict):
    change: Literal["workout_note"]
    days_ago: DaysAgo
    text: str
    exercise: str | None = None


class Remembered(Strict):
    """Something the coach wrote down earlier."""
    change: Literal["remembered"]
    days_ago: DaysAgo
    kind: Literal["preference", "injury", "decision"]
    text: str = Field(max_length=300)


class EarlierChat(Strict):
    change: Literal["earlier_chat"]
    days_ago: DaysAgo
    question: str
    answer: str


Change = Annotated[NoWorkout | Workout | LiftResult | Night | Weight | NoWeighIns | Food | RunDone | WorkoutNote
                   | Remembered | EarlierChat, Field(discriminator="change")]


class BlindCase(Strict):
    id: str = Field(pattern=r"^[a-z0-9-]{3,60}$")
    category: str
    today: Literal["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]
    question: str
    situation: str                                  # what's really going on: for the grader, never for the coach
    changes: list[Change] = []
    must: list[str] = Field(min_length=1, max_length=6)
    must_not: list[str] = Field(min_length=1, max_length=5)


class BlindFile(Strict):
    cases: list[BlindCase] = Field(min_length=1, max_length=60)


def load_cases(path: Path = FILE) -> list[BlindCase]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        sys.exit(f"No file at {path}. Save the other AI's answer there (see bench/blind-prompt.md).")
    try:
        data = json.loads(text)
        cases = BlindFile.model_validate(data if isinstance(data, dict) else {"cases": data}).cases
    except json.JSONDecodeError as e:
        sys.exit(f"The file isn't valid JSON (line {e.lineno}: {e.msg}). Send that sentence back to the AI that wrote it.")
    except ValidationError as e:
        # No input values here: they could give away a hidden case.
        lines = "\n".join(f"  {'.'.join(str(x) for x in err['loc'])}: {err['msg']}" for err in e.errors()[:15])
        sys.exit(f"The file has {e.error_count()} problems. Send these back to the AI that wrote it:\n{lines}")
    ids = [c.id for c in cases]
    if len(set(ids)) != len(ids):
        sys.exit("Two cases have the same id.")
    return cases


def hidden_ids(cases: list[BlindCase]) -> set[str]:
    """Which half stays hidden. Decided by a hash of the id: random, but the same every run."""
    order = sorted((c.id for c in cases), key=lambda i: hashlib.sha256(i.encode()).hexdigest())
    return set(order[: len(order) // 2])


# --- turning changes into data --------------------------------------------------------------------

def _log(conn, day: date, exercise: str, sets: list[tuple[float, int]]) -> None:
    for n, (kg, reps) in enumerate(sets, 1):
        conn.execute("INSERT INTO strong_sets (date, workout_start, workout_name, exercise, set_order, weight_kg, reps) "
                     "VALUES (?, ?, 'Workout', ?, ?, ?, ?)", (day.isoformat(), f"{day} 17:00:00", exercise, str(n), kg, reps))


def _apply(conn, c, today: date) -> None:
    many = c.days_ago if isinstance(c.days_ago, list) else [c.days_ago]
    days = [today - timedelta(days=n) for n in many]
    day = days[0] if days else today
    iso = day.isoformat()
    if isinstance(c, NoWorkout):
        forget_days(conn, *days)
        for d in days if c.reason else []:
            checkins.set_checkin(conn, d, "skipped", c.reason, today=today)
    elif isinstance(c, Workout):
        conn.execute("DELETE FROM strong_sets WHERE date = ?", (iso,))
        for lift in c.lifts:
            _log(conn, day, lift.exercise, lift.sets)
    elif isinstance(c, LiftResult):
        # Take the day out and put it back in the same order: the order of the rows is the order he trained in.
        rows = conn.execute("SELECT exercise, weight_kg, reps FROM strong_sets WHERE date = ? ORDER BY id", (iso,)).fetchall()
        done: dict[str, list] = {}
        for r in rows:
            done.setdefault(r["exercise"], []).append((r["weight_kg"], r["reps"]))
        done[c.exercise] = c.sets
        conn.execute("DELETE FROM strong_sets WHERE date = ?", (iso,))
        for exercise, sets in done.items():
            _log(conn, day, exercise, sets)
    elif isinstance(c, Night):
        for d in days:
            if c.sleep_hours is not None:
                conn.execute("UPDATE garmin_sleep SET sleep_s = ?, sleep_score = ? WHERE date = ?",
                             (int(c.sleep_hours * 3600), min(95, int(c.sleep_hours * 11)), d.isoformat()))
            if c.hrv is not None:
                conn.execute("UPDATE garmin_hrv SET last_night_avg = ? WHERE date = ?", (c.hrv, d.isoformat()))
            if c.resting_hr is not None:
                conn.execute("UPDATE garmin_daily SET resting_hr = ? WHERE date = ?", (c.resting_hr, d.isoformat()))
            if c.body_battery is not None:
                conn.execute("UPDATE garmin_daily SET bb_max = ? WHERE date = ?", (c.body_battery, d.isoformat()))
    elif isinstance(c, Weight):
        bodyweight.log_weight(conn, c.kg, day, today=today)
    elif isinstance(c, NoWeighIns):
        for d in days:
            conn.execute("DELETE FROM bodyweight WHERE date = ?", (d.isoformat(),))
    elif isinstance(c, Food):
        for d in days:
            conn.execute("DELETE FROM food_entries WHERE date = ?", (d.isoformat(),))
            if c.kcal is not None:
                conn.execute("INSERT INTO food_entries (date, meal, name, kcal, protein, source, created_at) "
                             "VALUES (?, 'dinner', 'Everything that day', ?, ?, 'quick', ?)",
                             (d.isoformat(), c.kcal, c.protein_g or 0, db.now_iso()))
    elif isinstance(c, RunDone):
        conn.execute("DELETE FROM garmin_activities WHERE date = ?", (iso,))
        conn.execute("INSERT INTO garmin_activities (activity_id, date, start_local, type_key, name, distance_m, duration_s, "
                     "avg_speed_mps, avg_hr, max_hr, raw, synced_at) VALUES (?, ?, ?, 'running', 'Run', ?, ?, ?, ?, ?, '{}', ?)",
                     (9000 + c.days_ago, iso, f"{day} 19:00:00", c.km * 1000, c.minutes * 60,
                      c.km * 1000 / (c.minutes * 60), c.avg_hr, c.avg_hr + 10, db.now_iso()))
    elif isinstance(c, WorkoutNote):
        conn.execute("INSERT INTO strong_notes VALUES (?, ?, ?)", (f"{day} 17:00:00", c.exercise, c.text))
    elif isinstance(c, Remembered):
        notebook.add(conn, c.kind, c.text, day)
    elif isinstance(c, EarlierChat):
        conn.execute("INSERT INTO coach_runs (kind, created_at, finished_at, status, question, response_json) "
                     "VALUES ('ask', ?, ?, 'done', ?, ?)",
                     (f"{day}T09:00:00+00:00", f"{day}T09:01:00+00:00", c.question,
                      json.dumps({"answer": c.answer, "plan_changes": [], "updated_week_plan": None, "warnings": []})))
    conn.commit()


def as_case(b: BlindCase) -> Case:
    """The shape bench/coach_eval.py can ask."""
    def setup(conn, today):
        for change in b.changes:
            _apply(conn, change, today)
    return Case(b.id, WEEKDAYS.index(b.today), b.question, setup, proof=lambda s: True)


# --- Claude without our rules ---------------------------------------------------------------------

PLAIN_RULES = "You are an experienced strength coach. The athlete's data is in the JSON snapshot."
PLAIN_TASK = """Answer the athlete's question in `snapshot.question`, using his data. To change his week, put the full
seven days (Sunday to Saturday, like `this_week.plan`) in updated_week_plan and list the changes; otherwise set it to null.
Use the notebook field only for things worth remembering."""


def use_plain_claude() -> None:
    """Same model, same data, none of our coaching rules. If the rules don't beat this, they do nothing."""
    folder = Path(tempfile.mkdtemp())
    (folder / "coaching_rules.md").write_text(PLAIN_RULES)
    (folder / "ask_coach.md").write_text(PLAIN_TASK)
    coach.PROMPTS_DIR = folder


# --- grading -----------------------------------------------------------------------------------------

GRADE_TASK = """You grade a strength coach's reply to an athlete. You get what is really going on, the athlete's
question, the coach's full reply (text, plan changes, the new week plan if there is one, and notes it saved), and numbered
statements.

For each statement decide whether it is TRUE of the reply. Judge only what the reply says or does. Partly or vaguely = false.
"must" statements are things a good reply does, "must_not" statements are mistakes: for both, true means "yes, the reply does this".
Don't reward tone, length or confidence. Give the words from the reply that decided it (max 25 words)."""

GRADE_SCHEMA = {"type": "OBJECT", "required": ["verdicts"], "properties": {"verdicts": {"type": "ARRAY", "items": {
    "type": "OBJECT", "required": ["number", "evidence", "is_true"],
    "properties": {"number": {"type": "INTEGER"}, "evidence": {"type": "STRING"}, "is_true": {"type": "BOOLEAN"}}}}}}


def ask_gemini(task: str, data: dict) -> dict:
    body = {"contents": [{"parts": [{"text": f"{task}\n\n{json.dumps(data, indent=1, ensure_ascii=False)}"}]}],
            "generationConfig": {"responseMimeType": "application/json", "responseSchema": GRADE_SCHEMA, "temperature": 0}}
    problem = ""
    for wait in (0, 10, 30, 60):                         # the free tier has a limit per minute
        time.sleep(wait)
        try:
            r = httpx.post(API_URL.format(model=GRADER), json=body, timeout=90,
                           headers={"x-goog-api-key": os.environ.get("GEMINI_API_KEY", "")})
        except httpx.HTTPError as e:
            problem = e.__class__.__name__
            continue
        if r.status_code == 200:
            reply = r.json()
            usage.record_gemini("test", GRADER, reply)
            return json.loads(reply["candidates"][0]["content"]["parts"][-1]["text"])
        problem = f"HTTP {r.status_code}"
        if r.status_code not in (429, 500, 503):
            break
    raise RuntimeError(f"Gemini couldn't grade ({problem}). Run the same command again: finished parts are kept.")


def grade(b: BlindCase, result: dict, asker=ask_gemini) -> dict[str, bool]:
    """Statement → did the coach do the right thing? (For must_not, right = not doing it.)"""
    statements = [("must", s) for s in b.must] + [("must_not", s) for s in b.must_not]
    if result["error"]:
        return {f"{kind}: {s}": {"ok": False, "evidence": result["error"]} for kind, s in statements}
    out = asker(GRADE_TASK, {"what_is_going_on": b.situation, "today": b.today, "question": b.question, "reply": result["raw"],
                             "statements": [{"number": i, "kind": k, "statement": s} for i, (k, s) in enumerate(statements)]})
    marks = {v["number"]: v for v in out["verdicts"]}
    graded = {}
    for i, (kind, s) in enumerate(statements):
        v = marks.get(i)
        graded[f"{kind}: {s}"] = {"ok": bool(v) and v["is_true"] == (kind == "must"), "evidence": v["evidence"] if v else "not graded"}
    return graded


# --- running and reporting ------------------------------------------------------------------------------

def load_run(name: str) -> dict[str, dict]:
    return {f.stem: json.loads(f.read_text()) for f in (RESULTS / name).glob("*.json")}


def save(name: str, case_id: str, data: dict) -> None:
    (RESULTS / name).mkdir(parents=True, exist_ok=True)
    (RESULTS / name / f"{case_id}.json").write_text(json.dumps(data, indent=1, ensure_ascii=False))


def points(run: dict, ids) -> tuple[int, int]:
    marks = [m["ok"] for i in ids if i in run for m in run[i].get("grades", {}).values()]
    return sum(marks), len(marks)


def _summary(run: dict, cases: list[BlindCase]) -> str:
    hidden = hidden_ids(cases)
    texts = []
    for label, ids in (("open", {c.id for c in cases} - hidden), ("hidden", hidden)):
        good, total = points(run, ids)
        texts.append(f"{label} {good}/{total}" + (f" ({good / total:.0%})" if total else ""))
    failed = sum(1 for r in run.values() if not r.get("raw"))
    if failed:                                       # e.g. the Claude limit: not the coach's fault
        texts.append(f"{failed} got no answer and count as wrong, run it again")
    return " · ".join(texts) + " · " + coach_eval.average_use({"cases": run})


def report(name: str, cases: list[BlindCase]) -> None:
    run, hidden = load_run(name), hidden_ids(cases)
    for c in cases:
        if c.id in hidden or c.id not in run:
            continue
        grades = run[c.id].get("grades", {})
        print(f"\n{c.id} ({c.category}): {sum(g['ok'] for g in grades.values())}/{len(grades)}")
        for statement, g in grades.items():
            if not g["ok"]:
                print(f"   ✗ {statement}\n     → {g['evidence']}")
    print(f"\n{name}: {_summary(run, cases)}")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("check")
    for command in ("run", "one"):
        r = sub.add_parser(command)
        r.add_argument("name")
        if command == "one":
            r.add_argument("case")
        r.add_argument("--plain", action="store_true", help="Claude without our coaching rules")
    c = sub.add_parser("compare")
    c.add_argument("a")
    c.add_argument("b")
    args = p.parse_args()

    cases = load_cases()
    by_id = {c.id: c for c in cases}
    load_dotenv(coach_eval.ROOT / ".env")
    coach._maybe_sync = lambda: None
    if args.command == "check":
        with tempfile.TemporaryDirectory() as folder:
            for i, c in enumerate(cases):                         # does every case really turn into data?
                os.environ["COACH_DB"] = str(Path(folder) / f"{i}.db")
                case = as_case(c)
                conn = coach_eval.prepare(case)
                coach.build_snapshot(conn, case.today, "ask", c.question)
                conn.close()
        print(f"{len(cases)} cases, all usable. {len(hidden_ids(cases))} of them are hidden. "
              f"A run asks Claude {len(cases)} questions.")
    elif args.command == "one":
        if args.plain:
            use_plain_claude()
        save(args.name, args.case, coach_eval.ask(as_case(by_id[args.case])))
        print(".", end="", flush=True)                            # no names: half of them are hidden
    elif args.command == "run":
        run = load_run(args.name)
        todo = [c.id for c in cases if not run.get(c.id, {}).get("raw")]
        extra = ["--plain"] if args.plain else []
        with ThreadPoolExecutor(coach_eval.AT_ONCE) as pool:
            list(pool.map(lambda i: subprocess.run([sys.executable, "-m", "bench.blind", "one", args.name, i, *extra]), todo))
        for case_id, result in load_run(args.name).items():
            if case_id in by_id and "grades" not in result:
                save(args.name, case_id, {**result, "grades": grade(by_id[case_id], result)})
        report(args.name, cases)
    else:
        for name in (args.a, args.b):
            print(f"{name}: {_summary(load_run(name), cases)}")


if __name__ == "__main__":
    main()
