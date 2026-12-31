"""Food search (app/food_search.py) and the English food list (app/usda.py)."""

import pytest

from app import backup, db, food, food_search, fooddb, usda


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setenv("COACH_DB", str(tmp_path / "t.db"))
    c = db.connect()
    yield c
    c.close()


def fill(conn, *names, **english):
    rows = [(n, None) for n in names] + [(he, en) for en, he in english.items()]
    fooddb.save_tzameret(conn, [{"source_ref": f"{n}", "name": n, "name_en": en, "kcal": 1, "protein": 1, "carbs": 1, "fat": 1, "units": None}
                                for n, en in rows])


def names(conn, q):
    return [f["name"] for f in fooddb.search(conn, q)]


def test_other_spellings_plurals_and_typos(conn):
    fill(conn, "Shnitzel, turkey", "Salad, humus", "Egg omelet", "Chicken, roasted", "Strawberries, raw")
    assert names(conn, "schnitzel") == ["Shnitzel, turkey"]
    assert names(conn, "hummus") == ["Salad, humus"]
    assert names(conn, "omelettes") == names(conn, "omel") == ["Egg omelet"]
    assert names(conn, "eggs") == ["Egg omelet"]
    assert names(conn, "chiken") == ["Chicken, roasted"]
    assert names(conn, "strawbery") == ["Strawberries, raw"]
    assert names(conn, "zzzz") == names(conn, "") == names(conn, "!!") == []


def test_a_typo_only_counts_when_nothing_fits(conn):
    fill(conn, "Beans", "Beats")
    assert names(conn, "beans") == ["Beans"]


def test_the_food_itself_comes_before_foods_that_contain_it(conn):
    fill(conn, "Cheese, cow milk, cottage", "Milk chocolate", "Milk, whole", "Milk, powder")
    assert names(conn, "milk")[0] == "Milk, whole"
    fill(conn, "Chicken, baked in olive oil", "Olive oil")
    assert names(conn, "olive oil")[0] == "Olive oil"
    fill(conn, "Apple, candied", "Pineapple", "Apple pie filling", "Apple, raw")
    assert names(conn, "apple")[0] == "Apple, raw"
    fill(conn, "Rice, white, uncooked", "Rice, white, cooked")
    assert names(conn, "rice")[0] == "Rice, white, cooked"


def test_hebrew(conn):
    fill(conn, "חלבה, וניל", "חלב פרה, 3% שומן", "ביצה שלמה", "חביתת ירק")
    assert names(conn, "חלב")[0] == "חלב פרה, 3% שומן"
    assert names(conn, "ביצים") == ["ביצה שלמה"]
    assert names(conn, "חביתה") == ["חביתת ירק"]


def test_homemade_and_little_words_arent_needed_but_help(conn):
    fill(conn, "Pizza, Maadanot", "Pizza, cheese, homemade")
    assert names(conn, "homemade pizza")[0] == "Pizza, cheese, homemade"
    fill(conn, "Lasagna, meat")
    assert names(conn, "my homemade lasagna with meat") == ["Lasagna, meat"]


def test_a_missing_word_still_finds_something(conn):
    fill(conn, "Pizza, cheese")
    assert names(conn, "pizza xylophone") == ["Pizza, cheese"]


def test_what_i_log_comes_first_unless_it_only_contains_the_word(conn):
    fill(conn, "Bread, white", "Bread, rye, Berman", "Milk, whole", "Cheese, cow milk, cottage")
    log = lambda n: food.create_entries(conn, [{"food_id": conn.execute("SELECT id FROM foods WHERE name = ?", (n,)).fetchone()[0], "grams": 50, "source": "search"}])
    log("Bread, rye, Berman")
    assert names(conn, "bread")[0] == "Bread, rye, Berman"
    for _ in range(9):
        log("Cheese, cow milk, cottage")
    assert names(conn, "milk")[0] == "Milk, whole"


def test_a_new_food_is_found_right_away(conn):
    fill(conn, "Bread, white")
    assert names(conn, "grandma cake") == []
    fooddb.create_food(conn, {"name": "Grandma's cake", "kcal": 300, "protein": 5})
    assert names(conn, "grandma cake") == ["Grandma's cake"]


@pytest.mark.parametrize("a, b, close", [("chiken", "chicken", True), ("bannana", "banana", True), ("brocoli", "broccoli", True),
                                         ("aple", "apple", True), ("milk", "silk", False), ("rice", "raisin", False)])
def test_typo(a, b, close):
    assert food_search.typo(a, b) is close


def test_usda_names_lose_the_survey_language():
    assert usda.clean_name("Egg, whole, fried, NS as to fat") == "Egg, whole, fried"
    assert usda.clean_name("Pancakes, NFS") == "Pancakes"
    assert usda.clean_name("Chicken breast, NS as to cooking method, skin eaten") == "Chicken breast, skin eaten"


def survey_food(code, name, category="Rice", portions=(), also=None):
    return {"foodCode": code, "description": name, "wweiaFoodCategory": {"wweiaFoodCategoryDescription": category},
            "foodNutrients": [{"nutrient": {"number": n}, "amount": a} for n, a in (("208", 130), ("203", 3), ("205", 28), ("204", 0.3))],
            "foodPortions": [{"portionDescription": d, "gramWeight": g, "sequenceNumber": i} for i, (d, g) in enumerate(portions)],
            "foodAttributes": [{"value": also, "foodAttributeType": {"name": "Additional Description"}}] if also else []}


def test_usda_parse():
    rows = usda.parse([survey_food(1, "Rice, cooked, made with oil"), survey_food(3, "Rice, cooked, NFS", also="steamed rice",
                       portions=[("1 cup", 160), ("1 fl oz", 20), ("Quantity not specified", 180)]),
                       survey_food(2, "Rice, cooked"), survey_food(4, "Rice cereal", "Baby food: cereals")])
    assert [r["name"] for r in rows] == ["Rice, cooked, made with oil", "Rice, cooked"]
    assert rows[1] == {"code": "3", "name": "Rice, cooked", "kcal": 130, "protein": 3, "carbs": 28, "fat": 0.3, "serving_g": 180,
                       "units": [{"name": "1 cup", "grams": 160}], "also": "steamed rice"}


def test_usda_goes_in_once_and_keeps_my_portion(conn):
    n = usda.ensure(conn)
    assert n > 5000 and usda.ensure(conn) == 0
    hummus = fooddb.search(conn, "hummus")[0]
    assert (hummus["name"], hummus["source"]) == ("Hummus, plain", "usda") and hummus["units"]
    food.create_entries(conn, [{"food_id": hummus["id"], "grams": 42, "source": "search"}])
    db.kv_set(conn, "usda_foods", "older")
    usda.ensure(conn)
    assert conn.execute("SELECT COUNT(*) FROM foods WHERE source = 'usda'").fetchone()[0] == n
    assert fooddb.get_food(conn, hummus["id"])["serving_g"] == 42


def test_the_public_list_isnt_mine(conn):
    usda.ensure(conn)
    assert fooddb.my_foods(conn) == []
    assert conn.execute(f"SELECT COUNT(*) FROM foods {backup.ROW_FILTERS['foods']}").fetchone()[0] == 0
