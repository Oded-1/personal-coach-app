"""FastAPI entry point.

Run it with:  uv run python -m app.main
Then open:    http://127.0.0.1:8000
"""

import datetime
import os
import threading
from contextlib import asynccontextmanager
from datetime import date, datetime as dt, timedelta, timezone
from pathlib import Path

import httpx
import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ValidationError

from app import bodyweight, coach, db, garmin, intervals, plan, progress, readiness, strong, week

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
    On start: sync Garmin in a background thread, so the page opens instantly
    instead of waiting for Garmin."""
    if _should_sync_on_start():
        threading.Thread(target=_startup_sync, daemon=True).start()
    yield


app = FastAPI(title="Personal Coach", lifespan=lifespan)

# Everything in static/ (CSS, JS, later Chart.js pages) is served under /static/...
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
def index() -> FileResponse:
    """The home page: today's workout first, then quick actions and data."""
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/plan")
def plan_page() -> FileResponse:
    """The whole week's plan, Sunday to Saturday."""
    return FileResponse(STATIC_DIR / "plan.html")


@app.get("/progress")
def progress_page() -> FileResponse:
    """Lift progress, stalled lifts, bodyweight and recovery trends."""
    return FileResponse(STATIC_DIR / "progress.html")


@app.get("/coach")
def coach_page() -> FileResponse:
    """Weekly review and Ask coach."""
    return FileResponse(STATIC_DIR / "coach.html")


@app.get("/settings")
def settings_page() -> FileResponse:
    """Theme, Strong import and Garmin sync."""
    return FileResponse(STATIC_DIR / "settings.html")


@app.get("/api/health")
def health() -> dict[str, str]:
    """Tiny 'are you alive?' check. Handy for testing and debugging."""
    return {"status": "ok"}


# Only one sync at a time: double-clicking Sync shouldn't double the Garmin calls.
_sync_lock = threading.Lock()


@app.post("/api/sync")
def sync_garmin():
    """Pull new Garmin data. A plain `def` (not async) on purpose: FastAPI runs it
    in a worker thread, so the slow network calls don't freeze the rest of the app."""
    if not _sync_lock.acquire(blocking=False):
        return JSONResponse({"error": "A sync is already running."}, status_code=409)
    try:
        result = garmin.run_sync()
        return {**result, "last_synced": _last_synced()}
    except garmin.GarminAuthError as e:
        return JSONResponse({"error": str(e)}, status_code=401)
    except garmin.GarminRateLimited as e:
        return JSONResponse({"error": str(e)}, status_code=429)
    except garmin.GarminError as e:
        return JSONResponse({"error": str(e)}, status_code=502)
    except httpx.HTTPError:
        return JSONResponse({"error": "Couldn't reach Garmin. Check your internet."}, status_code=502)
    finally:
        _sync_lock.release()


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
        result = garmin.run_sync()
        print(f"Startup sync: {result['counts']}")
    except (garmin.GarminError, httpx.HTTPError) as e:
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
    """Planned vs done for the week containing `day` (default: this week)."""
    conn = db.connect()
    try:
        return week.week_summary(conn, day or date.today(), date.today())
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
    """Is the coach ready, how fresh is the data, is it Saturday, is something running."""
    conn = db.connect()
    try:
        today = date.today()
        pending = conn.execute("SELECT id, kind, plan_week FROM coach_runs WHERE plan_status = 'proposed' "
                               "ORDER BY id DESC LIMIT 1").fetchone()
        return {
            **coach.coach_available(),
            "freshness": coach.freshness(conn, today),
            "is_saturday": today.weekday() == 5,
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
    conn = db.connect()
    try:
        return coach.apply_plan(conn, run_id, date.today())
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
        return {"saved": saved, **bodyweight.recent(conn)}
    except bodyweight.BodyweightError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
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
    return {**dict(row), "imported_at": db.kv_get(conn, "strong_imported_at")}


@app.get("/api/strong")
def get_strong_status():
    conn = db.connect()
    try:
        return _strong_status(conn)
    finally:
        conn.close()


@app.post("/api/strong/import")
async def import_strong(request: Request):
    """Upload a Strong CSV export (the raw file as the request body).

    Uses your parse_strong_csv + import_sets. The file is saved next to the DB as
    strong_workouts.csv (gitignored), so the latest export is always on disk too.
    It's written to a temp file first and only replaces the old one if it parses,
    so a wrong file can't clobber a good one.

    `async def` here (unlike /api/sync) because reading the uploaded body is an
    async operation in FastAPI. The import itself takes milliseconds.
    """
    body = await request.body()
    if not body:
        return JSONResponse({"error": "No file received."}, status_code=400)
    if len(body) > MAX_UPLOAD_BYTES:
        return JSONResponse({"error": "File is too big for a Strong export."}, status_code=413)

    data_dir = db.db_path().parent
    data_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = data_dir / "strong_upload.tmp.csv"
    tmp_path.write_bytes(body)
    try:
        sets = strong.parse_strong_csv(tmp_path)
    except (KeyError, ValueError, UnicodeDecodeError):
        # KeyError = a Strong column is missing (wrong file); ValueError = a bad number.
        tmp_path.unlink(missing_ok=True)
        return JSONResponse(
            {"error": "That doesn't look like a Strong export. In Strong: Settings → Export Data."},
            status_code=400,
        )
    if not sets:
        tmp_path.unlink(missing_ok=True)
        return JSONResponse({"error": "The file has no sets in it."}, status_code=400)

    tmp_path.replace(data_dir / "strong_workouts.csv")  # swap in the new export
    conn = db.connect()
    try:
        strong.import_sets(conn, sets)
        db.kv_set(conn, "strong_imported_at", db.now_iso())
        return _strong_status(conn)
    finally:
        conn.close()


def _is_true(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes", "on"}


def main() -> None:
    # Localhost by default: 127.0.0.1 means only this Mac can open the app.
    # ALLOW_LAN=true switches to 0.0.0.0 so your phone on the home Wi-Fi can reach it.
    allow_lan = _is_true(os.getenv("ALLOW_LAN"))
    host = "0.0.0.0" if allow_lan else "127.0.0.1"
    port = int(os.getenv("PORT", "8000"))

    if allow_lan:
        print(f"LAN access ON: open http://<this Mac's IP>:{port} on your phone")
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    main()
