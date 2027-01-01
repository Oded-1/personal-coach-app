# How the coach app works

A guide to everything built so far (milestones 1 and 2): what each piece does, **why** it's built that way, and how to poke at it yourself. Each section ends with a **Try it** you can run.

Read it with the code open next to it. The goal is that you could rebuild this yourself.

---

## 1. The big picture

```
 ┌──────────────┐   HTTP    ┌────────────────────────┐   HTTPS   ┌──────────────────┐
 │ Your browser │ ────────► │ Your app (FastAPI)     │ ────────► │ Garmin's servers │
 │ (or phone)   │ ◄──────── │ app/main.py            │ ◄──────── │ Personal API     │
 └──────────────┘   HTML,   │   │                    │   JSON    └──────────────────┘
                    JSON    │   ▼                    │
                            │ app/garmin.py ─────────┼──► calls Garmin, turns replies into rows
                            │ app/db.py ─────────────┼──► reads/writes the database
                            └──────────┬─────────────┘
                                       ▼
                            ┌────────────────────────┐
                            │ data/coach.db (SQLite) │  ← a single file on your Mac
                            └────────────────────────┘
```

Three ideas run through the whole project:

1. **Garmin is the source, SQLite is the cache.** We ask Garmin for data only when you sync. Everything else (the dashboard later, the coach) reads from the local database. It's fast, works offline, and doesn't use up Garmin's patience.
2. **Everything runs on your Mac.** No cloud server. Your health data stays in one file on your disk.
3. **Simple over clever.** Plain SQL, plain HTML, no frameworks we don't need. When something breaks, you can read the code and see why.

---

## 2. The tools: Python, uv, and the project files

### Python and packages
The app is written in **Python**. Python on its own can't easily run a web server or talk to APIs, so we use **packages**: code other people wrote and published:

| Package | What it does for us |
|---|---|
| `fastapi` | Lets Python answer browser requests ("when someone opens `/`, send back this page") |
| `uvicorn` | The actual server program: listens on a port and hands requests to FastAPI |
| `python-dotenv` | Reads the `.env` file into environment variables |
| `httpx` | Makes HTTP requests *out* to Garmin |
| `pytest` | Runs the tests (only needed while developing, so it's a "dev" dependency) |

### uv
**uv** manages Python and packages for this project.

- **`pyproject.toml`** is the shopping list: the Python version we need (3.12+) and which packages.
- **`uv.lock`** is the receipt: the *exact* version of every package, including the packages those packages need. Anyone who runs `uv sync` gets identical versions, so "works on my machine" problems don't happen.
- **`.venv/`** is a private folder where uv installs those packages. It's per-project, so this project's packages can't clash with anything else on your Mac. It's gitignored because anyone can rebuild it from `uv.lock`.
- **`uv run <command>`** runs a command *inside* that private environment. That's why every command starts with `uv run`.

> **Why not just `pip install`?** It works, but installs packages globally or needs you to manage a virtual environment by hand. uv does that automatically and also downloads the right Python. Your Mac has Python 3.9, which is too old, so uv fetched a newer one just for this project.

**Try it**
```bash
uv run python --version     # the project's Python (newer than your Mac's)
python3 --version           # your Mac's own Python (3.9)
uv tree                     # every package and what pulled it in
```

---

## 3. Settings and secrets: `.env` and `.gitignore`

Your Garmin API key is basically a password for your health data, so it must **never** end up on GitHub.

- **`.env`** is a plain text file of `NAME=value` lines. `load_dotenv()` in the code reads it and makes each line available via `os.getenv("NAME")`.
- **`.gitignore`** lists files git should pretend don't exist. It includes `.env`, `data/` and `*.db` (your health data), `.venv/` and Python cache files. If you run `git status` you'll never see them, and `git add .` can't accidentally commit them.

Why keep settings in `.env` instead of in the code? So the code can be public (it's on GitHub) while the secrets stay private, and so you can change settings without touching code.

**Try it**
```bash
git check-ignore -v .env data/coach.db   # shows which .gitignore rule hides each file
git status                               # .env and data/ never show up
```

---

## 4. The web server (`app/main.py`)

### Requests and routes
When you open `http://127.0.0.1:8000/api/health`:

- `127.0.0.1` is **your own computer** (also called "localhost").
- `8000` is the **port**, like an apartment number on that computer. Our server lives at 8000.
- `/api/health` is the **path**, meaning which "page" you want.

FastAPI maps paths to Python functions. These are called **routes**:

```python
@app.get("/api/health")
def health():
    return {"status": "ok"}
```

`@app.get(...)` is a **decorator**: it tells FastAPI "when a GET request comes in for this path, run the function below". A Python `dict` you return is automatically turned into **JSON**, the text format browsers and APIs use for data.

**GET vs POST:** GET means "give me something" (it shouldn't change anything). POST means "do something". That's why `/api/sync` is a POST: it changes the database.

### Our routes so far
| Route | What it does |
|---|---|
| `GET /` | Sends `static/index.html` (the page you see) |
| `GET /static/...` | Sends files from the `static/` folder (CSS now, JS and charts later) |
| `GET /api/health` | Says `{"status":"ok"}`, meaning "the server is alive" |
| `POST /api/sync` | Runs a Garmin sync and returns what it pulled |

### Frontend talks to backend
`static/index.html` has a few lines of JavaScript that call `fetch("/api/health")`. That's the browser asking our server for data *after* the page loaded, then putting the answer on screen ("Server check: ok"). The dashboard will work exactly the same way, just with more data.

### Localhost vs LAN
`main()` decides which **address** the server listens on:

- `127.0.0.1` (default): only your Mac can connect. Safe, since the app has your health data.
- `0.0.0.0` (when `ALLOW_LAN=true`): any device on your Wi-Fi can connect, like your phone at the gym. That's opt-in, because it opens the app to your whole network.

### The sync route details
```python
@app.post("/api/sync")
def sync_garmin(): ...
```
- It's a plain `def`, **not** `async def`, on purpose. FastAPI runs plain `def` routes in a separate worker thread. The sync waits on slow network calls to Garmin, and in a thread that waiting doesn't freeze the rest of the app.
- A **lock** (`threading.Lock`) makes sure only one sync runs at a time. Double-clicking Sync shouldn't double the requests to Garmin; the second click gets "A sync is already running" (HTTP 409).
- Errors are turned into clear messages with proper **status codes**: 401 = auth problem, 429 = too many requests, 502 = Garmin failed.

**Try it**
```bash
uv run python -m app.main                                # start it, then in a second Terminal tab:
curl http://127.0.0.1:8000/api/health
curl -X POST http://127.0.0.1:8000/api/sync
```
Also open http://127.0.0.1:8000/docs: FastAPI generates an interactive page listing every route, and you can call them from there.

---

## 5. Getting the data from Garmin (`app/garmin.py`)

### APIs in one paragraph
An **API** is a set of URLs a service exposes for programs instead of people. Your code sends an **HTTP request** (method + URL + **headers** + sometimes a body), and the server answers with a **status code** and usually JSON. Status codes you'll see:

| Code | Meaning |
|---|---|
| 200 | OK, here's your data |
| 204 | OK, but there's no data (e.g. no HRV for those days) |
| 401 | Who are you? (bad or expired credentials) |
| 403 | I know who you are, but no |
| 429 | Slow down, too many requests |
| 5xx | Garmin's side broke |

### Logging in: API key → access token
Garmin doesn't let you use your API key directly on data URLs. It's a two-step login:

```
1. POST .../personal-api-key/token     header:  Authorization: ApiKey <your key>
   ← reply: an access token (plain text)

2. GET  .../hrv-service/hrv/daily/...  header:  Authorization: Bearer <token>
   ← reply: your data as JSON
```

**Why two steps?** The key is long-lived (30 days to a year) and powerful. The token is short-lived (24 hours). If a token leaks, it's useless by tomorrow. The key itself travels over the network only once a day.

The token is a **JWT** ("JSON Web Token"): three chunks of base64 text joined by dots. The middle chunk is JSON containing, among other things, `exp`, the moment the token expires (in seconds since 1970). `token_expiry()` reads that number so we know when we need a new one. We don't need to verify the token's signature; Garmin does that.

> **How we found this out:** the docs didn't say the token comes back as plain text (not JSON), or that data calls use `Bearer`. Instead of guessing, I ran a small probe with your key that printed only the *shape* of the replies (field names and types, never the token). That's a good general habit: when docs are unclear, test with the real thing in a way that's safe.

### Token caching
Asking for a new token on every request would be wasteful, so `GarminClient._token()`:

1. Looks in the database (`kv` table) for a saved token and its expiry.
2. If it's still valid for more than 5 minutes, reuses it. The 5-minute margin is so it doesn't expire *mid-sync*.
3. Otherwise asks Garmin for a new one and saves it.

And in `get()`: if Garmin still says **401** (the token was revoked early, say), it deletes the saved token, gets a fresh one and **retries once**. Only once, because if a fresh token also fails, retrying forever would just hammer Garmin. Then you get a clear error telling you to make a new API key.

### Which data we pull
| What | Endpoint | Max days per request |
|---|---|---|
| Activities (runs etc.) | `/activitylist-service/activities/search/activities` | paged, 100 per page |
| Sleep | `/sleep-service/sleep/dailySleepSummariesByDate` | 31 |
| HRV | `/hrv-service/hrv/daily/{from}/{to}` | not documented, so we use 31 |
| Daily summary | `/usersummary-service/v2/dailysummaries` | 365 |

Garmin also has separate stress and Body Battery endpoints, but the daily summary **already contains** stress, Body Battery and resting HR, so we skip them. That's fewer requests for the same data.

**Chunking:** if a request may cover at most 31 days and you ask for 60, `chunk_ranges()` splits the range into pieces (31 + 29) and we make one request per piece.

**Paging (activities):** the activities endpoint returns at most `limit` items. We ask for 100 at a time. If we got a full 100, there may be more, so we ask again with `start=100`, and so on. If we got fewer than 100, we're done.

**Being polite:** a 0.3-second pause between requests, a hard stop on 429 ("too many requests"), and at most a year of data per sync.

---

## 6. Processing the data: JSON → rows

Garmin replies with big nested JSON. One day's summary looks roughly like this (shortened):

```json
{
  "calendarDate": "2026-11-26",
  "heartRate":   { "minValue": 48, "maxValue": 171, "restingValue": 52 },
  "movement":    { "steps": { "value": 9500, "goal": 8000 } },
  "stress":      { "avgLevel": 30, "maxLevel": 92, ... },
  "bodyBattery": { "minValue": 15, "maxValue": 88, ... }
}
```

Functions like `daily_row()` pick out the fields we care about and flatten them into one row:

```
date        resting_hr  steps  stress_avg  bb_min  bb_max  ...  raw
2026-11-26  52          9500   30          15      88      ...  {the whole JSON}
```

Two helpers make this safe:

- **`_dig(d, "heartRate", "restingValue")`** means `d["heartRate"]["restingValue"]`, but returns `None` instead of crashing if any level is missing. Real data often has gaps (a night without HRV, a day you didn't wear the watch).
- **`_value(v)`** handles fields that are sometimes a number and sometimes `{"value": 9500, "goal": 8000}`.

> **The bug story:** Garmin's docs suggested `steps` was a plain number. The first real sync crashed with `type 'dict' is not supported`, because SQLite can't store a dict in a number column. I looked at the real reply's shape, saw `{"value": ..., "goal": ...}`, added `_value()`, and added that exact shape to the test so it can't break again. **Docs describe what's supposed to happen; real data is the truth.**

### Why we also keep `raw`
Every row stores the **entire original JSON** in a `raw` column. If later (say, in the coach milestone) we want a field we didn't extract, like deep-sleep percentage or training effect, it's already in the database. We can read it out of `raw` without asking Garmin again.

---

## 7. SQLite: the database (`app/db.py`)

### What it is
A **database** stores data in **tables**, like spreadsheets: **columns** are the fields (date, steps…) and **rows** are the records (one per day). **SQLite** is a database that lives in a **single file** (`data/coach.db`). There's no separate server to install or run; Python has it built in (`import sqlite3`). That makes it perfect for a one-person local app.

You talk to it in **SQL**:

```sql
SELECT date, resting_hr FROM garmin_daily WHERE date >= '2026-11-20' ORDER BY date;
```

### Our tables
| Table | One row per | Key column |
|---|---|---|
| `garmin_activities` | activity | `activity_id` |
| `garmin_sleep` | night (dated by the morning you woke up) | `date` |
| `garmin_hrv` | night | `date` |
| `garmin_daily` | day | `date` |
| `sync_state` | data type: when it was last synced | `source` |
| `kv` | setting (currently: the Garmin token) | `key` |

### Key ideas in the code
- **`CREATE TABLE IF NOT EXISTS`**: `connect()` runs the whole schema every time it opens the DB. The first time it creates the tables; after that it does nothing. So there's no separate "set up the database" step.
- **Primary key**: the column that uniquely identifies a row (`date` for daily data, `activity_id` for activities). The database refuses two rows with the same key.
- **Upsert with `INSERT OR REPLACE`**: "insert this row, but if a row with the same primary key exists, replace it." That's what makes re-syncing safe. Syncing Nov 26 twice leaves **one** Nov 26 row with the newest data, never duplicates.
- **`?` placeholders**: `conn.execute("... WHERE key = ?", (key,))`. We never paste values into SQL text ourselves; SQLite fills in the `?` safely. That prevents a whole class of bugs (and attacks) called SQL injection.
- **`commit()`**: changes aren't saved permanently until you commit. The sync commits after each data type, so if Garmin fails halfway, what was already pulled is kept.
- **Index** (`idx_activities_date`): like a book's index, it makes "find activities by date" fast without reading every row. Not important with 5 rows, but nice with 5,000.
- **`sqlite3.Row`**: makes rows usable like dicts (`row["date"]`) instead of only by position (`row[0]`).

**Try it** (Mac has `sqlite3` built in):
```bash
sqlite3 data/coach.db
```
Then inside it:
```sql
.tables
.headers on
.mode column
SELECT date, resting_hr, steps, bb_max FROM garmin_daily ORDER BY date DESC LIMIT 7;
SELECT date, ROUND(sleep_s/3600.0, 1) AS hours, sleep_score FROM garmin_sleep ORDER BY date DESC LIMIT 7;
SELECT date, type_key, ROUND(distance_m/1000, 2) AS km FROM garmin_activities;
SELECT * FROM sync_state;
.quit
```

---

## 8. Caching and incremental sync: how it knows what to pull

This is `sync_window()` in `app/garmin.py`. For each data type, `sync_state` remembers the last date synced.

| Situation | What gets pulled | Why |
|---|---|---|
| First ever sync | Last 30 days | Nothing stored yet |
| You synced on Nov 27, sync again on Nov 27 | Nov 24 → Nov 27 | 3-day overlap |
| Last sync Nov 20, today Dec 1 | Nov 17 → Dec 1 | Catch up the gap, plus overlap |
| Last sync 2 years ago | Last 365 days | Capped, so one sync can't make hundreds of requests |
| `sync --days 30` | Last 30 days | You forced it |

**Why the 3-day overlap?** Recent days keep changing *after* they happen:
- Last night's sleep appears only once your watch syncs to your phone.
- Today's summary (steps, Body Battery) fills in during the day.
- Garmin recalculates HRV status and weekly averages.

Re-pulling the last few days catches those updates. Thanks to upserts, re-pulling never creates duplicates.

**So does it sync every time?** No. Reading data (dashboard, coach) only reads the DB. Garmin is called only when you run `sync` (and, from milestone 4, when you press Sync or start the app). A normal daily sync is about **4 requests**.

**Try it**
```bash
uv run python -m app.garmin sync      # see the date ranges it picks
uv run python -m app.garmin status
```
Then open `app/garmin.py`, change `OVERLAP_DAYS = 3` to `7`, sync again and watch the ranges change. Change it back afterwards.

---

## 9. Errors

`garmin.py` defines its own error types:

```
GarminError            ← anything Garmin-related; message is safe to show you
 ├─ GarminAuthError    ← key rejected/expired → "make a new key here: …"
 └─ GarminRateLimited  ← 429 → "try again later"
```

Because they're separate types, the code that *catches* them can react differently: the CLI prints a friendly line instead of a scary traceback, and `/api/sync` returns the right status code. Messages never include the key or token.

**Try it:** put a wrong key in `.env` (keep the real one copied somewhere!), run `uv run python -m app.garmin sync`, and see the auth error. Then restore it. You may need to delete the cached token first so it actually asks Garmin: `sqlite3 data/coach.db "DELETE FROM kv"`.

---

## 10. Tests (`tests/test_garmin.py`)

A **test** is code that runs your code and checks the result. `uv run pytest` finds every function starting with `test_` and runs it. If an `assert` is false, the test fails and tells you where.

```python
def test_later_sync_pulls_from_last_sync_minus_overlap():
    assert garmin.sync_window(date(2026, 11, 25), TODAY) == (date(2026, 11, 22), TODAY)
```

### The fake Garmin
Tests must never call the real API: that would be slow, need your key, count against Garmin's limits, and fail whenever your Wi-Fi does. So `FakeGarmin` pretends to be Garmin. `httpx.MockTransport` lets us plug it into the HTTP client, so every request goes to our fake instead of the internet. The fake also **records** requests, which lets tests check things like "the token was fetched only once".

This works because `GarminClient` accepts the HTTP client as a parameter (`http=...`) instead of always creating its own. That pattern, passing in the things a piece of code depends on, is called **dependency injection**, and it's the main trick that makes code testable.

### Fixtures
```python
@pytest.fixture
def conn(tmp_path, monkeypatch): ...
```
A **fixture** is setup that pytest runs before each test that asks for it (by having a `conn` parameter). Ours creates a fresh database in a temporary folder, so tests never touch your real data. It also sets the request pause to 0 so tests run fast. `monkeypatch` changes a value just for one test and undoes it afterwards.

### What the 14 tests prove
- The date window logic (first sync, overlap, forced days, one-year cap)
- Range chunking
- Reading the JWT expiry (and the fallback for weird tokens)
- A full sync stores the right values, including the real `steps` shape
- Syncing twice → no duplicates
- The token is reused, an expired one is replaced, and a 401 → new token + one retry
- A bad key gives a clear error
- A first sync makes only 5 requests

**Try it:** break something on purpose. In `app/garmin.py`, change `OVERLAP_DAYS = 3` to `2`, run `uv run pytest`, read the failure, then change it back.

---

## 11. Git and GitHub

- A **commit** is a saved snapshot of the project with a message saying what changed and why.
- **Small, focused commits** (one idea each) make history readable and let you undo one thing without undoing everything.
- **`git push`** uploads your commits to GitHub (`origin`).

```bash
git log --oneline        # history, newest first
git show 09c55aa         # what one commit changed (the Garmin sync commit)
```
The commit messages explain *why*, not just *what*. Read the Garmin sync one; it's a short summary of this whole doc.

---

## 12. Milestone 3: Strong import + bodyweight

You wrote most of the Strong import yourself, so this section is the short version, as a reference.

### Strong import (`app/strong.py`, yours)
```
strong_workouts.csv ──parse_strong_csv()──► list of dicts ──import_sets()──► strong_sets table
     (text)               csv.DictReader + type conversion       DELETE all + INSERT all + one commit
```
- **Parsing** turns text into the right types: `"10.0"` → `10`, `""` → `None`, `"D"` stays text.
- **No duplicates without a unique key.** Sets have no ID (two drop sets share date + exercise + `D`), so rows can't be matched. Strong always exports your full history, so the newest file **replaces everything**.
- **All or nothing.** Delete + inserts are committed once, at the end. A crash halfway means nothing is committed, so the old data survives. `test_a_failed_import_keeps_the_old_data` proves it.
- **`?` / `:name` placeholders**, never f-strings: SQLite fills in values safely (apostrophes, `None` → `NULL`, no SQL injection).

### Upload button (`POST /api/strong/import` in `main.py`)
The browser sends the raw file as the request body. The route:
1. writes it to a **temp file** next to the DB,
2. parses it with *your* `parse_strong_csv`. If a Strong column is missing (`KeyError`), it answers "That doesn't look like a Strong export" and **nothing else changes**,
3. swaps the temp file in as `data/strong_workouts.csv`,
4. runs *your* `import_sets` and records the import time in the `kv` table.

The route is `async def` because reading an uploaded body is asynchronous in FastAPI. `/api/sync` is plain `def` because it waits on the network for seconds. See section 4.

### Bodyweight (`app/bodyweight.py` + routes)
- Table `bodyweight` with **`date` as the primary key**: one weigh-in per day, and saving again the same day replaces it (an upsert, like the Garmin tables).
- **Validation** rejects weights below 30 kg or above 250 kg ("looks like a typo") and future dates. Rejected input gets a **400** with a readable message.
- **The 7-day average and week-over-week change** are what to watch. Daily weight swings ±1 kg from water and food. The coach will use this to tell you whether you're eating enough.
- `WeighIn` is a **Pydantic model**: it describes the JSON the route expects (`{"weight_kg": 72.4}`). FastAPI checks it *before* your code runs, so missing or non-number input gets an automatic **422**.

### Routes so far
| Route | Does |
|---|---|
| `GET /api/bodyweight?days=30` | Recent weigh-ins + 7-day averages |
| `POST /api/bodyweight` | Save a weigh-in |
| `DELETE /api/bodyweight/2026-11-28` | Delete one day |
| `GET /api/strong` | Sets, workouts, last workout, last import time |
| `POST /api/strong/import` | Upload a Strong CSV |

### The page (`static/index.html` + `static/app.js`)
Each card loads its data with `fetch()` from those routes and redraws itself. `api()` in `app.js` is a small helper that turns error responses into readable messages. The weigh-in card comes first on purpose: it's the daily reason to open the app.

### New test ideas
- **`tests/test_routes.py`** uses FastAPI's **`TestClient`**: it sends fake HTTP requests straight into the app, with no server or network. **`monkeypatch.setenv("COACH_DB", ...)`** points the app at a temporary DB.
- **`@pytest.mark.parametrize`** (in `test_bodyweight.py`) runs one test several times with different inputs, here for typo weights `7.2, 0, -70, 720`.

**Try it**
```bash
sqlite3 data/coach.db "SELECT date(workout_start) AS day, COUNT(*) AS sets FROM strong_sets GROUP BY day ORDER BY day DESC LIMIT 10;"
```
```bash
curl http://127.0.0.1:8000/api/bodyweight
```
Then open http://127.0.0.1:8000/docs and try `POST /api/bodyweight` with `{"weight_kg": 7.2}` to see the 400 error.

---

## 13. Milestone 4: the training plan

### Why one JSON document per week
A plan is nested: week → 7 days → lifts and runs → sets, reps, weight, effort. Spreading that over SQL tables (a `days` table, a `lifts` table, joins between them) is a lot of machinery for data that's always read and written **as a whole week**. So each week is one JSON document in the `plans` table, keyed by its Sunday. SQL is still the right tool for things you *search and add up*, like sets and weigh-ins; JSON is fine for a document you load whole.

### Pydantic models = the plan's contract (`app/plan.py`)
```python
class Lift(BaseModel):
    exercise: str
    sets: int = Field(ge=1, le=10)         # 1–10, anything else is rejected
    reps: str                              # "8-12" or "max"
    weight_kg: float | None = None
    effort: Literal["failure", "last_set_failure"] = "failure"
```
These classes describe exactly what a valid plan looks like. `WeekPlan.model_validate(data)` checks every field and gives a precise error if something is off ("days.0.lifts.0.effort: Input should be 'failure' or 'last_set_failure'"). Three things depend on this:
1. The **seed plan** (`app/seed_plan.json`) is checked when it loads, so a typo in it can't silently break the page.
2. **`POST /api/plan`** rejects bad plans and names the broken field.
3. In milestone 6, **the coach's output** goes through the same check before anything is saved. If the AI makes up a field or skips a day, it's caught.

`Literal[...]` means "only these exact values". A `@field_validator` adds custom rules: `week_start` must be a Sunday.

### `week_start()`: Sunday-based weeks
Python's `weekday()` counts Monday = 0 … Sunday = 6. `(weekday + 1) % 7` turns that into "days since Sunday" (Sunday → 0, Saturday → 6), and subtracting that many days gives the week's Sunday. `%` is the remainder after division, and it's what wraps Sunday's 6 + 1 = 7 back to 0.

### Carry-over (`get_week`)
1. Is there a plan saved for this exact week? Use it.
2. Otherwise, the most recent **earlier** plan, re-dated to this week (`source: "carried"`).
3. Otherwise, the seed.

So the week never goes empty: the coach writes a plan once, and it keeps applying until the next one.

### Sync on start (`lifespan` in `main.py`)
FastAPI's `lifespan` runs code when the server starts. The sync runs in a **background thread**, so the page opens instantly instead of waiting about 5 seconds for Garmin. It shares the same lock as the Sync button (no double syncs) and skips itself if the last sync was under 30 minutes ago, so restarting the app while coding doesn't hammer Garmin.

### Frontend: `common.js`
Both pages need the same helpers (`api()`, `niceDate()`) and must draw a planned day the same way, so those live in `static/common.js`, loaded before each page's own script. `dayHtml(day)` draws one day, and both the Today card and every day on the Plan page use it. `esc()` escapes text before it goes into HTML, the browser-side cousin of SQL's `?` placeholders.

**Try it**
- Open http://127.0.0.1:8000/docs and call `POST /api/plan` with a broken plan (e.g. `"week_start": "2026-11-30"`, a Monday) to see the validation error.
- Change a weight in `app/seed_plan.json`, restart the app, and see it on the home page. Then put a typo in `"effort"` and restart to see the error.
- Read `tests/test_plan.py`. The `test_seed_plan_*` tests check **coaching rules** (two leg days in the default week, no deadlifts, no run next to a leg day), not just code. Tests can protect decisions, too.

### The look (`static/style.css`)
**Direction: Apple (iOS).** History: the first redesign used violet→cyan gradients, glass cards and glowing blobs (the generic AI-app look), and the second was a condensed "training log" style you didn't like. The current one copies how Apple's own apps (Settings, Health, Calendar) are built:
- **The system font** (`-apple-system` = SF Pro on your Mac and iPhone), in iOS sizes: 34 px large titles, 17 px body, 13 px footnotes. No fonts to download.
- **Grouped lists:** white rounded cells on a light grey background (`#f2f2f7`; pure black and `#1c1c1e` in dark mode), with thin separators that start a little in from the left, like iOS lists. Small grey section headers above each group, explanation text below.
- **System blue** (`#007aff`, `#0a84ff` in dark) as the only accent: buttons, links, "Last set to failure", today's circle.
- **Lots of white space:** big margins between sections. Nothing competes with the workout.
- **iOS components rebuilt in CSS:** the segmented control (System / Light / Dark), Calendar-style day circles, and a translucent tab bar with `backdrop-filter: blur()`.
- **Line icons as inline SVG** (`icon()` in `common.js`), which take the text color, so they work in both themes.

**How the theme works**
- Every color is a token in `:root`. Light is the default; dark is a second set of values.
- **System** = follow the phone (`@media (prefers-color-scheme: dark)`). **Light/Dark** = Settings puts `data-theme="light"` or `"dark"` on `<html>`, and `:root[data-theme="dark"]` wins.
- The choice is saved in `localStorage` (this browser only; your phone and Mac each remember their own). A one-line script in each page's `<head>` applies it **before the page draws**, otherwise you'd see a flash of the wrong theme on every load.

**Motion:** small and quick. Sections fade in one after another (`.reveal` with a `--i` delay), buttons press in, the sync icon spins while syncing. `prefers-reduced-motion` turns all of it off.

**The chart** is hand-drawn SVG (`chart()` in `app.js`): a soft blue area, the line, a dashed average and today's point. It's about 20 lines, and a good look at how chart libraries work under the hood.

**Bug worth remembering:** `.stats div + div { border-left: … }` was meant for the three stat boxes, but it also matched the label `<div>` *inside* each box, drawing stray lines. `.stats > div + div` (`>` = direct children only) fixed it. CSS selectors match more than you expect.

**Lesson: restart the server after code changes.** Week and Settings once showed 404 errors. The server running in Terminal had been started the night before, so it was still running the *old* Python code that didn't have those routes. Static files (HTML/CSS/JS) are read from disk on every request, so the page *looked* new while the server underneath was old. Python code only reloads on restart. (`python app/main.py` also fails with `No module named 'app'`. Always use `python -m app.main`.)

---

## 14. Milestone 5: readiness, planned vs done, progress

### Readiness (`app/readiness.py`): **review this one**
A rule-based function, not AI: instant, free, and the same numbers always give the same answer.
1. **"Last night" = the rows dated today.** Garmin dates a night by the morning you wake up (a night from Fri 23:41 to Sat 08:55 is dated Saturday). If today's row isn't there yet (your watch hasn't uploaded), the answer is **"No data from last night yet"**. It never quietly uses an older night.
2. **Each number is compared with *your own* last 30 days,** not population norms, and rated good / warn / bad:

   | Number | Yellow flag | Red flag |
   |---|---|---|
   | Sleep | < 6.5 h, or score < 60 | < 5 h |
   | HRV | 12% below your 30-day avg | 25% below |
   | Body Battery (morning) | < 40 | < 20 |
   | Resting HR | 4+ bpm above your avg | 8+ bpm above |

3. **Decision** (deliberately hard to trigger, since rest is for rare, clearly bad mornings):
   - **3+ red flags** → **Swap or rest**
   - **2 reds, or 1 red + 2 yellows, or one "severe" flag on its own** → **Go lighter**
   - otherwise (yellow flags alone, or a single red) → **Train as planned**
   - A planned rest day is always "Rest day".

   **Severe** = Body Battery under 20 (it already blends sleep, HRV and stress into one number) or **sleep under 4 h** (too little to train hard on, whatever else says). Backtested on November: the original rules said go lighter 5 times and rest twice in 30 days; these say go lighter twice (Nov 13: HRV 34% low + resting HR +8; Nov 17: 3.2 h of sleep) and never rest.

**Why HRV uses your average, not Garmin's status:** Garmin said "LOW" on 24 of 27 nights in November. A light that's always on can't tell you anything about *today*.

All thresholds are named constants at the top of the file. Change one and run `uv run pytest tests/test_readiness.py`. The test names read like the rules ("two yellow flags go lighter"), so you see exactly what your change does.

### Planned vs done (`app/week.py`)
- A planned lifting day is **done** if Strong has any workout that date; runs come from Garmin (`running`, `treadmill_running`…).
- **Days:** done / **swapped** (trained, but no exercise in common with the plan, e.g. bench on a leg day) / missed (past, planned, nothing logged) / today / upcoming / rest. A day only counts as done if the workout shares at least one exercise with the plan. The coach found this one: its first real answer pointed out that bench + fly on a "Legs A" day was being counted as Legs A done.
- **`maybe_not_uploaded`:** if a day looks missed but Strong's newest workout is *older* than that day, you probably trained and just haven't uploaded, so the Week page suggests uploading instead of calling you lazy.
- **Bug found while testing:** `week_summary` once used one date for two jobs, *which week to show* and *what "today" is*. Viewing last week made it think today was last Sunday, so missed days showed as "upcoming". Now they're two parameters, with a test named after the bug.

### Lift progress (`app/progress.py`)
- **With accounts** the page is drawn from one answer (`progress.overview()`): workouts per week, where every exercise started and where it is now, weight in words that fit the goal, food, runs and sleep. Parts with nothing to say stay hidden, and the first workout already counts as a starting point.
- **`best_sets`:** for each session, the set with the best estimated 1RM, using **your `estimate_1rm`**. Warm-ups are ignored; bodyweight-only sets are skipped (no weight → no estimate).
- **`stalled_lifts`:** for lifts you trained in the last 2 weeks with 3+ sessions in the last 90 days, it walks the sessions in order and remembers when the last new best happened. 21+ days ago means stalled. That's the `CLAUDE.md` rule the coach will act on. Progress = a better top set, **or the same top set with more total reps at that weight**: going from 50×8, 6, 5 to 50×8, 8, 7 is double progression working, not a stall. (Before that rule it called 12 lifts stalled; 5 really were.)
- **Start date ("Progress counts from", Settings → Strong workouts):** saved in the `kv` table as `progress_from`. Every query in `progress.py` goes through `_floor()`, which takes the later of "the window this caller asked for" and the start date. So one setting covers the charts, the exercise picker, PRs, stalled lifts and the coach's lift progress. Older sets aren't deleted, only ignored (clear the date to see all history again). Why: early, messy months (testing heavy singles, different exercises) made old bests that new training was measured against.

### Scrub charts (`static/charts.js`)
The Apple Health interaction, built by hand (about 200 lines, no library):
- **Pointer events** (`pointerdown` / `pointermove` / `pointerup`) work the same for mouse, finger and pen. `pointerType` tells them apart: a mouse scrubs on hover, a finger only while touching.
- **`touch-action: pan-y`** on the chart is what lets you scroll the page up and down while sideways drags move the cursor.
- **Finding the point under your finger:** `x / width × (number of points − 1)`, rounded, gives the index.
- **`ResizeObserver`** redraws the chart when its width changes (rotating the phone).
- **Two bugs found while testing:** `setPointerCapture()` can throw and stop the scrub, so it's now wrapped in `try`. And a `.banner { display: flex }` overrode the HTML `hidden` attribute, so a global `[hidden] { display: none !important }` makes `hidden` always win.

**Try it**
- On the Progress tab, drag across the bench chart and watch the readout. Tap a stalled lift.
- In `app/readiness.py`, change `SLEEP_WARN_H = 6.5` to `7.5` and run `uv run pytest tests/test_readiness.py`. Read which tests fail and why. Then change it back (or keep it, if you think 7.5 suits you better!).
- `curl http://127.0.0.1:8000/api/readiness` shows the raw answer the Today card is drawn from.

---

## 15. Milestone 6: the AI coach

This is the "building with AI agents" part of the project. The interesting bit isn't calling Claude, it's everything **around** the call that makes the answers trustworthy.

### The flow (`app/coach.py`)
```
button click ─► sync Garmin if >30 min old ─► build snapshot ─► claude -p ─► validate ─► save ─► you Apply / Dismiss
```

**0. Which week gets planned?** `review_plan_week(today)` answers it: Friday and Saturday → next week, Sunday → the week that starts today (you missed Saturday, so last week gets reviewed), other days → none, just a check-in. Questions can change this week any day, and next week on Friday and Saturday (`plan_week` in the answer). A proposed plan you haven't applied yet goes into the snapshot too, so "also put bench first" builds on it instead of losing it.

**1. The snapshot: give the model everything, and only real data.** `build_snapshot()` gathers about 8,600 tokens of JSON: today's plan and readiness, this week's planned vs done, last week, every set from the last 28 days, best-set history per lift, stalled lifts, bodyweight trend, 14 nights of recovery, runs, **data freshness**, and **the coach's own previous answers** (so it remembers what it told you last time). An AI can only be as good as its context. It can't know you skipped legs unless that's in the data.

**2. The prompt files: the coach's rules and personality live in text.** In `prompts/`:
- **`coaching_rules.md`** is the *system prompt*: who the coach is, everything about you, the training rules, and the tone ("on his case… no softening words… praise only what's earned, with numbers"). This is the one to edit if you want the coach to behave differently.
- **`weekly_review.md`** and **`ask_coach.md`** are the *task*: what to do this time, field by field.

**3. Calling Claude without the API.** `run_claude()` runs the `claude` command like you would in Terminal:
```
claude -p "Do the task…"  --output-format json  --json-schema {…}
       --system-prompt-file prompts/coaching_rules.md  --no-session-persistence
       --tools ""
```
- The task + snapshot go in through **stdin** (like `cat file | claude -p`).
- **`--json-schema`** forces the answer into a fixed shape, and it arrives in `structured_output`. The schema comes straight from Pydantic models (`ReviewOut`, `AskOut`), so the code and the AI agree on one definition.
- It runs from an **empty folder** (`data/coach_workdir/`). Otherwise `claude -p` would load this repo's `CLAUDE.md`, whose coding instructions have nothing to do with coaching.
- **Not `--bare`:** bare mode ignores your Pro login and needs a paid API key.
- **`--tools ""`: no tools at all.** The coach only needs the data we send. This matters more than it looks: Claude Code sends the description of every tool it has with **every** call. A test call used ~29,600 input tokens with the default tools and ~1,500 without. Same answer, ~20× less of your Pro limit for that part.

**4. Never trust the output blindly.** Even with a schema, the answer is validated again with Pydantic. A plan must pass the same `WeekPlan` model as the seed plan (7 days, Sunday start, valid efforts…) **plus coaching checks in code**:
- **Hard rule:** any exercise containing "deadlift" rejects the whole answer. Your lower back isn't up to a language model's judgment.
- **Soft rules → warnings shown on the preview:** a run next to a leg day, **no leg day at all** (one hard leg day a week is the non-negotiable), training on your rest day (from Settings).

**5. A human approves every change.** Plans are stored as `proposed` and only become real when you press **Apply**. When applying this week's plan, days already past are kept as they were: the coach can't rewrite history.

### Why a background thread + polling
A review takes 1–2 minutes, and a web request shouldn't hang that long. So `POST /api/coach/review` creates a row in `coach_runs` (status `running`), starts a **background thread**, and returns the id immediately. The page asks `GET /api/coach/runs/{id}` every 2.5 seconds until it's `done` or `error`. That's why you can leave the page and come back. A lock allows **one coach call at a time**; a run cut off by a server restart is marked "Interrupted".

### Errors in plain words
The `claude` command's failures are translated: not installed → the install command; not logged in → "run `claude` once and log in"; usage limit → "try again after it resets"; no `structured_output` → "not in the required format, try again".

### Testing something that costs money and changes every time
The real `claude` never runs in tests (`tests/test_coach.py`):
- a **fake runner** (a Python function returning a canned answer) tests everything around the call: plans proposed only from Friday to Sunday, deadlifts rejected, Apply keeping past days, only one call at a time;
- a **fake `claude` program** (a 4-line shell script that prints canned JSON) tests how real CLI output is read: success, usage limit, not logged in, missing answer.
For the browser check, a slightly bigger stand-in printed a realistic blunt review after a 4-second pause, so the spinner, chat, review card and Apply button could all be clicked through for real.

**Try it**
- Read `prompts/coaching_rules.md`. Don't like a rule or the tone? Change it. That's prompt engineering, and the next answer follows it.
- After your first real review, look at the raw stored answer: `sqlite3 data/coach.db "SELECT response_json FROM coach_runs ORDER BY id DESC LIMIT 1;"`
- Ask the same question twice. The answers won't be identical. That's exactly why the readiness call is a rule-based function and not the AI.

## 16. Milestone 7: your plan on the watch

### Why intervals.icu is in the middle
Garmin's Personal API has **only GET endpoints** (we checked all 28): it can read your data, never write. Garmin does let approved partners send workouts, and **intervals.icu** is one. So the app sends the week to intervals.icu, intervals.icu sends it to Garmin Connect, and your watch picks it up on its next sync. Garmin's own support page says scheduled plan workouts **take priority** over its random Daily Suggested Workouts.

### Runs: from steps to watch text (`app/watch.py`)
Runs now have real `blocks` of `steps` in the plan (label, minutes, bpm range). `run_text()` turns them into intervals.icu's text format:
```
- Warmup 5m 69-80% LTHR

Main set 4x
- Tempo 5m 97-102% LTHR
- Easy jog 2m 69-80% LTHR

- Cooldown 3m 69-80% LTHR
```
Gotchas from their docs: heart rate is a **percentage**, not bpm. We use **% of LTHR** (bpm ÷ 181, see "Heart-rate zones" below); intervals.icu turns it back into bpm with the LTHR in *its* settings, so the two must match (Settings → intervals.icu shows both), `m` means minutes (metres are `mtr`), and repeat blocks need a blank line before and after. Runs without steps (older coach plans) fall back to one step built from the HR text.

### Sending a week (`app/intervals.py`)
- **One call sends everything:** `POST …/events/bulk?upsert=true`, a list of events (runs as `type: "Run"` + `target: "HR"`; gym days as `type: "WeightTraining"` with the exercises in the description, which Garmin shows as notes).
- **`external_id` = our own ID** (`coachapp-2026-12-02-run0`). That's what makes "send again" **update** instead of duplicate. Before sending, the app lists the week's events and deletes **only its own** (`coachapp-…`) that left the plan. Anything you add in intervals.icu yourself is never touched.
- **Past days are never sent or changed.** Rest days send nothing.
- **"Up to date?"** After a send the app stores a *fingerprint* of the plan (a short hash). If the plan or your LTHR changes, the fingerprint no longer matches, and the Week tab says "The plan changed since you last sent it".
- The API sits behind Cloudflare, which can block default library user agents, so requests use a browser-like `User-Agent`.

### Heart-rate zones (`app/zones.py`)
- **Why % of LTHR, not % of max HR:** LTHR (lactate threshold heart rate) is where effort really changes, it moves as you get fitter (max HR barely does), and it's what your Garmin uses. One basis everywhere means "Z2" means the same thing on the watch, in the app and to the coach.
- **The zones are Garmin's defaults:** Z1 57–69%, Z2 69–80%, Z3 80–91%, Z4 91–103%, Z5 >103% of LTHR. With LTHR 181: Z2 = 125–145 bpm, Z4 = 165–186. Your old targets fit them exactly: easy cap 145 = top of Z2, tempo 175–185 = Z4. Easy parts of a run (warm-up, cooldown, easy jogs) are set to exactly Z2, 125–145; warm-up at most 5 min, cooldown at most 3 (your call).
- **Where it shows:** run steps in the plan ("175–185 bpm (Z4)"), each run's average-HR zone on Progress, the zone list in Settings, and `heart_rate_zones` in the coach's snapshot. The plan itself still stores bpm.
- **A Python gotcha found on the way:** `week.py` already had a local variable called `zones` (time in each zone). After `from app import zones`, that local hid the module inside the function: `UnboundLocalError`. Renamed it to `in_zone`.

### Run analysis (`week.run_details`)
Garmin's activity data already had **time in each HR zone, cadence, training effect**. For each run the app adds what the plan said that day and flags **easy runs over their cap**, plus **metres per heartbeat** (speed ÷ HR): at similar effort, a rising number means better aerobic fitness. The coach gets all of it and is told to call out every easy run that wasn't easy.

### Small lessons
- **Clipboard on the phone:** `navigator.clipboard` only works on https or localhost. On your phone over Wi-Fi (plain http) the app falls back to the old select-and-copy trick, and the text stays selectable in the sheet.
- **Banker's rounding:** Python's `round(6.5)` is **6**, and `round(7.5)` is **8**: .5 rounds to the nearest even number. A test expecting 7 caught this.

**Try it:** Week tab → **Send week to Garmin**, then open Garmin Connect's calendar on your phone. Then on Progress → Runs, check whether your next easy run stays green.

---

## 17. Milestone 8: polish

The goal: the app knows what you actually did, even before you export from Strong, and nags you less by doing more on its own.

### Check-ins (`app/checkins.py`)
One row per day in `checkins`: `done`, `skipped` (with a reason from a fixed list) or `swapped`. Why a fixed list of reasons? The coach can count them ("3 skips for 'tired' in 2 weeks") much more reliably than free text. Future dates are refused: you can't skip tomorrow yet.

**Strong beats a check-in.** If Strong has sets for that day, the sets decide. A check-in fills the gap until you upload (`marked_only` in `week_summary`).

**Since 30 Dec 2026 the app no longer asks "Did you do it?"** Uploading the workout already answers that. Today says *Not uploaded yet* (with Add) or *Done · 21 sets*; the only thing you still tell it by hand is a skip and why.

### Smarter planned vs done (`week.matches_plan`)
Before, a workout only counted if it shared an exercise name with the plan. Now each exercise gets a kind (`exercise_kind`: legs / push / pull / core) from words in its name, and a workout matches if it shares an exercise **or** at least half of it is the planned day's kind. Order matters in `_KIND_WORDS`: "Leg Raise" has "leg" in it but is core, and "Reverse Fly" has "fly" but is back work, so the specific words are checked first.

### Notes and single workouts (`app/strong.py`)
- **Notes:** an export with notes has two extra columns. The workout note repeats on every row, so it's kept once. Strong writes line breaks as a literal `\n`, which `_clean_note` turns into real ones. An old export without the columns keeps the notes you already have.
- **Shared text:** a workout shared as text is parsed line by line with a regex (`SET_LINE`). The date line is the tricky bit: `"%B %d, %Y at %I:%M %p"`. Pounds become kg, `+10 kg` is added weight, tags like `[Drop Set]` become Strong's `D`. Lines it can't read are listed in `problems` instead of being silently dropped.
- **Same workout twice:** the text has minutes, the CSV has seconds. `import_workout` replaces anything that starts in the same minute, so the CSV and the text never double up.

### Auto-import and a lesson about time
On start, `maybe_autoimport` imports `data/strong_workouts.csv` if the file changed since the last import. The first version compared the file's modified time with the import time and re-imported **forever**: file times have fractions of a second, the saved time didn't. The fix: store the file's exact modified time (`remember_file`) and compare like with like.

### PRs (`progress.personal_records`, `workout_summary`)
A PR = a session whose best est. 1RM beats every earlier session of that exercise. The very first session isn't a PR (there's nothing to beat). Today's card and the Week tab show 🏆 badges; Progress lists recent ones.

### Profile (`app/profile.py`)
Height, date of birth, gain target, rest day, goal and the auto-send switch, validated by a Pydantic model and stored as JSON in the `kv` table. No new table needed for one small settings object. The coach gets it with your age worked out.

### Remembering each week's plan (`plan.remember_week`)
A week without a saved plan borrows the latest one. That meant applying next week's plan quietly rewrote **last** week's history too. Now the app saves the current week's plan the first time it sees the week, so history stays put.

### Errors, offline and backup
- A global exception handler in `main.py` turns any crash into `{"error": "..."}` JSON, so the page can always show a message instead of breaking.
- `api()` in `common.js` shows an "offline" banner when the server doesn't answer, and hides it once it does.
- `/api/backup` uses SQLite's own backup API, which copies the database safely even while it's in use. Copying the file by hand could catch it halfway through a write.

### Phone app (PWA)
`manifest.webmanifest` + icons + a few `<meta>` tags = Safari's "Add to Home Screen" gives an app icon that opens full screen. No service worker: the app needs your Mac running anyway.

### The coach sees more
The snapshot now has notes, check-ins, recent PRs, your profile and today's logged workout. `check_plan` also warns when a plan has no leg day.

### Tests
`tests/conftest.py` points `strong.DOWNLOADS` at a temp folder for **every** test (an `autouse` fixture), so no test can read your real Downloads. `test_strong_more.py` and `test_milestone8.py` cover the rest.

---

## 18. Milestone 9: your own server

### What a VM is
A **virtual machine** is a computer that's really a slice of one of Google's big machines. Yours (e2-micro) has 2 small CPUs (shared), 1 GB of memory and a 30 GB disk, runs Ubuntu Linux, and never sleeps. It's free because Google gives every account one of these.

### Why no IPv4 (and why that changed the deploy)
Every device on the internet needs an address. The old kind, **IPv4** (`34.75.1.2`), is running out, so Google charges for it (~$3.65/month). The new kind, **IPv6** (`2600:1900:…`), is plentiful and free. We checked that every service the app talks to answers on IPv6 (`dig AAAA garmin.com` and friends). Only GitHub doesn't. So:
- the server can't `git pull`. Instead your Mac **pushes** to it (`git push vm main`). `receive.denyCurrentBranch updateInstead` lets a push update the files directly.
- uv comes from PyPI instead of GitHub, and the app uses Ubuntu's own Python 3.12 (`UV_PYTHON_DOWNLOADS=never`).

### Tailscale: a private network that goes anywhere
Tailscale connects your phone, Mac and server as if they were on the same home Wi-Fi, wherever they are, encrypted. Each device gets an address (`100.x.y.z`) and a name (`coach-vm.tailXXXX.ts.net`). Google's firewall blocks **everything** from the internet, so the only way to the app is through Tailscale. That's why the app needs no password page: strangers can't even reach it. `/api/network` asks `tailscale status --json` for the name, so Settings shows the right address.

One bug we hit: `host="::"` sounds like "every address", but Python's server makes it **IPv6 only**, so `127.0.0.1` stopped answering. `host=""` opens one socket per family (IPv4 and IPv6). A test with `curl` on both caught it.

### systemd: keeping it running
On Linux, **systemd** starts programs at boot and restarts them when they crash. A **unit file** describes one program (`deploy/coach.service`). A **timer** (`deploy/coach-backup.timer`) is systemd's version of an alarm clock: it starts `coach-backup.service` every day at 04:00, and `Persistent=true` catches up if the server was off. `journalctl -u coach` shows everything the app printed. `deploy/install-units.sh` fills in your user name and folders (`__USER__`…) with `sed` and installs them. `update.sh` runs it on every update too: systemd keeps its own copy of each unit file, so without it a changed `coach.service` would ship but never take effect.

### Time zones
The server's clock would be in UTC (2–3 hours behind Israel). The app uses `date.today()` for "today's workout", so a UTC server would show yesterday's workout until 2 AM. `setup.sh` sets the server to `Asia/Jerusalem`.

### Backups (`app/backup.py`)
- **A consistent copy:** `sqlite3`'s `backup()` copies the database page by page under a lock, so it's never caught halfway through a write (copying the file with `cp` could be).
- **Two files:** the full `.db.gz` to restore from, and a `.json` of only what can't be rebuilt (coach answers, plans, check-ins, weigh-ins, settings). The JSON decodes the JSON-inside-a-column fields so it's readable, and leaves out the Garmin token.
- **No key file on the server:** inside Google Cloud, every VM can ask the **metadata server** (`metadata.google.internal`, only reachable from the VM itself) for a short-lived token for its own service account. The bucket gives that account permission to write. Nothing secret sits on disk.
- **Old ones delete themselves:** the bucket's lifecycle rule deletes files older than 30 days, and the app prunes its local copies after 14.
- **Failures are recorded, not hidden:** `run()` never crashes. It saves the result (OK or the error) in `kv`, and the Today tab warns if no backup worked for 2 days.
- **Restoring is safe:** `check()` runs SQLite's `PRAGMA integrity_check` and makes sure it's this app's database. `restore()` first keeps your current DB next to it, so even a restore can be undone.
- **Tests** use a fake Google (`httpx.MockTransport`), like the fake Garmin: uploads, a 403 error, download and restore.

### coach.oded.app: a normal web address, without opening the server
Tailscale works only while its app is on and connected on the phone. A web address works in any browser, but then strangers can knock too, so there are two locks:
1. **Cloudflare Access** stands in front. No login → you get the login page, and the request never reaches the server. Only my email is allowed (emailed code or passkey), for a month at a time.
2. **`cloudflared` on the server checks again.** Access signs every request it lets through (a JWT: a small signed note saying who logged in, and for which app). `cloudflared` verifies that signature, so if the login page were deleted by mistake, everyone is refused.

**Why a tunnel?** The server has no open ports. `cloudflared` calls *out* to Cloudflare and keeps the line open, and visits come back down that line.

**When the login runs out**, a background `fetch` would be redirected to a login page it can't show. So `api()` sends `X-Requested-With: XMLHttpRequest`: Access then answers a plain 401, and the app shows "Your login ran out. Log in again".

**Cross-site changes are refused.** The login is a cookie, and browsers can attach cookies to requests started by *other* websites. The app rejects any change whose `Sec-Fetch-Site` header says `cross-site`.

**Shortcuts** can't log in by email, so they carry a *service token* (`docs/phone-shortcuts.md`).

### The Claude token
`claude setup-token` makes a token that lasts a year, which `claude -p` reads from `CLAUDE_CODE_OAUTH_TOKEN`. `claude auth status` doesn't say when a token ends, so the app remembers the day it first saw it. It stores a fingerprint (the first 12 characters of the token's SHA-256 hash), never the token: a new token gives a new fingerprint and resets the date.

---

### Tuning after the first real use
Measured on the live server first, then fixed only what the numbers showed:
- **The coach runs with no tools (`--tools ""`).** Claude Code sends the description of every tool it has with *every* call. A test call took ~29,600 input tokens with the defaults and ~1,500 without, for the same answer. The coach gets everything in the prompt, so it never needs a tool. Less of your Pro limit, and it can't touch anything.
- **https through `tailscale serve`.** Tailscale gets a real certificate for `coach-vm.tailXXXX.ts.net` and passes requests to the app on `127.0.0.1:8000`. So the app no longer listens beyond the server itself (`ALLOW_LAN` off): one less open door, even behind the firewall. `/api/network` checks `tailscale serve status` to show the https address in Settings.
- **SQLite WAL mode.** Normally a write locks the whole file and readers wait. With WAL ("write-ahead log") writes go to `coach.db-wal` first and readers keep going. The web server, the Garmin sync thread, the coach thread and the 04:00 backup all share one file, so this (plus waiting up to 15 s instead of 5 when it *is* busy) makes "database is locked" basically impossible. The catch: recent changes can sit in the `-wal` side file, so copies go through `sqlite3`'s `backup()` (never `cp`), and a restore deletes the old side files so they can't be replayed onto the restored database.
- **swappiness 10.** The first tap after a quiet hour took ~2 s, while normal requests take 2–30 ms. Linux had moved the idle app to swap even with 500 MB of RAM free (Ubuntu's default, 60, swaps eagerly). At 10 it swaps only when memory is actually short.
- **Not done, on purpose:** caching, running the schema once, skipping `uv run`. Measured, and each would save a millisecond or 2 MB. Not worth the extra code.

### Strong from the share sheet (a Shortcut, not a share target)
iOS only lists **installed apps** in the share sheet; a home-screen web app can't receive shares (Android's "Web Share Target" doesn't exist on iPhone). A **Shortcut** can: "Show in Share Sheet", take the shared text, `POST` it as JSON to `/api/strong/workout`, then show the `message` the route returns as a notification. Every answer has a `message`, errors included ("Not saved: …"), so the notification is never blank. Setup: `docs/phone-shortcuts.md`.

Freshness used to be "when was the last **CSV** import", so a workout shared right after training still looked stale. Now `strong.mark_updated()` records the newest Strong data of **any** kind (`kv` key `strong_updated`: when + how), and Settings and the coach use that. The CSV time (`strong_imported_at`) stays separate, because the "newer export in Downloads" check compares against the last export specifically.

### Push notifications (`app/notify.py`, rules in `app/notify_rules.py`)
- **Who delivers:** Apple. The phone *subscribes* (Settings → Turn on): it asks Apple's push service for a private URL plus two encryption keys and gives them to us (`push_subs` table). To notify, the server encrypts the message with those keys and POSTs it to that URL, signed with our own key pair ("VAPID", made once, stored in `kv`; the private half is kept out of the JSON backups). That's why it works with Tailscale off on the phone: the server talks to Apple, Apple talks to the phone. (Checked first: Apple's push service has IPv6, so the IPv6-only server reaches it.)
- **The service worker** (`static/sw.js`, served at `/sw.js` so it covers every page) is a small script iOS keeps even when the app is closed. It shows the notification and opens the app on tap. iOS only allows all this for a home-screen app on **https**, and only asks permission after a tap, so it's a button.
- **When:** a systemd timer runs `python -m app.notify run` every 15 minutes. `facts()` turns the database into plain values (hour, weekday, today's plan, logged or not, backup state, days of Claude login left); `notify_rules.due(facts)` returns what should show; `run()` drops kinds switched off in Settings and kinds already sent today. Splitting it this way keeps the rules a **pure function**: same facts in, same messages out, so they're trivial to test without a phone or a clock.
- **No AI:** every message comes from rules. The coach still only runs on a tap.

## 18b. Milestone 10: food tracking

Full spec (tables, API, screens): `docs/food.md`. The why:

### The one rule: the AI never decides your kcal
The Round A benchmark (`bench/food_photo.py`, 40 weighed Nutrition5k dishes) showed vision models are fine at **naming** food and bad at **portion size**: even the best free one (Gemini Flash-Lite) was ~23% off on a typical plate. With the grams corrected, error fell to ~12%. So the photo flow is: the AI names foods and guesses grams → each name is matched to a real food in a database (per 100 g × grams) → **you fix the grams** with ± buttons. Every number on screen is from a database or a label, and items with no good match are marked **AI** so you know to check them.

### Where food numbers come from (`app/fooddb.py`)
1. **Your foods**: anything you used before. They come first in search. Most meals repeat, so holding a food on any day copies it to today (`POST /api/food/copy` copies the stored numbers as they are).
2. **Tzameret**: Israel's national nutrient database (Ministry of Health, data.gov.il): ~4,600 foods with Hebrew names and unit weights ("1 medium pita = 90 g", shown as chips). Imported once by `python -m app.fooddb import-tzameret` (safe to re-run).
   - **The everyday English list** (`app/usda.py`): Tzameret's English names were written for researchers ("Shnitzel", "Salad, humus"), so about 5,200 foods from the US diet survey sit next to it. Searching in English shows English names.
   - **How search picks** (`app/food_search.py`, no AI): every word you type is compared with every word in the list: the same word, another spelling, the start of a word, and only when nothing fits, a typo. Then the order: foods you log, then the food that *is* what you typed ("Milk, whole") before foods that only contain it ("Cheese, cow milk"), and plain versions before powder, candied or one brand. It's all rules in one place (`_score`), and `bench/food_search.py` checks that common searches still find the right food on the real list.
3. **Open Food Facts** for barcodes: good coverage of Israeli `729…` products. A hit is saved locally, so the next scan is instant.
   - **The phone asks OFF, not the server.** The server is IPv6-only (IPv4 costs money) and neither OFF nor data.gov.il has an IPv6 address. OFF allows browsers to call it (CORS), so the app checks my foods on the server (`?off=false`), then fetches OFF from the phone and posts the product to `/api/food/barcode/{code}/off` to save it. Tzameret is downloaded on the Mac (`dump-tzameret`) and imported on the server from that file (`import-tzameret --from`).
4. **Not found anywhere** → photo of the nutrition label → Gemini reads the per-100 g column (Israeli labels always have one) → you check the numbers and **type a name** → saved with the barcode. You add each product once.

### When food logging hangs (`app/food_health.py`, top of `static/food.js`)
Requests used to have no time limit, so when the phone's connection stalled (Tailscale waking up, a dead connection reused after the app was in the background) the spinner never stopped. Now:
- **Every request on the Food tab gives up**: 8 s for reading, 20 s for saving, 45 s for AI. The server's own limits are shorter (15 s for a busy database, 35 s for Gemini), so when it can answer, you get its clearer message instead of "no answer".
- **Reads try twice, saves don't.** A second try usually gets a fresh connection. But a save that got no answer may still have arrived, and trying again would log the food twice.
- **A red banner** opens **Check food logging** (also a link at the bottom of the tab). It tests the connection, saving, Gemini and Open Food Facts separately, and says what to do. The saving test takes the database's write lock and lets go, because reading keeps working when saving is stuck.
- **Restart the app** makes the process stop itself; systemd starts it again (`Restart=always`). The phone knows the new one is up because its `boot` id changed. It can't work when the phone has no connection to the server: then the sheet explains Tailscale, and Reset in Google Cloud.

### Matching a photo item to a food (`fooddb.match` + `fooddb.plausible`)
Matching by words alone made real mistakes in testing: "tofu" matched **baby formula**, "green salad" matched a soup. Two guards:
- **Names:** word overlap, ignoring order; a one-word name ("עוף") only matches a food named exactly that; never a food that says "not" ("uncooked rice" for "cooked rice"); never restaurant chains or baby food; foods with fat the AI didn't mention ("broccoli with margarine") rank lower, because the photo sheet's **Oil?** question adds cooking fat separately.
- **Numbers:** a name match is used only if its kcal and protein per 100 g are close to the AI's own estimate (`plausible`). If they disagree, the match is wrong more often than the AI, so the AI's numbers stay.

### Live barcode scanning (`static/scanner.js`)
iPhone Safari has no built-in barcode reader, so the app ships **zxing-wasm** (open source, MIT) in `static/vendor/`: WebAssembly, the same C++ decoder many apps use, served from our own server (no CDN). It reads only the box in the middle of the camera view (faster, fewer misreads), needs the same code twice in a row, and checks the barcode's check digit. Android/Chrome uses the browser's built-in `BarcodeDetector` instead.

### Why "iso()" around food names
A Hebrew name inside English text ("Logged גבינת קוטג' · 250 g") gets reordered by the browser's bidi algorithm. Wrapping it in Unicode **isolate** marks (U+2068 … U+2069) makes the name its own island, so the sentence reads correctly.

### iOS keyboard detail
iOS only opens the keyboard for a `focus()` that happens **during** a tap. Focusing a moment later (`setTimeout`) silently does nothing, so sheets focus their first field right inside the click handler.

### The coach
`food.for_coach` adds a `nutrition` block to the snapshot: last 14 days of kcal/protein, days logged, 7-day averages, top foods. The coach judges intake against 2,800 / 150 g **together with the bodyweight trend**, and calls out under-logging (few logged days, or logged kcal too low for a stable weight).

## 18c. Voice logging, library photos, app feel (Dec 2026)

**Voice.** The phone records audio with `MediaRecorder` and posts the raw bytes to `/api/food/voice`.
Why not the browser's own speech-to-text (`webkitSpeechRecognition`)? It's unreliable in home-screen
apps on iOS and bad at Hebrew and English in one sentence. Gemini can *hear* audio, so one call does
both jobs: write down what you said, and split it into foods with grams. The trick that makes it
useful for food you eat every day: the prompt includes **your own foods** (id, name, usual grams),
and Gemini answers with `my_food_id` when it's one of them. The server never trusts that id blindly:
`fooddb.resolve_items` only accepts ids that were in the list it sent. Then the same review sheet as
photos: you fix grams, swap or remove items, and log. Nothing is saved until you tap Log.

**Library photos.** `capture="environment"` on a file input forces the camera. Without it, iOS asks
Library or Camera. Photos taken hours ago carry their capture time in EXIF; `photoTakenAt()` in
`food.js` reads it from the JPEG's bytes (a small walk through the TIFF structure, both byte orders)
before the photo is shrunk on a canvas (which throws EXIF away).

**App feel** (`style.css` "feel like an app" block + `common.js`):
- No zoom: `maximum-scale=1` in the viewport stops iOS zooming in on a text box; `touch-action:
  manipulation` kills double-tap zoom; a cancelled `gesturestart` stops pinch zoom.
- No accidental copy: `user-select: none` and `-webkit-touch-callout: none` on the body, turned back
  on for inputs and `.sheet-text` / `.selectable` (text meant to be copied).
- No grey tap flash, no focus ring after a tap, the bounce area shows the app's background, and
  tab switches cross-fade with `@view-transition` (the tab bar stays still).

## 18d. The polish round (30 Dec 2026)

**The Week page** shows one day at a time: tap a day in the strip, or swipe. `/api/week-summary` adds a `workout` (your real sets and PRs) to each day you lifted, and `loggedHtml()` puts it next to the plan. That's added in the route and not in `week.week_summary()`, because the coach's prompt uses that function and would grow for nothing.

**Why half the screen went black:** one long name ("Legs A (moved from Sunday)") stretched its column, the strip got wider than the phone, and the empty extra width was the background. A grid column of `1fr` is never narrower than its content; `minmax(0, 1fr)` is. `overflow-x: clip` on the page is the safety net.

**One sheet engine** (`openSheet` in `common.js`) for every slide-up panel. `guard: true` = there's typed work in it, so a stray tap outside doesn't close it.

**Small helpers worth knowing:** `busy(button, fn)` (can't be tapped twice, says "Saving…"), `onReturn(fn)` (refresh when you come back to the app), `onSwipe`, `countTo` (rolling numbers), `haptic()`.

**Holding a food:** the row sinks in while you press (`.holding`), springs back when it fires (`.popped`), and the food's picture pops up in the menu. Vibration is a bonus: iPhone Safari has no vibration API, and `haptic()` uses a trick with a hidden iOS switch that newer versions may ignore.

**A bug worth remembering:** `.reveal` used to set `opacity: 0` and let the animation's end state (`forwards`) keep it visible. An element runs whatever `animation` says *now*, so adding a slide animation dropped the first one and the food list vanished. Now things are visible by default, and only the animation's start is hidden (`backwards`).

**Updates can't mix:** `page()` in `main.py` stamps each script and style link with its file's version (`common.js?v=…`). A new version = a new address, so a cached old script can't meet a new page.

**Motion rules:** short (0.2–0.5 s), only to show where something came from or that a tap worked, and all off with iOS's Reduce Motion.

## 19. File map and reading order

```
app/
  main.py        web server + routes              ← read 1st
  food.py        food log: entries, day, copy, coach summary
  fooddb.py      foods: search, Tzameret import, Open Food Facts, photo matching
  food_ai.py     Gemini Flash-Lite: meal photo, label, barcode digits
  db.py          SQLite tables + helpers          ← read 2nd
  garmin.py      Garmin client, parsing, sync     ← read 3rd, top to bottom
  strong.py      Strong CSV import (yours) + notes, shared text, auto-import
  lifts.py       estimate_1rm (yours)
  bodyweight.py  weigh-ins + weekly averages
  plan.py        plan shape (Pydantic), storage, carry-over
  seed_plan.json your starting week
  readiness.py   train / lighter / rest rules        ← review this
  week.py        planned vs done, recovery trends
  notebook.py    what the coach remembers: preferences, injuries, decisions, experiments
  chats.py       which old conversations the coach sees again
  trends.py      the long view: months, best lifts per month, sets per muscle group
  blocks.py      training blocks: 4-6 weeks with one goal
  problems.py    rules that spot problems (no AI), one card on Today
  usage.py       tokens and price of every AI call
  progress.py    best set per session, stalled lifts, PRs (all from the "counts from" date)
  coach.py       snapshot → claude -p → validate → save
  watch.py       run steps → intervals.icu workout text, gym notes
  zones.py       heart-rate zones as % of LTHR (Garmin's edges), your LTHR
  intervals.py   send the week to intervals.icu → Garmin
  checkins.py    done / skipped / swapped per day
  profile.py     your profile (kv table, Pydantic)
  backup.py      daily backups, bucket upload, check, restore
  notify.py      push notifications: keys, subscriptions, sending, facts, the 15-min run
  notify_rules.py  which notifications are due (rules + times at the top)
deploy/
  setup.sh       one-time server setup (run on the VM)
  coach.service  keeps the app running (systemd; exit 143 = a normal stop, not a crash)
  coach-backup.service/.timer   the 04:00 backup
  coach-notify.service/.timer   notifications check, every 15 min
  restore.sh     put a backup back
  update.sh      ship new code from the Mac: test, back up, push, restart, check
  install-units.sh  copy the systemd files into place (setup.sh and update.sh use it)
docs/server-setup.md  step-by-step server setup
docs/phone-shortcuts.md  iPhone shortcuts: "Send to Coach" (Strong) + weigh-in when Strong opens
prompts/
  coaching_rules.md  the coach's system prompt: you, the rules, the tone   ← edit to change the coach
  weekly_review.md   the weekly review task
  ask_coach.md       the ask-coach task
tests/
  test_garmin.py     tests with a fake Garmin
  test_strong.py     sample CSV in tests/fixtures/
  test_lifts.py      yours
  test_bodyweight.py
  test_routes.py     whole requests through the app
  test_plan.py       plan shape, carry-over, coaching rules
  test_readiness.py  the readiness rules, one test per rule
  test_progress.py   best sets, stalls, planned vs done
  test_coach.py      the coach with a fake runner and a fake `claude`
  test_watch.py      workout text, sending (fake intervals.icu), run analysis
  test_strong_more.py notes, shared workouts, auto-import
  test_milestone8.py check-ins, matching, PRs, profile, new routes
  conftest.py        keeps every test away from your real Downloads
  test_backup.py     backups with a fake Google Cloud Storage
static/
  index.html/app.js        Today: workout, log, readiness, this week
  plan.html/.js            Week: plan vs done
  progress.html/.js        Progress: lifts, stalls, bodyweight, recovery
  coach.html/.js           Coach: ask, weekly review, freshness, Apply
  settings.html/.js        checklist, theme, profile, coach, watch, Strong, Garmin, phone, backup
  common.js                shared helpers, icons, tab bar, dayHtml()
  charts.js                the drag-to-scrub charts
  style.css                colors (incl. dark mode) + layout
  manifest.webmanifest     Add to Home Screen (+ icon-*.png)
data/            your data: coach.db, strong_workouts.csv (gitignored)
tasks/           old task files, from when you wrote parts yourself
pyproject.toml   dependencies; uv.lock pins them
.env             your secrets (gitignored)
```

### Small exercises to check your understanding
1. Write a SQL query for your **average resting HR over the last 7 days**.
2. Add a test for `_value()`: it should return `9500` for `{"value": 9500}` and `9500` for `9500`.
3. Add a field: store the deep-sleep score from inside `sleepScores`. Don't guess the key name. Look at real data first (`SELECT raw FROM garmin_sleep LIMIT 1;`), find it, then add a column in `db.py` and a line in `sleep_row()`. (Hint: you'll also need to delete `data/coach.db` or add the column with `ALTER TABLE`, because `CREATE TABLE IF NOT EXISTS` won't change a table that already exists. Good thing to learn the hard way.)
4. Explain to yourself, without looking: why is `/api/sync` a `POST` and not a `GET`? Why is the token in the DB and not in `.env`?

## The coach's notebook and exercise order (31 Dec 2026)

**Why a notebook.** Every coach call is a new chat. The coach only knows what's in the snapshot, so a wish you typed three weeks ago was gone unless it was in the last few answers. Hard-coding wishes in the prompt worked, but you couldn't see or change them. Now they are rows in `coach_notes`.

**How a note gets written.** The answer format has a `notebook` list: `add`, `update` or `end`. `notebook.apply_updates()` saves each line on its own, so one bad line (an unknown id, a wrong date) is skipped and you still get your answer. The next snapshot has every active note, and the rules say each plan must follow them.

**Undo.** Before a change, the old values go into `undo_json`. Undo puts them back, one step. The button under an answer disappears once something newer changed that note (`still_undoable`).

**Experiments.** A stalled lift gets a fix with a check date. `for_coach()` attaches the lift's sessions before and since, so the coach judges with numbers and not from memory. Finished ones stay, so it doesn't prescribe the same failed fix twice.

**Exercise order.** You go to failure, so incline after bench is weaker than incline first. Strong's rows keep the order you trained in, so `progress._lifts_before()` counts the lifts for the same muscles that came earlier that day. Zero = spot "first", otherwise "later". PRs and stalled lifts compare a session with the best **in the same spot**. Two spots, not one per position, because more groups would leave too few sessions in each to compare.

## The coach's test set (31 Dec 2026)

**Why.** Change one sentence in a prompt and you can't see what else changed. The normal tests use a fake Claude, so they check the app, not the coaching. `bench/coach_cases.py` has 12 made-up situations; `bench/coach_eval.py` puts them to the real coach.

**One perfect athlete, one problem.** Every case starts from someone who does everything right for six weeks, then breaks one thing (two missed days, a stalled lift, three short nights). If a case fails, you know what the coach missed. `proof` checks, without Claude, that the problem really shows in the snapshot; those run with the normal tests.

**Two kinds of checks.** What code can check, code checks: is there a leg day, a deadlift, a note in the notebook. What needs reading ("does it say why the bench was lower?") goes to one extra Claude call that marks each statement and quotes the words that decided it. Code is preferred: it never has an opinion.

**Run it before and after a prompt change** (13 Claude calls, a few minutes, uses your limit). `deploy/coach-test.sh` runs it on the server, in its own folder, with throwaway databases:

- `bash deploy/coach-test.sh run before`, change the prompt, `… run after`, then `… compare before after`.
- `… run try --only "stalled lift"` for one case, `… show try` for the full answers.

**Read the answers, not just the score.** The first run scored 58/60, but reading it showed three mistakes no check looked for: a wrong weekday, weight added too early, and answers that were too long. Each became a check, then a fix.

**One check up or down can be luck**: the same prompt gives different answers. Two or more in the same case is a signal.

## Tests written by someone else (31 Dec 2026)

**Why.** The test set above has one author for the coach's rules, the situations and the checks, so it mostly shows that the coach follows its rules, not that the advice is good. `bench/blind.py` fixes that in four ways:

- **Another AI writes the situations.** `bench/blind-prompt.md` is what you send it. It describes the made-up athlete and the file format, never the coach's rules. The answer goes in `data/bench/blind-cases.json` (not in git).
- **Another AI grades.** Gemini marks the statements, not Claude.
- **Half is hidden.** The report shows details for one half and only a total for the other. If the open half goes up after a fix and the hidden half doesn't, the coach learned the test instead of getting better.
- **Claude without our rules** (`--plain`) answers the same questions. If the rules don't beat that, they do nothing.

Commands: `bash deploy/coach-test.sh blind check` (free), `… blind run first`, `… blind run plain --plain`, `… blind compare first plain`. One run = one Claude call per situation.

## What the AI costs (31 Dec 2026)

`app/usage.py` saves one row per AI call in `ai_usage`: tokens in and out, the price at API rates and which version of the app was running. Never the question or the answer. Test runs count separately (kind `test`), and live in the test folder's own database.

- `bash deploy/usage.sh`: this month, and the average per call for every version, so an expensive change shows.
- `bash deploy/usage.sh parts`: which parts of what the coach reads are the biggest.
- `bash deploy/coach-test.sh usage`: what the test runs used. `compare` shows tokens per answer too, so you see better *and* more expensive side by side.

A **token** is about ¾ of a word. The price isn't what you pay: your Claude plan covers it. It's what it would cost if every answer were billed, which is what counts once other people use the app. Gemini doesn't report a price, so its cost is left out.

## Which old chats the coach sees (31 Dec 2026)

**Why not all of them.** Old chats were the biggest part of every question, and most had nothing to do with it. `app/chats.py` picks: your last two chats of the past week (so "and tomorrow instead?" makes sense), plus older ones on the same subject. A subject is a list of words: "bench", "chest" and "dip" are one subject, "slept" and "tired" another. That's simple and free. It only looks at what **you** asked, because an answer often mentions half of everything. Things that have to last are in the notebook.

## The long view and training blocks (31 Dec 2026)

**Long view.** `app/trends.py` adds one line per month (weight, food, sleep, lifting days), the best lifts of each month and the working sets per muscle group each week. Code does the counting, because Claude makes mistakes when it has to add up a month of sets.

**Blocks.** Planning only next week never gets you anywhere on purpose. A block is 4–6 weeks with one goal ("bigger biceps"), one line per week and targets you can check. The weekly review writes it, and it starts when you press Apply on that review's plan: they belong together. The database keeps one row per block with the Sunday it starts. The block for any day is simply the latest one that has started, so nothing has to be switched off when a new one begins.

## The app notices problems (31 Dec 2026)

`app/problems.py` has six small rules, most urgent first. Each looks at the data and returns a problem or nothing. No AI: it's free, instant and always gives the same answer.

- **One card, not a list.** Six warnings a day get ignored. "Not now" silences that problem for a week and the next one shows.
- **Compared with you.** A bad session means about three reps fewer than your own last sessions, on at least two lifts, in the same spot of the workout. Days that were meant to be easy don't count.
- **Checked on your real data.** Replaying seven weeks showed a mistake: it called legs "missed" when you'd done them on another day. Now a workout on the wrong day makes up for the session it matches.

The card's button only fills in a question for the coach. You press send.

## The beta with accounts (31 Dec 2026)

`https://coachbeta.oded.app`, for friends and family. **Same code, one switch:** `ACCOUNTS=true` in `.env`. Without it the app is the single-person app, and every old test still checks that. So the beta lives on the branch `accounts`, in its own folder on the Mac (`personal-coach-app-beta`, a git *worktree*: one repo, two folders, two branches). `git merge main` in that folder brings your daily app's changes over. The other way around only at the very end.

**Who is this?** (`app/accounts.py`) Cloudflare does the login and adds a signed note to every request ("this is dana@…"). `PersonMiddleware` runs before anything else, checks the signature, who the note is for and that it hasn't expired, and looks the email up. No valid note = 401, no account = 403. The person is kept in a *contextvar*: a variable each request has its own copy of, so two people at the same moment can't mix.

**One database each.** `data/users/<random id>/coach.db`. `db.connect()` asks who the person is and opens only their file. If nobody is set it raises `NoPerson`, so a forgotten check gives an error and never somebody else's data. Shared: the list of people (`accounts.db`) and the public food table (`foods.db`).

**The coach** (`app/gemini_coach.py`) is Gemini here, with its own prompts (`prompts/people/`) that start from the person's setup answers, not from yours. Rules that matter for health aren't left to the AI: with a health condition and no doctor's OK, a plan with training in it is refused by `coach.check_for_person`. Each person has a monthly budget (`AI_LIMIT_USD`).

**Watches** (`app/devices.py`): Garmin with each person's own key; Fitbit through Google's "allow this app" page (`app/fitbit.py`); Apple Watch sent by an iPhone app (`app/apple_health.py`), because websites can't read Apple Health. All three fill the same tables, so charts and readiness didn't have to change.

**Tracking a workout** (`app/tracker.py`, `static/track.js`): saved on the phone at every tap and sent once at Finish. Same tables as Strong with `source = 'app'`, so a Strong import, which replaces everything from Strong, leaves it alone. A hold's seconds are kept as that exercise's note ("Held 20, 25 seconds"), because the table has no column for time. Days before the first applied plan get the status "before" (`week.plan_started`), so nobody "missed" a workout before they joined. A walk counts when they tap "I did it", or from the watch when one was planned.

**The tracking screen.** `track.js` is on every page, because the card above the tab bar ("Continue") has to open the workout from anywhere. All scripts of a page share one set of names, so a test checks that no name is used twice. Only the exercise you touched is drawn again, so nothing jumps. Holding a name folds every exercise and moves them with CSS transforms; the real order changes when you let go, because moving the element under a finger makes phones drop the touch. While any sheet is open the page behind is pinned (`pinPage` in `common.js`): iPhones ignore `overflow: hidden`, so it used to scroll along and a swipe down reloaded the app.

**On the server** (`deploy/beta.sh`): other Linux user, folder (`/srv/coach-beta`), port (8001), keys and memory limit. That user can't read `/home`, and can't ask Google for the token that opens the backup bucket (every program on the machine could); a small root-owned script uploads its backups instead.

**Trying the sign-up yourself** (Settings → People, only for the owner): a pretend person with their own empty database (`demo = 1` in the people list). A cookie says "show me the demo"; it only means something together with the owner's login. The demo gets no backups or notifications, and "Start over" deletes just that one folder. The bar on top of every page is drawn by `common.js`.

**Age:** the youngest is 12 (`MIN_AGE` in `.env` changes it; the server checks it, not just the page). Under 18 the calories come from a formula for growing bodies, and a diet isn't possible: the goal can't go more than 10% under what they use (`profile._enough`). The coach has its own rules for them in `prompts/people/coaching_rules.md`. Note that Google's Gemini API terms say 18+, both for the person with the key and for the app's users.

**Changing your answers later** (`/welcome?edit=1`, from Settings): it starts from what counts now (`profile.draft`), saves only at the end, and only logs a weigh-in when the weight changed.

**Changing the first plan** (`askChange` in `welcome.js`): the wish goes along as the question, and the coach gets the plan that's on the screen (`plan_waiting_for_apply`), so it edits that one instead of starting again. If it fails, the old plan is still there.

**The coach character** (`static/mascot.js` + `mascot.css`, only with accounts): a sky-blue balloon dumbbell with a face. It's made of layers: the 3D body and its shadow are two small pictures (30 KB together), and the face is drawn on top in code. So one body has 13 moods and can blink, and a new mood is a few lines, not a new picture. `coachPicture("strict")` gives one mood; CSS makes it jump, shake or tilt, and it stands still when the phone asks for less motion. It stays invisible until the body has loaded, so you never see a face floating alone. The pictures come from `design/mascot/layers.py` (see-through layers of the approved 3D design, `final.html`); after changing one, raise its `?v=` number in `mascot.js`, or phones keep the old one. `design/mascot/moods.html` shows all moods at once.
- *Setup:* on some questions it sits on top and answers your last tap (`SAY` in `welcome.js`); not where it would make you scroll. After Next on "What do you want most?" and "How should your coach talk?" it fills the screen for a moment (`says`), and the next page is drawn behind it, so it fades from one page into the other.
- *Waiting:* `coachWorking` shows it thinking, with lines that change (some from your own answers), for the first plan and the weekly review. A question in the chat gets a small one.
- *Done:* it cheers when setup is finished, when you use the plan and when a workout is saved.

**Put Coach on your phone** (`playPhone`): a small phone that does the three taps while the matching step lights up. Tap a step to see only that one.
