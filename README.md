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

3. Create a file named `.env` in the project folder with your settings. It's gitignored, so it never goes to GitHub:

   ```
   # Garmin Connect Personal API key (required for sync)
   GARMIN_API_KEY=paste-your-key-here

   # Optional. Port the app runs on (default 8000).
   PORT=8000

   # Optional. false = only this Mac can open the app (default).
   # true = phones on your home Wi-Fi can open it too.
   ALLOW_LAN=false
   ```

   Get the key at [Garmin Connect → Personal API Key](https://connect.garmin.com/app/settings/personalApiToken). It's shown only once, so paste it straight into `.env`.

## Run

```bash
uv run python -m app.main
```

Open http://127.0.0.1:8000. Five tabs at the bottom:
- **Today:** today's workout, weigh-in + Sync, the readiness call (train / go lighter / rest) from last night's sleep, HRV, Body Battery and resting HR, and this week's progress.
- **Week:** the plan for Sunday → Saturday next to what you actually did (from Strong and Garmin).
- **Progress:** lift charts (best set per session as est. 1RM), stalled lifts, bodyweight, sleep, HRV and resting HR. Drag across any chart to see the exact value and date.
- **Coach:** ask your AI coach anything, run the weekly review (Saturday = review day + next week's plan), and approve or dismiss its plan changes.
- **Settings:** theme (System / Light / Dark), Strong upload, Garmin sync.

Stop the server with `Ctrl+C`.

On start, the app syncs Garmin in the background (unless it synced in the last 30 minutes). Turn that off with `SYNC_ON_START=false` in `.env`.

Quick backend check from another Terminal tab: `curl http://127.0.0.1:8000/api/health` should print `{"status":"ok"}`.

## Garmin sync

Uses the official Garmin Connect Personal API with the key in `.env`. Data is cached in `data/coach.db` (gitignored).

```bash
uv run python -m app.garmin sync     # pull new data
uv run python -m app.garmin status   # what's stored + last sync dates
```

- **First sync** pulls the last 30 days. **Later syncs** pull only from a few days before the last sync up to today. The overlap catches late updates, like last night's sleep or today's still-filling summary.
- Force a full re-pull with `--days N`, e.g. `sync --days 30`.
- What it pulls: activities, sleep, HRV, and daily summaries (resting HR, steps, stress, Body Battery).
- The 24h access token is cached in the DB and renewed automatically. If your API key expires, the sync tells you to make a new one at [Garmin Connect](https://connect.garmin.com/app/settings/personalApiToken).
- While the app is running, `curl -X POST http://127.0.0.1:8000/api/sync` does the same sync. The Sync button comes with the dashboard.

## Strong workouts

Lifts are logged in the [Strong](https://www.strong.app/) app and imported from its CSV export (Strong → Settings → Export Data).

- **In the app:** Settings → **Upload Strong export**, then pick the file. The latest export is also saved as `data/strong_workouts.csv`.
- **From Terminal:**
  ```bash
  uv run python -m app.strong import data/strong_workouts.csv
  ```
- Re-importing is always safe: the newest export replaces everything (Strong exports your full history every time).

## Training plan

Each week (Sunday → Saturday) has a plan: the day's lifts with sets × reps × weight and effort, runs with heart-rate targets, and the week's focus notes.

- The starting plan lives in [app/seed_plan.json](app/seed_plan.json). Edit it to change your default week, then restart the app.
- A week with no saved plan reuses the most recent one, so there's never an empty week.
- `POST /api/plan` saves a full week (the coach will use this in milestone 6). Plans that don't match the expected shape are rejected with the exact field that's wrong.

## Coach (AI, uses your Claude Pro plan)

The coach runs through the Claude Code command line tool (`claude -p`) with your Pro login, so there are no API costs. It only runs when you press a button.

**One-time setup:**
```bash
curl -fsSL https://claude.ai/install.sh | bash
```
Open a new Terminal window, then run `claude` once and log in with your Pro account. Check with `claude --version`. The Coach tab shows "Ready" once it's set up.

- **Ask your coach** (Coach tab, or "Ask the coach about today" on Today): it sees all your data and its earlier answers, and can change this week's plan. Changes are shown first; nothing applies until you press **Apply plan**.
- **Weekly review:** any day as a check-in. **On Saturday** it's review day: sync Garmin, upload Strong, run the review, and it writes next week's plan for you to approve.
- Before every coach call the app syncs Garmin if the last sync is over 30 minutes old. The coach is told how fresh every data source is, and will call you out for stale data.
- Its rules and voice live in [prompts/](prompts/): `coaching_rules.md` (who you are, the rules, the tone), `weekly_review.md`, `ask_coach.md`. Edit them to change how the coach behaves.
- Optional `.env` settings: `COACH_MODEL` (e.g. `opus`), `COACH_REVIEW_TIMEOUT` / `COACH_ASK_TIMEOUT` in seconds.

## Watch (intervals.icu → Garmin)

Garmin's Personal API is read-only, so the app sends your plan through **intervals.icu** (an official Garmin partner), which passes it to Garmin Connect and your watch.

**One-time setup:** create a free intervals.icu account; in its settings connect Garmin Connect with **upload workouts** on, set max HR (206) for running, and create an API key (Settings → Developer Settings). Add it to `.env`:
```
INTERVALS_API_KEY=your-key
```
Restart the app, then Settings → **Test connection** should show Garmin connected and upload on.

- **Week tab → Send week to Garmin:** runs go as step-by-step workouts with heart-rate targets (% of your max HR); gym days as named workouts ("Push A") with the exercises in the notes; rest days send nothing; past days are never changed. Sending again updates instead of duplicating, and removes workouts that left the plan. The card says when the plan changed since the last send.
- **Copy workout** under each run shows the exact workout text, to paste into intervals.icu by hand.
- **Progress → Runs:** time in each heart-rate zone per run, "too hard" flags for easy runs over their cap, and running efficiency (metres per heartbeat) over time. The coach gets the same analysis.

## Bodyweight

Type your weight next to **Weigh in** each morning. One entry per day: saving again the same day replaces it. The card shows your 7-day average and the change vs the week before. That trend is what matters, not single days.

## Tests

```bash
uv run pytest
```

Tests use fake data and a temporary database, so they never call Garmin or Claude, or touch `data/coach.db`.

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
