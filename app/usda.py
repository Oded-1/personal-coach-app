"""The everyday English food list: ~5,000 foods the way people eat them ("Hummus, plain",
"Pasta with tomato-based sauce and meat"), with household amounts ("1 cup").

It's the food list behind the US government's diet survey (USDA FNDDS, public domain):
https://fdc.nal.usda.gov/download-datasets/ → "Survey Foods (FNDDS)", the JSON file.
A trimmed copy lives in the repo (usda_foods.json.gz), because the server is IPv6-only and
because the list changes once in two years. To make a new one from a downloaded file:
    uv run python -m app.usda build surveyDownload.json

`ensure()` puts it in the `foods` table (source "usda") the first time, and again when the file changes.
"""

import gzip
import json
import re
import sqlite3
import sys
from functools import lru_cache
from pathlib import Path

from app import db

FILE = Path(__file__).with_name("usda_foods.json.gz")
NUTRIENTS = {"208": "kcal", "203": "protein", "205": "carbs", "204": "fat"}
MAX_UNITS = 5

# Not something I'd log: baby food, American school food, and "tomatoes as ingredient in omelet".
_SKIP_CATEGORY = re.compile(r"baby|formula|human milk|on a sandwich", re.I)
_SKIP_NAME = re.compile(r"school lunch|school cafeteria|, school\b|\bbaby\b|toddler|infant|as ingredient", re.I)
# Survey language: "NS as to fat" = not specified, "NFS" = not further specified. Without it the
# name is simply the ordinary version: "Egg, whole, fried, NS as to fat" → "Egg, whole, fried".
_UNSAID = re.compile(r",?\s*\b(NS as to[^,;]*|NFS)\b", re.I)
_SKIP_UNIT = re.compile(r"not specified|guideline|fl oz|cubic inch|surface inch|\boz\b|yields|calorie|any size", re.I)


def clean_name(text: str) -> str:
    return re.sub(r"\s+", " ", _UNSAID.sub("", text)).strip(" ,;")


def parse(foods: list[dict]) -> list[dict]:
    """The survey file's foods → short rows for `foods`, one per name."""
    rows: dict[str, dict] = {}
    for f in sorted(foods, key=lambda f: ("NFS" not in f["description"], "NS as" not in f["description"])):
        category = (f.get("wweiaFoodCategory") or {}).get("wweiaFoodCategoryDescription") or ""
        name = clean_name(f["description"])
        if _SKIP_CATEGORY.search(category) or _SKIP_NAME.search(f["description"]) or name.lower() in rows:
            continue                      # the "not specified" version comes first and is the one to keep
        per100 = {NUTRIENTS[n["nutrient"]["number"]]: round(n.get("amount") or 0, 2) for n in f["foodNutrients"]
                  if n["nutrient"]["number"] in NUTRIENTS}
        if len(per100) < 4:
            continue
        units, serving = [], None
        for p in sorted(f.get("foodPortions") or [], key=lambda p: p.get("sequenceNumber") or 0):
            unit, grams = clean_name(p.get("portionDescription") or ""), p.get("gramWeight") or 0
            if "not specified" in unit:
                serving = grams or None   # the survey's own guess when somebody didn't say how much
            if grams > 0 and unit and not _SKIP_UNIT.search(unit) and all(u["name"] != unit for u in units):
                units.append({"name": unit, "grams": grams})
        words = [a["value"] for a in f.get("foodAttributes") or []
                 if (a.get("foodAttributeType") or {}).get("name") == "Additional Description" and a.get("value")]
        rows[name.lower()] = {"code": str(f["foodCode"]), "name": name, **per100, "serving_g": serving,
                              "units": units[:MAX_UNITS], "also": "; ".join(words)}
    return sorted(rows.values(), key=lambda r: r["code"])


def build(source: Path, dest: Path = FILE) -> int:
    rows = parse(json.loads(source.read_text(encoding="utf-8"))["SurveyFoods"])
    # mtime=0: the same foods always give the same file, so git sees no change
    dest.write_bytes(gzip.compress(json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode(), mtime=0))
    also_known_as.cache_clear()
    return len(rows)


def _rows() -> list[dict]:
    return json.loads(gzip.decompress(FILE.read_bytes()))


@lru_cache(maxsize=1)
def also_known_as() -> dict[str, str]:
    """code → other names for that food ("bolognese sauce"). Search looks at these too."""
    return {r["code"]: r["also"] for r in _rows() if r["also"]}


def ensure(conn: sqlite3.Connection) -> int:
    """Put the list in this database if it isn't there yet. Safe to call often: normally one tiny
    query. Ids stay the same on an update, and so does a portion I used before."""
    version = str(FILE.stat().st_size)
    if db.kv_get(conn, "usda_foods") == version:
        return 0
    rows, now = _rows(), db.now_iso()
    conn.executemany(
        "INSERT INTO foods (name, kcal, protein, carbs, fat, serving_g, units, source, source_ref, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, 'usda', ?, ?) "
        "ON CONFLICT (source, source_ref) WHERE source_ref IS NOT NULL DO UPDATE SET name = excluded.name, "
        "kcal = excluded.kcal, protein = excluded.protein, carbs = excluded.carbs, fat = excluded.fat, units = excluded.units",
        [(r["name"], r["kcal"], r["protein"], r["carbs"], r["fat"], r["serving_g"],
          json.dumps(r["units"], ensure_ascii=False) if r["units"] else None, r["code"], now) for r in rows])
    db.kv_set(conn, "usda_foods", version)
    conn.commit()
    return len(rows)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "build":
        print(f"{build(Path(sys.argv[2]))} foods saved to {FILE.name}")
    else:
        sys.exit("Usage: python -m app.usda build surveyDownload.json")
