"""FastAPI entry point.

Run it with:  uv run python -m app.main
Then open:    http://127.0.0.1:8000
"""

import datetime
import re
import os
from contextlib import asynccontextmanager
from datetime import date, datetime as dt, timedelta, timezone
from pathlib import Path
from typing import Literal

import httpx
import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, Header, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.concurrency import run_in_threadpool
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

from app import (accounts, apple_health, backup, blocks, bodyweight, checkins, coach, db, devices, fitbit, food, gemini_coach, food_health, fooddb, garmin, intervals,
                 notebook, notify, plan, problems, profile, progress, readiness, strong, tracker, usage, usda, week, zones)

# Read settings/secrets from .env into environment variables.
# Existing environment variables win, so .env never overrides something set on purpose.
load_dotenv()

# Paths are built from this file's location, so the app works no matter
# which folder you start it from.
ROOT_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = ROOT_DIR / "static"

# Don't sync on start if the last sync was this recent: restarting the app a few
# times while coding shouldn't hammer Garmin.
STARTUP_SYNC_MIN_GAP = timedelta(minutes=30)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Code that runs when the server starts (before `yield`) and stops (after).
    On start: freeze this week's plan, import a newly copied-in Strong export, and sync
    Garmin in a background thread (so the page opens instantly instead of waiting)."""
    for _ in accounts.everyone():
        try:
            conn = db.connect()
            try:
                plan.remember_week(conn, date.today())
                strong.maybe_autoimport(conn, db.db_path().parent)
                usda.ensure(conn)                   # the English food list, the first time
            finally:
                conn.close()
        except Exception as e:                      # never block start-up over this
            print(f"Start-up housekeeping failed: {e}")
    # With accounts on, a person's watch syncs when they open the app, not when the server starts.
    if not accounts.enabled() and _should_sync_on_start():
        accounts.background(_startup_sync)
    yield


app = FastAPI(title="Personal Coach", lifespan=lifespan)

# Everything in static/ (CSS, JS, later Chart.js pages) is served under /static/...
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


def page(name: str) -> HTMLResponse | RedirectResponse:
    """A page, with every script and style link stamped with its file's version
    ("common.js?v=18f3a…"). After an update the address changes, so neither the phone nor
    Cloudflare can mix yesterday's script with today's page (they'd break each other)."""
    if accounts.enabled() and name not in ("welcome.html", "settings.html") and not _setup_done():
        return RedirectResponse("/welcome", status_code=302)

    def stamp(m: re.Match) -> str:
        f = STATIC_DIR / m.group(1)
        return f'"/static/{m.group(1)}?v={f.stat().st_mtime_ns:x}"' if f.exists() else m.group(0)
    html = re.sub(r'"/static/([\w.-]+\.(?:js|css))"', stamp, (STATIC_DIR / name).read_text(encoding="utf-8"))
    if accounts.enabled():
        html = html.replace("<body>", _body_tag(), 1)
    return HTMLResponse(html, headers={"Cache-Control": "no-cache"})     # always ask for the newest page


def _body_tag() -> str:
    """What the pages have to know before they draw, as classes: style.css and the scripts show
    or hide things by them. No personal details, only an id and which parts are in use."""
    conn = db.connect()
    try:
        p, device = profile.get(conn), devices.connected(conn)
        if device == "apple" and not devices.status(conn)["last_synced"]:
            device = None                       # started but nothing has arrived: no empty watch cards
    finally:
        conn.close()
    names = ["accounts"] + ["no-food"] * (not p.track_food) + ["no-strong"] * (not p.uses_strong) + ["no-watch"] * (not device)
    names += ["demo"] * accounts.is_demo() + ["owner"] * accounts.current_person()["owner"] + ["experienced"] * (p.experience == "experienced")
    return f'<body class="{" ".join(names)}" data-me="{accounts.current_id()}" data-watch="{device or ""}">'


def _setup_done() -> bool:
    conn = db.connect()
    try:
        return profile.get(conn).setup_done
    finally:
        conn.close()


@app.middleware("http")
async def static_caching(request: Request, call_next):
    """A stamped file never changes, so the phone may keep it for good. Others: check first."""
    response = await call_next(request)
    if request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = ("private, max-age=31536000, immutable"
                                             if "v" in request.query_params else "no-cache")
    return response


@app.middleware("http")
async def no_cross_site_changes(request: Request, call_next):
    """Refuse changes sent by OTHER websites. Now that the app has a public address, a page
    somewhere else could make your logged-in browser send a request here ("CSRF"). Browsers
    label every request with where it came from; the iPhone shortcuts send no label, and they
    log in with their own token instead."""
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get("sec-fetch-site") == "cross-site":
        return JSONResponse({"error": "That request came from another website, so it was refused."}, status_code=403)
    return await call_next(request)


# Added last, so it runs first: before anything else happens, we know who this is.
app.add_middleware(accounts.PersonMiddleware)


@app.exception_handler(RequestValidationError)
async def bad_request(request: Request, exc: RequestValidationError):
    """A request with the wrong shape (e.g. {"weight": 75} instead of {"weight_kg": 75}).
    FastAPI's own answer is a list only a programmer reads. This one says it in words, as
    `error` (the pages show it) and `message` (the iPhone shortcuts show it as a notification),
    and names the fields that did arrive, which is usually the whole story."""
    problems = []
    for e in exc.errors():
        field = ".".join(str(x) for x in e["loc"] if x != "body") or "body"
        problems.append(f"{field}: {e['msg']}")
    body = exc.body if isinstance(exc.body, dict) else None
    got = f" Got fields: {', '.join(body) or 'none'}." if body is not None else ""
    text = "; ".join(problems) + "." + got
    return JSONResponse({"error": text, "message": f"Not saved: {text}", "detail": exc.errors()},
                        status_code=422)


@app.exception_handler(Exception)
async def unexpected_error(request: Request, exc: Exception):
    """Safety net: any crash in an /api route becomes a readable JSON message
    ({"error": ...}) that the page can show, instead of a bare "Internal Server Error".
    The full traceback still prints in the Terminal for debugging."""
    import traceback
    traceback.print_exception(exc)
    return JSONResponse({"error": f"Something went wrong on the server ({exc.__class__.__name__}). "
                                  "Check the Terminal running the app for details."}, status_code=500)


@app.get("/")
def index() -> HTMLResponse:
    """The home page: today's workout first, then quick actions and data."""
    return page("index.html")


@app.get("/plan")
def plan_page() -> HTMLResponse:
    """The whole week's plan, Sunday to Saturday."""
    return page("plan.html")


@app.get("/progress")
def progress_page() -> HTMLResponse:
    """Lift progress, stalled lifts, bodyweight and recovery trends."""
    return page("progress.html")


@app.get("/coach")
def coach_page() -> HTMLResponse:
    """Weekly review and Ask coach."""
    return page("coach.html")


@app.get("/settings")
def settings_page() -> HTMLResponse:
    """Theme, Strong import and Garmin sync."""
    return page("settings.html")


@app.get("/food")
def food_page() -> HTMLResponse:
    """The Food tab: log meals, scan barcodes, photo a plate."""
    return page("food.html")


@app.get("/api/health")
def health() -> dict[str, str]:
    """Tiny 'are you alive?' check. Handy for testing and debugging."""
    return {"status": "ok"}


# Only one sync at a time: double-clicking Sync shouldn't double the Garmin calls.
_sync_lock = accounts.PersonLock()


@app.post("/api/sync")
def sync_garmin():
    """Pull new Garmin data. A plain `def` (not async) on purpose: FastAPI runs it
    in a worker thread, so the slow network calls don't freeze the rest of the app."""
    if not _sync_lock.acquire(blocking=False):
        return JSONResponse({"error": "A sync is already running."}, status_code=409)
    try:
        result = devices.run_sync()
        return {**result, "last_synced": _last_synced()}
    except fitbit.FitbitError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    except garmin.GarminAuthError as e:
        return JSONResponse({"error": str(e)}, status_code=401)
    except garmin.GarminRateLimited as e:
        return JSONResponse({"error": str(e)}, status_code=429)
    except garmin.GarminError as e:
        return JSONResponse({"error": str(e)}, status_code=502)
    except httpx.HTTPError:
        who = "your watch's service" if accounts.enabled() else "Garmin"
        return JSONResponse({"error": f"Couldn't reach {who}. Check your internet."}, status_code=502)
    finally:
        _sync_lock.release()


AUTO_SYNC_AFTER = timedelta(hours=2)


@app.post("/api/sync/auto")
def sync_auto():
    """Called when you open the app: sync in the background if the last sync is over
    2 hours old. About 4 Garmin requests, so it stays well clear of "hammering"."""
    last = _last_synced()
    stale = last is None or dt.now(timezone.utc) - dt.fromisoformat(last) > AUTO_SYNC_AFTER
    if not stale or not devices.can_sync() or _sync_lock.locked():
        return {"started": False, "last_synced": last}
    accounts.background(_startup_sync)
    return {"started": True, "last_synced": last}


@app.get("/api/sync")
def sync_status():
    """When Garmin was last synced, and whether a sync is running right now."""
    return {"last_synced": _last_synced(), "running": _sync_lock.locked()}


def _last_synced() -> str | None:
    conn = db.connect()
    try:
        return conn.execute("SELECT MAX(last_run_at) FROM sync_state").fetchone()[0]
    finally:
        conn.close()


def _should_sync_on_start() -> bool:
    if not _is_true(os.getenv("SYNC_ON_START", "true")) or not os.getenv("GARMIN_API_KEY"):
        return False
    last = _last_synced()
    return last is None or dt.now(timezone.utc) - dt.fromisoformat(last) > STARTUP_SYNC_MIN_GAP


def _startup_sync() -> None:
    if not _sync_lock.acquire(blocking=False):
        return
    try:
        result = devices.run_sync()
        print(f"Startup sync: {result['counts']}")
    except (garmin.GarminError, fitbit.FitbitError, httpx.HTTPError) as e:
        # Never crash the app over a failed sync; the Sync button can retry.
        print(f"Startup sync failed: {e}")
    finally:
        _sync_lock.release()


# --- plan -----------------------------------------------------------------------

@app.get("/api/today")
def get_today():
    """Today's planned workout (from this week's plan)."""
    conn = db.connect()
    try:
        plan.remember_week(conn, date.today())       # freeze the week's plan once it starts
        return plan.today_view(conn, date.today())
    finally:
        conn.close()


@app.get("/api/plan")
def get_plan(day: date | None = None):
    """The plan for the week containing `day` (default: this week).
    e.g. /api/plan?day=2026-12-06 for next week."""
    conn = db.connect()
    try:
        return plan.week_view(plan.get_week(conn, day or date.today()), date.today())
    finally:
        conn.close()


@app.post("/api/plan")
async def save_plan(request: Request):
    """Save a full week's plan (JSON in the shape of plan.WeekPlan).
    The coach will use this in milestone 6. Anything that doesn't match the shape
    is rejected with the exact field that's wrong, and nothing is saved."""
    try:
        new_plan = plan.WeekPlan.model_validate_json(await request.body())
    except ValidationError as e:
        problems = [f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in e.errors()]
        return JSONResponse({"error": "Plan doesn't match the expected shape.", "problems": problems},
                            status_code=400)
    conn = db.connect()
    try:
        plan.save_plan(conn, new_plan)
        return plan.week_view(new_plan, date.today())
    finally:
        conn.close()


# --- readiness, this week, progress ------------------------------------------------

@app.get("/api/readiness")
def get_readiness():
    """Today's call (train / lighter / rest) from last night's numbers."""
    conn = db.connect()
    try:
        today = date.today()
        todays_plan = plan.today_view(conn, today)["day"]
        rest_day = not todays_plan["lifts"] and not todays_plan["runs"]
        return readiness.today_readiness(conn, today, rest_day=rest_day)
    finally:
        conn.close()


@app.get("/api/week-summary")
def get_week_summary(day: date | None = None):
    """Planned vs done for the week containing `day` (default: this week).
    Days with a Strong workout also get `workout`: every set you did, PRs and notes.
    (Added here and not in week_summary, which the coach's prompt uses: it would only get longer.)"""
    conn = db.connect()
    try:
        s = week.week_summary(conn, day or date.today(), date.today())
        lifted = [d for d in s["days"] if d["lifted"]]
        if lifted:
            start = date.fromisoformat(s["week_start"])
            prs = progress.personal_records(conn, start, start + timedelta(days=6))
            for d in lifted:
                d["workout"] = progress.workout_summary(conn, date.fromisoformat(d["date"]), prs)
        return s
    finally:
        conn.close()


@app.get("/api/recovery")
def get_recovery(days: int = 30):
    """Night-by-night sleep, HRV and resting HR."""
    conn = db.connect()
    try:
        return week.recovery_trend(conn, date.today(), days=max(7, min(days, 365)))
    finally:
        conn.close()


@app.get("/api/progress/exercises")
def get_exercises():
    conn = db.connect()
    try:
        return progress.exercises(conn)
    finally:
        conn.close()


@app.get("/api/progress/lift")
def get_lift_progress(exercise: str, days: int = 180):
    """Best set per session for one exercise, oldest first."""
    conn = db.connect()
    try:
        since = date.today() - timedelta(days=max(7, min(days, 3650)))
        return {"exercise": exercise, "sessions": progress.best_sets(conn, exercise, since)}
    finally:
        conn.close()


@app.get("/api/progress/stalled")
def get_stalled():
    conn = db.connect()
    try:
        return progress.stalled_lifts(conn, date.today())
    finally:
        conn.close()


@app.get("/api/progress/overview")
def get_progress_overview():
    """Everything the Progress page with accounts shows, in one answer."""
    conn = db.connect()
    try:
        return progress.overview(conn, date.today(), has_watch=bool(devices.connected(conn)))
    finally:
        conn.close()


@app.get("/api/progress/history")
def get_exercise_history(exercise: str):
    """Every session of one exercise, in plain words."""
    conn = db.connect()
    try:
        found = progress.exercise_history(conn, exercise)
        return found or JSONResponse({"error": "Nothing logged for this exercise yet."}, status_code=404)
    finally:
        conn.close()


class ProgressStart(BaseModel):
    start: date | None = None      # None = count all history


@app.post("/api/progress/start")
def set_progress_start(body: ProgressStart):
    """Lift progress (charts, PRs, stalled lifts, the coach's view) only counts sets from this date."""
    conn = db.connect()
    try:
        day = progress.set_start_date(conn, body.start)
        return {"progress_from": day.isoformat() if day else None}
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    finally:
        conn.close()


# --- watch (intervals.icu → Garmin) and runs -------------------------------------------------

def _intervals_error(e: Exception) -> JSONResponse:
    if isinstance(e, intervals.IntervalsError):
        return JSONResponse({"error": str(e)}, status_code=400)
    return JSONResponse({"error": "Couldn't reach intervals.icu. Check your internet."}, status_code=502)


@app.get("/api/watch/status")
def watch_status(day: date | None = None):
    conn = db.connect()
    try:
        return intervals.status(conn, day or date.today(), date.today())
    finally:
        conn.close()


@app.post("/api/watch/test")
def watch_test():
    """Read-only check of the intervals.icu key and its Garmin connection."""
    try:
        return intervals.test_connection()
    except (intervals.IntervalsError, httpx.HTTPError) as e:
        return _intervals_error(e)


@app.post("/api/watch/send")
def watch_send(day: date | None = None):
    """Send the week containing `day` (default: this week) to intervals.icu → Garmin.
    Only ever runs from a button click: it writes to an outside service."""
    conn = db.connect()
    try:
        return intervals.send_week(conn, day or date.today(), date.today())
    except (intervals.IntervalsError, httpx.HTTPError) as e:
        return _intervals_error(e)
    finally:
        conn.close()


@app.get("/api/watch/previews")
def watch_previews(day: date | None = None):
    """Each run's workout text, for the "Copy workout" fallback."""
    conn = db.connect()
    try:
        return intervals.previews(conn, day or date.today())
    finally:
        conn.close()


class MaxHr(BaseModel):
    max_hr: int


@app.post("/api/settings/max-hr")
def save_max_hr(body: MaxHr):
    conn = db.connect()
    try:
        return {"max_hr": intervals.set_max_hr(conn, body.max_hr)}
    except intervals.IntervalsError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    finally:
        conn.close()


class Lthr(BaseModel):
    lthr: int


@app.post("/api/settings/lthr")
def save_lthr(body: Lthr):
    """Threshold heart rate: the base of every heart-rate zone (app/zones.py)."""
    conn = db.connect()
    try:
        return {"lthr": zones.set_lthr(conn, body.lthr)}
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    finally:
        conn.close()


@app.get("/api/zones")
def get_zones():
    """Your heart-rate zones (% of LTHR, Garmin's edges) in % and bpm."""
    conn = db.connect()
    try:
        t = zones.lthr(conn)
        return {"lthr": t, "max_hr": intervals.max_hr(conn), "zones": zones.table(t)}
    finally:
        conn.close()


@app.get("/api/runs")
def get_runs(days: int = 90):
    """Runs with zones, cadence, efficiency and how they compare to the plan."""
    conn = db.connect()
    try:
        today = date.today()
        return week.run_details(conn, today - timedelta(days=max(7, min(days, 365)) - 1), today)
    finally:
        conn.close()


# --- coach ---------------------------------------------------------------------------
# The coach only ever runs from these POST routes, i.e. from a button click.

class Question(BaseModel):
    question: str


def _coach_error(e: coach.CoachError, status: int = 400) -> JSONResponse:
    return JSONResponse({"error": str(e)}, status_code=status)


@app.get("/api/coach/status")
def coach_status():
    """Is the coach ready, how fresh is the data, does a review write a plan today, is something running."""
    conn = db.connect()
    try:
        today = date.today()
        pending = conn.execute("SELECT id, kind, plan_week FROM coach_runs WHERE plan_status = 'proposed' "
                               "ORDER BY id DESC LIMIT 1").fetchone()
        return {
            **coach.coach_available(),
            "freshness": coach.freshness(conn, today),
            "is_saturday": today.weekday() == 5,
            "review_plans_week": plans.isoformat() if (plans := coach.review_plan_week(today)) else None,
            "running": coach.running_run(conn),
            "pending_plan": dict(pending) if pending else None,
        }
    finally:
        conn.close()


@app.post("/api/coach/review")
def coach_review():
    try:
        return {"id": coach.start("review")}
    except coach.CoachError as e:
        return _coach_error(e, 409)


@app.post("/api/coach/ask")
def coach_ask(q: Question):
    question = q.question.strip()
    if not question:
        return JSONResponse({"error": "Type a question first."}, status_code=400)
    try:
        return {"id": coach.start("ask", question[:2000])}
    except coach.CoachError as e:
        return _coach_error(e, 409)


@app.get("/api/coach/runs")
def coach_runs(limit: int = 30):
    conn = db.connect()
    try:
        coach.running_run(conn)        # tidies up runs cut off by a restart
        return coach.list_runs(conn, date.today(), limit=max(1, min(limit, 100)))
    finally:
        conn.close()


@app.get("/api/coach/runs/{run_id}")
def coach_run(run_id: int):
    conn = db.connect()
    try:
        run = coach.get_run(conn, run_id, date.today())
        return run if run else JSONResponse({"error": "No such coach answer."}, status_code=404)
    finally:
        conn.close()


@app.post("/api/coach/runs/{run_id}/apply")
def coach_apply(run_id: int):
    """Apply a proposed plan. If "send to Garmin automatically" is on in Settings,
    the plan's week is sent to the watch right away."""
    conn = db.connect()
    try:
        week_view = coach.apply_plan(conn, run_id, date.today())
        sent = None
        if profile.get(conn).auto_send_garmin and intervals.api_key():
            try:
                sent = intervals.send_week(conn, date.fromisoformat(week_view["week_start"]), date.today())
            except (intervals.IntervalsError, httpx.HTTPError) as e:
                sent = {"error": str(e) if isinstance(e, intervals.IntervalsError) else "Couldn't reach intervals.icu."}
        return {**week_view, "garmin": sent}
    except coach.CoachError as e:
        return _coach_error(e)
    finally:
        conn.close()


@app.post("/api/coach/runs/{run_id}/dismiss")
def coach_dismiss(run_id: int):
    conn = db.connect()
    try:
        coach.dismiss_plan(conn, run_id)
        return {"ok": True}
    finally:
        conn.close()


@app.get("/api/block")
def get_block(day: date | None = None):
    """The training block `day` falls in (Week page), or null."""
    conn = db.connect()
    try:
        block = blocks.current(conn, day or date.today())
        return {"block": block if block and not block["over"] else None}
    finally:
        conn.close()


@app.get("/api/problems")
def get_problem():
    """The most urgent thing going wrong, or null (Today)."""
    conn = db.connect()
    try:
        return {"problem": problems.for_today(conn, date.today())}
    finally:
        conn.close()


class ProblemKey(BaseModel):
    key: str = Field(min_length=1, max_length=200)


@app.post("/api/problems/snooze")
def snooze_problem(body: ProblemKey):
    """"Not now", or you asked the coach about it: quiet for a week."""
    conn = db.connect()
    try:
        problems.snooze(conn, body.key, date.today())
        return {"problem": problems.for_today(conn, date.today())}
    finally:
        conn.close()


@app.get("/api/usage")
def get_usage():
    """AI tokens used this month (Settings)."""
    conn = db.connect()
    try:
        month = usage.totals(conn, date.today().replace(day=1))
        return {**month, "limit_usd": usage.limit_usd()} if accounts.enabled() else month
    finally:
        conn.close()


# --- the coach's notebook --------------------------------------------------------------------

class NoteIn(BaseModel):
    text: str
    kind: notebook.Kind = "preference"
    exercise: str | None = None
    check_on: date | None = None


class NoteEdit(BaseModel):
    text: str
    check_on: date | None = None


def _notes_call(change=None) -> dict | JSONResponse:
    """Do one change to the notebook, then return all of it (the page redraws from that)."""
    conn = db.connect()
    try:
        if change:
            change(conn)
        return {"notes": notebook.active(conn), "past_experiments": notebook.past_experiments(conn),
                **notebook.check_status(conn, date.today())}
    except notebook.NoteError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    finally:
        conn.close()


@app.get("/api/notes")
def get_notes():
    return _notes_call()


@app.post("/api/notes")
def add_note(n: NoteIn):
    return _notes_call(lambda c: notebook.add(c, n.kind, n.text, date.today(), n.exercise, n.check_on))


@app.post("/api/notes/checked")
def notes_checked():
    """You went over the notes and they're still right: don't ask again for a month."""
    return _notes_call(lambda c: notebook.mark_checked(c, date.today()))


@app.post("/api/notes/{note_id}")
def edit_note(note_id: int, n: NoteEdit):
    return _notes_call(lambda c: notebook.edit(c, note_id, n.text, n.check_on))


@app.post("/api/notes/{note_id}/end")
def end_note(note_id: int):
    return _notes_call(lambda c: notebook.end(c, note_id))


@app.post("/api/notes/{note_id}/undo")
def undo_note(note_id: int):
    return _notes_call(lambda c: notebook.undo(c, note_id))


# --- bodyweight ----------------------------------------------------------------

class WeighIn(BaseModel):
    """The JSON body the weigh-in button sends: {"weight_kg": 72.4}.
    FastAPI checks it for us: a missing or non-number weight gets an automatic
    422 error before our code even runs. `date` is optional (defaults to today)."""
    weight_kg: float
    # Spelled datetime.date (not just `date`) because the field itself is named
    # `date`; inside this class, a bare `date` would mean the field, not the type.
    date: datetime.date | None = None


@app.get("/api/bodyweight")
def get_bodyweight(days: int = 30):
    conn = db.connect()
    try:
        return bodyweight.recent(conn, days=days)
    finally:
        conn.close()


@app.post("/api/bodyweight")
def post_bodyweight(weigh_in: WeighIn):
    conn = db.connect()
    try:
        saved = bodyweight.log_weight(conn, weigh_in.weight_kg, weigh_in.date)
        # `message`: shown as a notification by the iPhone weigh-in shortcut (docs/phone-shortcuts.md).
        return {"saved": saved, **bodyweight.recent(conn), "message": f"Weighed in: {weigh_in.weight_kg:g} kg"}
    except bodyweight.BodyweightError as e:
        return JSONResponse({"error": str(e), "message": f"Not saved: {e}"}, status_code=400)
    finally:
        conn.close()


@app.delete("/api/bodyweight/{day}")
def delete_bodyweight(day: date):
    conn = db.connect()
    try:
        if not bodyweight.delete_weight(conn, day):
            return JSONResponse({"error": f"No weigh-in on {day}."}, status_code=404)
        return bodyweight.recent(conn)
    finally:
        conn.close()


# --- Strong import ---------------------------------------------------------------

MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB: years of Strong history is well under 1 MB


def _strong_status(conn) -> dict:
    row = conn.execute(
        "SELECT COUNT(*) AS sets, COUNT(DISTINCT workout_start) AS workouts, MAX(date) AS last_workout "
        "FROM strong_sets"
    ).fetchone()
    notes = conn.execute("SELECT COUNT(*) FROM strong_notes").fetchone()[0]
    # imported_at = last full export (the Downloads check compares with it);
    # updated = newest Strong data of any kind, including a workout shared from the phone.
    return {**dict(row), "notes": notes, "imported_at": db.kv_get(conn, "strong_imported_at"),
            "updated": strong.last_updated(conn)}


def _download_info(conn) -> dict | None:
    """The newest strong_workouts*.csv in ~/Downloads, and whether it's newer than the last import."""
    path = strong.newest_download()
    if not path:
        return None
    modified = dt.fromtimestamp(path.stat().st_mtime).astimezone()
    imported = db.kv_get(conn, "strong_imported_at")
    return {"name": path.name, "modified_at": modified.isoformat(timespec="seconds"),
            "newer_than_import": imported is None or modified > dt.fromisoformat(imported)}


@app.get("/api/strong")
def get_strong_status():
    conn = db.connect()
    try:
        auto = strong.maybe_autoimport(conn, db.db_path().parent)   # picks up a copied-in export
        start = progress.start_date(conn)
        return {**_strong_status(conn), "auto_imported": auto, "download": _download_info(conn),
                "progress_from": start.isoformat() if start else None}
    finally:
        conn.close()


def _import_csv_bytes(conn, body: bytes) -> dict:
    """Full export → DB. Written to a temp file first and only swapped in if it parses,
    so a wrong file can't clobber a good export."""
    data_dir = db.db_path().parent
    data_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = data_dir / "strong_upload.tmp.csv"
    tmp_path.write_bytes(body)
    try:
        sets = strong.parse_strong_csv(tmp_path)
        notes = strong.parse_strong_notes(tmp_path) if strong.csv_has_notes(tmp_path) else None
    except (KeyError, ValueError, UnicodeDecodeError):
        # KeyError = a Strong column is missing (wrong file); ValueError = a bad number.
        tmp_path.unlink(missing_ok=True)
        raise strong.StrongTextError("That doesn't look like a Strong export. In Strong: Settings → Export Data.")
    if not sets:
        tmp_path.unlink(missing_ok=True)
        raise strong.StrongTextError("The file has no sets in it.")
    tmp_path.replace(data_dir / "strong_workouts.csv")  # swap in the new export
    strong.import_sets(conn, sets, notes)
    db.kv_set(conn, "strong_imported_at", db.now_iso())
    strong.mark_updated(conn, "export")
    strong.remember_file(conn, data_dir / "strong_workouts.csv")   # so auto-import won't redo it
    return {"kind": "export", "sets": len(sets), "workouts": len({s["workout_start"] for s in sets}),
            "notes": len(notes) if notes is not None else None}


@app.post("/api/strong/import")
async def import_strong(request: Request):
    """Upload from Strong: a full CSV export, or one workout's shared text (.txt).
    The kind is detected from the content.

    `async def` here (unlike /api/sync) because reading the uploaded body is an
    async operation in FastAPI. The import itself takes milliseconds.
    """
    body = await request.body()
    if not body:
        return JSONResponse({"error": "No file received."}, status_code=400)
    if len(body) > MAX_UPLOAD_BYTES:
        return JSONResponse({"error": "File is too big for a Strong export."}, status_code=413)
    text = body.decode("utf-8-sig", errors="replace")
    conn = db.connect()
    try:
        if strong.looks_like_csv(text):
            result = _import_csv_bytes(conn, body)
        else:
            try:
                parsed = strong.parse_strong_text(text)
            except strong.StrongTextError:
                raise strong.StrongTextError("That's not a Strong export (Settings → Export Data) or a workout "
                                             "shared from Strong as text.")
            result = strong.import_workout(conn, parsed)
        return {**_strong_status(conn), "result": result}
    except strong.StrongTextError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    finally:
        conn.close()


class WorkoutText(BaseModel):
    text: str


@app.post("/api/strong/preview")
def preview_workout(body: WorkoutText):
    """Read pasted workout text without saving: what will be added."""
    try:
        return strong.summarize(strong.parse_strong_text(body.text))
    except strong.StrongTextError as e:
        return JSONResponse({"error": str(e)}, status_code=400)


@app.post("/api/strong/workout")
def save_workout(body: WorkoutText):
    """Save one workout shared from Strong. Used by the paste sheet in Settings and by the
    iPhone share-sheet shortcut (docs/phone-shortcuts.md), which shows `message` as a
    notification, so every answer, good or bad, has one."""
    conn = db.connect()
    try:
        r = strong.import_workout(conn, strong.parse_strong_text(body.text))
        when = date.fromisoformat(r["date"]).strftime("%a %-d %b")
        r["message"] = (f"{'Updated' if r['replaced'] else 'Saved'} {r['name']} ({when}): "
                        f"{r['sets']} sets, {r['exercises']} exercises")
        return r
    except strong.StrongTextError as e:
        return JSONResponse({"error": str(e), "message": f"Not saved: {e}"}, status_code=400)
    finally:
        conn.close()


@app.post("/api/strong/import-download")
def import_download():
    """Import the newest Strong export in ~/Downloads (AirDropped from your phone)."""
    path = strong.newest_download()
    if not path:
        return JSONResponse({"error": "No strong_workouts…csv in your Downloads folder."}, status_code=404)
    conn = db.connect()
    try:
        return {**_strong_status(conn), "result": _import_csv_bytes(conn, path.read_bytes()), "file": path.name}
    except strong.StrongTextError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    finally:
        conn.close()


# --- food (docs/food.md) ------------------------------------------------------------------------

MAX_IMAGE_BYTES = 8 * 1024 * 1024    # photos are resized in the browser to ~200 KB; 8 MB is plenty


def _food_error(e: Exception, status: int = 400) -> JSONResponse:
    return JSONResponse({"error": str(e)}, status_code=status)


def _food_ai():
    """app/food_ai.py (the Gemini calls), imported when first needed: the app starts even if
    Gemini isn't set up, and tests can swap in a fake module through sys.modules."""
    import importlib
    return importlib.import_module("app.food_ai")


async def _image_body(request: Request) -> bytes | JSONResponse:
    """Raw image bytes from the request body (no multipart form: one less dependency)."""
    body = await request.body()
    if not body:
        return _food_error("No image received.")
    if len(body) > MAX_IMAGE_BYTES:
        return _food_error("That image is too big (max 8 MB).", 413)
    return body


class NewFoodEntry(BaseModel):
    """One thing to log. With food_id + grams the server computes the macros;
    without a food, name + kcal + protein are needed (food.create_entries checks)."""
    date: datetime.date | None = None     # see WeighIn for why it's spelled datetime.date
    meal: str | None = None
    food_id: int | None = None
    name: str | None = None
    grams: float | None = None
    kcal: float | None = None
    protein: float | None = None
    carbs: float | None = None
    fat: float | None = None
    source: str


class NewFoodEntries(BaseModel):
    entries: list[NewFoodEntry]


class FoodEntryPatch(BaseModel):
    grams: float | None = None
    meal: str | None = None
    name: str | None = None
    kcal: float | None = None
    protein: float | None = None
    carbs: float | None = None
    fat: float | None = None
    date: datetime.date | None = None


class FoodCopy(BaseModel):
    entry_ids: list[int]
    to_date: datetime.date
    meal: str | None = None


class NewFood(BaseModel):
    name: str
    barcode: str | None = None
    brand: str | None = None
    kcal: float
    protein: float
    carbs: float = 0
    fat: float = 0
    serving_g: float | None = None
    source: str = "custom"


@app.get("/api/food/day")
def food_day(day: str | None = Query(None, alias="date")):
    conn = db.connect()
    try:
        return food.day(conn, day)
    except food.FoodError as e:
        return _food_error(e)
    finally:
        conn.close()


@app.post("/api/food/entries")
def food_add(body: NewFoodEntries):
    conn = db.connect()
    try:
        items = [{k: (v.isoformat() if k == "date" and v else v) for k, v in e.model_dump().items()}
                 for e in body.entries]
        created = food.create_entries(conn, items)
        return {"created": created, "day": food.day(conn, created[0]["date"])}
    except food.FoodError as e:
        return _food_error(e)
    finally:
        conn.close()


@app.patch("/api/food/entries/{entry_id}")
def food_edit(entry_id: int, body: FoodEntryPatch):
    conn = db.connect()
    try:
        # exclude_unset: only the fields the page actually sent count as changes.
        changes = body.model_dump(exclude_unset=True)
        if changes.get("date"):
            changes["date"] = changes["date"].isoformat()
        entry = food.patch_entry(conn, entry_id, changes)
        if not entry:
            return _food_error("No such food entry.", 404)
        return {"entry": entry, "day": food.day(conn, entry["date"])}
    except food.FoodError as e:
        return _food_error(e)
    finally:
        conn.close()


@app.delete("/api/food/entries/{entry_id}")
def food_delete(entry_id: int):
    conn = db.connect()
    try:
        entry = food.delete_entry(conn, entry_id)
        if not entry:
            return _food_error("No such food entry.", 404)
        return {"day": food.day(conn, entry["date"])}
    finally:
        conn.close()


@app.post("/api/food/copy")
def food_copy(body: FoodCopy):
    conn = db.connect()
    try:
        created = food.copy_entries(conn, body.entry_ids, body.to_date.isoformat(), body.meal)
        return {"created": created, "day": food.day(conn, body.to_date.isoformat())}
    except food.FoodError as e:
        return _food_error(e)
    finally:
        conn.close()


@app.get("/api/food/search")
def food_search(q: str = "", limit: int = 20):
    conn = db.connect()
    try:
        if accounts.enabled() and not q.strip():
            return fooddb.my_foods(conn, 12)            # nothing typed yet: what this person eats most
        usda.ensure(conn)
        return fooddb.search(conn, q, max(1, min(limit, 100)))
    finally:
        conn.close()


@app.get("/api/food/foods/{food_id}")
def food_get(food_id: int):
    conn = db.connect()
    try:
        f = fooddb.get_food(conn, food_id)
        return f if f else _food_error("No such food.", 404)
    finally:
        conn.close()


@app.post("/api/food/foods")
def food_create(body: NewFood):
    if body.source not in ("label", "custom"):
        return _food_error('source must be "label" or "custom".')
    conn = db.connect()
    try:
        return fooddb.create_food(conn, body.model_dump(), source=body.source)
    except fooddb.FoodExists as e:
        return JSONResponse({"error": str(e), "food": e.food}, status_code=409)
    except fooddb.FoodDBError as e:
        return _food_error(e)
    finally:
        conn.close()


@app.get("/api/food/barcode/{code}")
def food_barcode(code: str, off: bool = True):
    """My foods first, then Open Food Facts. A plain `def`: the OFF call is slow network
    work, so FastAPI runs it in a worker thread. off=false: my foods only (the app asks
    OFF from the phone, since the IPv6-only server can't reach it)."""
    # The check digit catches a misread code before we ask anyone about it.
    if not _food_ai().ean_ok(code):
        return _food_error("That isn't a valid barcode (8, 12 or 13 digits with a correct check digit).")
    conn = db.connect()
    try:
        return fooddb.find_barcode(conn, code, ask_off=off)
    except fooddb.FoodDBError as e:
        return _food_error(e, 502)
    finally:
        conn.close()


@app.post("/api/food/barcode/{code}/off")
async def food_barcode_off(code: str, request: Request):
    """The phone looked the barcode up on Open Food Facts; save the product it found.
    Body: OFF's `product` object (or null when OFF had nothing)."""
    if not _food_ai().ean_ok(code):
        return _food_error("That isn't a valid barcode (8, 12 or 13 digits with a correct check digit).")
    try:
        product = await request.json()
    except ValueError:
        return _food_error("Send Open Food Facts' product as JSON.")
    try:
        return await run_in_threadpool(_save_off_product, code, product)
    except fooddb.FoodDBError as e:
        return _food_error(e)


@app.post("/api/food/label")
async def food_label(request: Request):
    """Photo of a nutrition label → per-100 g values to check and save (nothing saved here)."""
    body = await _image_body(request)
    if isinstance(body, JSONResponse):
        return body
    ai = _food_ai()
    try:
        # The Gemini call blocks for seconds: run it in a thread so other requests keep flowing.
        label = await run_in_threadpool(ai.read_label, body)
    except ai.FoodAIError as e:
        return _food_error(e, 502)
    return {**label, "per": "100g"}


# In an `async def` route, database work must also go through run_in_threadpool: waiting for a
# busy database (up to 15 s) right in the route would freeze the whole app, not just that request.
def _resolve_items(items: list[dict], mine: list[dict] | None = None) -> list[dict]:
    conn = db.connect()
    try:
        return fooddb.resolve_items(conn, items, mine)
    finally:
        conn.close()


def _save_off_product(code: str, product: dict | None) -> dict:
    conn = db.connect()
    try:
        return fooddb.save_off_product(conn, code, product)
    finally:
        conn.close()


def _my_foods() -> list[dict]:
    conn = db.connect()
    try:
        return fooddb.my_foods(conn)
    finally:
        conn.close()


@app.post("/api/food/photo")
async def food_photo(request: Request, hint: str | None = None):
    """Photo of a plate → items. Each item is matched to a real food when the match is
    confident (numbers from the database, source "db"); otherwise the AI's own per-100 g
    estimate is kept (source "ai") so I know to double-check it."""
    import time
    started = time.monotonic()
    body = await _image_body(request)
    if isinstance(body, JSONResponse):
        return body
    ai = _food_ai()
    try:
        items = await run_in_threadpool(ai.analyze_meal, body, (hint or "").strip() or None)
    except ai.FoodAIError as e:
        return _food_error(e, 502)
    out = await run_in_threadpool(_resolve_items, items)
    return {"items": out, "seconds": round(time.monotonic() - started, 1)}


MAX_AUDIO_BYTES = 8 * 1024 * 1024    # a minute of iPhone AAC is ~0.5 MB


@app.post("/api/food/voice")
async def food_voice(request: Request):
    """What I ate, said out loud (raw audio body) or typed (JSON {"text": ...}) → items,
    matched first to my own foods, then the food DB (fooddb.resolve_items)."""
    import time
    started = time.monotonic()
    audio, text = None, None
    if request.headers.get("content-type", "").startswith("application/json"):
        try:
            text = str((await request.json()).get("text") or "").strip()
        except ValueError:
            return _food_error("Bad request.")
        if not text:
            return _food_error("Type what you ate first.")
    else:
        audio = await request.body()
        if not audio:
            return _food_error("No recording received.")
        if len(audio) > MAX_AUDIO_BYTES:
            return _food_error("That recording is too long. Keep it under a minute.", 413)
    mine = await run_in_threadpool(_my_foods)
    ai = _food_ai()
    try:
        parsed = await run_in_threadpool(ai.parse_spoken_meal, audio, text, mine)
    except ai.FoodAIError as e:
        return _food_error(e, 502)
    items = await run_in_threadpool(_resolve_items, parsed["items"], mine)
    return {"transcript": parsed["transcript"], "meal": parsed.get("meal"), "items": items,
            "seconds": round(time.monotonic() - started, 1)}


@app.post("/api/food/barcode-photo")
async def food_barcode_photo(request: Request):
    """Fallback when live scanning fails: read the digits under the barcode from a photo."""
    body = await _image_body(request)
    if isinstance(body, JSONResponse):
        return body
    ai = _food_ai()
    try:
        code = await run_in_threadpool(ai.read_barcode, body)
    except ai.FoodAIError as e:
        return _food_error(e, 502)
    if not code:
        return _food_error("Couldn't read a barcode in that photo. Try closer, with the digits in focus.", 404)
    return {"code": code}


@app.get("/api/food/health")
def food_health_check(quick: bool = False):
    """Is food logging working? quick=true: just "I'm up" (the phone polls it after a restart)."""
    out = {"boot": food_health.BOOT_ID}
    if not quick:
        out |= {"database": food_health.check_database(), "ai": food_health.check_ai()}
    return out


@app.post("/api/restart")
def restart_app(x_coach_app: str | None = Header(None)):
    """Restart the app from the phone. The custom header is there because another website open
    in my browser could send a plain POST here, but browsers don't let it add headers."""
    if not x_coach_app:
        return _food_error("Restart only works from the app.", 403)
    try:
        food_health.restart()
    except food_health.RestartError as e:
        return _food_error(e, 409)
    return {"ok": True, "boot": food_health.BOOT_ID}


@app.get("/api/food/history")
def food_history(days: int = 28):
    conn = db.connect()
    try:
        return food.history(conn, days=days)
    finally:
        conn.close()


# --- check-ins: did I do today's workout? -------------------------------------------------------

class Checkin(BaseModel):
    status: str
    reason: str | None = None
    note: str | None = None
    date: datetime.date | None = None     # see WeighIn for why it's spelled datetime.date


@app.post("/api/checkin")
def post_checkin(body: Checkin):
    conn = db.connect()
    try:
        return checkins.set_checkin(conn, body.date or date.today(), body.status, body.reason, body.note)
    except checkins.CheckinError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    finally:
        conn.close()


@app.delete("/api/checkin/{day}")
def delete_checkin(day: date):
    conn = db.connect()
    try:
        checkins.clear_checkin(conn, day)
        return {"ok": True}
    finally:
        conn.close()


@app.get("/api/today/log")
def today_log():
    """What actually happened today: your check-in, the Strong workout with PRs, and runs
    from Garmin (so the Today card can tick off the planned run)."""
    conn = db.connect()
    try:
        today = date.today()
        strong.maybe_autoimport(conn, db.db_path().parent)
        runs = [{k: r[k] for k in ("km", "minutes", "pace", "avg_hr", "too_hard")}
                for r in week.run_details(conn, today, today)]
        return {"checkin": checkins.between(conn, today, today).get(today.isoformat()),
                "workout": progress.workout_summary(conn, today), "runs": runs}
    finally:
        conn.close()


@app.get("/api/progress/prs")
def get_prs(days: int = 28):
    conn = db.connect()
    try:
        today = date.today()
        return progress.personal_records(conn, today - timedelta(days=max(1, min(days, 3650)) - 1), today)
    finally:
        conn.close()


# --- profile, backup, phone access ---------------------------------------------------------------

@app.get("/api/profile")
def get_profile():
    conn = db.connect()
    try:
        return profile.get(conn).model_dump(mode="json")
    finally:
        conn.close()


@app.post("/api/profile")
async def save_profile(request: Request):
    try:
        changes = await request.json()
    except ValueError:
        return JSONResponse({"error": "Send the profile as JSON."}, status_code=400)
    conn = db.connect()
    try:
        return profile.save(conn, changes if isinstance(changes, dict) else {}).model_dump(mode="json")
    except profile.ProfileError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    finally:
        conn.close()


@app.get("/api/backup")
def download_backup():
    """Download a copy of your whole database. sqlite3's backup() makes a consistent copy
    even while the app is using the DB. Remembered, so Settings can say when you last
    kept a copy off the server."""
    import tempfile
    out = Path(tempfile.mkdtemp()) / f"coach-backup-{date.today().isoformat()}.db.gz"
    backup.copy_database(db.db_path(), out)
    conn = db.connect()
    try:
        db.kv_set(conn, "backup_downloaded_at", dt.now().isoformat(timespec="seconds"))
    finally:
        conn.close()
    return FileResponse(out, filename=out.name, media_type="application/gzip")


@app.get("/api/backup/status")
def backup_status():
    conn = db.connect()
    try:
        return backup.status(conn)
    finally:
        conn.close()


@app.post("/api/backup/run")
def backup_now():
    """The "Back up now" button. Same as the daily timer on the server."""
    return backup.run("button")


# --- push notifications (app/notify.py) ---------------------------------------------------------

@app.get("/sw.js")
def service_worker() -> FileResponse:
    """The service worker must be served from the site root (not /static/) so it covers every
    page. no-cache: the phone re-checks it on each visit and picks up changes."""
    return FileResponse(STATIC_DIR / "sw.js", media_type="text/javascript",
                        headers={"Cache-Control": "no-cache"})


class PushSub(BaseModel):
    subscription: dict
    device: str | None = None


@app.get("/api/push")
def push_status():
    conn = db.connect()
    try:
        return {**notify.status(conn), "public_key": notify.keys(conn)[0]}
    finally:
        conn.close()


@app.post("/api/push/subscribe")
def push_subscribe(body: PushSub):
    if accounts.enabled() and accounts.is_demo():       # one phone has one sign-up: it would replace your own
        return JSONResponse({"error": "Notifications are off in the demo."}, status_code=400)
    conn = db.connect()
    try:
        notify.subscribe(conn, body.subscription, (body.device or "")[:40] or None)
        return notify.status(conn)
    except notify.PushError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    finally:
        conn.close()


class PushEndpoint(BaseModel):
    endpoint: str


@app.post("/api/push/unsubscribe")
def push_unsubscribe(body: PushEndpoint):
    conn = db.connect()
    try:
        notify.unsubscribe(conn, body.endpoint)
        return notify.status(conn)
    finally:
        conn.close()


@app.post("/api/push/prefs")
def push_prefs(body: dict):
    conn = db.connect()
    try:
        return {"prefs": notify.set_prefs(conn, body)}
    finally:
        conn.close()


@app.post("/api/push/test")
def push_test():
    conn = db.connect()
    try:
        r = notify.send(conn, "Coach", "Test notification. If you see this, it works.")
        if not r["sent"]:
            return JSONResponse({"error": "Nothing was delivered. " + ("; ".join(r["errors"]) or
                                 "No device has notifications on."), **r}, status_code=502)
        return r
    finally:
        conn.close()


@app.get("/api/network")
def network():
    """The address to open on your phone (when LAN access is on)."""
    import socket
    ip = None
    try:
        # Opening a UDP "connection" sends nothing; it just makes the OS pick the
        # network interface (and so the IP) it would use to reach the internet.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 80))         # a reserved documentation address; never contacted
            ip = s.getsockname()[0]
    except OSError:
        pass
    port = int(os.getenv("PORT") or 8000)
    lan = _is_true(os.getenv("ALLOW_LAN"))
    ts_name = _tailscale_name()
    ts_url = None
    if ts_name and _tailscale_https(ts_name):
        ts_url = f"https://{ts_name}"            # `tailscale serve` passes it on to us (server setup)
    elif ts_name and lan:
        ts_url = f"http://{ts_name}:{port}"      # only reachable when we listen beyond localhost
    return {"lan_enabled": lan, "ip": ip, "url": f"http://{ip}:{port}" if ip else None,
            "tailscale_url": ts_url, "public_url": public_url()}


def public_url() -> str | None:
    """The app's own web address (PUBLIC_URL in .env, e.g. https://coach.oded.app), when it's
    behind Cloudflare's login (docs/server-setup.md, part E). None on the Mac."""
    return (os.getenv("PUBLIC_URL") or "").strip().rstrip("/") or None


def _tailscale_name() -> str | None:
    """This machine's Tailscale name (e.g. coach-vm.tail1234.ts.net), if Tailscale runs here.
    That address works from your phone anywhere, as long as Tailscale is on there too."""
    import json, shutil, subprocess
    exe = shutil.which("tailscale")
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "status", "--json"], capture_output=True, text=True, timeout=3)
        return (json.loads(out.stdout)["Self"]["DNSName"] or "").rstrip(".") or None
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
        return None


def _tailscale_https(name: str) -> bool:
    """Is `tailscale serve` giving this machine an https address (https://<name>)?
    Its status lists every served address, like "coach-vm.tail1234.ts.net:443"."""
    import json, shutil, subprocess
    exe = shutil.which("tailscale")
    if not exe:
        return False
    try:
        out = subprocess.run([exe, "serve", "status", "--json"], capture_output=True, text=True, timeout=3)
        return f"{name}:443" in (json.loads(out.stdout or "{}").get("Web") or {})
    except (OSError, ValueError, AttributeError, subprocess.TimeoutExpired):
        return False


def _is_true(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes", "on"}


# --- accounts: who am I, the setup, people --------------------------------------------------------------

def _accounts_only() -> JSONResponse | None:
    return None if accounts.enabled() else JSONResponse({"error": "This app has one person."}, status_code=404)


@app.get("/welcome")
def welcome_page():
    if not accounts.enabled():
        return RedirectResponse("/", status_code=302)
    return page("welcome.html")


@app.get("/api/me")
def me():
    """Who's looking, and what the pages should show them."""
    if not accounts.enabled():
        return {"accounts": False}
    p = accounts.current_person()
    conn = db.connect()
    try:
        prof = profile.get(conn)
        return {"accounts": True, "name": p["name"], "email": p["email"], "owner": p["owner"], "setup_done": prof.setup_done,
                "track_food": prof.track_food, "uses_strong": prof.uses_strong, "goal": profile.GOALS.get(prof.goal_kind),
                "tone": prof.tone, "watch": devices.status(conn),
                "has_plan": conn.execute("SELECT 1 FROM plans LIMIT 1").fetchone() is not None}
    finally:
        conn.close()


@app.get("/api/setup")
def get_setup():
    if refused := _accounts_only():
        return refused
    conn = db.connect()
    try:
        return {"name": accounts.current_person()["name"], "draft": profile.draft(conn), "goals": profile.GOALS,
                "health": profile.HEALTH, "min_age": profile.min_age(), "watch": devices.status(conn), "setup_done": profile.get(conn).setup_done,
                "ai_paid": gemini_coach.paid(), "ai_ready": gemini_coach.available()["ready"], "owner_name": next((p["name"] for p in accounts.people() if p["owner"]), "the owner"),
                "has_plan": conn.execute("SELECT 1 FROM plans LIMIT 1").fetchone() is not None}
    finally:
        conn.close()


@app.post("/api/setup/draft")
def save_setup_draft(body: dict):
    if refused := _accounts_only():
        return refused
    conn = db.connect()
    try:
        profile.save_draft(conn, body)
        return {"ok": True}
    except profile.ProfileError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    finally:
        conn.close()


class Body(BaseModel):
    """What the calorie suggestion needs."""
    sex: Literal["female", "male"] | None = None
    birth_date: datetime.date
    height_cm: float = Field(ge=120, le=230)
    weight_kg: float = Field(ge=30, le=250)
    goal_kind: Literal["muscle", "strength", "fat_loss", "running", "health"]
    days_per_week: int = Field(ge=1, le=6)
    activity: Literal["sitting", "standing", "physical"]
    health: list[str] = []


@app.post("/api/setup/suggest")
def suggest_targets(b: Body):
    try:
        years = profile.check_age(b.birth_date, date.today())
    except profile.ProfileError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    return profile.suggest(b.sex, years, b.height_cm, b.weight_kg, b.goal_kind, b.days_per_week, b.activity, b.health)


@app.post("/api/setup/finish")
def finish_setup(body: dict):
    if refused := _accounts_only():
        return refused
    conn = db.connect()
    try:
        return profile.finish_setup(conn, body, date.today()).model_dump(mode="json")
    except (profile.ProfileError, food.FoodError, bodyweight.BodyweightError) as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    finally:
        conn.close()


class FirstPlan(BaseModel):
    change: str = Field(default="", max_length=500)        # what should be different from the one they just got


@app.post("/api/coach/first-plan")
def first_plan(body: FirstPlan | None = None):
    """The coach writes somebody's first week, right after the setup, or changes the one it just
    wrote. A button, like every coach call."""
    if refused := _accounts_only():
        return refused
    if not _setup_done():
        return JSONResponse({"error": "Finish the setup first."}, status_code=400)
    try:
        return {"id": coach.start("first", (body.change.strip() if body else "") or None)}
    except coach.CoachError as e:
        return _coach_error(e, 409)


class Targets(BaseModel):
    kcal: float
    protein: float


@app.post("/api/food/targets")
def save_targets(t: Targets):
    conn = db.connect()
    try:
        if accounts.enabled():
            profile.check_food_target(conn, t.kcal, date.today())
        return food.set_targets(conn, t.kcal, t.protein)
    except profile.ProfileError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    except food.FoodError as e:
        return _food_error(e)
    finally:
        conn.close()


class NewPerson(BaseModel):
    email: str
    name: str


def _people() -> dict:
    """For the owner: who has an account and what their AI costs. Never what's in their app."""
    out = []
    for p in accounts.people(include_inactive=True):
        with accounts.as_person(p["id"]):
            conn = db.connect()
            try:
                cost = usage.totals(conn, date.today().replace(day=1))["cost_usd"]
            finally:
                conn.close()
        out.append({**p, "ai_cost_usd": cost})
    return {"people": out, "limit_usd": usage.limit_usd(), "ai_paid": gemini_coach.paid(),
            "has_demo": accounts.demo() is not None}


class DemoStep(BaseModel):
    do: Literal["new", "back", "exit"]


@app.post("/api/demo")
def demo_step(s: DemoStep):
    """The owner walks through the sign-up as somebody new, goes back into that demo, or leaves it."""
    if refused := _accounts_only():
        return refused
    if s.do == "new" or (s.do == "back" and not accounts.demo()):
        accounts.new_demo()
    r = JSONResponse({"go": "/settings" if s.do == "exit" else "/welcome" if s.do == "new" else "/"})
    if s.do == "exit":
        r.delete_cookie(accounts.DEMO_COOKIE)
    else:                       # lax, not strict: coming back from Google (Fitbit) must still be the demo
        r.set_cookie(accounts.DEMO_COOKIE, "1", max_age=30 * 86400, httponly=True, samesite="lax",
                     secure=(os.getenv("PUBLIC_URL") or "").startswith("https"))
    return r


@app.get("/api/people")
def list_people():
    return _accounts_only() or _people()


@app.post("/api/people")
def add_person(p: NewPerson):
    if refused := _accounts_only():
        return refused
    try:
        accounts.add(p.email, p.name)
    except accounts.AccountError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    return _people()


class PersonState(BaseModel):
    active: bool


@app.post("/api/people/{person_id}")
def change_person(person_id: str, s: PersonState):
    if refused := _accounts_only():
        return refused
    try:
        accounts.set_active(person_id, s.active)
    except accounts.AccountError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    return _people()


# --- connecting a watch -------------------------------------------------------------------------------------

@app.get("/api/devices")
def device_status():
    if refused := _accounts_only():
        return refused
    conn = db.connect()
    try:
        return devices.status(conn)
    finally:
        conn.close()


class GarminKey(BaseModel):
    key: str


@app.post("/api/devices/garmin")
def connect_garmin(body: GarminKey):
    if refused := _accounts_only():
        return refused
    conn = db.connect()
    try:
        garmin.connect_key(conn, body.key)
        devices.set_device(conn, "garmin")
        return devices.status(conn)
    except garmin.GarminError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    except httpx.HTTPError:
        return JSONResponse({"error": "Couldn't reach Garmin. Try again."}, status_code=502)
    finally:
        conn.close()


@app.post("/api/devices/fitbit")
def connect_fitbit():
    """Gives the address of Google's "allow this app?" page."""
    if refused := _accounts_only():
        return refused
    conn = db.connect()
    try:
        return {"url": fitbit.connect_url(conn)}
    except fitbit.FitbitError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    finally:
        conn.close()


@app.get(fitbit.CALLBACK)
def fitbit_callback(code: str | None = None, state: str | None = None):
    """Google sends the person back here. The page then says how it went (?watch=…)."""
    if refused := _accounts_only():
        return refused
    conn = db.connect()
    try:
        has_plan = conn.execute("SELECT 1 FROM plans LIMIT 1").fetchone()
        back = "/settings" if has_plan else "/welcome"           # still in the setup, or later
        try:
            fitbit.finish(conn, code, state)
        except fitbit.FitbitError as e:
            db.kv_set(conn, "connect_error", str(e))
            return RedirectResponse(f"{back}?watch=failed", status_code=303)
        except httpx.HTTPError:
            db.kv_set(conn, "connect_error", "Couldn't reach Google. Try again.")
            return RedirectResponse(f"{back}?watch=failed", status_code=303)
        devices.set_device(conn, "fitbit")
    finally:
        conn.close()
    accounts.background(_startup_sync)
    return RedirectResponse(f"{back}?watch=fitbit", status_code=303)


@app.get("/api/devices/error")
def connect_error():
    conn = db.connect()
    try:
        return {"error": db.kv_get(conn, "connect_error")}
    finally:
        conn.close()


@app.post("/api/devices/apple")
def connect_apple():
    """What to fill in in Health Auto Export. The key is shown this once; asking again makes a new one."""
    if refused := _accounts_only():
        return refused
    conn = db.connect()
    try:
        if not devices.status(conn)["apple_ready"]:
            return JSONResponse({"error": "Apple Watch isn't switched on in this app yet."}, status_code=400)
        devices.set_device(conn, "apple")
    finally:
        conn.close()
    return {"url": f"{public_url()}/api/apple/health", "headers": {
        "CF-Access-Client-Id": os.environ["UPLOAD_CLIENT_ID"], "CF-Access-Client-Secret": os.environ["UPLOAD_CLIENT_SECRET"],
        "X-Upload-Key": accounts.new_upload_key(accounts.current_id())}}


@app.post("/api/devices/none")
def disconnect_watch():
    if refused := _accounts_only():
        return refused
    conn = db.connect()
    try:
        devices.set_device(conn, None)
        return devices.status(conn)
    finally:
        conn.close()


@app.post("/api/apple/health")
async def apple_upload(request: Request):
    """Health Auto Export posts here. Who it is comes from the upload key (accounts.py)."""
    if refused := _accounts_only():
        return refused
    size = request.headers.get("content-length", "")
    if size.isdigit() and int(size) > apple_health.MAX_BYTES:
        return JSONResponse({"error": "That's too much at once. Send fewer days."}, status_code=413)
    body = await request.body()

    def store():
        conn = db.connect()
        try:
            return apple_health.save(conn, body)
        finally:
            conn.close()
    try:
        return await run_in_threadpool(store)
    except apple_health.AppleError as e:
        return JSONResponse({"error": str(e)}, status_code=400)


# --- tracking a workout (app/tracker.py) ---------------------------------------------------------------------

@app.get("/api/track")
def track_start():
    """Today's plan with last time's numbers, and every exercise you can add."""
    conn = db.connect()
    try:
        return tracker.start_view(conn, date.today())
    finally:
        conn.close()


@app.post("/api/track")
def track_save(w: tracker.Workout):
    conn = db.connect()
    try:
        return tracker.save(conn, w)
    except tracker.TrackError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    finally:
        conn.close()


@app.get("/api/track/day")
def track_day(day: date | None = None):
    conn = db.connect()
    try:
        return {"workouts": tracker.tracked(conn, day or date.today())}
    finally:
        conn.close()


class WorkoutKey(BaseModel):
    workout_start: str


@app.post("/api/track/delete")
def track_delete(k: WorkoutKey):
    conn = db.connect()
    try:
        if not tracker.delete(conn, k.workout_start):
            return JSONResponse({"error": "That workout isn't there any more."}, status_code=404)
        return {"ok": True}
    finally:
        conn.close()


def main() -> None:
    # Localhost by default: 127.0.0.1 means only this Mac can open the app.
    # ALLOW_LAN=true switches to 0.0.0.0 so your phone on the home Wi-Fi can reach it.
    # On the server it's ALLOW_LAN=true too: Google's firewall blocks everything from the
    # internet, so only devices on your Tailscale network can reach it.
    allow_lan = _is_true(os.getenv("ALLOW_LAN"))
    # "" = every address, IPv4 and IPv6 (asyncio opens one socket per family; "::" would be
    # IPv6 only, and Tailscale gives the phone an IPv4 100.x address).
    host = "" if allow_lan else "127.0.0.1"
    port = int(os.getenv("PORT", "8000"))

    if allow_lan:
        print(f"LAN access ON: open http://<this Mac's IP>:{port} on your phone")
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    main()
