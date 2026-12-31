"""Does food search still find the right food? 60 ordinary searches on the real food list.

    uv run python -m bench.food_search            (or COACH_DB=a-copy.db ...)

A search passes when one of the first 3 results has the expected words. Run it before and after
changing app/food_search.py, and fix the rules, never one search. My own logged foods are left
out, so the result is what a new person sees.
"""

import sqlite3
import sys

from app import db, food_search, fooddb, usda

# what I type: words the right food has in its name (| = or)
CASES = {
    "chicken breast": "chicken breast", "grilled chicken": "chicken grilled", "egg": "egg whole", "scrambled eggs": "scrambled egg",
    "fried egg": "egg fried", "banana": "banana raw", "apple": "apple raw", "rice": "rice cooked", "pasta": "pasta cooked",
    "spaghetti bolognese": "pasta sauce meat|spaghetti sauce meat", "schnitzel": "shnitzel chicken", "homemade schnitzel": "shnitzel homemade",
    "oatmeal": "oatmeal", "oats": "oats|oatmeal", "peanut butter": "peanut butter", "greek yogurt": "yogurt greek", "cottage cheese": "cottage",
    "tuna": "tuna", "tuna salad": "tuna salad", "mashed potatoes": "mashed", "potato": "potato baked|potato boiled", "sweet potato": "sweet potato",
    "hummus": "hummus", "pita": "pita", "bread": "bread", "omelette": "omelet", "ground beef": "beef ground", "burger": "hamburger",
    "pizza": "pizza", "chiken brest": "chicken breast", "brocoli": "broccoli", "avacado": "avocado", "yoghurt": "yogurt",
    "chicken soup": "soup chicken", "olive oil": "olive oil", "milk": "milk whole|milk 3%", "coffee with milk": "latte|cappuccino",
    "salmon": "salmon", "french fries": "french fries", "steak": "steak", "almonds": "almonds", "ice cream": "ice cream", "butter": "butter",
    "falafel": "falafel", "orange juice": "orange juice", "tomato": "tomatoes raw", "whole wheat bread": "bread whole wheat",
    "חזה עוף": "חזה", "ביצה": "ביצה שלמה", "חביתה": "חביתה", "אורז": "אורז מבושל", "חלב": "חלב", "בננה": "בננה טריה", "טונה": "טונה",
    "שניצל ביתי": "שניצל ביתי", "גבינה צהובה": "גבינה צהובה", "מלפפון": "מלפפון", "תפוח": "תפוח", "קוטג": "קוטג", "לחם": "לחם", "חומוס": "חומוס",
}


def right(food: dict, expected: str) -> bool:
    name = " ".join(fooddb.tokens(f"{food['name']} {food['name_en'] or ''}"))
    return any(all(w.strip("%") in name for w in option.split()) for option in expected.split("|"))


def main() -> int:
    source = db.connect()
    conn = sqlite3.connect(":memory:")                 # a copy without what I ate
    conn.row_factory = sqlite3.Row
    source.backup(conn)
    source.close()
    usda.ensure(conn)
    conn.execute("DELETE FROM food_entries")
    conn.execute("DELETE FROM foods WHERE source NOT IN ('tzameret', 'usda')")
    bad = 0
    for q, expected in CASES.items():
        top = food_search.search(conn, q, 3)
        if not any(right(f, expected) for f in top):
            bad += 1
            print(f"✗ {q}: " + " | ".join((f["name_en"] or f["name"])[:60] for f in top))
    print(f"{len(CASES) - bad} of {len(CASES)} searches find the right food in the first 3")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
