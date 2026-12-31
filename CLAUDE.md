# CLAUDE.md — Personal Training Coach App

## What this project is
A personal, local-only web app that acts as my training coach. It pulls my Garmin data, lets me log lifts, shows everything on a clean dashboard, and uses Claude (via the Claude Code CLI on my Pro plan, NOT the API) to review my week and write my next week's plan.

This is also a learning project: I'm practicing building software with AI agents. Explain non-obvious decisions briefly in code comments or commit messages, keep code readable, and prefer simple solutions over clever ones.

**This branch (`accounts`) is the beta for friends and family** (https://coachbeta.oded.app, since 31 Dec 2026): `ACCOUNTS=true`, one database per person, coach on Gemini, workout tracking, Garmin / Fitbit / Apple Watch. Deploy it only with `bash deploy/beta.sh update`; `deploy/update.sh` is for `main` and the real app. Merge `main` into it after big changes, never the other way until the end. With accounts off the app must behave exactly like `main`. How it works: end of `docs/how-it-works.md`; setup: `docs/server-setup.md` part F. The profile and rules below are only for the single-person app.

Single user (me). Runs on my Mac, or 24/7 on my own free Google Cloud VM (e2-micro, IPv6 only, see `docs/server-setup.md`), at **https://coach.oded.app** (Dec 2026): Cloudflare Tunnel + a Cloudflare Access login (my email only, code or passkey). Never reachable without that login.

---

## About me (the athlete)
- 18, male, **175 cm, ~73 kg** (late Dec 2026). Enlisting in the army May 2027 (no fitness test or tryout to prepare for). Free full-time until then.
- **Main goal:** get stronger and bigger. Specifically: **stronger bench and pull-ups, bigger overall, biceps most of all** (my weakest point). Running is for cardio and health, not a running goal.
- **Lifting experience:** 6–12 months, very consistent. Full commercial gym (has every leg machine; I mostly use leg press, leg curl, leg extension).
- **Availability:** **5 lifting days a week**, a 6th is a bonus, any session length. **Saturday is always rest** (sometimes moves to Friday).
- **Effort:** I like taking sets to failure; it fuels my sessions. Don't take that away completely.
- **Favourite exercises (keep these):** Pull: pull-ups, T-bar row, biceps curls (cable or dumbbell). Push: bench press, incline dumbbell press, fly, overhead press, lateral raises, dips. Abs: crunch machine, leg raises.
- **Legs:** I don't like training them. I used to skip leg day; since 29 Nov 2026 I've done one every week. Keep it short and simple.
- **Side goal:** walk on my hands one day (handstand push-ups on Push A).
- **Order matters:** I go to failure, so the first exercise goes best.
- **Runs:** 5k best ~26 min, max HR 206 (checked Nov 2026; Garmin says 207). **LTHR 181** (Garmin, Dec 2026). **Heart-rate zones are % of LTHR, like my Garmin** (Z1 57–69 · Z2 69–80 · Z3 80–91 · Z4 91–103 · Z5 >103%), never % of max HR. Running is hard to start but I enjoy beach runs.
- **Lower back:** gets irritated under really heavy loads. **No deadlifts**, and avoid heavy spinal loading in general. I also just prefer other exercises. Prefer machines, supported and unilateral options for legs and back. No other pain.
- **Nutrition:** still under-eating: ~2,210 kcal and ~134 g protein a day (late Dec 2026, logged in the Food tab) vs 2,800 / 150.
- **Sleep:** mostly 6.5–8.8 h, but short nights come in runs (5.8, 4.9, 3.4 h on 27–29 Dec 2026). HRV status has been BALANCED since mid-December.
- **Scale:** I own one since 31 Dec 2026: weigh-in every morning.

### What the data showed (Nov 2026 baseline review: history, not how things are now)
- Actually lifting **3–4 sessions/week**, not 6; ~10–15 sets per session.
- **Legs: 5 sessions in 8 weeks, none Nov 2–29.** Leg press went 65→80 kg × 8 in a month when trained.
- Bench est. 1RM flat ~95–99 kg for 5 weeks (testing heavy singles/triples). DB OHP, T-bar row and preacher curl trending down (partly a deload in late Nov).
- **HRV status LOW 24 of 27 nights** in Nov 2026 (below my own baseline): chronic under-recovery.
- "Zone 2" run averaged 163 bpm and tempo runs 178–184 bpm avg: both runs were hard.

## Coaching rules (the coach prompt must follow these)
- **Tone:** blunt, and **on my ass**. If there's a complaint, say it every time. Tell me straight when I'm slacking, skipping sessions, under-eating, not progressing, or not syncing/uploading my data. Complain, push, hold me accountable so I actually get big. No fluff, no fake hype, no softening. Praise only what's earned, with numbers.
- **Authority:** full control. The coach may change the split, swap exercises, change sets/reps/weights and run sessions. It must explain each change in one line.
- **Priorities, in order:** (1) progressive overload on lifts, (2) enough food/protein to grow, (3) recovery (sleep, HRV, Body Battery), (4) running for cardio without eating into leg recovery.
- **Known coaching notes to start from:**
  - **Legs: one hard, quality leg day every week** (Legs A). No Legs B unless I ask for it (removed Dec 2026). Running does NOT count as leg hypertrophy work.
  - **Missed sessions: the coach decides how to save the week** (31 Dec 2026, replaces "never reshuffle"). It looks at all the days left, not only the one I ask about, and may merge push + pull into an Upper day to fit legs in.
  - **Effort rule:** every working set as close to failure as possible, compounds too (31 Dec 2026, replaces "early sets stop 1 rep short"). Don't test heavy singles/triples; build reps in the plan's range instead.
  - **Progression:** double progression. When every set hits the top of the rep range, add the smallest weight jump next session.
  - **Runs:** one easy, one tempo a week. Warm-up **max 5 min**, cooldown **max 3 min**, both Z2 (125–145). Easy run **capped at 145 bpm** (walk breaks are fine). Tempo intervals at 175–185 bpm, not all-out, on their own day (usually Thursday), with 2–3 min recoveries that start with walking and have no HR target. **No run on a leg day or the day before or after one** (my preference). Current layout: Sun Legs A · Mon Push A · Tue Pull A + easy run · Wed Push B · Thu tempo run · Fri Pull B · Sat rest.
  - **My plan requests live in the coach's notebook** (Settings), not in the prompt or here: bench first on push days, pull-ups first on pull days, leg press first on leg days (3 sets), 2 pullover sets, handstand push-ups on Push A after lateral raises.
  - **Exercise order changes my numbers** (bench est. 1RM since 30 Nov: 97–103 kg done first, 91–94 kg after other push lifts). PRs, stalled lifts and the coach compare a lift only with sessions in the same spot (`spot` first / later in `app/progress.py`).
  - **A stall fix is an experiment** with a check date in the notebook; the coach judges it when it's due.
  - **Pull A is built on my best back session (Nov 28, 2026):** weighted pull-ups (+15 kg × 8), T-bar row 50 kg × 8, pullovers, rear delts, cable hammer curls, DB curls. Keep its shape; progress its weights.
  - **Food:** start at ~2,800 kcal and **150 g protein/day**. Use the 7-day average bodyweight: target +0.25–0.4 kg/week. If it hasn't risen after 2 weeks, add ~250 kcal/day. Give concrete food swaps, not just numbers.
  - 5 lifting days is the normal week. With 4 or fewer: keep Legs A hard and merge Push B + Pull B into one Upper day.
  - Use bodyweight trend as the main signal for eating enough. If weight isn't rising slowly, tell me to eat more, with concrete numbers.
  - Flag any lift that hasn't progressed in 3+ weeks (no better top set, and no extra reps at the same top weight) and prescribe a fix (rep scheme change, deload, exercise swap).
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

**Built after the MVP (Dec 2026):**
- **Push notifications** (home-screen app, iOS): only three, rule-based, no AI: *evening* (21:00, a lift day planned but nothing logged and no check-in), *Saturday* (09:00, review day), *something broke* (10:00, backups failing 2+ days or the Claude login ending within 7 days). Each kind at most once a day, switchable in Settings. Rules in `app/notify_rules.py`, plumbing in `app/notify.py`, a systemd timer every 15 min. No weigh-in reminder (I don't want one).
- **Strong → app without copy-paste:** an iPhone Shortcut "Send to Coach" in Strong's share sheet posts the workout to `/api/strong/workout` (`docs/phone-shortcuts.md`). Strong freshness counts shared workouts, not just CSV exports.
- **Progress start date:** Settings → Strong workouts → "Progress counts from" (kv `progress_from`, set to **1 Nov 2026**). Charts, PRs, stalled lifts and the coach's lift view ignore older sets; nothing is deleted.
- **Heart-rate zones are % of LTHR** (`app/zones.py`, Garmin's edges), see Runs above and the intervals.icu section.
- Today card: no "Did you do it?" (uploading the workout answers it). It says "Not uploaded yet" + Add, or "Done · 21 sets" with what I did next to the plan; "Not training today?" = skip + reason. Green pill for a finished run.
- **Week page (30 Dec 2026):** one day at a time (tap or swipe), past days show the sets I actually did, never wider than the screen.
- **Polish rules:** small, intuitive animations only (don't overdo it), tap targets ≥ 44 px, no developer words in the UI, long lists folded, every failure says so and offers Try again.

**Later:** scheduled automatic weekly review.

**Food tracking (milestone 10, Dec 2026):** Food tab (replaces Week in the tab bar; Week is a button on Today). Hold a food → copy to today / select more, small picture per food (`static/food-icons.js`), search (`app/food_search.py`: typos, spellings, plain foods first; my foods → Tzameret, Israel's national nutrient DB + USDA's everyday English list, `app/usda.py`; check changes with `python -m bench.food_search`), meal photo, live barcode scan (zxing-wasm in `static/vendor/`) → my foods → Open Food Facts → not found: label photo → I name it → saved with the barcode. Copy entries from any of the last 7 days. Today card shows kcal/protein vs 2,800 / 150 g; the coach gets real intake. AI = **Gemini Flash-Lite** (free tier, `GEMINI_API_KEY`), picked by `bench/food_photo.py` on 40 weighed Nutrition5k dishes: AI names food and guesses grams, numbers come from the DB, I correct grams. Spec: `docs/food.md`. No food reminder notification (I said skip it).
**Voice + library photos (Dec 2026):** Voice button: say (or type) what I ate → Gemini hears it with my own foods listed, so "my usual oats" = my oats at the usual grams → review sheet → Log. Photo button offers the library too; the photo's EXIF time picks the meal/day. App feel: no zoom, no accidental text selection (inputs and `.selectable` excepted).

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
- Pull-only and read-only: activities, sleep, HRV, Body Battery, stress, resting HR, daily summaries. No write-back (the Personal API has only GET endpoints).

### intervals.icu (the only way plans reach the watch)
- Garmin's Personal API can't write, so planned workouts go to **intervals.icu** (official Garmin partner, Garmin "upload workouts" on), which pushes them to Garmin Connect → watch.
- API key in `.env` as `INTERVALS_API_KEY` (basic auth, user `API_KEY`). Docs: https://intervals.icu/api/v1/docs. `POST /api/v1/athlete/0/events/bulk?upsert=true&upsertOnUid=false&updatePlanApplied=false`, `PUT …/events/bulk-delete`. Every event this app creates has `external_id` starting with `coachapp-`; never touch other events.
- Runs: structured workout text with HR as % of LTHR (`69-80% LTHR`). intervals.icu turns it into bpm with **its own** LTHR, so it must match the app's: intervals.icu run settings are LTHR **181**, max HR **207** and Garmin's 5 zones (set Dec 2026; Settings → intervals.icu → Test connection shows ✓). Whole percentages make the bpm ~1 under the plan (144 instead of 145): fine. Gym days: `WeightTraining` events with exercises in the description (Garmin shows them as notes). Only send on a button click.
- **Do NOT use** unofficial libraries (python-garminconnect, garth, etc.) or log in with my Garmin password.
- Cache pulled data in SQLite. Sync on demand ("Sync" button) plus on app start. Don't hammer the API.

### Lifts and bodyweight
- **Lifts come from the Strong app's CSV export** (Strong → Settings → Export Data). It's the source of truth for sets/reps/weight; Garmin's strength data is unreliable (exercise names are guessed). Columns: `Date, Workout Name, Duration, Exercise Name, Set Order, Weight, Reps, Distance, Seconds, RPE`. Weights are in kg. With notes turned on, the export also has `Notes` and `Workout Notes` columns (imported into `strong_notes`; the coach reads them). Single workouts can also be pasted as Strong's shared text. Gotchas: `Set Order` can be `W`/`D`/`F` (warm-up/drop/failure), not just numbers; weight 0 = bodyweight exercise; `Duration` is unreliable (forgot-to-end workouts show 18h+).
- **Bodyweight** is entered in the app (weigh-in button).
- **Check-ins:** a day can be marked skipped (with a reason); older ones may be done / swapped. Strong data beats a check-in.
- **Each week keeps its own plan:** the current week's plan is saved the first time the app sees that week, so applying a new plan never rewrites history. A week with no saved plan carries over the latest earlier one (then `app/seed_plan.json`).

## Coach integration (no API credits)
- The coach runs through the **Claude Code CLI in headless mode** (`claude -p`), using my logged-in Pro account.
- Flow: backend builds a JSON snapshot (last 7–28 days of Garmin data + imported Strong sets + bodyweight + current plan + my profile) → calls `claude -p` with a prompt from `prompts/` → expects **structured JSON output** (review text + next week's plan in a defined schema) → validates it → saves it to SQLite → UI renders it.
- Keep the coaching prompt in version-controlled files: `prompts/weekly_review.md`, `prompts/ask_coach.md`, `prompts/coaching_rules.md` (built from the "Coaching rules" section above).
- Run the subprocess with a timeout. Show a loading state in the UI. Handle failures gracefully (e.g. CLI not found, usage limit hit) with a clear error message.
- The coach call is triggered **only by an explicit button click**: never on page load or on a timer (it counts against my Pro usage limits).
- **Saturday is review day**: the app highlights it (sync Garmin, upload Strong, run the weekly review). A review can run **any day** (a check-in on the week so far), but **only Friday to Sunday does it write a plan** (Fri/Sat: next week; Sunday: the week that starts today).
- **Plans are previewed, never auto-applied:** a coach plan shows with every change + its one-line reason and an **Apply** button.
- **Ask coach is available anytime** (Coach tab, plus shortcuts like "Ask the coach about today"). Its answer can propose changes to the **current** week, and on Friday and Saturday to **next** week too (preview + Apply; days already past are never changed).
- **The coach must know everything:** profile and rules, current plan, planned vs done, full recent training log, lift progress (improvements and plateaus), bodyweight trend, recovery, runs, readiness, its own previous reviews/answers, and **how fresh the data is**. Before each call the app syncs Garmin if the last sync is over 30 minutes old. If data is stale (Strong not uploaded, no weigh-ins, watch not synced), the UI shows it and the coach calls it out.
- `claude -p` runs from its own empty folder (`data/coach_workdir/`) so it doesn't load this repo's CLAUDE.md, with `--system-prompt-file prompts/coaching_rules.md`, `--output-format json --json-schema …` (answer arrives in `structured_output`), `--no-session-persistence`. Don't use `--bare` (it ignores the Pro login). Install: `curl -fsSL https://claude.ai/install.sh | bash`, then run `claude` once to log in.

## Security / secrets
- Garmin API key goes in `.env` (loaded with python-dotenv). The short-lived access token is cached in the gitignored SQLite DB (`kv` table) so the app can renew it without rewriting `.env`. **`.env` must be in `.gitignore`.** No `.env.example` (removed on purpose): the README lists every `.env` variable instead.
- Never print, log or commit secrets. The SQLite DB file is also gitignored (it holds my personal health data).
- The app binds to localhost by default. LAN access (for using the app from my phone) is an opt-in setting. On the server the app stays on localhost and `tailscale serve` gives my devices https to it; Google's firewall + Tailscale keep it private. `https://coach.oded.app` goes through `cloudflared` (service `coach-tunnel`), which also checks the Access login itself (`access.required`), so a deleted login page locks everyone out rather than letting everyone in. Never remove that check or open a port. Domain: Cloudflare, $14.20/year; Zero Trust stays on the Free plan. `PUBLIC_URL` in the server's `.env`.
- **No surprise charges on Google Cloud:** only free-tier resources (e2-micro in us-east1, standard disk ≤30 GB, no external IPv4, no snapshots, Standard storage in us-east1). Check any new cloud resource against the free tier before suggesting it.
  - **Checked Dec 2026: the real bill is $0.** Billing → Reports shows small usage (VM Manager, Network Intelligence Center) fully cancelled by savings; the overview's *Total cost* is what counts.
  - **Ops Agent removed** (the VM creation default): it couldn't upload (no permission), retried nonstop (~4 GB/day, 84 MB RAM) and came with VM Manager charges. VM metadata `enable-osconfig=FALSE`. Don't reinstall it.
  - **Budget emails:** there are two $1 budgets. "$1 Monthly Budget Alert" counts savings (shows $0). "budget alert" counts usage *before* savings, so it sends false "1% / 10% / 30%" alarms. I haven't decided whether to switch it to count savings or delete it.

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
1. ✅ **Setup:** repo skeleton, `.gitignore`, FastAPI "hello" page, README with run instructions for macOS.
2. ✅ **Garmin sync:** auth with personal API key, pull last 30 days of activities, sleep, HRV and daily summaries into SQLite. A CLI command to test it.
3. ✅ **Strong import + bodyweight:** parse the Strong CSV into SQLite (CLI command + upload button), and a small weigh-in button + list. (I write the Strong import myself; see `tasks/`.)
4. ✅ **Plan model + Plan view:** store a weekly plan, seeded with my current split; today's workout at the top of the home page. (Swapped with the dashboard: today's workout is the most important thing on the page, so the plan comes first.)
5. ✅ **Dashboard + Today card:** readiness, Sync, charts and weekly summary from the DB (planned vs done), lift progress (est. 1RM, top set) and lifts stalled 3+ weeks.
6. ✅ **Coach:** `claude -p` integration, prompts, weekly review + ask coach, saving the results.
7. ✅ **Watch:** send the week to Garmin through the intervals.icu API (runs as structured HR workouts, gym days as named workouts), Copy workout fallback, run analysis (zones, too-hard easy runs, efficiency) for the coach and Progress tab.
8. ✅ **Polish:** check-ins (done / skipped + reason / swapped), Strong notes + single workouts shared as text, auto-import, PRs, profile settings + setup checklist, backup, auto-sync, PWA, error handling, tests.

9. ✅ **Server + automatic backups:** free GCP e2-micro (no IPv4: it costs money; IPv6 is free), Tailscale only, systemd service, `claude setup-token` for the coach, daily backups (full DB + readable JSON of app-only data) to a Cloud Storage bucket with a 30-day lifecycle, restore script. Code reaches the server by `git push vm main` (GitHub has no IPv6). I write `deploy/update.sh`.
10. ✅ **Food tracking:** see above and `docs/food.md`.

**Smarter coach (agreed 31 Dec 2026):**

Built 31 Dec 2026: the **coach's notebook** (`app/notebook.py`, table `coach_notes`): preferences, injuries, decisions and experiments with a check date. The coach writes it with an answer (Undo right there), I edit it in Settings, and once a month Today asks if it's all still right. Also: reviews no longer pushed out by questions, and the coach sees whether I applied a plan. The **test set** (`bench/coach_cases.py`, 13 made-up situations): `bash deploy/coach-test.sh run <name>` before and after changing a prompt, then `compare`. 14 Claude calls on my limit, so ask me first. Last run `blocks`: 82/84. **Fair test** (`bench/blind.py`): situations written by another AI from `bench/blind-prompt.md`, saved in `data/bench/blind-cases.json`, graded by Gemini, half hidden. Results 31 Dec 2026 on the 15 situations graded in all runs: before milestones 11–13 74/78, after 76/78 with 18% fewer tokens, **Claude without our rules 71/78** (so the rules help only a little on advice; they matter for my own wishes). Gemini's free tier: 20 requests a day per model, 4 per run.  **Never read that file or the hidden cases' results, and never tune the prompts to one case.** **Token use:** `bash deploy/usage.sh` (per month, per app version; `parts` = what's big), `bash deploy/coach-test.sh usage` for test runs. When I ask about usage, run these. Check tokens per answer before and after changing the prompts or the snapshot.

11. ✅ **Test set + memory:** the notebook, both test sets and the token counter above, and `app/chats.py`: a question gets the last 2 chats of the past week plus older ones on the same subject (max 4, 6,000 characters); a review gets the past week's chats, shortened. Only the last review goes along in full.
12. ✅ **Deeper coaching:** `app/trends.py` (`long_term` in the snapshot: months, best lifts per month, working sets per muscle group) and `app/blocks.py` (**training blocks** of 4–6 weeks with one goal, written by the weekly review, started by applying that review's plan, shown on the Week page). A result is written when the next block starts.
13. ✅ **It notices problems:** `app/problems.py`, rules without AI: short nights, missed workouts, a bad session, an experiment that's due, flat weight, a stalled lift. Today shows **one** card, the most urgent; "Not now" (or asking) silences it for a week. "Ask your coach" only fills in the question. The coach sees all of them (`problems_spotted`). Before changing a rule, replay it on a copy of the real data to see how often it fires.

## How to work with me
- Work milestone by milestone. Before coding each one, give a short plan (a few bullets) and wait for my OK.
- **Claude writes all the code** (31 Dec 2026, replaces "I code too"), unless I say otherwise. Quality code with good tests. No task files. Keep `docs/how-it-works.md` updated so I understand the why.
- After each milestone: tell me exactly how to run and test it (Terminal commands) and what I should see.
- Make small, focused commits with clear messages.
- If something is ambiguous (especially Garmin API details), check the docs or ask. Don't invent.
- Keep explanations short and casual. When I ask for detail, give real detail.
- **When a change is done: commit, push to GitHub and deploy** (I've asked for this every time). Deploy = `PATH="$HOME/.local/bin:$PATH" bash deploy/update.sh` from the Mac: it checks main is clean, runs tests, backs up the server, `git push vm main`, syncs deps + systemd units, restarts, health-checks, and copies the backup to `~/CoachBackups`. It prints the rollback command if the health check fails.

## Notes for Claude (environment)
- `uv` and `claude` live in `~/.local/bin`, which isn't on the Bash tool's PATH: call them by full path. macOS has no `timeout`.
- The server is `ssh coach-vm` (Tailscale SSH; the first connection in a while may print a login.tailscale.com check link that I must approve; SSH hangs when the Mac is on an iPhone hotspot, use Wi-Fi). App on the server: `cd coach-app`, `uv run --no-dev python -m app.…`, logs `journalctl -u coach`. Useful: `python -m app.notify facts` (what the notification rules see), `curl http://127.0.0.1:8000/api/...`.
- The server has no `gcloud` permissions beyond its bucket; billing questions are answered in the Cloud console (Billing → Reports, group by SKU; Budgets & caps).
- Test UI changes on a copy of the DB: `COACH_DB=<scratch copy> SYNC_ON_START=false uv run uvicorn app.main:app --port 8011`, stop it with `lsof -ti tcp:8011 | xargs kill` (never pkill). Pages fade in, so wait before screenshots. The embedded test browser can't register service workers ("unknown error fetching the script"): that's the browser, not the app.
- My Mac's `data/coach.db` is a stale local copy; the real data is on the server.
