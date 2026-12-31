# Personal Coach App

A local-only web app that acts as my training coach. It pulls my Garmin data (official Personal API), lets me log lifts and bodyweight, shows it all on a dashboard, and uses the Claude Code CLI (`claude -p`) to review my week and write next week's plan.

Single user. Runs on my Mac, or 24/7 on a free Google Cloud VM that only I can reach (behind a Cloudflare login): see [docs/server-setup.md](docs/server-setup.md).

## Status

Milestones 1–8 done, milestone 9 (server + automatic backups) built: Garmin sync, Strong import, plan, dashboard, AI coach, watch sync and polish. See [CLAUDE.md](CLAUDE.md) for the full spec.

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
- **Today:** today's workout (or what you logged, with PRs and notes) whether it's uploaded yet, "Not training today?" (skip + why), weigh-in + Sync, the readiness call (train / go lighter / rest) from last night's sleep, HRV, Body Battery and resting HR, and this week's progress.
- **Week:** the plan for Sunday → Saturday next to what you actually did (from Strong and Garmin).
- **Progress:** recent PRs, lift charts (best set per session as est. 1RM), stalled lifts, bodyweight, sleep, HRV and resting HR. Drag across any chart to see the exact value and date.
- **Coach:** ask your AI coach anything, run the weekly review (Saturday = review day; Friday to Sunday it also writes your next plan), and approve or dismiss its plan changes.
- **Settings:** a setup checklist, theme (System / Light / Dark), the coach's notebook (what it remembers about you), your profile (height, date of birth, weight-gain target, rest day, goal, max HR, LTHR), coach login status, watch, Strong upload, Garmin sync, the phone link and a database backup.

Stop the server with `Ctrl+C`.

On start, the app syncs Garmin in the background (unless it synced in the last 30 minutes). Turn that off with `SYNC_ON_START=false` in `.env`. Opening the Today page also syncs quietly if the last sync is over 2 hours old.

Banners tell you when something needs you: no weigh-in today, a newer Strong export in Downloads, the coach login running out within a week, or the server not answering (offline).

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
- **Notes:** turn on notes in Strong's export. Workout and exercise notes are imported and the coach reads them.
- **Newer export in Downloads:** the app spots `strong_workouts*.csv` in `~/Downloads` and offers a one-tap import (Today banner or Settings).
- **Copied into `data/`:** a newer `data/strong_workouts.csv` is imported automatically on start.
- **One workout at a time:** in Strong open a workout → Share → copy as text, then **Log a workout from Strong…** on Today (or Settings) and paste it, or pick the `.txt` file. You see a preview before saving; adding the same workout again replaces it.
- **Straight from Strong's share sheet (iPhone):** a Shortcut called **Send to Coach** sends the workout to the app with no copy-paste and shows a notification. Setup (plus a weigh-in that pops up when you open Strong): [docs/phone-shortcuts.md](docs/phone-shortcuts.md). Settings shows when Strong data last came in and how (full export or shared workout); the coach counts either as fresh.

## Notifications (iPhone)
Settings → **Notifications** → **Turn on** (open the app from its home-screen icon, https address). Three kinds, each with its own switch: **something broke** (backups failing, Claude login ending within a week), **Saturday review day** (09:00) and **evening** (21:00: a lift day planned but nothing logged). Each is sent at most once a day by a 15-minute timer on the server (`deploy/coach-notify.timer`). The rules and their times live at the top of `app/notify_rules.py`. Test: **Send a test notification**, or on the server `python -m app.notify facts` to see what's due.

## Check-ins

The app knows you trained when the workout arrives from Strong, so there's nothing to tick off. If you skip, tap **Not training today?** on Today (or **I skipped it** on a past day in Week) and pick why: tired / sick / no time / sore / injury / other + a note. The coach sees the reason. Strong data always wins over a skip. A workout counts as the planned one if it shares an exercise or mostly trains the same thing (e.g. seated leg press on leg day).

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
- **Weekly review:** any day as a check-in. **Saturday** is review day: sync Garmin, upload Strong, run the review, and it writes next week's plan for you to approve. Friday works too, and on Sunday it reviews last week and plans the week that starts today.
- **Training blocks:** when there's no block running, the review also writes one: 4–6 weeks with one goal. It starts when you apply that plan. See it on the Week page.
- **Problems:** Today shows a card when something goes wrong (short nights, missed workouts, a bad session, flat weight, a stalled lift). "Ask your coach" fills in the question; you send it.
- Before every coach call the app syncs Garmin if the last sync is over 30 minutes old. The coach is told how fresh every data source is, and will call you out for stale data.
- Its rules and voice live in [prompts/](prompts/): `coaching_rules.md` (who you are, the rules, the tone), `weekly_review.md`, `ask_coach.md`. Edit them to change how the coach behaves.
- Optional `.env` settings: `COACH_MODEL` (e.g. `opus`), `COACH_REVIEW_TIMEOUT` / `COACH_ASK_TIMEOUT` in seconds.

## Own web address (optional)

`PUBLIC_URL=https://coach.oded.app` in the server's `.env` tells the app its address (Settings shows it, notifications use it). The setup itself (Cloudflare Tunnel + login): `docs/server-setup.md`, part E.

## Watch (intervals.icu → Garmin)

Garmin's Personal API is read-only, so the app sends your plan through **intervals.icu** (an official Garmin partner), which passes it to Garmin Connect and your watch.

**One-time setup:** create a free intervals.icu account; in its settings connect Garmin Connect with **upload workouts** on, set max HR and **LTHR (181)** for running, the same as Garmin, and create an API key (Settings → Developer Settings). Add it to `.env`:
```
INTERVALS_API_KEY=your-key
```
Restart the app, then Settings → **Test connection** should show Garmin connected and upload on.

- **Week tab → Send week to Garmin:** runs go as step-by-step workouts with heart-rate targets (% of your LTHR, like Garmin's zones); gym days as named workouts ("Push A") with the exercises in the notes; rest days send nothing; past days are never changed. Sending again updates instead of duplicating, and removes workouts that left the plan. The card says when the plan changed since the last send.
- **Auto-send:** turn on "Send to Garmin after applying a coach plan" in Settings → Watch and applying a coach plan sends it right away.
- **Copy workout** under each run shows the exact workout text, to paste into intervals.icu by hand.
- **Progress → Runs:** time in each heart-rate zone per run, "too hard" flags for easy runs over their cap, and running efficiency (metres per heartbeat) over time. The coach gets the same analysis.

## Food

The **Food** tab: recent foods (one tap), search, meal photo, barcode scan, copy from past days, quick add. Details and the why: `docs/food.md`.

One-time setup:
1. Get a free Gemini API key at [Google AI Studio](https://aistudio.google.com/apikey) (used for meal photos, nutrition labels and barcode photos) and add it to `.env`:
   ```
   GEMINI_API_KEY=...
   ```
   Optional: `FOOD_AI_MODEL` (default `gemini-flash-lite-latest`).
2. Import Israel's national nutrient database (Tzameret, ~4,600 foods, about 10 s, safe to re-run):
   ```bash
   uv run python -m app.fooddb import-tzameret
   ```
   On the server (IPv6 only; data.gov.il has no IPv6) download on the Mac and copy the file over:
   ```bash
   uv run python -m app.fooddb dump-tzameret /tmp/tzameret.json
   scp /tmp/tzameret.json coach-vm:/tmp/ && ssh coach-vm 'cd coach-app && ~/.local/bin/uv run --no-dev python -m app.fooddb import-tzameret --from /tmp/tzameret.json'
   ```

Barcodes are looked up in your own foods (server), then Open Food Facts (from the phone, because OFF has no IPv6 address). Unknown ones: photograph the label once and name it.
To re-run the photo-model benchmark: `uv run python -m bench.food_photo score` (see `bench/food_photo.py`).

## Bodyweight

Type your weight next to **Weigh in** each morning. One entry per day: saving again the same day replaces it. The card shows your 7-day average and the change vs the week before. That trend is what matters, not single days.

## Tests

```bash
uv run pytest
```

Tests use fake data and a temporary database, so they never call Garmin or Claude, or touch `data/coach.db`.

### Using it from your phone

Set `ALLOW_LAN=true` in `.env` and restart. Settings → **On your phone** shows the address to open (same Wi-Fi only; or find your Mac's IP with `ipconfig getifaddr en0`). macOS may ask whether to allow incoming connections; click Allow. In Safari use Share → **Add to Home Screen** to get it as an app icon.

## Running it on a server (free, private)

Step by step in [docs/server-setup.md](docs/server-setup.md): a free Google Cloud e2-micro with **no IPv4 address** (that's what keeps it at $0), Tailscale so only your devices can reach it, a 1-year Claude token, and the app + daily backups as services. Code gets there with `git push vm main` (the server can't reach GitHub), via your `deploy/update.sh` (`tasks/09-update-script.md`).

Extra `.env` settings on the server: `BACKUP_BUCKET`, `CLAUDE_CODE_OAUTH_TOKEN`, `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1`. Optional anywhere: `BACKUP_DIR` (default `data/backups`).

## Backups

Every backup has **everything**: plans and their history, coach answers, check-ins, weigh-ins, profile, Garmin and Strong data. Two files: `coach-<date>.db.gz` (the whole database, for restoring) and `coach-<date>.json` (only what exists nowhere else, readable in any editor; no secrets).

- **On the server:** automatically every day at 04:00 (and before each update) to your Cloud Storage bucket, which keeps 30 days. Today warns if no backup has worked for 2 days.
- **Settings → Back up now** any time. **Download** gives you a copy on your phone or Mac.
- Command line: `uv run python -m app.backup run | list | fetch NAME | check FILE | restore FILE`. On the server, `bash deploy/restore.sh` does the whole restore (it keeps your current database too).

## Project layout

```
app/        Python backend (FastAPI)
static/     web pages, CSS, JS
prompts/    coach prompt files
deploy/     server setup, services, backup timer, restore
tests/      tests
```

## Privacy

`.env` (secrets) and the SQLite database (personal health data) are gitignored and never committed.
