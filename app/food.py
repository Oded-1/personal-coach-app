"""What I ate: food log entries, a day's totals, copying meals, recent foods, history,
targets and the nutrition summary the coach reads. The food database itself (search,
barcodes, Tzameret) lives in app/fooddb.py. Spec: docs/food.md.

An entry stores its own name and absolute macros (for the grams eaten), copied at log
time. So editing or deleting a food later never rewrites what I ate last week.
"""

import sqlite3
from datetime import date, datetime, timedelta

from app import db, fooddb

MEALS = ("breakfast", "lunch", "dinner", "snack")
ENTRY_SOURCES = {"recent", "search", "photo", "voice", "barcode", "label", "quick", "copy"}
DEFAULT_TARGETS = {"kcal": 2800, "protein": 150}
RECENT_DAYS = 21
MACROS = ("kcal", "protein", "carbs", "fat")
ENTRY_COLS = ("id", "date", "meal", "food_id", "name", "grams", "kcal", "protein", "carbs", "fat",
              "source", "created_at")


class FoodError(Exception):
    """Bad input; str(e) is fit to show in the app."""


# --- small helpers -----------------------------------------------------------------------------

def targets(conn: sqlite3.Connection) -> dict:
    """Daily targets from Settings (kv), or the starting targets from CLAUDE.md."""
    out = {}
    for key, default in DEFAULT_TARGETS.items():
        try:
            out[key] = float(db.kv_get(conn, f"food_target_{key}") or default)
        except ValueError:
            out[key] = float(default)
    return {k: int(v) if v == int(v) else v for k, v in out.items()}


def default_meal(now: datetime | None = None) -> str:
    """Before 11:00 breakfast, 11-16 lunch, 16-21 dinner, otherwise snack."""
    hour = (now or datetime.now()).hour
    if hour < 11:
        return "breakfast" if hour >= 4 else "snack"     # a 2 am bite isn't breakfast
    if hour < 16:
        return "lunch"
    if hour < 21:
        return "dinner"
    return "snack"


def _date(value, today: date | None = None) -> str:
    if value in (None, ""):
        return (today or date.today()).isoformat()
    try:
        return date.fromisoformat(str(value)).isoformat()
    except ValueError:
        raise FoodError(f"Not a date: {value}. Use YYYY-MM-DD.")


def _meal(value) -> str:
    if value in (None, ""):
        return default_meal()
    if value not in MEALS:
        raise FoodError(f"Meal must be one of: {', '.join(MEALS)}.")
    return value


def _amount(value, what: str, limit: float) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise FoodError(f"{what} must be a number.")
    if not 0 <= v <= limit:
        raise FoodError(f"{what} must be between 0 and {limit:g} (got {v:g}). Typo?")
    return round(v, 1)


def _grams(value) -> float:
    g = _amount(value, "grams", 5000)
    if g <= 0:
        raise FoodError("grams must be more than 0.")
    return g


def _from_food(food: dict, grams: float) -> dict:
    """Per-100 g values × grams eaten."""
    return {m: round(food[m] * grams / 100, 1) for m in MACROS}


def entry_out(row) -> dict:
    return {c: row[c] for c in ENTRY_COLS}


def get_entry(conn: sqlite3.Connection, entry_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM food_entries WHERE id = ?", (entry_id,)).fetchone()
    return entry_out(row) if row else None


# --- creating, editing, deleting -----------------------------------------------------------------

def _prepare(conn: sqlite3.Connection, item: dict, today: date | None) -> dict:
    """One NewEntry → a full row. With food_id + grams the server does the maths;
    without a food, name + kcal + protein must come with it (quick add, AI-only item)."""
    source = item.get("source")
    if source not in ENTRY_SOURCES:
        raise FoodError(f"source must be one of: {', '.join(sorted(ENTRY_SOURCES))}.")
    row = {"date": _date(item.get("date"), today), "meal": _meal(item.get("meal")), "source": source,
           "food_id": None, "grams": None}
    food = None
    if item.get("food_id") is not None:
        food = fooddb.get_food(conn, int(item["food_id"]))
        if not food:
            raise FoodError(f"No food with id {item['food_id']}.")
        row["food_id"] = food["id"]
    if item.get("grams") not in (None, ""):
        row["grams"] = _grams(item["grams"])
    if food and row["grams"]:
        row.update(_from_food(food, row["grams"]))
    else:
        if item.get("kcal") in (None, "") or item.get("protein") in (None, ""):
            raise FoodError("Give grams for a food, or kcal and protein for a quick add.")
        row["kcal"] = _amount(item["kcal"], "kcal", 10000)
        row["protein"] = _amount(item["protein"], "protein", 1000)
        row["carbs"] = _amount(item.get("carbs") or 0, "carbs", 2000)
        row["fat"] = _amount(item.get("fat") or 0, "fat", 1000)
    name = (item.get("name") or "").strip() or (food["name"] if food else "")
    if not name:
        name = "Quick add" if source == "quick" else ""
    if not name:
        raise FoodError("Give the entry a name.")
    row["name"] = name
    return row


def create_entries(conn: sqlite3.Connection, items: list[dict], today: date | None = None) -> list[dict]:
    """Log one or many entries (a photo's items arrive together). All or nothing:
    every item is checked before anything is saved."""
    if not items:
        raise FoodError("Nothing to log.")
    rows = [_prepare(conn, item, today) for item in items]
    now = db.now_iso()
    ids = []
    for r in rows:
        cur = conn.execute(
            "INSERT INTO food_entries (date, meal, food_id, name, grams, kcal, protein, carbs, fat, source,"
            " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (r["date"], r["meal"], r["food_id"], r["name"], r["grams"], r["kcal"], r["protein"], r["carbs"],
             r["fat"], r["source"], now))
        ids.append(cur.lastrowid)
        if r["food_id"] and r["grams"]:
            fooddb.remember_serving(conn, r["food_id"], r["grams"])
    conn.commit()
    return [get_entry(conn, i) for i in ids]


def patch_entry(conn: sqlite3.Connection, entry_id: int, changes: dict) -> dict | None:
    """Change any of grams, meal, name, kcal, protein, carbs, fat, date. Returns None if no
    such entry. When grams change (macros sent along still win):
    - an entry from a food is recomputed from that food's per-100 g values;
    - an entry without a food (an AI-only photo item) is scaled by the same ratio,
      so 200 g → 300 g means 1.5× the kcal, as you'd expect."""
    entry = get_entry(conn, entry_id)
    if not entry:
        return None
    new = dict(entry)
    if "date" in changes:
        new["date"] = _date(changes["date"])
    if "meal" in changes:
        new["meal"] = _meal(changes["meal"])
    if "name" in changes:
        name = (changes["name"] or "").strip()
        if not name:
            raise FoodError("The name can't be empty.")
        new["name"] = name
    sent_macros = {m for m in MACROS if changes.get(m) is not None}
    if changes.get("grams") is not None:
        grams = _grams(changes["grams"])
        food = fooddb.get_food(conn, entry["food_id"]) if entry["food_id"] else None
        if food:
            new.update(_from_food(food, grams))
        elif entry["grams"]:
            new.update({m: round(entry[m] * grams / entry["grams"], 1) for m in MACROS})
        new["grams"] = grams
        if food:
            fooddb.remember_serving(conn, food["id"], grams)
    limits = {"kcal": 10000, "protein": 1000, "carbs": 2000, "fat": 1000}
    for m in sent_macros:
        new[m] = _amount(changes[m], m, limits[m])
    conn.execute("UPDATE food_entries SET date = ?, meal = ?, name = ?, grams = ?, kcal = ?, protein = ?,"
                 " carbs = ?, fat = ? WHERE id = ?",
                 (new["date"], new["meal"], new["name"], new["grams"], new["kcal"], new["protein"],
                  new["carbs"], new["fat"], entry_id))
    conn.commit()
    return get_entry(conn, entry_id)


def delete_entry(conn: sqlite3.Connection, entry_id: int) -> dict | None:
    """Delete one entry; returns it (so the caller knows its date), or None if missing."""
    entry = get_entry(conn, entry_id)
    if entry:
        conn.execute("DELETE FROM food_entries WHERE id = ?", (entry_id,))
        conn.commit()
    return entry


def copy_entries(conn: sqlite3.Connection, entry_ids: list[int], to_date, meal: str | None = None) -> list[dict]:
    """Copy entries (e.g. yesterday's breakfast) to another day. meal=None keeps each
    entry's own meal. Copies keep the same food, grams and macros."""
    if not entry_ids:
        raise FoodError("Pick something to copy.")
    target = _date(to_date)
    meal = _meal(meal) if meal else None
    entries = []
    for i in entry_ids:
        e = get_entry(conn, int(i))
        if not e:
            raise FoodError(f"No food entry with id {i}.")
        entries.append(e)
    # The stored macros are copied as they are (not recomputed from the food), so a copy
    # always equals the original, even if the food was edited since.
    now = db.now_iso()
    ids = [conn.execute(
        "INSERT INTO food_entries (date, meal, food_id, name, grams, kcal, protein, carbs, fat, source,"
        " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'copy', ?)",
        (target, meal or e["meal"], e["food_id"], e["name"], e["grams"], e["kcal"], e["protein"], e["carbs"],
         e["fat"], now)).lastrowid for e in entries]
    conn.commit()
    return [get_entry(conn, i) for i in ids]


# --- reading ------------------------------------------------------------------------------------

def day(conn: sqlite3.Connection, day_str: str | date | None = None) -> dict:
    """One day's log: entries, totals, targets and entry ids grouped by meal."""
    d = _date(day_str.isoformat() if isinstance(day_str, date) else day_str)
    entries = [entry_out(r) for r in conn.execute(
        "SELECT * FROM food_entries WHERE date = ? ORDER BY created_at, id", (d,))]
    totals = {m: round(sum(e[m] for e in entries), 1) for m in MACROS}
    by_meal = {m: [e["id"] for e in entries if e["meal"] == m] for m in MEALS}
    return {"date": d, "entries": entries, "totals": totals, "targets": targets(conn), "by_meal": by_meal}


def recent(conn: sqlite3.Connection, today: date | None = None, limit: int = 12) -> list[dict]:
    """Foods I logged in the last 3 weeks, most-logged first, each with the grams and
    macros of the last time (one tap logs it again)."""
    today = today or date.today()
    since = (today - timedelta(days=RECENT_DAYS - 1)).isoformat()
    rows = conn.execute("SELECT * FROM food_entries WHERE date BETWEEN ? AND ? ORDER BY date DESC, id DESC",
                        (since, today.isoformat())).fetchall()
    groups: dict = {}
    for r in rows:
        # The same food is one chip; entries without a food are grouped by name.
        key = ("food", r["food_id"]) if r["food_id"] else ("name", r["name"].strip().lower())
        if key not in groups:      # rows are newest first, so the first one is "last time"
            groups[key] = {"food_id": r["food_id"], "name": r["name"], "grams": r["grams"],
                           **{m: r[m] for m in MACROS}, "count": 0, "last_date": r["date"]}
        groups[key]["count"] += 1
    # Most-logged first; ties: the most recently eaten first.
    items = sorted(groups.values(), key=lambda g: (g["count"], g["last_date"]), reverse=True)
    return items[:max(1, min(limit, 50))]


def _daily(conn: sqlite3.Connection, start: date, end: date) -> list[dict]:
    """kcal/protein per day, oldest first, including empty days (entries = 0)."""
    sums = {r["date"]: r for r in conn.execute(
        "SELECT date, SUM(kcal) AS kcal, SUM(protein) AS protein, COUNT(*) AS n FROM food_entries "
        "WHERE date BETWEEN ? AND ? GROUP BY date", (start.isoformat(), end.isoformat()))}
    out = []
    for i in range((end - start).days + 1):
        d = (start + timedelta(days=i)).isoformat()
        r = sums.get(d)
        out.append({"date": d, "kcal": round(r["kcal"], 1) if r else 0, "protein": round(r["protein"], 1) if r else 0,
                    "entries": r["n"] if r else 0})
    return out


def avg7(conn: sqlite3.Connection, today: date) -> dict:
    """Average kcal/protein of the logged days among the 7 days before today.
    Today is left out because it isn't over yet (half a day would drag the average down),
    and unlogged days are left out because 0 kcal there means "didn't log", not "didn't eat".
    days_logged says how much the average is worth."""
    days = [d for d in _daily(conn, today - timedelta(days=7), today - timedelta(days=1)) if d["entries"]]
    if not days:
        return {"kcal": None, "protein": None, "days_logged": 0}
    return {"kcal": round(sum(d["kcal"] for d in days) / len(days)),
            "protein": round(sum(d["protein"] for d in days) / len(days)), "days_logged": len(days)}


def history(conn: sqlite3.Connection, today: date | None = None, days: int = 28) -> dict:
    today = today or date.today()
    days = max(1, min(int(days), 365))
    return {"days": _daily(conn, today - timedelta(days=days - 1), today), "avg7": avg7(conn, today),
            "targets": targets(conn)}


def for_coach(conn: sqlite3.Connection, today: date) -> dict:
    """Compact nutrition summary for the coach's snapshot: real intake vs targets,
    and how complete the logging is (so he can call out under-logging)."""
    start = today - timedelta(days=13)
    daily = _daily(conn, start, today)
    logged = [{k: d[k] for k in ("date", "kcal", "protein", "entries")} for d in daily if d["entries"]]
    top = conn.execute(
        "SELECT name, COUNT(*) AS times, ROUND(AVG(grams)) AS avg_grams, ROUND(SUM(protein)) AS protein_total "
        "FROM food_entries WHERE date BETWEEN ? AND ? GROUP BY lower(name) ORDER BY times DESC, protein_total DESC "
        "LIMIT 10", (start.isoformat(), today.isoformat())).fetchall()
    first = conn.execute("SELECT MIN(date) FROM food_entries").fetchone()[0]
    return {
        "targets_per_day": targets(conn),
        "window": f"{start.isoformat()} to {today.isoformat()} (14 days; today may be incomplete)",
        "days_logged": len(logged),
        "first_ever_log": first,
        "avg_last_7_full_days": avg7(conn, today),
        "logged_days": logged,
        "top_foods": [dict(r) for r in top],
    }
