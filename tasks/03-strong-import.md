# Task: import your Strong workouts (milestone 3)

**You write this.** Claude reviews it when you're done, and only points things out; it doesn't rewrite your code unless you ask.

When you're finished, this command should work:

```bash
uv run python -m app.strong import data/strong_workouts.csv
# → Imported 862 sets from 74 workouts.
```

…and running it a second time should **not** create duplicates.

Do the steps in order. Each one is small. Run `uv run pytest` often.

---

## What the real file looks like

Claude looked at your export so you don't have to guess (we learned that lesson with Garmin's `steps`):

```
Date,Workout Name,Duration,Exercise Name,Set Order,Weight,Reps,Distance,Seconds,RPE
2026-11-25 15:37:47,"Afternoon Workout",3h 25m,"Triceps Dip",1,10.0,10.0,0,0.0,
```

- **862 rows** (sets), **74 workouts**, **78 exercises**, July 2024 → Nov 2026.
- **`Date`** is when the *workout started*. Every set in one workout has the same `Date`, so it works as a workout ID.
- **`Weight`** is in **kg**. Old sets have odd decimals like `74.84` because you logged them in pounds back then (74.84 kg = 165 lb) and Strong converted them.
- **`Reps`** looks like `10.0` (a decimal) but is always a whole number.
- **`RPE`** is usually empty. Only 23 sets have it.
- **`Distance`** and **`Seconds`** are basically unused (cardio fields). You can ignore them.
- **`Duration`** can't be trusted: some workouts say `18h 16m` because you forgot to end them. Ignore it.
- ⚠️ **`Set Order` is not always a number.** Besides `1`, `2`, `3`… it can be:
  - `W` = warm-up set (14 of them)
  - `D` = drop set (92)
  - `F` = failure set (13)
- **Weight `0`** appears 43 times: bodyweight exercises like pull-ups or dips without added weight.

---

## Step 0: put the file in the project (1 min)

```bash
mv ~/Downloads/strong_workouts.csv data/
```

`data/` is gitignored, so your workout history stays off GitHub. Check it with `git status`: the file should **not** show up.

---

## Step 1: warm-up: estimate 1RM (15 min)

Create **`app/lifts.py`** with one function:

```python
def estimate_1rm(weight_kg: float, reps: int) -> float | None:
    ...
```

It estimates your one-rep max from a set, using the **Epley formula**:

```
1RM = weight × (1 + reps / 30)
```

Example: 100 kg × 5 reps → 100 × (1 + 5/30) = **116.7 kg**.

Decide these edge cases yourself (there's no single right answer, but be able to explain your choice):
- `reps == 1`: should it return the weight exactly? (Epley gives 103.3 for 100×1.)
- `weight_kg == 0` (bodyweight pull-ups): does a 1RM make sense? Maybe return `None`.
- `reps == 0`: probably `None`.
- Very high reps (like 20+): the formula gets inaccurate. Return `None` above some limit, or allow it?

Then create **`tests/test_lifts.py`** with at least 3 tests. Look at `tests/test_garmin.py` for the style: each test is a function starting with `test_` that uses `assert`.

> **Hint:** comparing decimals with `==` can fail because of tiny rounding errors (`116.66666…`). Use `round(x, 1) == 116.7` or `pytest.approx(116.7, abs=0.1)`.

**Check:** `uv run pytest` shows your new tests passing.

---

## Step 2: design the table (15 min)

In **`app/db.py`**, add a `strong_sets` table to `SCHEMA`. Copy the style of the Garmin tables above it.

Think about which columns you need. A suggestion (change it if you disagree):

| column | type | example |
|---|---|---|
| `id` | `INTEGER PRIMARY KEY` | auto-numbered by SQLite |
| `workout_start` | `TEXT NOT NULL` | `2026-11-25 15:37:47` |
| `date` | `TEXT NOT NULL` | `2026-11-25` |
| `workout_name` | `TEXT` | `Afternoon Workout` |
| `exercise` | `TEXT NOT NULL` | `Triceps Dip` |
| `set_order` | `TEXT NOT NULL` | `1`, `W`, `D` |
| `weight_kg` | `REAL` | `10.0` |
| `reps` | `INTEGER` | `10` |
| `rpe` | `REAL` | empty → `NULL` |

Questions to think about:
- Why is `set_order` `TEXT` and not `INTEGER`?
- Which column(s) will you search by a lot later (charts per exercise, "this week's sets")? Should it get an **index**, like `idx_activities_date`?

**Check:** `uv run python -m app.garmin status` still works. It opens the DB, so if your SQL has a typo you'll see an error right away.

---

## Step 3: read the CSV (30–45 min)

Create **`app/strong.py`** with:

```python
def parse_strong_csv(path) -> list[dict]:
    """Read a Strong export and return one dict per set."""
```

Each dict should have the same keys as your table columns (minus `id`):
`workout_start, date, workout_name, exercise, set_order, weight_kg, reps, rpe`.

Hints:
- Python has a built-in `csv` module. `csv.DictReader` gives you each row as a dict keyed by the header names (`row["Exercise Name"]`).
- Open the file like this. `newline=""` is what the `csv` docs ask for, and `utf-8-sig` quietly handles an invisible marker some apps put at the start of files:
  ```python
  with open(path, newline="", encoding="utf-8-sig") as f:
      for row in csv.DictReader(f):
          ...
  ```
- Everything comes out of a CSV as **text**. `"10.0"` is a string, not a number. You need `float(...)`, and for reps `int(float("10.0"))`. (Why not just `int("10.0")`? Try it in `uv run python` and see.)
- `date` is just the first 10 characters of `Date`. Remember string slicing?
- Empty RPE is `""`. Turn it into `None` (that becomes `NULL` in SQLite).

**Try it as you go.** Start Python with `uv run python` and type:
```python
from app.strong import parse_strong_csv
sets = parse_strong_csv("data/strong_workouts.csv")
len(sets)        # should be 862
sets[0]
sets[-1]
```

---

## Step 4: save into the database, safely re-importable (30 min)

Add to `app/strong.py`:

```python
def import_sets(conn, sets: list[dict]) -> int:
    """Save parsed sets into strong_sets. Returns how many were saved."""
```

**The interesting part: how do you avoid duplicates when you import the same file twice?**

With Garmin we used `INSERT OR REPLACE` with a primary key, like `date`. That only works if something *uniquely identifies* each row.

1. **Investigate first.** Is `(Date, Exercise Name, Set Order)` unique in your file? Write a few lines in `uv run python` to check. (Hint: put the three values in a tuple for every set, then compare `len(list)` with `len(set(...))`. Think about what drop sets `D` do here.)
2. Based on what you find, pick an approach. Strong's export **always contains your entire history**, so think about the simplest thing that's correct. What if you didn't try to match old rows at all?
3. Whatever you pick: if the import crashes halfway, you must **not** end up with half your history deleted. Look at when `conn.commit()` runs in `garmin.sync`. Nothing is saved permanently until you commit, so where should yours go?

Use `?` placeholders for values, never f-strings (see "Key ideas" in `docs/how-it-works.md`, section 7). `conn.executemany(sql, list_of_tuples)` inserts many rows in one go.

---

## Step 5: the command (15 min)

At the bottom of `app/strong.py`, make this work:

```bash
uv run python -m app.strong import data/strong_workouts.csv
```

It should print how many sets and workouts were imported. Copy the structure of `main()` in `app/garmin.py` (argparse plus `if __name__ == "__main__":`). Remember `db.connect()` opens the database, and close it when you're done.

Then check with SQL:
```bash
sqlite3 data/coach.db "SELECT COUNT(*) FROM strong_sets;"
sqlite3 data/coach.db "SELECT exercise, COUNT(*) FROM strong_sets GROUP BY exercise ORDER BY 2 DESC LIMIT 5;"
```
Run the import twice. Is the count still 862?

---

## Step 6: tests (30 min)

Create **`tests/test_strong.py`**:

1. Make a small fake CSV in **`tests/fixtures/strong_sample.csv`**: about 6–8 rows, same header, **made-up numbers** (this file goes on GitHub, so don't paste your real history). Include at least one `W` set, two `D` sets in the same exercise, a weight-0 set, and an empty RPE.
2. Test that `parse_strong_csv` gives the right count, turns `"10.0"` into `10`, keeps `"D"` as text, and turns empty RPE into `None`.
3. Test that importing **twice** leaves the same number of rows. Use a temporary DB like the `conn` fixture in `tests/test_garmin.py`.

> Getting the fixture file's path: `Path(__file__).parent / "fixtures" / "strong_sample.csv"` means "next to this test file".

---

## Done when

- [ ] `uv run pytest` is all green (old tests and yours)
- [ ] `uv run python -m app.strong import data/strong_workouts.csv` imports 862 sets
- [ ] Running it twice still gives 862
- [ ] `git status` doesn't show `data/strong_workouts.csv`
- [ ] You can explain your duplicate strategy in one sentence

Then tell Claude "review my Strong import". Commit it yourself if you want the practice: `git add …`, `git commit -m "…"`, `git push`.

## Meanwhile, Claude builds

- The **bodyweight** table, routes and the weigh-in button on the home page.
- After your `import_sets` exists: an **upload button** in the app that calls *your* `parse_strong_csv` + `import_sets`, so you can import from the browser instead of Terminal. That's why the function names above matter: they're the contract between your code and Claude's.
