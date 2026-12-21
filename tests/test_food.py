"""Tests for food tracking: the food log (app/food.py), the food database (app/fooddb.py)
and the /api/food routes. No network: Open Food Facts and data.gov.il are faked with
httpx.MockTransport, and the Gemini module is replaced by a fake one."""

import json
import sys
import types
from datetime import date, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from app import backup, coach, db, food, fooddb
from app.main import app

TODAY = date(2026, 12, 13)


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setenv("COACH_DB", str(tmp_path / "test.db"))
    c = db.connect()
    yield c
    c.close()


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("COACH_DB", str(tmp_path / "test.db"))
    monkeypatch.setattr("app.strong.DOWNLOADS", tmp_path / "Downloads")
    return TestClient(app)


def add_food(conn, name, kcal=100, protein=10, carbs=5, fat=2, **extra):
    return fooddb.create_food(conn, {"name": name, "kcal": kcal, "protein": protein, "carbs": carbs,
                                     "fat": fat, **extra}, source=extra.pop("source", "custom"))


def add_tz(conn, code, name, name_en=None, kcal=100, protein=10, carbs=0, fat=0, units=None):
    """A Tzameret row, the way the importer saves it."""
    fooddb.save_tzameret(conn, [{"source_ref": code, "name": name, "name_en": name_en, "kcal": kcal,
                                 "protein": protein, "carbs": carbs, "fat": fat, "units": units}])


# --- entries --------------------------------------------------------------------------------------

def test_food_entry_macros_come_from_the_food(conn):
    chicken = add_food(conn, "Chicken breast", kcal=165, protein=31, carbs=0, fat=3.6)
    [e] = food.create_entries(conn, [{"food_id": chicken["id"], "grams": 200, "source": "search",
                                      "date": "2026-12-13", "meal": "lunch"}])
    assert (e["name"], e["kcal"], e["protein"], e["fat"]) == ("Chicken breast", 330, 62, 7.2)
    assert fooddb.get_food(conn, chicken["id"])["serving_g"] == 200     # last used portion remembered


def test_quick_add_needs_kcal_and_protein(conn):
    [e] = food.create_entries(conn, [{"kcal": 500, "protein": 30, "source": "quick", "date": "2026-12-13"}])
    assert (e["name"], e["grams"], e["food_id"], e["carbs"]) == ("Quick add", None, None, 0)
    with pytest.raises(food.FoodError):
        food.create_entries(conn, [{"name": "Shawarma", "kcal": 700, "source": "quick"}])


def test_bad_entries_are_rejected_and_nothing_is_saved(conn):
    f = add_food(conn, "Rice")
    with pytest.raises(food.FoodError):
        food.create_entries(conn, [{"food_id": f["id"], "grams": 100, "source": "search"},
                                   {"food_id": f["id"], "grams": 100, "source": "nonsense"}])
    with pytest.raises(food.FoodError):
        food.create_entries(conn, [{"food_id": f["id"], "grams": 100, "source": "search", "meal": "brunch"}])
    with pytest.raises(food.FoodError):
        food.create_entries(conn, [{"food_id": 999, "grams": 100, "source": "search"}])
    assert conn.execute("SELECT COUNT(*) FROM food_entries").fetchone()[0] == 0


def test_meal_default_by_time():
    at = lambda h: food.default_meal(datetime(2026, 12, 13, h, 30))
    assert [at(h) for h in (7, 10, 11, 15, 16, 20, 21, 23)] == [
        "breakfast", "breakfast", "lunch", "lunch", "dinner", "dinner", "snack", "snack"]


def test_changing_grams_recomputes_from_the_food(conn):
    f = add_food(conn, "Oats", kcal=380, protein=13, carbs=60, fat=7)
    [e] = food.create_entries(conn, [{"food_id": f["id"], "grams": 50, "source": "search"}])
    e = food.patch_entry(conn, e["id"], {"grams": 100, "meal": "snack"})
    assert (e["grams"], e["kcal"], e["protein"], e["meal"]) == (100, 380, 13, "snack")


def test_changing_grams_of_an_ai_item_scales_it(conn):
    [e] = food.create_entries(conn, [{"name": "Mystery stew", "grams": 200, "kcal": 300, "protein": 20,
                                      "source": "photo"}])
    e = food.patch_entry(conn, e["id"], {"grams": 300})
    assert (e["kcal"], e["protein"]) == (450, 30)


def test_sent_macros_win_over_recompute(conn):
    f = add_food(conn, "Oats", kcal=380, protein=13)
    [e] = food.create_entries(conn, [{"food_id": f["id"], "grams": 50, "source": "search"}])
    e = food.patch_entry(conn, e["id"], {"grams": 100, "kcal": 400})
    assert (e["kcal"], e["protein"]) == (400, 13)
    assert food.patch_entry(conn, 999, {"grams": 1}) is None


def test_editing_a_food_doesnt_change_history(conn):
    f = add_food(conn, "Bread", kcal=250)
    [e] = food.create_entries(conn, [{"food_id": f["id"], "grams": 100, "source": "search"}])
    conn.execute("UPDATE foods SET kcal = 999, name = 'Renamed' WHERE id = ?", (f["id"],))
    again = food.get_entry(conn, e["id"])
    assert (again["kcal"], again["name"]) == (250, "Bread")


def test_day_totals_and_meals(conn):
    food.create_entries(conn, [
        {"name": "Eggs", "kcal": 200, "protein": 14, "source": "quick", "meal": "breakfast", "date": "2026-12-13"},
        {"name": "Shake", "kcal": 300, "protein": 40, "carbs": 10, "source": "quick", "meal": "snack",
         "date": "2026-12-13"},
        {"name": "Other day", "kcal": 999, "protein": 1, "source": "quick", "date": "2026-12-12"},
    ])
    d = food.day(conn, "2026-12-13")
    assert d["totals"] == {"kcal": 500, "protein": 54, "carbs": 10, "fat": 0}
    assert d["targets"] == {"kcal": 2800, "protein": 150}
    assert [len(d["by_meal"][m]) for m in food.MEALS] == [1, 0, 0, 1]
    db.kv_set(conn, "food_target_kcal", "3050")
    assert food.day(conn, "2026-12-13")["targets"]["kcal"] == 3050


def test_copy_keeps_macros_and_meal_unless_told(conn):
    f = add_food(conn, "Cottage", kcal=95, protein=11)
    made = food.create_entries(conn, [
        {"food_id": f["id"], "grams": 250, "source": "search", "meal": "breakfast", "date": "2026-12-12"},
        {"name": "Banana", "kcal": 105, "protein": 1, "source": "quick", "meal": "snack", "date": "2026-12-12"}])
    copies = food.copy_entries(conn, [e["id"] for e in made], "2026-12-13")
    assert [(c["meal"], c["source"], c["kcal"], c["food_id"], c["date"]) for c in copies] == [
        ("breakfast", "copy", 237.5, f["id"], "2026-12-13"), ("snack", "copy", 105, None, "2026-12-13")]
    copies = food.copy_entries(conn, [made[0]["id"]], "2026-12-14", meal="dinner")
    assert copies[0]["meal"] == "dinner"
    with pytest.raises(food.FoodError):
        food.copy_entries(conn, [12345], "2026-12-14")


def test_recent_most_logged_first_with_last_grams(conn):
    cottage = add_food(conn, "Cottage", kcal=95, protein=11)
    rice = add_food(conn, "Rice", kcal=130, protein=2.7)
    log = lambda f, g, d: food.create_entries(conn, [{"food_id": f["id"], "grams": g, "source": "search",
                                                      "date": d}])
    log(cottage, 200, "2026-12-10")
    log(cottage, 250, "2026-12-12")
    log(rice, 300, "2026-12-13")
    log(rice, 300, "2026-11-01")            # older than 21 days: doesn't count
    food.create_entries(conn, [{"name": "shake", "kcal": 300, "protein": 40, "source": "quick", "date": "2026-12-10"},
                               {"name": "Shake", "kcal": 300, "protein": 40, "source": "quick", "date": "2026-12-11"}])
    items = food.recent(conn, TODAY)
    assert [(i["name"], i["count"]) for i in items] == [("Cottage", 2), ("Shake", 2), ("Rice", 1)]
    assert (items[0]["grams"], items[0]["kcal"], items[0]["last_date"]) == (250, 237.5, "2026-12-12")
    assert len(food.recent(conn, TODAY, limit=1)) == 1


def test_history_and_avg7_skip_today_and_unlogged_days(conn):
    for d, kcal in (("2026-12-13", 500), ("2026-12-12", 2000), ("2026-12-10", 2400), ("2026-12-01", 3000)):
        food.create_entries(conn, [{"name": "x", "kcal": kcal, "protein": 100, "source": "quick", "date": d}])
    h = food.history(conn, TODAY, days=7)
    assert [d["date"] for d in h["days"]][0] == "2026-12-07" and len(h["days"]) == 7
    assert h["days"][-1] == {"date": "2026-12-13", "kcal": 500, "protein": 100, "entries": 1}
    assert h["avg7"] == {"kcal": 2200, "protein": 100, "days_logged": 2}
    assert food.history(conn, date(2020, 1, 1))["avg7"] == {"kcal": None, "protein": None, "days_logged": 0}


def test_coach_summary(conn):
    food.create_entries(conn, [{"name": "Cottage", "grams": 250, "kcal": 240, "protein": 28, "source": "quick",
                                "date": "2026-12-12"},
                               {"name": "Cottage", "grams": 250, "kcal": 240, "protein": 28, "source": "quick",
                                "date": "2026-12-11"}])
    s = food.for_coach(conn, TODAY)
    assert s["days_logged"] == 2 and s["targets_per_day"] == {"kcal": 2800, "protein": 150}
    assert s["top_foods"][0]["name"] == "Cottage" and s["top_foods"][0]["times"] == 2
    assert s["avg_last_7_full_days"]["kcal"] == 240
    json.dumps(s)                          # must be JSON-able for the snapshot


def test_snapshot_has_nutrition(conn):
    snap = coach.build_snapshot(conn, TODAY, "ask", "how am I eating?")
    assert snap["nutrition"]["days_logged"] == 0


# --- foods + search -------------------------------------------------------------------------------

def test_create_food_validates_and_rejects_duplicate_barcode(conn):
    f = add_food(conn, "Protein yogurt", barcode="7290000066318", source="label", serving_g=200)
    assert (f["source"], f["serving_g"], f["units"]) == ("label", 200, [])
    with pytest.raises(fooddb.FoodExists) as err:
        add_food(conn, "Again", barcode="7290000066318")
    assert err.value.food["id"] == f["id"]
    for bad in ({"kcal": -1}, {"protein": 120}, {"kcal": 2000}):
        with pytest.raises(fooddb.FoodDBError):
            add_food(conn, "Bad", **{**{"kcal": 100, "protein": 10}, **bad})
    with pytest.raises(fooddb.FoodDBError):
        add_food(conn, "  ")


def test_search_hebrew_english_and_quotes(conn):
    add_tz(conn, "494", "גבינת קוטג' 5% שומן, תנובה", "Cheese, cow milk, cottage, 5% fat, Tnuva")
    add_tz(conn, "1", "בשר עוף, חזה, ללא עצם, צלוי", "Chicken, breast, roasted")
    add_tz(conn, "2", "שניצל חזה עוף מטוגן בשמן זית")
    add_tz(conn, "3", "אורז לבן, מבושל")
    names = lambda q: [f["name"] for f in fooddb.search(conn, q)]
    assert names("קוטג'") == names("קוטג") == names("קוטג׳") == names("cottage") == names("Cottage") \
        == ["גבינת קוטג' 5% שומן, תנובה"]
    assert set(names("חזה עוף")) == {"בשר עוף, חזה, ללא עצם, צלוי", "שניצל חזה עוף מטוגן בשמן זית"}
    assert names("tnuva") == ["גבינת קוטג' 5% שומן, תנובה"]          # brand words in names match
    assert names("") == [] and names("פיצה") == []


def test_search_ranks_my_foods_then_exact_then_prefix(conn):
    add_tz(conn, "1", "סלט טחינה")
    add_tz(conn, "2", "טחינה גולמית")
    add_tz(conn, "3", "טחינה")
    assert [f["name"] for f in fooddb.search(conn, "טחינה")] == ["טחינה", "טחינה גולמית", "סלט טחינה"]
    salad = fooddb.search(conn, "סלט טחינה")[0]
    food.create_entries(conn, [{"food_id": salad["id"], "grams": 50, "source": "search"}])
    assert fooddb.search(conn, "טחינה")[0]["name"] == "סלט טחינה"    # the one I actually eat


def test_match_is_confident_or_nothing(conn):
    add_tz(conn, "1", "בשר עוף, חזה, ללא עצם, צלוי", "Chicken, breast, roasted", kcal=165)
    add_tz(conn, "2", "אורז, לבן, לא מבושל", "Rice, white, raw", kcal=365)
    add_tz(conn, "3", "אורז לבן, מבושל", "Rice, white, cooked", kcal=130)
    add_tz(conn, "4", "פאי עוף", kcal=234)
    add_tz(conn, "5", "FFQ-בננה", kcal=89)
    assert fooddb.match(conn, "חזה עוף, צלוי")["kcal"] == 165       # word order doesn't matter
    assert fooddb.match(conn, "אורז לבן, מבושל")["kcal"] == 130     # never "not cooked" for "cooked"
    assert fooddb.match(conn, "בננה")["kcal"] == 89
    assert fooddb.match(conn, "עוף") is None                         # not chicken pie
    assert fooddb.match(conn, "סושי", "sushi") is None
    assert fooddb.match(conn, None, "roasted chicken breast")["kcal"] == 165   # English fallback


# --- Open Food Facts ------------------------------------------------------------------------------

def off_client(products: dict, calls: list | None = None) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        if calls is not None:
            calls.append(request)
        code = request.url.path.split("/")[-1].removesuffix(".json")
        if code not in products:
            return httpx.Response(404, json={"status": 0, "status_verbose": "product not found"})
        return httpx.Response(200, json={"status": 1, "product": products[code]})
    return httpx.Client(transport=httpx.MockTransport(handler))


BAMBA = {"product_name": "Bamba", "product_name_he": "במבה", "brands": "Osem,Nestle", "serving_quantity": "25",
         "nutriments": {"energy-kcal_100g": 534, "proteins_100g": 15, "carbohydrates_100g": 40, "fat_100g": 34}}


def test_barcode_from_off_is_saved_then_found_offline(conn):
    calls = []
    http = off_client({"7290000066318": BAMBA}, calls)
    r = fooddb.find_barcode(conn, "7290000066318", http)
    assert (r["found"], r["from"]) == (True, "off")
    f = r["food"]
    assert (f["name"], f["name_en"], f["brand"], f["kcal"], f["serving_g"], f["source"]) == (
        "במבה", "Bamba", "Osem", 534, 25, "off")
    assert calls[0].headers["user-agent"].startswith("coach-app/1.0")
    r = fooddb.find_barcode(conn, "7290000066318", off_client({}))
    assert (r["found"], r["from"], r["food"]["id"]) == (True, "mine", f["id"])


def test_off_kcal_from_kilojoules_and_useless_products():
    assert fooddb.parse_off_product("1", {"product_name": "X", "nutriments": {
        "energy_100g": 1046, "proteins_100g": 5}})["kcal"] == 250
    assert fooddb.parse_off_product("1", {"product_name": "X", "nutriments": {"energy_100g": 1046}}) is None
    assert fooddb.parse_off_product("1", {"product_name": "X", "nutriments": {}}) is None
    assert fooddb.parse_off_product("12345678", {"nutriments": {"energy-kcal_100g": 50, "proteins_100g": 1}}
                                    )["name"] == "Product 12345678"


def test_barcode_not_found_and_no_macros(conn):
    assert fooddb.find_barcode(conn, "7290000000001", off_client({})) == {"found": False, "code": "7290000000001"}
    http = off_client({"7290000000002": {"product_name": "Empty", "nutriments": {}}})
    assert fooddb.find_barcode(conn, "7290000000002", http)["found"] is False
    assert conn.execute("SELECT COUNT(*) FROM foods").fetchone()[0] == 0


def test_off_network_error_is_a_clear_message():
    def boom(request):
        raise httpx.ConnectError("down")
    with pytest.raises(fooddb.FoodDBError, match="Open Food Facts"):
        fooddb.lookup_off("7290000066318", httpx.Client(transport=httpx.MockTransport(boom)))


# --- Tzameret import ------------------------------------------------------------------------------

FAKE_FOODS = [
    {"Code": 1946, "smlmitzrach": 51140509, "shmmitzrach": "פיתה,  אנג'ל", "english_name": "Pita, Angel",
     "food_energy": 227, "protein": 8.2, "carbohydrates": 45.5, "total_fat": 1.2},
    {"Code": 494, "smlmitzrach": 1, "shmmitzrach": "גבינת קוטג' 5% שומן", "english_name": "",
     "food_energy": "95", "protein": "11", "carbohydrates": None, "total_fat": "5"},
    {"Code": 7, "smlmitzrach": 2, "shmmitzrach": "ללא אנרגיה", "food_energy": None, "protein": 1},
]
FAKE_UNIT_NAMES = [{"smlmida": "100", "shmmida": "יחידה"}, {"smlmida": "102", "shmmida": "יחידה  קטנה"},
                   {"smlmida": "700", "shmmida": "גרמים"}, {"smlmida": "2000", "shmmida": "קילוגרם"}]
FAKE_UNIT_WEIGHTS = [{"mmitzrach": "1946", "mida": "102", "mishkal": "50"},
                     {"mmitzrach": "1946", "mida": "100", "mishkal": "100"},
                     {"mmitzrach": "1946", "mida": "700", "mishkal": "1"},
                     {"mmitzrach": "1946", "mida": "2000", "mishkal": "1000"}]


def ckan_client(page_size: int = 2) -> tuple[httpx.Client, list]:
    """A fake data.gov.il that serves each table in small pages, like the real one does."""
    tables = {fooddb.TZAMERET_FOODS: FAKE_FOODS, fooddb.TZAMERET_UNIT_NAMES: FAKE_UNIT_NAMES,
              fooddb.TZAMERET_UNIT_WEIGHTS: FAKE_UNIT_WEIGHTS}
    calls = []

    def handler(request):
        p = request.url.params
        rows = tables[p["resource_id"]]
        offset = int(p["offset"])
        calls.append((p["resource_id"], offset))
        page = rows[offset:offset + page_size]
        return httpx.Response(200, json={"success": True, "result": {"records": page, "total": len(rows)}})
    return httpx.Client(transport=httpx.MockTransport(handler)), calls


def test_tzameret_import_parses_pages_units_and_reimports_safely(conn, monkeypatch):
    monkeypatch.setattr(fooddb, "PAGE_SIZE", 2)
    http, calls = ckan_client()
    r = fooddb.import_tzameret(conn, http)
    assert r == {"records": 3, "added": 2, "updated": 0, "with_units": 1}
    assert sum(1 for c in calls if c[0] == fooddb.TZAMERET_UNIT_WEIGHTS) == 2     # paged through
    pita = fooddb.search(conn, "פיתה")[0]
    assert (pita["name"], pita["name_en"], pita["kcal"], pita["source"]) == ("פיתה, אנג'ל", "Pita, Angel", 227, "tzameret")
    assert pita["units"] == [{"name": "יחידה", "grams": 100}, {"name": "יחידה קטנה", "grams": 50}]
    cottage = fooddb.search(conn, "קוטג")[0]
    assert (cottage["name_en"], cottage["carbs"], cottage["units"]) == (None, 0, [])

    # logging a food and importing again keeps its id and my last-used portion
    food.create_entries(conn, [{"food_id": pita["id"], "grams": 90, "source": "search"}])
    http, _ = ckan_client()
    assert fooddb.import_tzameret(conn, http)["added"] == 0
    again = fooddb.get_food(conn, pita["id"])
    assert (again["name"], again["serving_g"]) == ("פיתה, אנג'ל", 90)
    assert conn.execute("SELECT COUNT(*) FROM foods").fetchone()[0] == 2


# --- backup ---------------------------------------------------------------------------------------

def test_backup_json_has_food_log_and_my_foods_only(conn):
    add_tz(conn, "1", "פיתה", units=[{"name": "יחידה", "grams": 90}])
    mine = add_food(conn, "My shake", source="label", barcode="7290000066318")
    food.create_entries(conn, [{"food_id": mine["id"], "grams": 300, "source": "barcode"}])
    data = backup.personal_data(conn, "now")["tables"]
    assert [f["name"] for f in data["foods"]] == ["My shake"]
    assert len(data["food_entries"]) == 1


# --- routes ---------------------------------------------------------------------------------------

def test_routes_log_edit_copy_delete(client):
    conn = db.connect()
    f = add_food(conn, "Cottage", kcal=95, protein=11)
    conn.close()
    r = client.post("/api/food/entries", json={"entries": [
        {"food_id": f["id"], "grams": 250, "source": "recent", "date": "2026-12-12", "meal": "breakfast"},
        {"name": "Shake", "kcal": 300, "protein": 40, "source": "quick", "date": "2026-12-12"}]})
    assert r.status_code == 200
    body = r.json()
    assert [e["kcal"] for e in body["created"]] == [237.5, 300]
    assert body["day"]["date"] == "2026-12-12" and body["day"]["totals"]["kcal"] == 537.5
    eid = body["created"][0]["id"]

    r = client.patch(f"/api/food/entries/{eid}", json={"grams": 100})
    assert r.json()["entry"]["kcal"] == 95 and r.json()["day"]["totals"]["kcal"] == 395

    r = client.post("/api/food/copy", json={"entry_ids": [eid], "to_date": "2026-12-13"})
    assert r.json()["created"][0]["meal"] == "breakfast" and r.json()["day"]["date"] == "2026-12-13"

    assert client.get("/api/food/day?date=2026-12-12").json()["totals"]["protein"] == 51
    assert client.delete(f"/api/food/entries/{eid}").json()["day"]["totals"]["kcal"] == 300
    assert client.delete(f"/api/food/entries/{eid}").status_code == 404
    assert client.patch("/api/food/entries/999", json={"grams": 5}).status_code == 404


def test_route_errors_are_400_with_error(client):
    r = client.post("/api/food/entries", json={"entries": [{"name": "x", "source": "quick"}]})
    assert r.status_code == 400 and "kcal" in r.json()["error"]
    assert client.get("/api/food/day?date=nope").status_code == 400
    assert client.post("/api/food/copy", json={"entry_ids": [1], "to_date": "2026-12-13"}).status_code == 400


def test_day_defaults_to_today(client):
    assert client.get("/api/food/day").json()["date"] == date.today().isoformat()


def test_routes_foods_search_recent_history(client):
    r = client.post("/api/food/foods", json={"name": "חלבון וניל", "barcode": "7290000066318", "kcal": 380,
                                             "protein": 80, "carbs": 5, "fat": 4, "serving_g": 30, "source": "label"})
    assert r.status_code == 200
    fid = r.json()["id"]
    dup = client.post("/api/food/foods", json={"name": "x", "barcode": "7290000066318", "kcal": 1, "protein": 1,
                                               "source": "label"})
    assert dup.status_code == 409 and dup.json()["food"]["id"] == fid
    assert client.post("/api/food/foods", json={"name": "x", "kcal": 1, "protein": 1, "source": "off"}).status_code == 400
    assert client.get(f"/api/food/foods/{fid}").json()["name"] == "חלבון וניל"
    assert client.get("/api/food/foods/999").status_code == 404
    assert client.get("/api/food/search", params={"q": "חלבון"}).json()[0]["id"] == fid
    client.post("/api/food/entries", json={"entries": [{"food_id": fid, "grams": 30, "source": "search"}]})
    assert client.get("/api/food/recent").json()[0]["food_id"] == fid
    h = client.get("/api/food/history?days=7").json()
    assert len(h["days"]) == 7 and h["days"][-1]["kcal"] == 114 and h["targets"]["protein"] == 150


def test_barcode_route(client, monkeypatch):
    monkeypatch.setattr(fooddb, "lookup_off", lambda code, http=None: None)
    assert client.get("/api/food/barcode/7290000066318").json() == {"found": False, "code": "7290000066318"}
    assert client.get("/api/food/barcode/7290000066319").status_code == 400      # bad check digit
    assert client.get("/api/food/barcode/abc").status_code == 400

    def down(code, http=None):
        raise fooddb.FoodDBError("Couldn't reach Open Food Facts.")
    monkeypatch.setattr(fooddb, "lookup_off", down)
    r = client.get("/api/food/barcode/7290000066318")
    assert r.status_code == 502 and "Open Food Facts" in r.json()["error"]


@pytest.fixture
def fake_ai(monkeypatch):
    """Stand-in for app/food_ai.py (the Gemini calls). The routes import it by name through
    sys.modules, so this fake is what they get."""
    from app import food_ai as real

    class FoodAIError(Exception):
        pass
    fake = types.SimpleNamespace(FoodAIError=FoodAIError, ean_ok=real.ean_ok, calls=[],
                                 analyze_meal=None, read_label=None, read_barcode=None,
                                 parse_spoken_meal=None)
    monkeypatch.setitem(sys.modules, "app.food_ai", fake)
    return fake


def test_photo_route_matches_items_to_foods(client, fake_ai):
    conn = db.connect()
    add_tz(conn, "1", "בשר עוף, חזה, ללא עצם, צלוי", kcal=165, protein=31)
    conn.close()

    def analyze(image, hint=None):
        fake_ai.calls.append((image, hint))
        return [{"name": "grilled chicken", "name_he": "חזה עוף, צלוי", "grams": 180, "kcal": 190, "protein": 29,
                 "carbs": 0, "fat": 8},
                {"name": "sushi roll", "name_he": "סושי", "grams": 150, "kcal": 150, "protein": 5, "carbs": 30,
                 "fat": 1}]
    fake_ai.analyze_meal = analyze
    r = client.post("/api/food/photo?hint=lunch at work", content=b"\xff\xd8jpeg", headers={"Content-Type": "image/jpeg"})
    assert r.status_code == 200
    db_item, ai_item = r.json()["items"]
    assert (db_item["source"], db_item["kcal"], db_item["matched_name"], db_item["grams"]) == (
        "db", 165, "בשר עוף, חזה, ללא עצם, צלוי", 180)
    assert db_item["food_id"] is not None
    assert (ai_item["source"], ai_item["food_id"], ai_item["matched_name"], ai_item["kcal"]) == ("ai", None, None, 150)
    assert isinstance(r.json()["seconds"], float)
    assert fake_ai.calls == [(b"\xff\xd8jpeg", "lunch at work")]


def test_photo_route_errors(client, fake_ai):
    def fail(image, hint=None):
        raise fake_ai.FoodAIError("Gemini is busy. Try again in a minute.")
    fake_ai.analyze_meal = fail
    r = client.post("/api/food/photo", content=b"img")
    assert r.status_code == 502 and r.json()["error"] == "Gemini is busy. Try again in a minute."
    assert client.post("/api/food/photo", content=b"").status_code == 400
    assert client.post("/api/food/photo", content=b"x" * (8 * 1024 * 1024 + 1)).status_code == 413


def test_my_foods_lists_what_i_eat_not_all_of_tzameret(conn):
    add_tz(conn, "1", "פיתה")
    add_tz(conn, "2", "אורז")
    pita = fooddb.match(conn, "פיתה")
    label = add_food(conn, "חטיף חלבון", source="label")      # saved, never logged: still mine
    food.create_entries(conn, [{"food_id": pita["id"], "grams": 90, "source": "search"}] * 2)
    names = [f["name"] for f in fooddb.my_foods(conn)]
    assert names == ["פיתה", label["name"]]                    # most-logged first, no rice


def test_voice_route_prefers_my_foods(client, fake_ai):
    conn = db.connect()
    oats = add_food(conn, "שיבולת שועל שלי", kcal=380, protein=13, serving_g=80)
    add_tz(conn, "1", "פיתה", kcal=270, protein=9)
    conn.close()

    def parse(audio, text, mine):
        fake_ai.calls.append((audio, text, [f["id"] for f in mine]))
        return {"transcript": "my oats and a pita", "items": [
            {"name": "oats", "name_he": "שיבולת שועל", "my_food_id": oats["id"], "amount_said": False,
             "grams": 50, "kcal": 380, "protein": 13, "carbs": 60, "fat": 7},
            {"name": "pita", "name_he": "פיתה", "my_food_id": None, "amount_said": True, "grams": 90,
             "kcal": 275, "protein": 8, "carbs": 55, "fat": 1},
            {"name": "ghost", "name_he": "רוח", "my_food_id": 99999, "amount_said": True, "grams": 10,
             "kcal": 100, "protein": 1, "carbs": 1, "fat": 1}]}
    fake_ai.parse_spoken_meal = parse
    r = client.post("/api/food/voice", content=b"\x00\x00\x00\x1cftypM4A ", headers={"Content-Type": "audio/mp4"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["transcript"] == "my oats and a pita"
    mine, pita, ghost = body["items"]
    assert (mine["source"], mine["food_id"], mine["grams"]) == ("mine", oats["id"], 80)   # no amount said: usual 80 g
    assert (pita["source"], pita["matched_name"], pita["kcal"]) == ("db", "פיתה", 270)
    assert (ghost["source"], ghost["food_id"]) == ("ai", None)       # an id that isn't mine is ignored
    assert fake_ai.calls[0][0].startswith(b"\x00\x00\x00\x1cftyp") and fake_ai.calls[0][2] == [oats["id"]]


def test_voice_route_typed_text_and_errors(client, fake_ai):
    fake_ai.parse_spoken_meal = lambda audio, text, mine: (fake_ai.calls.append((audio, text)) or
                                                           {"transcript": text, "items": []})
    r = client.post("/api/food/voice", json={"text": "  two eggs "})
    assert r.status_code == 200 and fake_ai.calls == [(None, "two eggs")]
    assert client.post("/api/food/voice", json={"text": ""}).status_code == 400
    assert client.post("/api/food/voice", content=b"", headers={"Content-Type": "audio/mp4"}).status_code == 400
    assert client.post("/api/food/voice", content=b"x" * (8 * 1024 * 1024 + 1),
                       headers={"Content-Type": "audio/mp4"}).status_code == 413

    def fail(audio, text, mine):
        raise fake_ai.FoodAIError("Gemini is busy, try again.")
    fake_ai.parse_spoken_meal = fail
    r = client.post("/api/food/voice", json={"text": "eggs"})
    assert r.status_code == 502 and r.json()["error"] == "Gemini is busy, try again."


def test_label_and_barcode_photo_routes(client, fake_ai):
    fake_ai.read_label = lambda image: {"kcal": 120, "protein": 8, "carbs": 10, "fat": 5, "serving_g": None,
                                        "name_guess": "יוגורט", "confidence": "high"}
    r = client.post("/api/food/label", content=b"img")
    assert r.json() == {"kcal": 120, "protein": 8, "carbs": 10, "fat": 5, "serving_g": None,
                        "name_guess": "יוגורט", "confidence": "high", "per": "100g"}
    assert conn_count_foods() == 0                                    # a label read saves nothing

    fake_ai.read_barcode = lambda image: "7290000066318"
    assert client.post("/api/food/barcode-photo", content=b"img").json() == {"code": "7290000066318"}
    fake_ai.read_barcode = lambda image: None
    assert client.post("/api/food/barcode-photo", content=b"img").status_code == 404


def conn_count_foods() -> int:
    conn = db.connect()
    try:
        return conn.execute("SELECT COUNT(*) FROM foods").fetchone()[0]
    finally:
        conn.close()


def test_food_page_is_served(client, tmp_path, monkeypatch):
    # static/food.html is written by another part of the project; serve a stand-in here.
    page = tmp_path / "food.html"
    page.write_text("<h1>Food</h1>")
    monkeypatch.setattr("app.main.STATIC_DIR", tmp_path)
    r = client.get("/food")
    assert r.status_code == 200 and "Food" in r.text


def test_plausible_rejects_name_matches_with_wrong_numbers():
    # Real case from testing: "tofu" name-matched baby formula powder.
    formula = {"kcal": 510, "protein": 11}
    assert not fooddb.plausible(formula, {"kcal": 144, "protein": 15})
    # Close numbers pass, even when the AI is a bit off.
    rice = {"kcal": 130, "protein": 2.7}
    assert fooddb.plausible(rice, {"kcal": 150, "protein": 3})
    # Same kcal but very different protein (creamy chicken vs plain pasta) fails.
    pasta = {"kcal": 160, "protein": 5}
    assert not fooddb.plausible(pasta, {"kcal": 170, "protein": 18})
    # No AI numbers to compare: keep the name match.
    assert fooddb.plausible(rice, {})


def test_barcode_local_only_then_phone_hands_over_off_product(client, monkeypatch):
    # The server is IPv6-only and can't reach OFF, so off=false must never call it.
    def boom(code, http=None):
        raise AssertionError("asked OFF")
    monkeypatch.setattr(fooddb, "lookup_off", boom)
    r = client.get("/api/food/barcode/7290000066318?off=false").json()
    assert r == {"found": False, "code": "7290000066318"}

    product = {"product_name_he": "במבה", "brands": "Osem", "serving_quantity": 25,
               "nutriments": {"energy-kcal_100g": 534, "proteins_100g": 15.5}}
    r = client.post("/api/food/barcode/7290000066318/off", json=product).json()
    assert r["found"] and r["from"] == "off" and r["food"]["name"] == "במבה" and r["food"]["kcal"] == 534
    # now it's mine: found locally, and a second hand-over doesn't duplicate it
    assert client.get("/api/food/barcode/7290000066318?off=false").json()["from"] == "mine"
    assert client.post("/api/food/barcode/7290000066318/off", json=product).json()["from"] == "mine"

    assert client.post("/api/food/barcode/7290000000008/off", content=b"null").json()["found"] is False
    assert client.post("/api/food/barcode/7290000000008/off", json={"nutriments": {}}).json()["found"] is False
    assert client.post("/api/food/barcode/7290000066319/off", json=product).status_code == 400


def test_import_tzameret_from_dump(conn):
    raw = {"foods": [{"Code": "1946", "shmmitzrach": "פיתה", "english_name": "Pita", "food_energy": "275",
                      "protein": "9.1", "carbohydrates": "55.7", "total_fat": "1.2"}],
           "unit_names": [{"smlmida": "2", "shmmida": "יחידה קטנה"}],
           "unit_weights": [{"mmitzrach": "1946", "mida": "2", "mishkal": "50"}]}
    r = fooddb.import_tzameret(conn, raw=raw)
    assert r["records"] == 1 and r["added"] == 1 and r["with_units"] == 1
    assert fooddb.search(conn, "פיתה")[0]["units"] == [{"name": "יחידה קטנה", "grams": 50.0}]
