"""Search with nothing typed: the foods this person eats, not an empty box."""

from app import db, fooddb


def test_usual_foods_come_most_eaten_first(tmp_path, monkeypatch):
    monkeypatch.setenv("COACH_DB", str(tmp_path / "t.db"))
    conn = db.connect()
    for name in ("Oats", "Egg", "Never eaten"):
        conn.execute("INSERT INTO foods (name, kcal, protein, carbs, fat, source, created_at) VALUES (?, 1, 1, 1, 1, 'tzameret', 'x')", (name,))
    for food_id, times in ((1, 1), (2, 3)):
        for _ in range(times):
            conn.execute("INSERT INTO food_entries (date, meal, food_id, name, grams, kcal, protein, carbs, fat, source, created_at) "
                         "VALUES ('2026-12-30', 'lunch', ?, 'x', 10, 1, 1, 1, 1, 'search', 'x')", (food_id,))
    assert [f["name"] for f in fooddb.my_foods(conn, 12)] == ["Egg", "Oats"]
    assert fooddb.search(conn, "") == []              # the search itself is unchanged
