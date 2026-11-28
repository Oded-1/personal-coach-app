"""FastAPI entry point.

Run it with:  uv run python -m app.main
Then open:    http://127.0.0.1:8000
"""

import datetime
import os
import threading
from datetime import date
from pathlib import Path

import httpx
import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app import bodyweight, db, garmin, strong

# Read settings/secrets from .env into environment variables.
# Existing environment variables win, so .env never overrides something set on purpose.
load_dotenv()

# Paths are built from this file's location, so the app works no matter
# which folder you start it from.
ROOT_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = ROOT_DIR / "static"

app = FastAPI(title="Personal Coach")

# Everything in static/ (CSS, JS, later Chart.js pages) is served under /static/...
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
def index() -> FileResponse:
    """The home page. Plain HTML for now; the dashboard replaces it in milestone 4."""
    return FileResponse(STATIC_DIR / "index.html")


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
        return garmin.run_sync()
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
