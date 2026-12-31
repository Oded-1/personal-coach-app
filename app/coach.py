"""The AI coach: builds a data snapshot, asks Claude (via the `claude -p` CLI on the
Pro plan, no API credits), validates the answer, and stores it.

Flow for every call (weekly review or a question):
  1. Sync Garmin first if the last sync is over 30 minutes old.
  2. Build a snapshot: plan, planned vs done, training log, lift progress, bodyweight,
     recovery, readiness, runs, data freshness, and the coach's own previous answers.
  3. Run `claude -p` with the coaching rules as the system prompt and the task + snapshot
     as input. `--json-schema` makes Claude answer in a fixed shape (structured_output).
  4. Validate the answer with Pydantic. Plans go through the same WeekPlan model as the
     seed plan, plus a hard "no deadlifts" check. A proposed plan is stored, never applied
     until you press Apply.

Calls run in a background thread (a review takes 1-2 minutes); the page polls for the result.
Only one coach call runs at a time.
"""

import json
import os
import shutil
import sqlite3
import subprocess
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from app import (accounts, blocks, bodyweight, chats, checkins, db, devices, exercises, food, garmin, gemini_coach, intervals, notebook, plan, problems, profile,
                 progress, readiness, strong, trends, usage, week, zones)
from app.notebook import NoteUpdate
from app.notify_rules import ends_text

ROOT_DIR = Path(__file__).resolve().parent.parent
PROMPTS_DIR = ROOT_DIR / "prompts"
SYNC_IF_OLDER_THAN = timedelta(minutes=30)
REVIEW_TIMEOUT_S = int(os.getenv("COACH_REVIEW_TIMEOUT", "420"))
ASK_TIMEOUT_S = int(os.getenv("COACH_ASK_TIMEOUT", "240"))
INSTALL_HINT = "Install it: curl -fsSL https://claude.ai/install.sh | bash, then run `claude` once to log in."


class CoachError(Exception):
    """Something went wrong calling the coach. The message is safe to show."""


# --- the answer shapes (what Claude must return) ------------------------------------------

class PlanBody(BaseModel):
    """A week's plan as the coach writes it. The app adds week_start and source."""
    notes: list[str] = []
    days: list[plan.Day] = Field(min_length=7, max_length=7)


class Change(BaseModel):
    change: str
    why: str


class Working(BaseModel):
    answer: Literal["yes", "partly", "no"]
    why: str


class ReviewOut(BaseModel):
    headline: str
    verdict: Literal["on_track", "mixed", "off_track"]
    did_vs_plan: str
    working: Working
    slacking: list[str]
    recovery: str
    food: str
    data_issues: list[str]
    plan_changes: list[Change]
    next_week_plan: PlanBody | None
    focus: list[str] = Field(max_length=3)
    training_block: blocks.Block | None = None            # a new one, only when it's time for it
    last_block_result: str | None = None                  # how the one before it went
    notebook: list[NoteUpdate] = []


class AskOut(BaseModel):
    answer: str
    plan_changes: list[Change]
    updated_week_plan: PlanBody | None
    plan_week: Literal["this_week", "next_week"] = "this_week"     # which week the plan is for
    notebook: list[NoteUpdate] = []                       # what it wants to remember


def json_schema(model: type[BaseModel]) -> dict:
    """The model's JSON Schema with every $ref inlined (one self-contained object)."""
    schema = model.model_json_schema()
    defs = schema.pop("$defs", {})

    def inline(node):
        if isinstance(node, dict):
            if "$ref" in node:
                return inline(defs[node["$ref"].split("/")[-1]])
            return {k: inline(v) for k, v in node.items()}
        if isinstance(node, list):
            return [inline(x) for x in node]
        return node

    # Fields with a default count as optional, and Claude may then skip them. Ask for all of
    # them, so "nothing to remember" is an answer and not something it forgot.
    schema["required"] = list(schema["properties"])
    return inline(schema)


# --- which week a review plans ------------------------------------------------------------------

def review_plan_week(today: date) -> date | None:
    """The Sunday of the week a review run today writes a plan for (None = just a check-in).

    Saturday is review day, but life happens: Friday works too (early), and so does Sunday
    (you missed Saturday). On Sunday the new week has already started, so the plan is for the
    week that begins today, and the week being reviewed is the one that just ended.
    """
    this_sunday = plan.week_start(today)
    days_in = (today - this_sunday).days          # 0 = Sunday … 5 = Friday, 6 = Saturday
    if days_in == 0:
        return this_sunday
    return this_sunday + timedelta(days=7) if days_in >= 5 else None


def next_week_open(today: date) -> bool:
    """Friday and Saturday: a question may change next week's plan too."""
    return (today - plan.week_start(today)).days >= 5


def _plan_waiting(conn: sqlite3.Connection, today: date) -> dict | None:
    """A plan the coach proposed that you haven't applied or dismissed yet."""
    row = conn.execute("SELECT plan_week, plan_json FROM coach_runs WHERE plan_status = 'proposed' AND plan_week >= ? "
                       "ORDER BY id DESC LIMIT 1", (plan.week_start(today).isoformat(),)).fetchone()
    if not row:
        return None
    return {"week_start": row["plan_week"],
            "plan": plan.week_view(plan.WeekPlan.model_validate_json(row["plan_json"]), today)}


# --- data freshness ---------------------------------------------------------------------------

def freshness(conn: sqlite3.Connection, today: date) -> dict:
    """How up to date each data source is, plus plain-English warnings."""
    if accounts.enabled():
        return devices.freshness(conn, today)
    last_sync = conn.execute("SELECT MAX(last_run_at) FROM sync_state").fetchone()[0]
    hours = None
    if last_sync:
        hours = round((datetime.now(timezone.utc) - datetime.fromisoformat(last_sync)).total_seconds() / 3600, 1)
    latest_night = readiness.latest_night(conn)
    strong_last = conn.execute("SELECT MAX(date) FROM strong_sets").fetchone()[0]
    updated = strong.last_updated(conn)          # export OR a workout shared from the phone
    strong_import = updated["at"] if updated else None
    import_days = None
    if strong_import:
        import_days = (datetime.now(timezone.utc) - datetime.fromisoformat(strong_import)).days
    since7 = (today - timedelta(days=6)).isoformat()
    weighins = conn.execute("SELECT COUNT(*) FROM bodyweight WHERE date >= ?", (since7,)).fetchone()[0]
    last_weighin = conn.execute("SELECT MAX(date) FROM bodyweight").fetchone()[0]

    warnings = []
    if hours is None or hours > 24:
        warnings.append("Garmin hasn't synced in over a day. Tap Sync.")
    if latest_night != today.isoformat():
        warnings.append("Last night's sleep isn't in Garmin yet. Open Garmin Connect on your phone so the watch uploads, then Sync.")
    if strong_last is None:
        warnings.append("No Strong workouts imported yet. Upload your export in Settings.")
    elif (today - date.fromisoformat(strong_last)).days >= 3:
        warnings.append(f"Your newest Strong workout is from {strong_last}. If you trained since, upload your Strong export.")
    if weighins < 4:
        warnings.append(f"Only {weighins} weigh-in{'s' if weighins != 1 else ''} in the last 7 days. Weigh in every morning.")
    return {
        "garmin_last_sync": last_sync,
        "hours_since_garmin_sync": hours,
        "latest_night_in_garmin": latest_night,
        "last_night_synced": latest_night == today.isoformat(),
        "strong_last_workout": strong_last,
        "strong_last_import": strong_import,
        "days_since_strong_import": import_days,
        "weighins_last_7_days": weighins,
        "last_weighin": last_weighin,
        "warnings": warnings,
    }


# --- the snapshot (everything the coach sees) ----------------------------------------------------

def _training_log(conn, since: date) -> list[dict]:
    """Every workout since `since`, compact: one line of sets per exercise."""
    workouts: dict[str, dict] = {}
    for r in conn.execute(
        "SELECT workout_start, date, workout_name, exercise, set_order, weight_kg, reps FROM strong_sets "
        "WHERE date >= ? ORDER BY workout_start, id", (since.isoformat(),)
    ):
        w = workouts.setdefault(r["workout_start"], {
            "date": r["date"],
            "weekday": plan.WEEKDAYS[(date.fromisoformat(r["date"]).weekday() + 1) % 7],
            "exercises": {},
        })
        tag = "" if r["set_order"].isdigit() else f"{r['set_order']}:"   # W/D/F marked
        w["exercises"].setdefault(r["exercise"], []).append(f"{tag}{r['weight_kg']:g}x{r['reps']}")
    # Your notes from Strong: on the workout ("Feeling - 6") or on an exercise
    # ("did incline before bench, benches taken"). They explain what the numbers can't.
    for n in conn.execute("SELECT workout_start, exercise, note FROM strong_notes WHERE workout_start >= ?",
                          (since.isoformat(),)):
        w = workouts.get(n["workout_start"])
        if w is not None:
            w.setdefault("notes", []).append(f"{n['exercise']}: {n['note']}" if n["exercise"] else n["note"])
    return [{**w, "exercises": {k: ", ".join(v) for k, v in w["exercises"].items()}} for w in workouts.values()]


def _lift_progress(conn, today: date) -> list[dict]:
    """Recent best-set history for every lift trained in the last 6 weeks."""
    recent = (today - timedelta(days=42)).isoformat()
    since = today - timedelta(days=120)
    out = []
    for ex in progress.exercises(conn):
        if ex["last"] < recent:
            continue
        sessions = progress.best_sets(conn, ex["exercise"], since)
        if not sessions:
            continue
        best = max(sessions, key=lambda s: s["e1rm"])
        out.append({
            "exercise": ex["exercise"],
            "best_e1rm_120d": best["e1rm"], "best_set": f"{best['weight_kg']:g}x{best['reps']}", "best_date": best["date"],
            "last_sessions": [progress.session_line(s) for s in sessions[-6:]],
        })
        # Both spots trained: give the best of each, so like gets compared with like.
        spots = {spot: [s for s in sessions if s["spot"] == spot] for spot in progress.SPOT_TEXT}
        if all(spots.values()):
            out[-1]["best_per_spot"] = {progress.SPOT_TEXT[k]: progress.session_line(max(v, key=lambda s: s["e1rm"]))
                                        for k, v in spots.items()}
    return out


def _recovery(conn, today: date, days: int = 14) -> list[dict]:
    since = (today - timedelta(days=days - 1)).isoformat()
    rows: dict[str, dict] = {}
    for r in conn.execute("SELECT date, sleep_s, sleep_score FROM garmin_sleep WHERE date >= ?", (since,)):
        rows.setdefault(r["date"], {})["sleep_h"] = round((r["sleep_s"] or 0) / 3600, 1)
        rows[r["date"]]["sleep_score"] = r["sleep_score"]
    for r in conn.execute("SELECT date, last_night_avg, status FROM garmin_hrv WHERE date >= ?", (since,)):
        rows.setdefault(r["date"], {}).update(hrv=r["last_night_avg"], hrv_status=r["status"])
    for r in conn.execute("SELECT date, resting_hr, bb_max, stress_avg, steps FROM garmin_daily WHERE date >= ?", (since,)):
        rows.setdefault(r["date"], {}).update(resting_hr=r["resting_hr"], body_battery_morning=r["bb_max"],
                                             stress_avg=r["stress_avg"], steps=r["steps"])
    return [{"date": d, **v} for d, v in sorted(rows.items())]


def _hrv_trend(conn, today: date) -> dict:
    """His HRV against his own normal, which moves over the months."""
    def average(first: int, last: int) -> float | None:      # days ago, both included
        avg = conn.execute("SELECT AVG(last_night_avg) FROM garmin_hrv WHERE date BETWEEN ? AND ?",
                           ((today - timedelta(days=first)).isoformat(), (today - timedelta(days=last)).isoformat())).fetchone()[0]
        return round(avg, 1) if avg is not None else None
    return {"last_7_nights": average(6, 0), "last_30_nights": average(29, 0), "the_30_nights_before_that": average(59, 30)}


def _stalled(conn, today: date) -> list[dict]:
    """Stalled lifts, each with the experiment already running on it, if any."""
    running = notebook.running_experiments(conn)
    return [{**s, "spot": progress.SPOT_TEXT[s["spot"]], "experiment": running.get(s["exercise"])}
            for s in progress.stalled_lifts(conn, today)]


def build_snapshot(conn: sqlite3.Connection, today: date, kind: str, question: str | None = None) -> dict:
    """Everything the coach needs to know, as one JSON-able dict."""
    plan_week = review_plan_week(today)
    this_sunday = plan.week_start(today)
    prof = profile.get(conn)
    this_plan = plan.get_week(conn, today)
    today_plan = plan.today_view(conn, today)
    rest_day = not today_plan["day"]["lifts"] and not today_plan["day"]["runs"]
    snap = {
        "review": {"today": today.isoformat(), "weekday": today_plan["weekday"], "kind": kind,
                   "writes_plan": kind == "review" and plan_week is not None,
                   "plan_week_start": plan_week.isoformat() if plan_week else None,
                   # On Sunday the plan is for the week starting today, so last week gets reviewed.
                   "week_reviewed": (this_sunday - timedelta(days=7) if plan_week == this_sunday else this_sunday).isoformat(),
                   "next_week_open": next_week_open(today)},
        # Which weekday a date falls on is something Claude gets wrong when it has to count.
        "calendar_next_4_weeks": [f"{d:%A} {d.isoformat()}" for d in (today + timedelta(days=i) for i in range(28))],
        "data_freshness": freshness(conn, today),
        "problems_spotted": [{"problem": p.title, "details": p.text} for p in problems.find(conn, today)],
        "today": {"planned": today_plan["day"],
                  "readiness": readiness.today_readiness(conn, today, rest_day=rest_day)},
        "this_week": {"plan": plan.week_view(this_plan, today), "planned_vs_done": week.week_summary(conn, today, today)},
        "last_week_planned_vs_done": week.week_summary(conn, today - timedelta(days=7), today),
        "readiness_last_7_days": [
            {"date": (today - timedelta(days=i)).isoformat(),
             "call": readiness.readiness(readiness.last_night(conn, today - timedelta(days=i)))["call"]}
            for i in range(1, 8)],
        "profile": profile.for_coach(conn, today),
        "checkins_last_14_days": list(checkins.between(conn, today - timedelta(days=13), today).values()),
        "training_log_last_28_days": _training_log(conn, today - timedelta(days=27)),
        "todays_logged_workout": progress.workout_summary(conn, today),
        "personal_records_last_28_days": progress.personal_records(conn, today - timedelta(days=27), today),
        "lift_progress": _lift_progress(conn, today),
        "stalled_lifts": _stalled(conn, today),
        "notebook": notebook.for_coach(conn, today),
        "bodyweight": {**bodyweight.recent(conn, days=28, today=today), "target_gain_per_week_kg": f"{prof.gain_min_kg_week:g}-{prof.gain_max_kg_week:g}"},
        "nutrition": food.for_coach(conn, today),       # what he actually logged eating (Food tab)
        "recovery_last_14_days": _recovery(conn, today),
        "hrv_trend": _hrv_trend(conn, today),
        "runs_last_28_days": week.run_details(conn, today - timedelta(days=27), today),
        "heart_rate_zones": {"basis": "% of LTHR (same as his Garmin)", "lthr": zones.lthr(conn),
                             "max_hr": intervals.max_hr(conn), "zones": zones.table(zones.lthr(conn))},
        "long_term": trends.for_coach(conn, today),
        "training_block": blocks.for_coach(conn, today, plan_week if kind == "review" else None),
        "coach_history": chats.for_coach(conn, today, question if kind == "ask" else None),
    }
    if next_week_open(today):
        snap["next_week_current_plan"] = plan.week_view(plan.get_week(conn, this_sunday + timedelta(days=7)), today)
    elif kind == "review" and plan_week:                 # Sunday: the week to plan is this one
        snap["next_week_current_plan"] = plan.week_view(this_plan, today)
    waiting = _plan_waiting(conn, today)
    if waiting:
        snap["plan_waiting_for_apply"] = waiting
    if question:
        snap["question"] = question
    if accounts.enabled():
        snap["exercise_names"] = exercises.names_for(prof.equipment)
        if not prof.track_food:
            snap["nutrition"] = "They chose not to track food."
    return snap


# --- calling Claude --------------------------------------------------------------------------------

def prompts_dir() -> Path:
    """My own prompts, or the ones that go by each person's profile."""
    return PROMPTS_DIR / "people" if accounts.enabled() else PROMPTS_DIR


def default_runner():
    if not accounts.enabled():
        return run_claude

    def run_gemini(task: str, snapshot: dict, schema: dict, timeout: int) -> dict:
        rules = (prompts_dir() / "coaching_rules.md").read_text(encoding="utf-8")
        return gemini_coach.run(rules, task, snapshot, schema, timeout)
    return run_gemini


def claude_path() -> str | None:
    """Where the `claude` command is. The native installer puts it in ~/.local/bin,
    which may not be on the server's PATH, so check there too."""
    found = shutil.which("claude")
    if found:
        return found
    fallback = Path.home() / ".local" / "bin" / "claude"
    return str(fallback) if fallback.exists() else None


_auth_cache: dict = {"at": 0.0, "value": None}


def coach_available() -> dict:
    """Is the coach ready? Installed + logged in (cached for 10 minutes)."""
    if accounts.enabled():
        return gemini_coach.available()
    exe = claude_path()
    if not exe:
        return {"ready": False, "problem": "Claude Code isn't installed on this machine. " + INSTALL_HINT}
    if time.time() - _auth_cache["at"] < 600 and _auth_cache["value"] is not None:
        return _auth_cache["value"]
    try:
        r = subprocess.run([exe, "auth", "status"], capture_output=True, text=True, timeout=20)
        ok = r.returncode == 0
        value = {"ready": ok, "problem": None if ok else "Claude Code isn't logged in. Run `claude auth login` in Terminal and log in with your Pro account."}
        # `claude auth status` prints JSON; loginExpiresAt says when the login ends.
        # Only that one field is read: nothing personal (email etc.) leaves this function.
        try:
            expires = json.loads(r.stdout).get("loginExpiresAt")
        except (json.JSONDecodeError, AttributeError):
            expires = None
        if ok and not expires and _uses_token(r.stdout):
            expires = _token_expiry()
        value["login_expires_at"] = expires
        if ok and expires:
            days = (datetime.fromisoformat(expires.replace("Z", "+00:00")) - datetime.now(timezone.utc)).days
            value["login_days_left"] = days
            if days <= 7:
                value["warning"] = (f"Your Claude login {ends_text(days)}. "
                                    "Run `claude auth login` in Terminal to renew it, or the coach stops working."
                                    if not _uses_token(r.stdout) else
                                    f"Your Claude login {ends_text(days)}. On your Mac run "
                                    "`claude setup-token` and put the new token in the server's .env "
                                    "(docs/server-setup.md, step C4).")
    except (OSError, subprocess.TimeoutExpired):
        value = {"ready": True, "problem": None}   # can't check; let the real call report problems
    _auth_cache.update(at=time.time(), value=value)
    return value


def _uses_token(status_json: str) -> bool:
    """On the server Claude Code logs in with a 1-year token (CLAUDE_CODE_OAUTH_TOKEN)."""
    try:
        return json.loads(status_json).get("authMethod") == "oauth_token"
    except (json.JSONDecodeError, AttributeError):
        return False


def _token_expiry() -> str:
    """`claude auth status` doesn't say when a token ends, so remember the day the app first
    saw it (tokens last a year) and count from there. A new token = a new date, because the
    app stores a short fingerprint of the token (never the token itself)."""
    import hashlib
    fingerprint = hashlib.sha256(os.getenv("CLAUDE_CODE_OAUTH_TOKEN", "").encode()).hexdigest()[:12]
    conn = db.connect()
    try:
        seen = json.loads(db.kv_get(conn, "claude_token_seen") or "{}")
        if seen.get("fingerprint") != fingerprint:
            seen = {"fingerprint": fingerprint, "at": datetime.now(timezone.utc).isoformat()}
            db.kv_set(conn, "claude_token_seen", json.dumps(seen))
    finally:
        conn.close()
    return (datetime.fromisoformat(seen["at"]) + timedelta(days=365)).isoformat()


def _explain_failure(text: str) -> str:
    t = text.lower()
    if "limit" in t and ("usage" in t or "rate" in t or "reached" in t or "reset" in t):
        return "You've hit your Claude Pro usage limit. Try again after it resets."
    if "log in" in t or "login" in t or "not logged" in t or "authenticat" in t or "/login" in t:
        return "Claude Code isn't logged in. Run `claude` in Terminal once and log in with your Pro account."
    snippet = text.strip().splitlines()[-1][:220] if text.strip() else "no details"
    return f"The coach call failed: {snippet}"


def run_claude(task: str, snapshot: dict, schema: dict, timeout: int) -> dict:
    """Run `claude -p` and return its structured answer (a dict matching `schema`)."""
    exe = claude_path()
    if not exe:
        raise CoachError("Claude Code isn't installed on this machine. " + INSTALL_HINT)
    workdir = db.db_path().parent / "coach_workdir"   # empty folder: no project CLAUDE.md gets loaded
    workdir.mkdir(parents=True, exist_ok=True)
    prompt = f"{task}\n\n## Data snapshot\n\n```json\n{json.dumps(snapshot, separators=(',', ':'), ensure_ascii=False, default=str)}\n```\n"
    cmd = [
        exe, "-p", "Do the task described in the input, using the data snapshot. Answer only in the required format.",
        "--output-format", "json",
        "--json-schema", json.dumps(schema),
        "--system-prompt-file", str(PROMPTS_DIR / "coaching_rules.md"),
        "--no-session-persistence",
        "--max-turns", "8",
    ]
    if os.getenv("COACH_MODEL"):
        cmd += ["--model", os.environ["COACH_MODEL"]]
    # No tools at all: the coach gets everything in the prompt and never needs to read files,
    # search or run commands. Every tool's description is otherwise sent along with EVERY call:
    # a test call took ~29,600 input tokens with the default tools and ~1,500 without, and
    # those tokens count against the Pro usage limits. Also safer: it can't touch anything.
    cmd += ["--tools", ""]
    try:
        r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=timeout, cwd=workdir)
    except subprocess.TimeoutExpired:
        raise CoachError(f"The coach took longer than {timeout // 60} minutes and was stopped. Try again.")
    except OSError as e:
        raise CoachError(f"Couldn't start Claude Code ({e.__class__.__name__}). " + INSTALL_HINT)

    try:
        out = json.loads(r.stdout)
    except json.JSONDecodeError:
        raise CoachError(_explain_failure(r.stderr or r.stdout))
    usage.record_claude((snapshot.get("review") or {}).get("kind", "other"), out)
    if r.returncode != 0 or out.get("is_error"):
        raise CoachError(_explain_failure(str(out.get("result") or r.stderr)))
    structured = out.get("structured_output")
    if not isinstance(structured, dict):
        raise CoachError("The coach answered, but not in the required format. Try again.")
    return structured


# --- checking a proposed plan ------------------------------------------------------------------------

def check_plan(body: PlanBody, week_start: date, rest_day: str = "Saturday") -> tuple[plan.WeekPlan, list[str]]:
    """Turn the coach's plan into a WeekPlan. Hard rules raise; soft rules become warnings."""
    wp = plan.WeekPlan(week_start=week_start, source="coach", notes=body.notes, days=body.days)
    if accounts.enabled():
        return wp, []                                    # the rules below are mine; see check_for_person
    for d in wp.days:
        for lift in d.lifts:
            if "deadlift" in lift.exercise.lower():
                raise CoachError(f"The coach put a deadlift in the plan ({lift.exercise}). Rejected: no deadlifts, ever.")
    warnings = []
    is_legs = [d.title.lower().startswith("legs") for d in wp.days]
    for i, d in enumerate(wp.days):
        if d.runs and (is_legs[i] or is_legs[(i - 1) % 7] or is_legs[(i + 1) % 7]):
            warnings.append(f"{plan.WEEKDAYS[i]} has a run on or next to a leg day.")
    if sum(is_legs) == 0:
        # The one non-negotiable: one hard leg day a week.
        warnings.append("No leg day this week. One hard leg day is non-negotiable.")
    rest = wp.days[plan.WEEKDAYS.index(rest_day)]        # your rest day from Settings
    if rest.lifts or rest.runs:
        warnings.append(f"{rest_day} isn't a rest day.")
    return wp, warnings


# --- running a coach call ----------------------------------------------------------------------------

_lock = accounts.PersonLock()          # one call at a time, per person


def check_for_person(wp: plan.WeekPlan, p: profile.Profile) -> list[str]:
    """What the person should know about this plan before pressing Apply. Raises when it breaks
    a rule that has to do with their health, whatever the AI thought of it."""
    training = [i for i, d in enumerate(wp.days) if d.lifts or any(r.kind != "easy" for r in d.runs)]
    if profile.needs_doctor(p) and training:
        raise CoachError("You marked a health condition, so check with your doctor before you start training. "
                         "Once that's fine, tick it in Settings → Change my goal, days, equipment… and ask for a plan again.")
    warnings = []
    if p.days_per_week and len(training) > p.days_per_week:
        warnings.append(f"This has {len(training)} training days. You asked for {p.days_per_week}.")
    busy = [d for d in p.rest_days if wp.days[plan.WEEKDAYS.index(d)].lifts]
    if busy:
        warnings.append(f"There's a workout on {' and '.join(busy)}, when you'd rather rest.")
    return warnings


def running_run(conn: sqlite3.Connection) -> int | None:
    """The run that's in progress right now, if any. A run still marked 'running' while
    nothing holds the lock was cut off (e.g. the server restarted): mark it as an error."""
    row = conn.execute("SELECT id FROM coach_runs WHERE status = 'running' ORDER BY id DESC LIMIT 1").fetchone()
    if row and not _lock.locked():
        conn.execute("UPDATE coach_runs SET status = 'error', error = 'Interrupted (the app was restarted). Run it again.' "
                     "WHERE status = 'running'")
        conn.commit()
        return None
    return row["id"] if row else None


def start(kind: Literal["review", "ask", "first"], question: str | None = None, today: date | None = None,
          runner=None) -> int:
    """Create the run and start it in a background thread. Returns the run id."""
    try:
        usage.check_limit()
    except usage.LimitReached as e:
        raise CoachError(str(e)) from None
    if not _lock.acquire(timeout=0.3):          # not 0: an answer is visible a moment before its lock is free
        raise CoachError("The coach is already working on something. Wait for it to finish.")
    conn = db.connect()
    try:
        cur = conn.execute("INSERT INTO coach_runs (kind, created_at, status, question) VALUES (?, ?, 'running', ?)",
                           (kind, db.now_iso(), question))
        conn.commit()
        run_id = cur.lastrowid
    except Exception:
        _lock.release()
        raise
    finally:
        conn.close()
    accounts.background(_execute, run_id, kind, question, today or date.today(), runner or default_runner())
    return run_id


def _maybe_sync() -> str | None:
    """Sync Garmin first if it's been a while, so the coach sees fresh data."""
    conn = db.connect()
    try:
        last = conn.execute("SELECT MAX(last_run_at) FROM sync_state").fetchone()[0]
    finally:
        conn.close()
    if last and datetime.now(timezone.utc) - datetime.fromisoformat(last) < SYNC_IF_OLDER_THAN:
        return None
    if accounts.enabled():
        if not devices.can_sync():
            return None                                # no watch, or one that sends by itself
    elif not os.getenv("GARMIN_API_KEY"):
        return "No Garmin key set, so Garmin wasn't synced."
    try:
        devices.run_sync()
        return None
    except Exception as e:   # never block the coach on a failed sync; tell it instead
        return (f"Your watch didn't sync just now: {e}" if accounts.enabled()
                else f"Garmin sync before this call failed: {e}")


TASKS = {"review": "weekly_review.md", "ask": "ask_coach.md", "first": "first_plan.md"}


def _execute(run_id: int, kind: str, question: str | None, today: date, runner) -> None:
    try:
        sync_problem = _maybe_sync()
        conn = db.connect()
        try:
            snapshot = build_snapshot(conn, today, kind, question)
            if sync_problem:
                snapshot["data_freshness"]["warnings"].insert(0, sync_problem)
            task = (prompts_dir() / TASKS[kind]).read_text(encoding="utf-8")
            model = ReviewOut if kind == "review" else AskOut
            timeout = REVIEW_TIMEOUT_S if kind == "review" else ASK_TIMEOUT_S
            raw = runner(task, snapshot, json_schema(model), timeout)
            try:
                answer = model.model_validate(raw)
            except ValidationError as e:
                raise CoachError(f"The coach's answer didn't pass validation ({e.error_count()} problems). Try again.")

            plan_json = plan_week = plan_status = None
            extras: dict = {"warnings": []}
            body = for_week = None
            if kind == "review":
                body, for_week = answer.next_week_plan, review_plan_week(today)
            elif answer.updated_week_plan:
                body, for_week = answer.updated_week_plan, plan.week_start(today)
                if kind != "first" and answer.plan_week == "next_week":
                    if not next_week_open(today):
                        raise CoachError("The coach tried to change next week's plan, but that opens on Friday. Ask again then.")
                    for_week += timedelta(days=7)
            if kind == "first" and not body:
                raise CoachError("The coach didn't write a plan. Try again.")
            if body and for_week:
                wp, extras["warnings"] = check_plan(body, for_week, profile.get(conn).rest_day)
                if accounts.enabled():
                    extras["warnings"] += check_for_person(wp, profile.get(conn))
                plan_json, plan_week, plan_status = wp.model_dump_json(), wp.week_start.isoformat(), "proposed"

            # Last step before saving: if anything above fails, nothing gets written down either.
            extras["noted"] = notebook.apply_updates(conn, answer.notebook, run_id, today)
            response = {**answer.model_dump(mode="json", exclude={"notebook"}), **extras,
                        "data_warnings": snapshot["data_freshness"]["warnings"]}
            conn.execute(
                "UPDATE coach_runs SET status = 'done', finished_at = ?, response_json = ?, plan_json = ?, "
                "plan_week = ?, plan_status = ? WHERE id = ?",
                (db.now_iso(), json.dumps(response), plan_json, plan_week, plan_status, run_id))
            conn.commit()
        finally:
            conn.close()
    except Exception as e:
        message = str(e) if isinstance(e, CoachError) else f"Unexpected error: {e.__class__.__name__}: {e}"
        conn = db.connect()
        try:
            conn.execute("UPDATE coach_runs SET status = 'error', finished_at = ?, error = ? WHERE id = ?",
                         (db.now_iso(), message, run_id))
            conn.commit()
        finally:
            conn.close()
    finally:
        _lock.release()


# --- reading and applying results -------------------------------------------------------------------

def run_view(row: sqlite3.Row, today: date) -> dict:
    out = {k: row[k] for k in ("id", "kind", "created_at", "finished_at", "status", "question", "error",
                               "plan_week", "plan_status")}
    out["response"] = json.loads(row["response_json"]) if row["response_json"] else None
    out["plan"] = plan.week_view(plan.WeekPlan.model_validate_json(row["plan_json"]), today) if row["plan_json"] else None
    return out


def _with_notes(conn: sqlite3.Connection, run: dict) -> dict:
    """Say which notes under this answer can still be undone."""
    if run["response"] and run["response"].get("noted"):
        run["response"]["noted"] = notebook.still_undoable(conn, run["response"]["noted"], run["id"])
    return run


def get_run(conn: sqlite3.Connection, run_id: int, today: date) -> dict | None:
    row = conn.execute("SELECT * FROM coach_runs WHERE id = ?", (run_id,)).fetchone()
    return _with_notes(conn, run_view(row, today)) if row else None


def list_runs(conn: sqlite3.Connection, today: date, limit: int = 30) -> list[dict]:
    rows = conn.execute("SELECT * FROM coach_runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [_with_notes(conn, run_view(r, today)) for r in rows]


def apply_plan(conn: sqlite3.Connection, run_id: int, today: date) -> dict:
    """Save a proposed plan as the real plan for its week. Days already past keep
    whatever was planned before (the coach can't rewrite history)."""
    row = conn.execute("SELECT * FROM coach_runs WHERE id = ?", (run_id,)).fetchone()
    if not row or not row["plan_json"]:
        raise CoachError("There's no proposed plan on this coach answer.")
    if row["plan_status"] != "proposed":
        raise CoachError(f"This plan was already {row['plan_status']}.")
    new = plan.WeekPlan.model_validate_json(row["plan_json"])
    if new.week_start < plan.week_start(today):
        raise CoachError("That plan is for a week that's already over.")
    if row["kind"] == "first":
        # Applied on, say, a Thursday, this week only gets its last days. Next week starts with
        # the whole plan, unless there already is one.
        following = new.week_start + timedelta(days=7)
        if not conn.execute("SELECT 1 FROM plans WHERE week_start = ?", (following.isoformat(),)).fetchone():
            plan.save_plan(conn, new.model_copy(update={"week_start": following}))
    if new.week_start == plan.week_start(today):
        current = plan.get_week(conn, today)
        past = (today - new.week_start).days            # days before today stay as they were
        new = new.model_copy(update={"days": current.days[:past] + new.days[past:]})
    plan.save_plan(conn, new)
    answer = json.loads(row["response_json"] or "{}")
    if answer.get("training_block"):                       # it belongs to this plan: both or neither
        blocks.save(conn, blocks.Block.model_validate(answer["training_block"]), new.week_start,
                    answer.get("last_block_result"), run_id)
    conn.execute("UPDATE coach_runs SET plan_status = 'dismissed' WHERE plan_week = ? AND plan_status = 'proposed' AND id != ?",
                 (row["plan_week"], run_id))
    conn.execute("UPDATE coach_runs SET plan_status = 'applied' WHERE id = ?", (run_id,))
    conn.commit()
    return plan.week_view(new, today)


def dismiss_plan(conn: sqlite3.Connection, run_id: int) -> None:
    conn.execute("UPDATE coach_runs SET plan_status = 'dismissed' WHERE id = ? AND plan_status = 'proposed'", (run_id,))
    conn.commit()
