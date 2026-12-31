"""Test set for the coach: does a change to the prompts make it better or worse?

Each case (bench/coach_cases.py) builds a throwaway database with a made-up athlete, asks the
real coach a question through the same code the app uses, and goes through a checklist. Code
checks what code can check. One extra Claude call at the end reads all the answers and marks
the rest true or false.

A full run is 13 Claude calls on your own plan, so it only runs when you start it. Two cases run
at a time, each in its own process with its own database (more would be too much for the small
server). Every answer is saved right away: running the same name again skips what's done.

Usage:
  python -m bench.coach_eval run before          # name the run; then change the prompts…
  python -m bench.coach_eval run after           # …and run it again
  python -m bench.coach_eval compare before after
  python -m bench.coach_eval run try --only "stalled lift"
  python -m bench.coach_eval show before         # the answers, in full
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from dotenv import load_dotenv

from app import coach, db, usage
from bench.coach_cases import CASES, Answer, Case, perfect_athlete, wrong_dates

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "data" / "bench" / "coach"            # one folder per run, one file per case
AT_ONCE = 2

JUDGE_TASK = """You check a strength coach's answers against a checklist. The snapshot has, for each
situation: the athlete's question, the coach's full answer, and statements about that answer.

Mark a statement true only if the answer really does what it says. If it does so only partly or
vaguely, mark it false. Judge what's written, not whether you'd have advised the same. Return one
verdict per statement, with the id you were given and the words from the answer that decided it
(max 25 words)."""

JUDGE_SCHEMA = {
    "type": "object", "required": ["verdicts"],
    "properties": {"verdicts": {"type": "array", "items": {
        "type": "object", "required": ["id", "evidence", "true"],
        "properties": {"id": {"type": "string"}, "evidence": {"type": "string"}, "true": {"type": "boolean"}}}}},
}


# --- one case -------------------------------------------------------------------------------------

def prepare(case: Case):
    """A fresh database with the made-up athlete and this case's problem. Uses COACH_DB."""
    conn = db.connect()
    perfect_athlete(conn, case.today)
    case.setup(conn, case.today)
    return conn


def ask(case: Case, runner=None) -> dict:
    """Run one case through the app's own coach code. Returns Claude's raw answer."""
    seen = {}

    def spy(task, snapshot, schema, timeout):
        # The case plays in January 2027, but sync times come from the real clock. Make them fit.
        snapshot["data_freshness"].update(garmin_last_sync=f"{case.today}T07:00:00+00:00", hours_since_garmin_sync=0.5,
                                          strong_last_import=f"{case.today}T07:00:00+00:00", days_since_strong_import=0)
        # Keep the raw answer: the app stores only parts of it.
        seen["raw"] = (runner or coach.run_claude)(task, snapshot, schema, timeout)
        return seen["raw"]

    old = os.environ.get("COACH_DB")
    with tempfile.TemporaryDirectory() as folder:
        os.environ["COACH_DB"] = str(Path(folder) / "coach.db")       # never the real database
        try:
            prepare(case).close()
            run_id = coach.start("ask" if case.question else "review", case.question, today=case.today, runner=spy)
            while True:
                time.sleep(0.05 if runner else 1)
                conn = db.connect()
                run = coach.get_run(conn, run_id, case.today)
                conn.close()
                # The lock is let go last, after the thread is done with the database.
                if run["status"] != "running" and not coach._lock.locked():
                    break
            conn = db.connect()
            used = [dict(r) for r in conn.execute("SELECT * FROM ai_usage")]
            conn.close()
        finally:
            if old is None:
                del os.environ["COACH_DB"]
            else:
                os.environ["COACH_DB"] = old
    # That database is gone now, so count the tokens again in the one that stays.
    for u in used:
        usage._save("test", u["model"], (u["input_tokens"], u["cached_tokens"], u["output_tokens"]), u["cost_usd"], u["seconds"])
    return {"raw": seen.get("raw"), "error": run["error"], "usage": used}


def average_use(run: dict) -> str:
    """Tokens and price of the average answer in a run."""
    used = [u for r in run["cases"].values() for u in r.get("usage", [])]
    if not used:
        return "tokens not measured"
    n = len(used)
    return (f"{sum(u['input_tokens'] + u['cached_tokens'] for u in used) / n:,.0f} tokens in, "
            f"{sum(u['output_tokens'] for u in used) / n:,.0f} out, ${sum(u['cost_usd'] or 0 for u in used) / n:.3f} per answer")


def check(case: Case, result: dict) -> dict[str, bool]:
    """The checks code can do. An answer the app rejected fails them all."""
    if result["error"]:
        return {"the app accepts the answer": False, "weekdays match their dates": False, **{name: False for name in case.checks}}
    answer = Answer(result["raw"], case.today)
    return {"the app accepts the answer": True, "weekdays match their dates": not wrong_dates(result["raw"]), **{name: bool(test(answer)) for name, test in case.checks.items()}}


# --- the reader ------------------------------------------------------------------------------------

def readable(raw: dict) -> dict:
    """The answer without the seven-day plan: long, and code already checks it."""
    return {k: v for k, v in raw.items() if k not in ("updated_week_plan", "next_week_plan")}


def judge(results: dict[str, dict], runner=None) -> dict[str, dict]:
    """One Claude call marks every statement of every case. Returns {id: {"true", "evidence"}}."""
    items = [{"situation": c.name, "question": c.question or "(weekly review)", "answer": readable(results[c.name]["raw"]),
              "statements": {f"{c.name} #{i}": s for i, s in enumerate(c.judge)}}
             for c in CASES if c.judge and results.get(c.name, {}).get("raw")]
    if not items:
        return {}
    out = (runner or coach.run_claude)(JUDGE_TASK, {"review": {"kind": "test"}, "situations": items}, JUDGE_SCHEMA, 300)
    return {v["id"]: {"true": v["true"], "evidence": v["evidence"]} for v in out["verdicts"]}


# --- runs on disk -------------------------------------------------------------------------------------

def load(name: str) -> dict:
    files = {f.stem: json.loads(f.read_text()) for f in (RESULTS / name).glob("*.json")}
    return {"verdicts": files.pop("verdicts", {}), "cases": files}


def save(name: str, what: str, data: dict) -> None:
    (RESULTS / name).mkdir(parents=True, exist_ok=True)
    (RESULTS / name / f"{what}.json").write_text(json.dumps(data, indent=1, ensure_ascii=False))


def run_one(name: str, case: Case) -> None:
    start = time.time()
    result = ask(case)
    seconds = round(time.time() - start)
    save(name, case.name, {**result, "seconds": seconds})
    print(f"{case.name}: {result['error'] or 'answered'} ({seconds} s)", flush=True)


def score(run: dict) -> dict[str, dict[str, bool | None]]:
    """Case → check → passed. None = the reader hasn't marked it."""
    out = {}
    for case in CASES:
        result = run["cases"].get(case.name)
        if result:
            marks = dict(check(case, result))
            for i, statement in enumerate(case.judge):
                marks[statement] = False if result["error"] else run["verdicts"].get(f"{case.name} #{i}", {}).get("true")
            out[case.name] = marks
    return out


def report(run: dict) -> None:
    passed = total = 0
    for name, marks in score(run).items():
        good = sum(m is True for m in marks.values())
        passed, total = passed + good, total + len(marks)
        print(f"\n{name}: {good}/{len(marks)}" + (f"  ({run['cases'][name].get('seconds')} s)"))
        if run["cases"][name]["error"]:
            print(f"   error: {run['cases'][name]['error']}")
        for i, (what, ok) in enumerate(marks.items()):
            if ok is not True:
                n = i - (len(marks) - len(next(c for c in CASES if c.name == name).judge))
                why = run["verdicts"].get(f"{name} #{n}", {}).get("evidence") if n >= 0 else None
                print(f"   {'✗' if ok is False else '?'} {what}" + (f"\n     → {why}" if why else ""))
    print(f"\nTotal: {passed}/{total}\nAverage: {average_use(run)}")


def compare(a: str, b: str) -> None:
    old, new = score(load(a)), score(load(b))
    changed = False
    for name in old.keys() & new.keys():
        for what in old[name].keys() & new[name].keys():
            if old[name][what] != new[name][what]:
                changed = True
                print(f"{'better' if new[name][what] else 'WORSE '}  {name}: {what}")
    for label, s in ((a, old), (b, new)):
        marks = [m for case in s.values() for m in case.values()]
        print(f"{label}: {sum(m is True for m in marks)}/{len(marks)} · {average_use(load(label))}")
    print("One check either way can be luck: the same prompt doesn't always give the same answer."
          if changed else "Nothing changed.")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="command", required=True)
    r = sub.add_parser("run")
    r.add_argument("name")
    r.add_argument("--only", action="append", help="just this case (can be repeated)")
    sub.add_parser("show").add_argument("name")
    one = sub.add_parser("one", help="used by run: a single case, in this process")
    one.add_argument("name")
    one.add_argument("case")
    c = sub.add_parser("compare")
    c.add_argument("before")
    c.add_argument("after")
    args = p.parse_args()

    if args.command == "compare":
        return compare(args.before, args.after)
    load_dotenv(ROOT / ".env")
    coach._maybe_sync = lambda: None                   # the athlete is made up: never call Garmin
    if args.command == "one":
        return run_one(args.name, next(c for c in CASES if c.name == args.case))
    run = load(args.name)
    if args.command == "show":
        for name, result in run["cases"].items():
            print(f"\n=== {name}\n{json.dumps(readable(result['raw'] or {}), indent=1, ensure_ascii=False)}")
        return report(run)

    unknown = set(args.only or []) - {c.name for c in CASES}
    if unknown:
        sys.exit(f"No such case: {', '.join(unknown)}. Cases: {', '.join(c.name for c in CASES)}")
    todo = [c.name for c in CASES if (not args.only or c.name in args.only) and not run["cases"].get(c.name, {}).get("raw")]
    with ThreadPoolExecutor(AT_ONCE) as pool:
        list(pool.map(lambda case: subprocess.run([sys.executable, "-m", "bench.coach_eval", "one", args.name, case]), todo))
    run = load(args.name)
    if todo or not run["verdicts"]:
        run["verdicts"] = judge(run["cases"])
        save(args.name, "verdicts", run["verdicts"])
    report(run)


if __name__ == "__main__":
    main()
