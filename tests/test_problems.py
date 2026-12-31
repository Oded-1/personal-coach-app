"""Tests for the problem spotter (app/problems.py), on the coach tests' made-up athlete, who does
everything right. Each test breaks one thing. The week is Sunday 10 to Saturday 16 January 2027."""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app import bodyweight, checkins, db, notebook, plan, problems
from app.main import app
from bench.coach_cases import BENCH, DAYS, INCLINE, SUNDAY, forget_days, log_workout, perfect_athlete, set_night

WEDNESDAY = SUNDAY + timedelta(days=3)
THURSDAY = SUNDAY + timedelta(days=4)
SATURDAY = SUNDAY + timedelta(days=6)


@pytest.fixture
def athlete(tmp_path, monkeypatch):
    """athlete(day) → a database where today is `day` and nothing is wrong."""
    monkeypatch.setenv("COACH_DB", str(tmp_path / "test.db"))
    conn = db.connect()

    def make(today=WEDNESDAY):
        perfect_athlete(conn, today)
        return conn
    yield make
    conn.close()


def keys(conn, today=WEDNESDAY):
    return [p.key.split(":")[0] for p in problems.find(conn, today)]


@pytest.mark.parametrize("weekday", range(7))
def test_nothing_wrong_means_no_card_on_any_day(athlete, weekday):
    today = SUNDAY + timedelta(days=weekday)
    assert problems.find(athlete(today), today) == []


def test_an_empty_app_has_no_problems(tmp_path, monkeypatch):
    monkeypatch.setenv("COACH_DB", str(tmp_path / "empty.db"))
    assert [k for k in keys(db.connect(), SUNDAY)] == []


# --- short nights

@pytest.mark.parametrize("hours, found", [
    ((5.1, 4.6), True), ((5.9, 5.9), True),
    ((5.1, 6.0), False),               # last night was fine again
    ((7.5, 4.0), False),               # one bad night isn't a pattern
])
def test_short_nights(athlete, hours, found):
    conn = athlete()
    for ago, h in zip((1, 0), hours):
        set_night(conn, WEDNESDAY - timedelta(days=ago), h)
    assert ("short_nights" in keys(conn)) == found


def test_no_sleep_data_from_last_night_says_nothing(athlete):
    conn = athlete()
    for ago in (2, 1):
        set_night(conn, WEDNESDAY - timedelta(days=ago), 4)
    conn.execute("DELETE FROM garmin_sleep WHERE date = ?", (WEDNESDAY.isoformat(),))
    assert "short_nights" not in keys(conn)


# --- missed workouts

def test_two_missed_workouts(athlete):
    conn = athlete()
    forget_days(conn, SUNDAY, SUNDAY + timedelta(days=1))
    p = problems.missed_sessions(conn, WEDNESDAY)
    assert "2 workouts" in p.title and "Legs A (Sunday) and Push A (Monday)" in p.text and "add it" in p.text
    assert "Push A" in p.question


def test_one_missed_push_day_is_no_drama_but_a_missed_leg_day_is(athlete):
    conn = athlete()
    forget_days(conn, SUNDAY + timedelta(days=1))
    assert problems.missed_sessions(conn, WEDNESDAY) is None
    log_workout(conn, SUNDAY + timedelta(days=1), DAYS[1][1], 12)
    forget_days(conn, SUNDAY)
    assert problems.missed_sessions(conn, WEDNESDAY).title == "No leg day this week"


def test_a_missed_leg_day_thats_already_replanned_is_fine(athlete):
    conn = athlete()
    forget_days(conn, SUNDAY)
    week_plan = plan.get_week(conn, WEDNESDAY)
    week_plan.days[5] = week_plan.days[0]
    plan.save_plan(conn, week_plan)
    assert problems.missed_sessions(conn, WEDNESDAY) is None


def test_legs_on_another_day_count_as_legs(athlete):
    conn = athlete()
    forget_days(conn, SUNDAY, SUNDAY + timedelta(days=2))
    log_workout(conn, SUNDAY + timedelta(days=2), DAYS[0][1], 12)              # legs instead of Pull A
    assert problems.missed_sessions(conn, WEDNESDAY) is None                   # only Pull A is open
    forget_days(conn, SUNDAY + timedelta(days=1))
    p = problems.missed_sessions(conn, WEDNESDAY)
    assert "Push A (Monday) and Pull A (Tuesday)" in p.text and "Legs" not in p.text


def test_one_workout_makes_up_for_one_session(athlete):
    """Push on Tuesday can't stand for both Monday's push and the pull day it replaced."""
    conn = athlete()
    forget_days(conn, SUNDAY + timedelta(days=1), SUNDAY + timedelta(days=2))
    log_workout(conn, SUNDAY + timedelta(days=2), DAYS[1][1], 12)
    assert problems._not_done(conn, WEDNESDAY, plan.get_week(conn, WEDNESDAY),
                              problems.week.week_summary(conn, WEDNESDAY, WEDNESDAY)["days"]) == [2]


def test_a_new_plan_settles_the_days_before_it(athlete):
    conn = athlete()
    forget_days(conn, SUNDAY, SUNDAY + timedelta(days=1))
    saved = "UPDATE plans SET saved_at = ? WHERE week_start = ?"
    conn.execute(saved, (f"{SUNDAY + timedelta(days=2)}T08:00:00+00:00", SUNDAY.isoformat()))
    assert problems.missed_sessions(conn, WEDNESDAY) is None
    conn.execute(saved, (f"{SUNDAY}T08:00:00+00:00", SUNDAY.isoformat()))      # written before the week went wrong
    assert problems.missed_sessions(conn, WEDNESDAY) is not None


def test_skipped_with_a_reason_counts_but_isnt_called_unlogged(athlete):
    conn = athlete()
    for i in range(2):
        forget_days(conn, SUNDAY + timedelta(days=i))
        checkins.set_checkin(conn, SUNDAY + timedelta(days=i), "skipped", "sick", today=WEDNESDAY)
    assert "add it" not in problems.missed_sessions(conn, WEDNESDAY).text


def test_saturday_has_nothing_left_to_move(athlete):
    conn = athlete(SATURDAY)
    forget_days(conn, SUNDAY, SUNDAY + timedelta(days=1))
    assert problems.missed_sessions(conn, SATURDAY) is None


# --- a bad session (Wednesday's push day, seen on Thursday)

def _bad_wednesday(conn, reps=5):
    forget_days(conn, WEDNESDAY)
    log_workout(conn, WEDNESDAY, DAYS[3][1], reps)


def test_a_bad_session(athlete):
    conn = athlete(THURSDAY)
    _bad_wednesday(conn)
    p = problems.bad_session(conn, THURSDAY)
    assert p.title == "Yesterday's workout went badly" and BENCH in p.text
    assert problems.bad_session(conn, THURSDAY + timedelta(days=1)) is None          # old news


def test_one_or_two_reps_less_is_a_normal_day(athlete):
    conn = athlete(THURSDAY)
    _bad_wednesday(conn, reps=10)
    assert problems.bad_session(conn, THURSDAY) is None


def test_a_day_meant_to_be_easier_isnt_a_bad_session(athlete):
    conn = athlete(THURSDAY)
    _bad_wednesday(conn)
    set_night(conn, WEDNESDAY, 3.5)                       # the app itself said "go lighter"
    assert problems.bad_session(conn, THURSDAY) is None
    set_night(conn, WEDNESDAY)
    week_plan = plan.get_week(conn, WEDNESDAY)
    for lift in week_plan.days[3].lifts:
        lift.effort = "last_set_failure"                  # the coach planned a deload
    plan.save_plan(conn, week_plan)
    assert problems.bad_session(conn, THURSDAY) is None


def test_another_order_isnt_a_bad_session(athlete):
    """Bench after three other lifts is lower. There's nothing in the same spot to compare with."""
    conn = athlete(THURSDAY)
    forget_days(conn, WEDNESDAY)
    lifts = DAYS[3][1]
    log_workout(conn, WEDNESDAY, lifts[1:], 12)
    log_workout(conn, WEDNESDAY, lifts[:1], 6)
    assert problems.bad_session(conn, THURSDAY) is None


# --- weight, lifts, experiments

def _weigh(conn, today, now, before, days=7):
    conn.execute("DELETE FROM bodyweight")
    for i in range(days):
        bodyweight.log_weight(conn, now, today - timedelta(days=i), today=today)
        bodyweight.log_weight(conn, before, today - timedelta(days=14 + i), today=today)


@pytest.mark.parametrize("now, days, found", [
    (73.0, 7, "flat"), (72.4, 7, "down 0.6 kg"), (73.4, 7, None),
    (73.0, 3, None),                   # three weigh-ins prove nothing
])
def test_flat_weight(athlete, now, days, found):
    conn = athlete()
    _weigh(conn, WEDNESDAY, now, 73.0, days)
    p = problems.flat_weight(conn, WEDNESDAY)
    assert (found in p.text) if found else p is None


def _stall(conn, exercise):
    conn.execute("UPDATE strong_sets SET reps = 8 WHERE exercise = ? AND date >= ?",
                 (exercise, (SUNDAY - timedelta(weeks=5)).isoformat()))
    conn.commit()


def test_a_stall_shows_until_someone_works_on_it(athlete):
    conn = athlete()
    _stall(conn, INCLINE)
    assert INCLINE in problems.stalled_lift(conn, WEDNESDAY).title
    notebook.add(conn, "experiment", "4x6", WEDNESDAY, INCLINE, WEDNESDAY + timedelta(days=14))
    assert problems.stalled_lift(conn, WEDNESDAY) is None


def test_a_stalled_main_lift_comes_first(athlete):
    conn = athlete()
    for exercise in ("Lateral Raise (Dumbbell)", "Pull Up"):
        _stall(conn, exercise)
    assert "Pull Up" in problems.stalled_lift(conn, WEDNESDAY).title


def test_an_experiment_is_due_on_its_day_not_before(athlete):
    conn = athlete()
    notebook.add(conn, "experiment", "4x6", SUNDAY, INCLINE, WEDNESDAY)
    assert problems.experiment_due(conn, WEDNESDAY - timedelta(days=1)) is None
    assert "4x6" in problems.experiment_due(conn, WEDNESDAY).question


# --- one card at a time

def test_not_now_shows_the_next_problem_and_comes_back_after_a_week(athlete):
    conn = athlete()
    for ago in (1, 0):
        set_night(conn, WEDNESDAY - timedelta(days=ago), 5)
    _stall(conn, INCLINE)
    first = problems.for_today(conn, WEDNESDAY)
    assert first["key"] == "short_nights"
    problems.snooze(conn, first["key"], WEDNESDAY)
    assert problems.for_today(conn, WEDNESDAY)["key"].startswith("stalled")
    assert len(problems.find(conn, WEDNESDAY)) == 2                       # the coach still hears both
    assert problems._snoozed(conn)["short_nights"] == (WEDNESDAY + timedelta(days=6)).isoformat()


def test_the_routes(tmp_path, monkeypatch):
    monkeypatch.setenv("COACH_DB", str(tmp_path / "test.db"))
    monkeypatch.setattr(problems, "RULES", (lambda conn, today: problems.Problem("k", "Title", "Text", "Question?"),))
    with TestClient(app) as client:
        assert client.get("/api/problems").json()["problem"]["question"] == "Question?"
        assert client.post("/api/problems/snooze", json={"key": "k"}).json() == {"problem": None}
        assert client.get("/api/problems").json() == {"problem": None}
        assert client.post("/api/problems/snooze", json={"key": ""}).status_code >= 400
