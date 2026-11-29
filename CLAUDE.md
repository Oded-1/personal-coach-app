# CLAUDE.md — Personal Training Coach App

## What this project is
A personal, local-only web app that acts as my training coach. It pulls my Garmin data, lets me log lifts, shows everything on a clean dashboard, and uses Claude (via the Claude Code CLI on my Pro plan, NOT the API) to review my week and write my next week's plan.

This is also a learning project: I'm practicing building software with AI agents. Explain non-obvious decisions briefly in code comments or commit messages, keep code readable, and prefer simple solutions over clever ones.

Single user (me). Runs on my Mac. Not deployed anywhere.

---

## About me (the athlete)
- 18, male. Enlisting in the army May 2027. Free full-time until then.
- **Main goal:** get stronger and bigger. Running is for cardio and health, not a running goal.
- **Lifting experience:** 6–12 months, very consistent. Full commercial gym.
- **Training days:** 6+ per week.
- **Current split (7-day cycle):** Legs / Push / Pull / Run / Rest / Push / Pull
  - Some days I also run separately (e.g. run in the morning, lift in the evening). 2–3 runs/week total.
  - When fatigued I merge Push + Pull into one Upper day to get an extra rest day.
- **Runs:** mixed: some easy, some intervals or fast.
- **Lower back:** gets irritated under really heavy loads. **No deadlifts**, and avoid heavy spinal loading in general. I also just prefer other exercises. Prefer machines, supported and unilateral options for legs and back.
- **Nutrition:** not tracking right now. I think I'm not eating enough.
- **Known problems:** probably under-eating; some lifts have stalled.
- **Not known yet (the app should collect these in onboarding/settings):** height, bodyweight + trend, current working weights per lift, easy/hard run paces, typical sleep.

## Coaching rules (the coach prompt must follow these)
- **Tone:** blunt. Tell me straight when I'm slacking, under-eating, or doing something that doesn't serve the goal. No fluff, no fake hype.
- **Authority:** full control. The coach may change the split, swap exercises, change sets/reps/weights and run sessions. It must explain each change in one line.
- **Priorities, in order:** (1) progressive overload on lifts, (2) enough food/protein to grow, (3) recovery (sleep, HRV, Body Battery), (4) running for cardio without eating into leg recovery.
- **Known coaching notes to start from:**
  - Legs are trained once a week vs upper twice. Running does NOT count as leg hypertrophy work. Consider a second leg session.
  - Use bodyweight trend as the main signal for eating enough. If weight isn't rising slowly, tell me to eat more, with concrete numbers.
  - Flag any lift that hasn't progressed in 3+ weeks and prescribe a fix (rep scheme change, deload, exercise swap).
- **Never prescribe:** deadlifts or heavy spinal-loaded movements. Respect the lower back.
- **Weekly review format:** what I did vs the plan → is it working toward size and strength (yes/no + why) → where I slacked → recovery read → next week's full plan → 1–3 focus points.
- **Daily readiness:** based on last night's sleep, HRV and Body Battery, say "train as planned / go lighter / swap or rest", with a one-line reason. This is a **rule-based function** (instant, free, same answer for the same numbers), not an AI call. An "Ask the coach about today" shortcut sends the numbers + context to the coach on a click when I want nuance.

---

## Features (MVP)
1. **Dashboard:** this week at a glance: sessions done vs planned, runs (distance, pace, HR), sleep, HRV, Body Battery, resting HR. Clean charts. **Weeks start on Sunday** (everywhere: dashboard, averages, weekly review). Lift progress chart defaults to **Bench Press (Barbell)**.
2. **Home page order** (most important first): (1) today's planned workout, (2) Sync + weigh-in as small, compact buttons (not big blocks), (3) readiness + last night's numbers, (4) this week, (5) progress.
3. **Strong import:** I log lifts in the Strong app (it's already perfect for me; don't rebuild a logger). Upload Strong's CSV export → every set goes into SQLite. Re-importing the full export must be safe (no duplicates). Per-exercise progress charts (est. 1RM, top set over time) come from this data.
4. **Bodyweight log:** a small, quick weigh-in button in the app (on purpose: it gives me a reason to open the app daily) + trend line.
5. **Plan view:** current week's plan laid out by day.
6. **Coach:**
   - "Run weekly review" button → generates the review + next week's plan and saves both.
   - "Ask coach" box for quick questions (e.g. "back's tight, swap today?").
7. **Copy for watch:** a button that formats a run workout as intervals.icu workout text so I can paste it in and sync it to my Garmin.

**Later (not MVP):** scheduled automatic weekly review, nutrition logging, export/backup.

---

## Tech stack
- **Backend:** Python 3.12+, FastAPI, SQLite (via SQLModel or plain sqlite3; keep it simple).
- **Frontend:** plain HTML + CSS + vanilla JS served by FastAPI, plus a small chart library (e.g. Chart.js). Clean, minimal, dark-mode friendly, mobile-friendly. Don't add a build step unless clearly needed.
- **Package/env:** `uv` (or venv + pip if uv causes trouble).
- **OS:** macOS. Use paths and commands that work in the macOS Terminal (zsh).

## Data sources
### Garmin: official Garmin Connect **Personal API**
- Docs: https://developer.garmin.com/gc-developer-program/personal/ (read the docs; **do not guess endpoints or auth flow**).
- I generate a personal API key on Garmin Connect web. The key is used to generate access tokens (tokens are short-lived, about 24h, so handle refresh automatically).
- Pull-only and read-only: activities, sleep, HRV, Body Battery, stress, resting HR, daily summaries. No write-back.
- **Do NOT use** unofficial libraries (python-garminconnect, garth, etc.) or log in with my Garmin password.
- Cache pulled data in SQLite. Sync on demand ("Sync" button) plus on app start. Don't hammer the API.

### Lifts and bodyweight
- **Lifts come from the Strong app's CSV export** (Strong → Settings → Export Data). It's the source of truth for sets/reps/weight; Garmin's strength data is unreliable (exercise names are guessed). Columns: `Date, Workout Name, Duration, Exercise Name, Set Order, Weight, Reps, Distance, Seconds, RPE`. Weights are in kg. Gotchas: `Set Order` can be `W`/`D`/`F` (warm-up/drop/failure), not just numbers; weight 0 = bodyweight exercise; `Duration` is unreliable (forgot-to-end workouts show 18h+).
- **Bodyweight** is entered in the app (weigh-in button).

## Coach integration (no API credits)
- The coach runs through the **Claude Code CLI in headless mode** (`claude -p`), using my logged-in Pro account.
- Flow: backend builds a JSON snapshot (last 7–28 days of Garmin data + imported Strong sets + bodyweight + current plan + my profile) → calls `claude -p` with a prompt from `prompts/` → expects **structured JSON output** (review text + next week's plan in a defined schema) → validates it → saves it to SQLite → UI renders it.
- Keep the coaching prompt in version-controlled files: `prompts/weekly_review.md`, `prompts/ask_coach.md`, `prompts/coaching_rules.md` (built from the "Coaching rules" section above).
- Run the subprocess with a timeout. Show a loading state in the UI. Handle failures gracefully (e.g. CLI not found, usage limit hit) with a clear error message.
- The coach call is triggered **only by an explicit button click**: never on page load or on a timer (it counts against my Pro usage limits).

## Security / secrets
- Garmin API key goes in `.env` (loaded with python-dotenv). The short-lived access token is cached in the gitignored SQLite DB (`kv` table) so the app can renew it without rewriting `.env`. **`.env` must be in `.gitignore`.** No `.env.example` (removed on purpose): the README lists every `.env` variable instead.
- Never print, log or commit secrets. The SQLite DB file is also gitignored (it holds my personal health data).
- The app binds to localhost by default. LAN access (for using the app from my phone) is an opt-in setting.

## Project structure (suggested)
```
coach-app/
  CLAUDE.md
  README.md
  .gitignore
  pyproject.toml
  app/
    main.py            # FastAPI app + routes
    db.py              # SQLite models/queries
    garmin.py          # Personal API client + sync
    coach.py           # builds snapshot, calls `claude -p`, parses output
    plan.py            # plan data model + intervals.icu text export
  prompts/
    coaching_rules.md
    weekly_review.md
    ask_coach.md
  static/              # css, js
  templates/ or static/index.html
  tests/
```

## Build order (one milestone at a time; stop and let me test after each)
1. **Setup:** repo skeleton, `.gitignore`, FastAPI "hello" page, README with run instructions for macOS.
2. **Garmin sync:** auth with personal API key, pull last 30 days of activities, sleep, HRV and daily summaries into SQLite. A CLI command to test it.
3. **Strong import + bodyweight:** parse the Strong CSV into SQLite (CLI command + upload button), and a small weigh-in button + list. (I write the Strong import myself; see `tasks/`.)
4. **Plan model + Plan view:** store a weekly plan, seeded with my current split; today's workout at the top of the home page. (Swapped with the dashboard: today's workout is the most important thing on the page, so the plan comes first.)
5. **Dashboard + Today card:** readiness, Sync, charts and weekly summary from the DB (planned vs done), lift progress (est. 1RM, top set) and lifts stalled 3+ weeks.
6. **Coach:** `claude -p` integration, prompts, weekly review + ask coach, saving the results.
7. **Copy for watch:** intervals.icu text export for run workouts.
8. **Polish:** settings/onboarding (height, weight, lifts, paces), error handling, tests for the core logic.

## How to work with me
- Work milestone by milestone. Before coding each one, give a short plan (a few bullets) and wait for my OK.
- **I code too.** Each milestone plan splits the work: parts I write (Claude writes a task file in `tasks/` with goals and hints, not the solution, then reviews my code without rewriting it) and parts Claude writes. Keep `docs/how-it-works.md` updated so I understand the why.
- After each milestone: tell me exactly how to run and test it (Terminal commands) and what I should see.
- Make small, focused commits with clear messages.
- If something is ambiguous (especially Garmin API details), check the docs or ask. Don't invent.
- Keep explanations short and casual.
