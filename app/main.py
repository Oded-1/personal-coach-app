"""FastAPI entry point.

Run it with:  uv run python -m app.main
Then open:    http://127.0.0.1:8000
"""

import os
import threading
from pathlib import Path

import httpx
import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app import garmin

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
