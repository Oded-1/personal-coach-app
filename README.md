# Personal Coach App

A local-only web app that acts as my training coach. It pulls my Garmin data (official Personal API), lets me log lifts and bodyweight, shows it all on a dashboard, and uses the Claude Code CLI (`claude -p`) to review my week and write next week's plan.

Single user, runs on my Mac, not deployed anywhere.

## Status

Early setup. See [CLAUDE.md](CLAUDE.md) for the full spec and build order.

## Tech

- Python 3.12+, FastAPI, SQLite
- Plain HTML/CSS/JS + Chart.js (no build step)
- `uv` for packages
- Coach runs through the Claude Code CLI in headless mode (Pro plan, no API credits)

## Setup (macOS, Terminal)

1. Install [uv](https://docs.astral.sh/uv/) (one time), then close and reopen Terminal:

   ```bash
   curl -LsSf https://astral.sh/uv/install.sh | sh
   ```

2. Get the code and install dependencies. `uv sync` also downloads Python 3.12 if you don't have it:

   ```bash
   git clone https://github.com/Oded-1/personal-coach-app.git
   cd personal-coach-app
   uv sync
   ```

3. Create your settings file and fill in your Garmin API key:

   ```bash
   cp .env.example .env
   ```

## Run

```bash
uv run python -m app.main
```

Open http://127.0.0.1:8000. You should see "Personal Coach" with **Server check: ok**. Stop the server with `Ctrl+C`.

Quick backend check from another Terminal tab: `curl http://127.0.0.1:8000/api/health` should print `{"status":"ok"}`.

### Using it from your phone

Set `ALLOW_LAN=true` in `.env` and restart. Find your Mac's IP with `ipconfig getifaddr en0`, then open `http://<that IP>:8000` on your phone (same Wi-Fi only). macOS may ask whether to allow incoming connections; click Allow.

## Project layout

```
app/        Python backend (FastAPI)
static/     web pages, CSS, JS
prompts/    coach prompt files (milestone 6)
tests/      tests
```

## Privacy

`.env` (secrets) and the SQLite database (personal health data) are gitignored and never committed.
