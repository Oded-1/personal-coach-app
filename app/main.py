"""FastAPI entry point.

Run it with:  uv run python -m app.main
Then open:    http://127.0.0.1:8000
"""

import os
from pathlib import Path

import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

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
