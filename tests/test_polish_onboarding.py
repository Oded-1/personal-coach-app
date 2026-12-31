"""The setup: careful calorie suggestions, and changing your answers weeks later."""

from datetime import date, timedelta

import pytest

from app import accounts, bodyweight, db, food, profile

TODAY = date(2026, 12, 31)
ANSWERS = {"sex": "female", "birth_date": "1990-05-02", "height_cm": 163, "weight_kg": 70, "goal_kind": "fat_loss", "experience": "new",
           "days_per_week": 3, "session_minutes": 45, "equipment": "gym", "activity": "sitting", "tone": "gentle"}


@pytest.fixture
def conn(tmp_path, monkeypatch):
    for k, v in {"ACCOUNTS": "true", "ACCOUNTS_DIR": str(tmp_path / "beta"), "OWNER_EMAIL": "o@example.com"}.items():
        monkeypatch.setenv(k, v)
    p = accounts.add("ruth@example.com", "Ruth")
    with accounts.as_person(p["id"]):
        c = db.connect()
        yield c
        c.close()


def test_no_diet_when_pregnant():
    usual = profile.suggest("female", 30, 165, 75, "fat_loss")
    pregnant = profile.suggest("female", 30, 165, 75, "fat_loss", health=["pregnant"])
    assert usual["kcal"] < usual["maintenance_kcal"] == pregnant["kcal"]
    assert pregnant["gain_min_kg_week"] > -0.3 and "midwife" in pregnant["note"]


def test_the_setup_uses_the_health_answers(conn):
    p = profile.finish_setup(conn, {**ANSWERS, "health": ["pregnant"]}, TODAY)
    assert p.gain_min_kg_week > -0.3
    assert food.targets(conn)["kcal"] == profile.suggest("female", 36, 163, 70, "health")["kcal"]


def test_a_small_person_isnt_expected_to_lose_fast():
    s = profile.suggest("female", 70, 150, 48, "fat_loss", 1)
    assert s["kcal"] >= 1400 and (s["gain_min_kg_week"], s["gain_max_kg_week"]) == (-0.3, 0.0)


def test_a_height_with_a_comma_is_rounded(conn):
    assert profile.finish_setup(conn, {**ANSWERS, "height_cm": 162.5}, TODAY).height_cm == 162


def test_the_answers_come_back_as_they_are_now(conn):
    profile.save_draft(conn, {**ANSWERS, "kcal": 1500, "born": [1990, 5, 2], "screen": "plan"})
    assert profile.draft(conn)["born"] == [1990, 5, 2]
    profile.finish_setup(conn, ANSWERS, TODAY)
    bodyweight.log_weight(conn, 68.4, TODAY + timedelta(days=30), today=TODAY + timedelta(days=30))
    food.set_targets(conn, 1900, 120)
    profile.save(conn, {"doctor_ok": True})
    d = profile.draft(conn)
    assert (d["weight_kg"], d["kcal"], d["protein"], d["doctor_ok"], d["screen"]) == (68.4, 1900, 120, True, "plan")
    assert "born" not in d


def test_changing_an_answer_later_is_not_a_weigh_in(conn):
    profile.finish_setup(conn, ANSWERS, TODAY - timedelta(days=30))
    profile.finish_setup(conn, {**ANSWERS, "days_per_week": 4}, TODAY - timedelta(days=1))
    assert conn.execute("SELECT COUNT(*) FROM bodyweight").fetchone()[0] == 1
    profile.finish_setup(conn, {**ANSWERS, "weight_kg": 69}, TODAY)
    assert conn.execute("SELECT COUNT(*) FROM bodyweight").fetchone()[0] == 2
