"""The food database: the `foods` table, search, barcodes and the Tzameret import.

Where foods come from (docs/food.md):
- `tzameret`: Israel's national nutrient database (Ministry of Health), ~4,600 foods per 100 g
  with Hebrew names and unit weights ("1 medium pita = 90 g"). Imported once:
      uv run python -m app.fooddb import-tzameret
- `off`: Open Food Facts, looked up by barcode. A hit is saved here, so the next scan is
  instant and works offline.
- `label` / `custom`: typed in by me (from a nutrition label photo, or by hand).

Everything is per 100 g. food.py multiplies by grams when something is logged.

Try a search from the Terminal:
    uv run python -m app.fooddb search "חזה עוף"
"""

import argparse
import json
import re
import sqlite3
import sys

import httpx

from app import db

USER_AGENT = "coach-app/1.0 (personal)"   # Open Food Facts asks apps to say who they are

OFF_URL = "https://world.openfoodfacts.org/api/v2/product/{code}.json"
OFF_FIELDS = "product_name,product_name_he,brands,nutriments,serving_quantity"

CKAN_URL = "https://data.gov.il/api/3/action/datastore_search"
TZAMERET_FOODS = "c3cb0630-0650-46c1-a068-82d575c094b2"
TZAMERET_UNIT_NAMES = "98fb46fe-e8de-4067-94d2-b0a8ea4269da"
TZAMERET_UNIT_WEIGHTS = "755d28c0-75f7-40e1-9c8c-ecdd106f9b2d"
PAGE_SIZE = 1000
# Unit codes that aren't useful as chips: 700 = "grams" (1 g) and 2000 = "kilogram".
SKIP_UNITS = {"700", "2000"}

SOURCES = {"tzameret", "off", "label", "custom"}


class FoodDBError(Exception):
    """A bad food or a failed lookup; str(e) is fit to show in the app."""


class FoodExists(FoodDBError):
    """A food with this barcode is already saved. `.food` is that food."""

    def __init__(self, food: dict):
        super().__init__(f"A food with barcode {food['barcode']} already exists: {food['name']}.")
        self.food = food


# --- text helpers -----------------------------------------------------------------------------

# Apostrophes and Hebrew geresh/gershayim are part of words ("קוטג'", "צ'יפס"). Dropping them
# means "קוטג" and "קוטג'" (or "קוטג׳" from the iPhone's Hebrew keyboard) find the same food.
_QUOTES = "'\"׳״`’"


def tokens(text: str | None) -> list[str]:
    """Lowercased words without quote marks: "גבינת קוטג' 5%" → ["גבינת", "קוטג", "5"]."""
    if not text:
        return []
    for q in _QUOTES:
        text = text.replace(q, "")
    return re.findall(r"\w+", text.lower())


def _normalized(text: str | None) -> str:
    return " ".join(tokens(text))


# The same quote-stripping, done inside SQLite, so LIKE compares like with like.
def _sql_clean(col: str) -> str:
    expr = f"lower(IFNULL({col}, ''))"
    for q in _QUOTES:
        expr = f"REPLACE({expr}, '{q.replace(chr(39), chr(39) * 2)}', '')"
    return expr


_SEARCH_COLS = [_sql_clean(c) for c in ("name", "name_en", "brand")]


# --- foods CRUD ---------------------------------------------------------------------------------

def food_out(row: sqlite3.Row | dict) -> dict:
    """A foods row → the API's Food shape (units decoded from JSON)."""
    r = dict(row)
    # Tzameret's "FFQ-" rows are generic averages from a diet survey; the prefix means nothing to me.
    name = r["name"][4:] if (r["name"] or "").startswith("FFQ-") else r["name"]
    return {"id": r["id"], "name": name, "name_en": r["name_en"], "brand": r["brand"],
            "barcode": r["barcode"], "source": r["source"], "kcal": r["kcal"], "protein": r["protein"],
            "carbs": r["carbs"], "fat": r["fat"], "serving_g": r["serving_g"],
            "units": json.loads(r["units"]) if r["units"] else []}


def get_food(conn: sqlite3.Connection, food_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM foods WHERE id = ?", (food_id,)).fetchone()
    return food_out(row) if row else None


def by_barcode(conn: sqlite3.Connection, code: str) -> dict | None:
    row = conn.execute("SELECT * FROM foods WHERE barcode = ?", (code,)).fetchone()
    return food_out(row) if row else None


def _per100(data: dict, key: str, required: bool = True) -> float:
    v = data.get(key)
    if v is None or v == "":
        if required:
            raise FoodDBError(f"{key} per 100 g is missing.")
        return 0.0
    try:
        v = float(v)
    except (TypeError, ValueError):
        raise FoodDBError(f"{key} must be a number.")
    # Per 100 g nothing can be negative, no macro can pass 100 g, and pure fat is ~900 kcal.
    limit = 950 if key == "kcal" else 100
    if not 0 <= v <= limit:
        raise FoodDBError(f"{key} per 100 g must be between 0 and {limit} (got {v:g}). Typo?")
    return round(v, 2)


def clean_barcode(code: str | None) -> str | None:
    if code is None or str(code).strip() == "":
        return None
    code = str(code).strip()
    if not code.isdigit() or not 6 <= len(code) <= 14:
        raise FoodDBError("A barcode is 6 to 14 digits.")
    return code


def create_food(conn: sqlite3.Connection, data: dict, source: str | None = None) -> dict:
    """Save a food (per 100 g). Raises FoodExists if the barcode is already saved."""
    source = source or data.get("source") or "custom"
    if source not in SOURCES:
        raise FoodDBError(f"Unknown food source: {source}.")
    name = (data.get("name") or "").strip()
    if not name:
        raise FoodDBError("Give the food a name.")
    barcode = clean_barcode(data.get("barcode"))
    if barcode and (existing := by_barcode(conn, barcode)):
        raise FoodExists(existing)
    serving = _num(data.get("serving_g"))
    serving = serving if serving and serving > 0 else None
    cur = conn.execute(
        "INSERT INTO foods (name, name_en, brand, barcode, source, source_ref, kcal, protein, carbs, fat,"
        " serving_g, units, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (name, (data.get("name_en") or "").strip() or None, (data.get("brand") or "").strip() or None,
         barcode, source, data.get("source_ref"),
         _per100(data, "kcal"), _per100(data, "protein"),
         _per100(data, "carbs", required=False), _per100(data, "fat", required=False),
         serving, json.dumps(data["units"], ensure_ascii=False) if data.get("units") else None,
         db.now_iso()))
    conn.commit()
    return get_food(conn, cur.lastrowid)


def remember_serving(conn: sqlite3.Connection, food_id: int, grams: float) -> None:
    """The last amount I logged becomes the food's default portion next time."""
    conn.execute("UPDATE foods SET serving_g = ? WHERE id = ?", (grams, food_id))


# --- search -------------------------------------------------------------------------------------
# Plain LIKE instead of an FTS5 index: the table is ~5,000 rows (a scan takes a few ms),
# and LIKE matches the middle of Hebrew words and survives the quote marks above, which
# FTS5's tokenizer would need extra setup for.

def search(conn: sqlite3.Connection, q: str, limit: int = 20) -> list[dict]:
    """Foods whose name, English name or brand contain every word of `q`.
    Order: foods I log most first, then exact matches, then names starting with the
    query, then words starting with each query word, then shorter (more generic) names."""
    words = tokens(q)
    if not words:
        return []
    where = " AND ".join("(" + " OR ".join(f"{c} LIKE ?" for c in _SEARCH_COLS) + ")" for _ in words)
    params = [f"%{w}%" for w in words for _ in _SEARCH_COLS]
    rows = conn.execute(
        "SELECT foods.*, (SELECT COUNT(*) FROM food_entries e WHERE e.food_id = foods.id) AS uses "
        f"FROM foods WHERE {where} ORDER BY uses DESC, length(name) LIMIT 500", params).fetchall()

    query = " ".join(words)

    def rank(row) -> tuple:
        names = [_normalized(row["name"]), _normalized(row["name_en"])]
        name_words = set(tokens(row["name"]) + tokens(row["name_en"]) + tokens(row["brand"]))
        exact = query in names
        prefix = any(n.startswith(query) for n in names)
        word_starts = all(any(nw.startswith(w) for nw in name_words) for w in words)
        mine = row["source"] != "tzameret"
        return (-row["uses"], not exact, not prefix, not word_starts, not mine, len(row["name"]))

    return [food_out(r) for r in sorted(rows, key=rank)[:limit]]


# --- matching a photo item to a food ------------------------------------------------------------

def _word_match(q: str, f: str) -> bool:
    """Same word, or one is the start of the other (both 3+ letters): "צלוי"~"צלויה"."""
    if q == f:
        return True
    return len(q) >= 3 and len(f) >= 3 and (f.startswith(q) or q.startswith(f))


# "FFQ-" marks Tzameret's survey averages ("FFQ-בננה"): not a real word of the food's name.
_IGNORE_WORDS = {"ffq"}
# Common Israeli brands. A brand in the name means a specific product; for a photo we'd
# rather have the generic food, so branded rows only win when nothing generic fits.
_BRANDS = {"תנובה", "שטראוס", "טרה", "אסם", "עלית", "טבעול", "זוגלובק", "צבר", "שמיר", "מאמא",
           "אנגל", "יטבתה", "תלמה", "סנפרוסט", "שופרסל", "יוטבתה", "מעדנות", "פיקניק", "אחלה"}
# Never on my plate: restaurant-chain items and baby food/formula (which name-match "salad", "tofu").
_CHAINS = {"מקדונלדס", "מקדונלד", "דומינוס", "ארומה", "בורגרים", "קינג", "kfc", "mcdonalds",
           "תינוקות", "לתינוקות", "תמל", "סימילאק", "מטרנה", "infant", "baby"}
_NEGATIONS = {"לא", "ללא"}          # "not" / "without": "אורז, לבן, לא מבושל" is UNcooked rice
# Cooking fats, also with Hebrew prefixes ("בשמן", "במרגרינה", "ושמן"). Not "שמנת" (cream).
_FAT_STEMS = ("שמן", "מרגרינ", "חמאה", "butter", "oil", "margarine")


def _has_fat(words: list[str]) -> bool:
    return any(stem in w and "שמנת" not in w for w in words for stem in _FAT_STEMS)


def _words(text: str | None) -> list[str]:
    return [w for w in tokens(text) if w not in _IGNORE_WORDS]


def _score(query_words: list[str], food_words: list[str]) -> tuple[float, float, int]:
    """(coverage, precision, matched): how much of the query the food explains, and how
    much of the food's name is explained by the query (low = a long, specific dish)."""
    if not query_words or not food_words:
        return 0.0, 0.0, 0
    matched = sum(1 for q in query_words if any(_word_match(q, f) for f in food_words))
    used = sum(1 for f in food_words if any(_word_match(q, f) for q in query_words))
    return matched / len(query_words), used / len(food_words), matched


def _negated(query_words: list[str], food_words: list[str]) -> bool:
    """True when the food says "not/without <a word I asked for>" ("לא מבושל" vs "מבושל")."""
    return any(w in _NEGATIONS and i + 1 < len(food_words)
               and any(_word_match(q, food_words[i + 1]) for q in query_words)
               for i, w in enumerate(food_words))


def _confident(query_words: list[str], food_words: list[str]) -> tuple[float, float] | None:
    """(coverage, precision) if this food is a safe match for the query, else None."""
    coverage, precision, matched = _score(query_words, food_words)
    if _negated(query_words, food_words):
        return None
    if len(query_words) == 1:
        # One word ("לחם", "עוף") is easy to over-match ("לחם שום" = garlic bread, "פאי עוף" =
        # chicken pie): only a food with exactly that one-word name counts.
        ok = precision == 1 and coverage == 1
    elif len(query_words) == 2:
        ok = coverage == 1 and precision >= 0.2        # every word, not buried in a long dish
    else:
        ok = coverage >= 0.6 and matched >= 2 and precision >= 0.2
    return (coverage, precision) if ok else None


def match(conn: sqlite3.Connection, name_he: str | None, name_en: str | None = None) -> dict | None:
    """The food an AI photo item most likely is, or None when unsure.
    Better no match (the AI's own estimate, marked "AI") than a confident wrong one.
    Tries the Hebrew name first (Tzameret is Hebrew), then the English one."""
    for text, column in ((name_he, "name"), (name_en, "name_en")):
        words = _words(text)
        if not words:
            continue
        where = " OR ".join(f"{_sql_clean(column)} LIKE ?" for _ in words)
        rows = conn.execute(
            "SELECT foods.*, (SELECT COUNT(*) FROM food_entries e WHERE e.food_id = foods.id) AS uses "
            f"FROM foods WHERE {where} ORDER BY length(name) LIMIT 3000",
            [f"%{w}%" for w in words]).fetchall()
        best, best_key = None, None
        for row in rows:
            # Restaurant-chain items (a McDonald's baked potato) are never what's on my plate.
            if _CHAINS & set(tokens(row["name"])):
                continue
            food_words = _words(row[column])
            scores = _confident(words, food_words) if food_words else None
            if not scores:
                continue
            coverage, precision = scores
            branded = bool(_BRANDS & set(tokens(row["name"]))) or bool(row["brand"])
            # Fat the AI didn't mention ("broccoli cooked WITH MARGARINE") would be counted twice:
            # the photo sheet's "Oil?" question adds cooking fat separately.
            extra_fat = _has_fat(food_words) and not _has_fat(words) and not _NEGATIONS & set(food_words)
            # Most of the query first, then no surprise fat, then foods I actually eat, then a name
            # that starts like the query, then the fewest extra words, then generic, then shortest.
            # "FFQ-" rows are survey averages ("eggs: omelette, scrambled, shakshuka"): a decent
            # fallback, but a specific food that matches equally well comes first.
            survey = (row["name"] or "").startswith("FFQ")
            key = (coverage, not extra_fat, min(row["uses"], 1), not survey,
                   _word_match(words[0], food_words[0]), round(precision, 1), not branded,
                   -len(row[column] or ""))
            if best_key is None or key > best_key:
                best, best_key = row, key
        if best is not None:
            return food_out(best)
    return None


def plausible(food: dict, ai_item: dict) -> bool:
    """Does a name match also make sense by the numbers? The AI's per-100 g estimate is rough,
    but it's never 3x off: "tofu" (~140 kcal) matching baby formula powder (~500 kcal), or a
    creamy chicken dish (protein) matching plain pasta, fails this check and keeps the AI's numbers.
    Close enough = within 40 kcal or 35%, and protein within 6 g or 50%."""
    ai_kcal, ai_protein = ai_item.get("kcal"), ai_item.get("protein")
    if ai_kcal is None or ai_protein is None:
        return True       # nothing to compare against: trust the name match
    kcal_ok = abs(food["kcal"] - ai_kcal) <= max(40, 0.35 * ai_kcal)
    protein_ok = abs(food["protein"] - ai_protein) <= max(6, 0.5 * ai_protein)
    return kcal_ok and protein_ok


def my_foods(conn: sqlite3.Connection, limit: int = 80) -> list[dict]:
    """The foods I actually eat, most-logged first: the list the voice parser picks from.
    Any food I logged once counts (whatever its source), plus my own saved foods (label /
    custom / barcode) even if never logged yet."""
    rows = conn.execute(
        "SELECT foods.*, COUNT(e.id) AS uses, MAX(e.date) AS last_date FROM foods "
        "LEFT JOIN food_entries e ON e.food_id = foods.id "
        "GROUP BY foods.id HAVING uses > 0 OR foods.source != 'tzameret' "
        "ORDER BY uses DESC, last_date DESC, foods.id DESC LIMIT ?", (limit,)).fetchall()
    return [food_out(r) for r in rows]


def resolve_items(conn: sqlite3.Connection, items: list[dict], mine: list[dict] | None = None) -> list[dict]:
    """AI items (photo or voice) -> review rows. Per item, in order:
    1. my_food_id that's really one of MY foods (voice only) -> that food; with no amount
       said, its usual portion (the last grams I logged).
    2. a confident, plausible name match in the food DB -> the DB numbers.
    3. otherwise the AI's own per-100 g estimate, marked "ai" so I double-check it."""
    mine_by_id = {f["id"]: f for f in (mine or [])}
    out = []
    for it in items:
        grams = it.get("grams")
        found, how = mine_by_id.get(it.get("my_food_id") or 0), "mine"
        if found:
            if not it.get("amount_said") and found.get("serving_g"):
                grams = found["serving_g"]
        else:
            found, how = match(conn, it.get("name_he"), it.get("name")), "db"
            if found and not plausible(found, it):
                found = None    # the names matched but the numbers don't: a wrong match is worse than none
        values = found if found else it
        out.append({"name": it.get("name"), "name_he": it.get("name_he"), "grams": grams,
                    "food_id": found["id"] if found else None,
                    "matched_name": found["name"] if found else None,
                    "matched_name_en": found["name_en"] if found else None,
                    **{m: values.get(m) for m in ("kcal", "protein", "carbs", "fat")},
                    "source": how if found else "ai"})
    return out


# --- Open Food Facts (barcodes) ------------------------------------------------------------------

def _num(v) -> float | None:
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def parse_off_product(code: str, product: dict) -> dict | None:
    """An OFF product → our food fields, or None when it has no usable numbers.
    kcal comes from energy-kcal_100g, else from energy_100g (which is kJ) / 4.184.
    Without kcal and protein per 100 g the product is useless to me, so it counts as not found."""
    n = product.get("nutriments") or {}
    kcal = _num(n.get("energy-kcal_100g"))
    if kcal is None and (kj := _num(n.get("energy_100g"))) is not None:
        kcal = kj / 4.184
    protein = _num(n.get("proteins_100g"))
    if kcal is None or protein is None:
        return None
    name_he = (product.get("product_name_he") or "").strip()
    name_any = (product.get("product_name") or "").strip()
    brand = (product.get("brands") or "").split(",")[0].strip() or None
    name = name_he or name_any or (f"{brand} {code}" if brand else f"Product {code}")
    serving = _num(product.get("serving_quantity"))
    return {"name": name, "name_en": name_any if name_any and name_any != name else None,
            "brand": brand, "barcode": code, "source_ref": code,
            "kcal": round(kcal, 1), "protein": protein,
            "carbs": _num(n.get("carbohydrates_100g")) or 0.0, "fat": _num(n.get("fat_100g")) or 0.0,
            "serving_g": serving if serving and serving > 0 else None}


def lookup_off(code: str, http: httpx.Client | None = None) -> dict | None:
    """Ask Open Food Facts about a barcode. Returns food fields (not saved) or None."""
    client = http or httpx.Client()
    try:
        r = client.get(OFF_URL.format(code=code), params={"fields": OFF_FIELDS},
                       headers={"User-Agent": USER_AGENT}, timeout=10)
    except httpx.HTTPError:
        raise FoodDBError("Couldn't reach Open Food Facts. Check your internet, or read the label instead.")
    finally:
        if http is None:
            client.close()
    if r.status_code == 404:
        return None
    if r.status_code != 200:
        raise FoodDBError(f"Open Food Facts answered HTTP {r.status_code}. Try again, or read the label.")
    body = r.json()
    if body.get("status") in (0, "failure") or not body.get("product"):
        return None
    return parse_off_product(code, body["product"])


def find_barcode(conn: sqlite3.Connection, code: str, http: httpx.Client | None = None,
                 ask_off: bool = True) -> dict:
    """My foods first (instant, offline), then Open Food Facts (a hit gets saved).
    ask_off=False stops after my foods: the phone then asks OFF itself (see save_off_product)."""
    code = clean_barcode(code)
    if not code:
        raise FoodDBError("A barcode is 6 to 14 digits.")
    if mine := by_barcode(conn, code):
        return {"found": True, "food": mine, "from": "mine"}
    if not ask_off:
        return {"found": False, "code": code}
    fields = lookup_off(code, http)
    if not fields:
        return {"found": False, "code": code}
    return {"found": True, "food": create_food(conn, fields, source="off"), "from": "off"}


def save_off_product(conn: sqlite3.Connection, code: str, product: dict | None) -> dict:
    """An OFF product the phone fetched itself → saved like a server-side hit.
    Why: the server is IPv6-only and OFF has no IPv6 address, but OFF allows browsers to
    call it (CORS), so the phone does the lookup and hands the product over."""
    code = clean_barcode(code)
    if not code:
        raise FoodDBError("A barcode is 6 to 14 digits.")
    if mine := by_barcode(conn, code):
        return {"found": True, "food": mine, "from": "mine"}
    fields = parse_off_product(code, product) if isinstance(product, dict) else None
    if not fields:
        return {"found": False, "code": code}
    return {"found": True, "food": create_food(conn, fields, source="off"), "from": "off"}


# --- Tzameret import ----------------------------------------------------------------------------

def fetch_resource(resource_id: str, http: httpx.Client) -> list[dict]:
    """Every record of one data.gov.il table, 1,000 per request (CKAN's datastore API)."""
    records, offset = [], 0
    while True:
        r = http.get(CKAN_URL, params={"resource_id": resource_id, "limit": PAGE_SIZE, "offset": offset},
                     headers={"User-Agent": USER_AGENT}, timeout=60)
        r.raise_for_status()
        result = r.json()["result"]
        page = result["records"]
        records += page
        offset += len(page)
        if not page or offset >= result.get("total", 0):
            return records


def _clean_text(v) -> str | None:
    text = " ".join(str(v).split()) if v is not None else ""
    return text or None


def parse_tzameret(foods: list[dict], unit_names: list[dict], unit_weights: list[dict]) -> list[dict]:
    """Raw records of the three tables → rows for `foods`.
    Unit weights point at a food's `Code` (not `smlmitzrach`: checked against the data, e.g.
    pita Code 1946 has "יחידה קטנה" = 50 g), so `Code` is the key and also our source_ref."""
    names = {str(u["smlmida"]).strip(): _clean_text(u["shmmida"]) for u in unit_names}
    units: dict[str, list[dict]] = {}
    for w in sorted(unit_weights, key=lambda w: int(_num(w["mida"]) or 0)):
        unit, grams = str(w["mida"]).strip(), _num(w["mishkal"])
        name = names.get(unit)
        if unit in SKIP_UNITS or not name or not grams or grams <= 0:
            continue
        food_units = units.setdefault(str(w["mmitzrach"]).strip(), [])
        if all(u["name"] != name for u in food_units):
            food_units.append({"name": name, "grams": grams})
    rows = []
    for f in foods:
        code, name, kcal = str(f.get("Code") or "").strip(), _clean_text(f.get("shmmitzrach")), _num(f.get("food_energy"))
        if not code or not name or kcal is None:
            continue                       # nothing to log without a name and calories
        rows.append({"source_ref": code, "name": name, "name_en": _clean_text(f.get("english_name")),
                     "kcal": kcal, "protein": _num(f.get("protein")) or 0.0,
                     "carbs": _num(f.get("carbohydrates")) or 0.0, "fat": _num(f.get("total_fat")) or 0.0,
                     "units": units.get(code) or None})
    return rows


def save_tzameret(conn: sqlite3.Connection, rows: list[dict]) -> dict:
    """Insert new foods, update the ones already imported (matched by code). Safe to re-run:
    ids stay the same, so logged entries keep pointing at the right food. serving_g is left
    alone because it holds my last-used portion."""
    existing = {r["source_ref"]: r["id"] for r in
                conn.execute("SELECT id, source_ref FROM foods WHERE source = 'tzameret'")}
    added = updated = 0
    now = db.now_iso()
    for r in rows:
        units = json.dumps(r["units"], ensure_ascii=False) if r["units"] else None
        values = (r["name"], r["name_en"], r["kcal"], r["protein"], r["carbs"], r["fat"], units)
        if r["source_ref"] in existing:
            conn.execute("UPDATE foods SET name = ?, name_en = ?, kcal = ?, protein = ?, carbs = ?, fat = ?, "
                         "units = ? WHERE id = ?", (*values, existing[r["source_ref"]]))
            updated += 1
        else:
            conn.execute("INSERT INTO foods (name, name_en, kcal, protein, carbs, fat, units, source, source_ref, "
                         "created_at) VALUES (?, ?, ?, ?, ?, ?, ?, 'tzameret', ?, ?)", (*values, r["source_ref"], now))
            existing[r["source_ref"]] = None
            added += 1
    conn.commit()
    return {"added": added, "updated": updated, "with_units": sum(1 for r in rows if r["units"])}


def download_tzameret(http: httpx.Client | None = None) -> dict:
    """The three raw tables from data.gov.il."""
    client = http or httpx.Client()
    try:
        return {"foods": fetch_resource(TZAMERET_FOODS, client),
                "unit_names": fetch_resource(TZAMERET_UNIT_NAMES, client),
                "unit_weights": fetch_resource(TZAMERET_UNIT_WEIGHTS, client)}
    except (httpx.HTTPError, KeyError, ValueError) as e:
        raise FoodDBError(f"Couldn't download Tzameret from data.gov.il: {e}")
    finally:
        if http is None:
            client.close()


def import_tzameret(conn: sqlite3.Connection, http: httpx.Client | None = None, raw: dict | None = None) -> dict:
    """raw: the tables already downloaded (a dump file). The server needs this because
    data.gov.il has no IPv6 address: download on the Mac, copy the file over, import there."""
    raw = raw or download_tzameret(http)
    rows = parse_tzameret(raw["foods"], raw["unit_names"], raw["unit_weights"])
    return {"records": len(raw["foods"]), **save_tzameret(conn, rows)}


# --- command line -------------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m app.fooddb", description="The food database")
    sub = p.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("import-tzameret", help="download Israel's nutrient database into the app (safe to re-run)")
    i.add_argument("--from", dest="src", metavar="FILE", help="import a file made by dump-tzameret instead of downloading")
    d = sub.add_parser("dump-tzameret", help="download the raw tables to a JSON file (for a machine without IPv4)")
    d.add_argument("file")
    s = sub.add_parser("search", help="search foods like the app does")
    s.add_argument("q")
    args = p.parse_args(argv)
    if args.cmd == "dump-tzameret":     # no DB needed
        try:
            raw = download_tzameret()
        except FoodDBError as e:
            print(e, file=sys.stderr)
            return 1
        with open(args.file, "w", encoding="utf-8") as f:
            json.dump(raw, f, ensure_ascii=False)
        print(f"Saved {len(raw['foods'])} foods to {args.file}.")
        return 0
    conn = db.connect()
    try:
        if args.cmd == "import-tzameret":
            if args.src:
                with open(args.src, encoding="utf-8") as f:
                    r = import_tzameret(conn, raw=json.load(f))
            else:
                print("Downloading Tzameret from data.gov.il (takes a minute)...")
                r = import_tzameret(conn)
            print(f"Done: {r['records']} records, {r['added']} added, {r['updated']} updated, "
                  f"{r['with_units']} with unit weights.")
        elif args.cmd == "search":
            for f in search(conn, args.q):
                print(f"{f['id']:>6}  {f['name']}  |  {f['kcal']:g} kcal, {f['protein']:g} g protein / 100 g"
                      f"  ({f['source']})")
        return 0
    except FoodDBError as e:
        print(e, file=sys.stderr)
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
