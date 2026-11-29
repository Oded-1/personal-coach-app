"""Tests for the weekly plan (app/plan.py) and its routes."""

from datetime import date

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import db, plan
from app.main import app

SUNDAY = date(2026, 11, 29)


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "test.db")
    yield c
    c.close()


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("COACH_DB", str(tmp_path / "test.db"))
    return TestClient(app)   # not used as `with`, so the startup sync never runs


# --- week_start --------------------------------------------------------------------

@pytest.mark.parametrize("day, expected", [
    (date(2026, 11, 29), date(2026, 11, 29)),   # Sunday → itself
    (date(2026, 11, 30), date(2026, 11, 29)),   # Monday → the day before
    (date(2026, 12, 5), date(2026, 11, 29)),    # Saturday → 6 days back
    (date(2026, 12, 6), date(2026, 12, 6)),     # next Sunday starts a new week
    (date(2027, 1, 1), date(2026, 12, 27)),     # across a year boundary
])
def test_week_start_is_the_sunday_before(day, expected):
    assert plan.week_start(day) == expected


# --- the seed plan (your real week) -----------------------------------------------------

def test_seed_plan_is_valid_and_has_the_agreed_split():
    p = plan.load_seed(SUNDAY)
    assert [d.title for d in p.days] == ["Legs A", "Push A", "Pull A", "Push B", "Pull B", "Legs B", "Rest"]


def test_seed_plan_trains_legs_twice():
    p = plan.load_seed(SUNDAY)
    assert sum(d.title.startswith("Legs") for d in p.days) == 2


def test_seed_plan_has_one_easy_and_one_quality_run():
    runs = [r.kind for d in plan.load_seed(SUNDAY).days for r in d.runs]
    assert sorted(runs) == ["easy", "quality"]


def test_seed_plan_keeps_runs_away_from_leg_days():
    # No run on a leg day, or the day before or after one. The week repeats,
    # so Saturday's "next day" is Sunday: (i + 1) % 7 wraps around.
    days = plan.load_seed(SUNDAY).days
    is_legs = [d.title.startswith("Legs") for d in days]
    for i, d in enumerate(days):
        if d.runs:
            assert not is_legs[i], f"{d.title} has a run on a leg day"
            assert not is_legs[(i - 1) % 7], f"run on {d.title} is the day after legs"
            assert not is_legs[(i + 1) % 7], f"run on {d.title} is the day before legs"


def test_seed_plan_has_no_deadlifts():
    names = [l.exercise.lower() for d in plan.load_seed(SUNDAY).days for l in d.lifts]
    assert not any("deadlift" in n for n in names)


def test_seed_plan_rest_day_is_saturday():
    assert plan.load_seed(SUNDAY).days[6].title == "Rest"


# --- validation: the shape the coach must follow ---------------------------------------------

def _plan_dict(**changes):
    data = plan.load_seed(SUNDAY).model_dump(mode="json")
    data.update(changes)
    return data


def test_week_must_start_on_sunday():
    with pytest.raises(ValidationError, match="Sunday"):
        plan.WeekPlan.model_validate(_plan_dict(week_start="2026-11-30"))


def test_week_must_have_seven_days():
    data = _plan_dict()
    data["days"] = data["days"][:6]
    with pytest.raises(ValidationError):
        plan.WeekPlan.model_validate(data)


def test_effort_must_be_a_known_value():
    data = _plan_dict()
    data["days"][0]["lifts"][0]["effort"] = "go crazy"
    with pytest.raises(ValidationError):
        plan.WeekPlan.model_validate(data)


# --- storage and carry-over --------------------------------------------------------------------

def test_no_saved_plan_uses_the_seed(conn):
    p = plan.get_week(conn, SUNDAY)
    assert (p.source, p.week_start) == ("seed", SUNDAY)


def test_saved_plan_is_returned_for_its_week(conn):
    p = plan.load_seed(SUNDAY).model_copy(update={"source": "coach", "notes": ["eat more"]})
    plan.save_plan(conn, p)
    got = plan.get_week(conn, date(2026, 12, 2))           # a Wednesday in that week
    assert (got.source, got.notes) == ("coach", ["eat more"])


def test_latest_plan_carries_over_to_later_weeks(conn):
    p = plan.load_seed(SUNDAY).model_copy(update={"source": "coach", "notes": ["eat more"]})
    plan.save_plan(conn, p)
    got = plan.get_week(conn, date(2026, 12, 16))         # two weeks later
    assert got.source == "carried"
    assert got.week_start == date(2026, 12, 13)
    assert got.notes == ["eat more"]


def test_earlier_weeks_dont_use_a_later_plan(conn):
    plan.save_plan(conn, plan.load_seed(SUNDAY).model_copy(update={"source": "coach"}))
    assert plan.get_week(conn, date(2026, 11, 25)).source == "seed"


def test_today_view_picks_the_right_day(conn):
    t = plan.today_view(conn, date(2026, 12, 1))           # Tuesday
    assert (t["weekday"], t["day"]["title"]) == ("Tuesday", "Pull A")


# --- routes ---------------------------------------------------------------------------------

def test_today_route(client):
    r = client.get("/api/today")
    assert r.status_code == 200
    assert r.json()["day"]["title"] in {"Push A", "Pull A", "Legs A", "Push B", "Pull B", "Legs B", "Rest"}


def test_plan_route_marks_exactly_one_day_as_today(client):
    days = client.get("/api/plan").json()["days"]
    assert len(days) == 7
    assert sum(d["is_today"] for d in days) == 1


def test_plan_route_for_another_week(client):
    r = client.get("/api/plan?day=2027-01-01").json()
    assert r["week_start"] == "2026-12-27"


def test_saving_a_plan_through_the_route(client):
    body = _plan_dict(source="manual", notes=["test"])
    assert client.post("/api/plan", json=body).status_code == 200
    assert client.get("/api/plan?day=2026-11-29").json()["notes"] == ["test"]


def test_bad_plan_is_rejected_with_the_problem_named(client):
    body = _plan_dict(week_start="2026-11-30")
    r = client.post("/api/plan", json=body)
    assert r.status_code == 400
    assert any("week_start" in p for p in r.json()["problems"])


def test_sync_status_route(client):
    assert client.get("/api/sync").json() == {"last_synced": None, "running": False}
