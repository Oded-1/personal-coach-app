"""The Progress page with accounts: true at every stage, from nothing logged to a year of training."""

from datetime import date, datetime, timedelta

import pytest

from app import accounts, bodyweight, db, food, plan, profile, progress, tracker

TODAY = date(2026, 12, 31)               # a Thursday
BLANK = plan.Day(title="Rest")


@pytest.fixture
def conn(tmp_path, monkeypatch):
    for k, v in {"ACCOUNTS": "true", "ACCOUNTS_DIR": str(tmp_path / "beta"), "OWNER_EMAIL": "o@example.com"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("ACCOUNTS_DEV_EMAIL", raising=False)
    p = accounts.add("ruth@example.com", "Ruth")
    with accounts.as_person(p["id"]):
        c = db.connect()
        yield c
        c.close()


def join(conn, day):
    conn.execute("INSERT INTO coach_runs (kind, created_at, status, plan_status) VALUES ('first', ?, 'done', 'applied')", (f"{day}T12:00:00+00:00",))
    conn.commit()


def log(conn, day, **exercises):
    """log(conn, day, Leg_Press=[(40, 12), (40, 10)])"""
    exs = [{"name": n.replace("_", " "), "sets": [{"weight_kg": kg, "reps": r} for kg, r in sets]} for n, sets in exercises.items()]
    now = datetime(day.year, day.month, day.day, 20)
    tracker.save(conn, tracker.Workout(started_at=f"{day}T18:00:00", name="Workout", exercises=exs), now)


def plan_week(conn, day, **days):
    """plan_week(conn, day, Monday="Leg Press", Tuesday="run:Easy walk")"""
    out = []
    for name in plan.WEEKDAYS:
        what = days.get(name)
        if not what:
            out.append(BLANK)
        elif what.startswith("run:"):
            out.append(plan.Day(title=what[4:], runs=[plan.Run(title=what[4:], kind="easy", duration_min=30, heart_rate="easy", details="", blocks=[])]))
        else:
            out.append(plan.Day(title="Full body", lifts=[plan.Lift(exercise=what, sets=3, reps="10-12")]))
    plan.save_plan(conn, plan.WeekPlan(week_start=plan.week_start(day), source="coach", days=out))


def story(conn, name):
    return next(e for e in progress.exercise_stories(conn, TODAY) if e["exercise"] == name)


# --- nothing yet, and the first workout ------------------------------------------------------------------

def test_a_new_person_gets_no_claims(conn):
    o = progress.overview(conn, TODAY, has_watch=False)
    assert o["exercises"] == [] and o["runs"] == [] and o["recovery"] is None and o["food"] is None and o["first_workout"] is None
    assert o["training"] == {"weeks": [{"date": "2026-12-27", "done": 0, "planned": None}], "total": 0, "since": None, "next": None}
    assert o["weight"]["entries"] == [] and "Weigh in" in o["weight"]["words"]


def test_the_first_workout_shows_up_right_away(conn):
    log(conn, TODAY, Leg_Press=[(40, 12), (40, 10)], Plank=[(0, 1), (0, 1)])
    o = progress.overview(conn, TODAY, has_watch=False)
    assert o["first_workout"]["set_count"] == 4
    assert o["training"]["total"] == 1 and o["training"]["weeks"][-1]["done"] == 1
    press = story(conn, "Leg Press")
    assert (press["times"], press["now"], press["change"], press["new_best"]) == (1, "40 kg × 12", None, False)
    assert story(conn, "Plank")["now"] == "2 sets"


def test_the_card_for_the_first_workout_is_gone_after_the_second(conn):
    log(conn, TODAY - timedelta(days=2), Leg_Press=[(40, 12)])
    log(conn, TODAY, Leg_Press=[(40, 12)])
    assert progress.overview(conn, TODAY, has_watch=False)["first_workout"] is None


# --- "you started with X, now Y" -------------------------------------------------------------------------

@pytest.mark.parametrize("first, now, change, way", [
    ((25, 12), (37.5, 10), "+12.5 kg", "up"),
    ((30, 10), (27.5, 12), "−2.5 kg", "down"),
    ((20, 8), (20, 10), "+2 reps", "up"),
    ((20, 8), (20, 7), "−1 rep", "down"),
    ((20, 8), (20, 8), "same", "same"),
    ((-30, 8), (-20, 8), "10 kg less help", "up"),
    ((-10, 8), (-20, 8), "10 kg more help", "down"),
    ((-10, 8), (0, 5), "no more help", "up"),
    ((0, 12), (5, 8), "+5 kg", "up"),
    ((20, 15), (20, 18), "+3 reps", "up"),            # over 12 reps there's no estimated max, but there is progress
])
def test_the_change_in_plain_words(conn, first, now, change, way):
    log(conn, TODAY - timedelta(days=20), Lift=[first])
    log(conn, TODAY, Lift=[now])
    s = story(conn, "Lift")
    assert (s["change"], s["way"]) == (change, way)


def test_a_hold_counts_seconds_only_when_somebody_typed_them(conn):
    log(conn, TODAY - timedelta(days=7), Plank=[(0, 1)], Side_Plank=[(0, 20)])
    log(conn, TODAY, Plank=[(0, 1)], Side_Plank=[(0, 35)])
    assert story(conn, "Plank")["change"] is None and story(conn, "Plank")["times"] == 2
    assert (story(conn, "Side Plank")["first"], story(conn, "Side Plank")["change"]) == ("20 sec", "+15 sec")


def test_seconds_from_the_tracker(conn):
    for back, secs in ((9, None), (6, 20), (0, 35)):
        day = TODAY - timedelta(days=back)
        sets = [{"weight_kg": 0, "reps": 1, "seconds": secs}] * 2
        tracker.save(conn, tracker.Workout(started_at=f"{day}T18:00:00", name="W", exercises=[{"name": "Plank", "sets": sets}]), datetime(day.year, day.month, day.day, 20))
    s = story(conn, "Plank")
    assert (s["times"], s["first"], s["now"], s["change"], s["new_best"]) == (3, "20 sec", "35 sec", "+15 sec", True)
    h = progress.exercise_history(conn, "Plank")
    assert h["views"][0]["values"] == [None, 20, 35] and [x["sets"] for x in h["sessions"]] == ["2 sets", "20, 20 sec", "35, 35 sec"]


def test_a_few_heavy_reps_dont_beat_a_better_lighter_set(conn):
    log(conn, TODAY - timedelta(days=10), Row=[(37.5, 12)])
    log(conn, TODAY, Row=[(40, 3)])
    assert story(conn, "Row")["way"] == "up" and not story(conn, "Row")["new_best"]
    log(conn, TODAY - timedelta(days=1), Row=[(40, 12)])
    assert story(conn, "Row")["new_best"]


def test_stuck_only_after_three_weeks_of_the_same(conn):
    for back in (28, 21, 14, 7, 1):
        log(conn, TODAY - timedelta(days=back), Leg_Press=[(60, 10)])
    assert story(conn, "Leg Press")["stuck_weeks"] == 4
    log(conn, TODAY, Leg_Press=[(62.5, 10)])
    assert story(conn, "Leg Press")["stuck_weeks"] is None


def test_what_they_stopped_doing_goes_last(conn):
    for back in (80, 77, 74):
        conn.execute("INSERT INTO strong_sets (date, workout_start, workout_name, exercise, set_order, weight_kg, reps, source) VALUES (?, ?, 'W', 'Old', '1', 20, 10, 'app')",
                     (str(TODAY - timedelta(days=back)), f"{TODAY - timedelta(days=back)} 18:00:00"))
    log(conn, TODAY, New=[(20, 10)])
    assert [e["exercise"] for e in progress.exercise_stories(conn, TODAY)] == ["New", "Old"]


def test_the_start_date_from_settings_counts_here_too(conn):
    log(conn, TODAY - timedelta(days=30), Row=[(20, 10)])
    log(conn, TODAY, Row=[(30, 10)])
    progress.set_start_date(conn, TODAY - timedelta(days=5))
    assert story(conn, "Row")["times"] == 1


# --- one exercise ----------------------------------------------------------------------------------------

def test_history_has_only_views_that_say_something(conn):
    log(conn, TODAY - timedelta(days=7), Push_Up=[(0, 8), (0, 6)], Leg_Press=[(60, 8)], Pull_Up=[(-30, 8)], Plank=[(0, 1)])
    log(conn, TODAY, Push_Up=[(0, 10)], Leg_Press=[(60, 11), (50, 12)], Pull_Up=[(-20, 6)], Plank=[(0, 1), (0, 1)])

    def views(name):
        h = progress.exercise_history(conn, name)
        return h["start_with"], {v["key"]: v["values"] for v in h["views"]}
    assert views("push up") == ("reps", {"reps": [8, 10]})
    start, v = views("Leg Press")
    assert start == "reps" and v["weight"] == [60, 60] and v["reps"] == [8, 11] and len(v["max"]) == 2     # the weight never moved
    assert views("Pull Up") == ("weight", {"weight": [30, 20], "reps": [8, 6]})                            # 30, 20 kg of help
    assert views("Plank") == ("sets", {"sets": [1, 2]})
    assert progress.exercise_history(conn, "Leg Press")["sessions"][-1]["sets"] == "60 kg × 11 · 50 kg × 12"
    assert progress.exercise_history(conn, "Nope") is None


# --- workouts per week -----------------------------------------------------------------------------------

def test_days_before_they_joined_were_never_planned(conn):
    join(conn, TODAY)
    plan_week(conn, TODAY, Monday="Row", Thursday="Row", Friday="Row")
    [w] = progress.training_weeks(conn, TODAY, has_watch=False)["weeks"]
    assert (w["done"], w["planned"]) == (0, 2)                                    # Monday was before the app


def test_weeks_before_the_plan_have_no_target_and_quiet_weeks_stay_in(conn):
    join(conn, TODAY - timedelta(days=7))
    plan_week(conn, TODAY - timedelta(days=7), Monday="Row", Thursday="Row")
    log(conn, TODAY - timedelta(days=21), Row=[(20, 10)])
    log(conn, TODAY, Row=[(20, 10)])
    weeks = progress.training_weeks(conn, TODAY, has_watch=False)["weeks"]
    assert [(w["done"], w["planned"]) for w in weeks] == [(1, None), (0, None), (0, 1), (1, 2)]


def test_a_walk_isnt_missed_without_a_watch(conn):
    join(conn, TODAY - timedelta(days=4))
    plan_week(conn, TODAY, Monday="run:Easy walk", Tuesday="run:Easy run", Wednesday="Row")
    planned = lambda watch: progress.training_weeks(conn, TODAY, has_watch=watch)["weeks"][-1]["planned"]
    assert planned(False) == 1 and planned(True) == 3


def test_at_most_twelve_weeks_and_the_next_workout(conn):
    join(conn, TODAY - timedelta(days=300))
    plan_week(conn, TODAY - timedelta(days=300), Thursday="Row")
    log(conn, TODAY - timedelta(days=300), Row=[(20, 10)])
    t = progress.training_weeks(conn, TODAY, has_watch=False)
    assert len(t["weeks"]) == 12 and t["next"] == {"date": "2026-12-31", "title": "Full body"}
    log(conn, TODAY, Row=[(20, 10)])
    assert progress.training_weeks(conn, TODAY, has_watch=False)["next"]["date"] == "2027-01-07"


# --- weight, by goal -------------------------------------------------------------------------------------

def person(**changes):
    return profile.Profile(**{"height_cm": 165, "birth_date": "1980-01-01", "birth_year": None, "gain_min_kg_week": 0, "gain_max_kg_week": 0, **changes})


LOSING = {"goal_kind": "fat_loss", "gain_min_kg_week": -0.6, "gain_max_kg_week": -0.3}
GROWING = {"goal_kind": "muscle", "gain_min_kg_week": 0.1, "gain_max_kg_week": 0.3}


@pytest.mark.parametrize("who, change, kg, expect", [
    (LOSING, -0.4, 80, "fits your plan"), (LOSING, 0.5, 80, "One week says little"), (LOSING, -1.2, 80, "faster than planned"),
    (GROWING, 0.2, 65, "fits your plan"), (GROWING, -0.3, 65, "a bit more food"), (GROWING, 0.8, 65, "faster than planned"),
    ({}, 0.5, 65, "look at the weeks"), (LOSING, -0.4, 48, "light for your height"), ({}, -0.4, 48, "light for your height"),
])
def test_weight_words_fit_the_goal(who, change, kg, expect):
    assert expect in progress.weight_words(person(**who), change, kg, TODAY)


@pytest.mark.parametrize("change", [-1.5, -0.4, 0, 0.6])
def test_nobody_losing_hears_eat_more_for_going_up_and_teens_get_no_targets(change):
    if change >= 0:
        assert "food" not in progress.weight_words(person(**LOSING), change, 80, TODAY)
    for who in ({**LOSING, "birth_date": "2012-01-01"}, {**GROWING, "health": ["pregnant"]}):
        words = progress.weight_words(person(**who), change, 70, TODAY)
        assert "plan" not in words and "food" not in words and "Eat" not in words


def test_no_verdict_from_one_weigh_in_a_week(conn):
    profile.save(conn, GROWING)
    for back in (8, 0):
        bodyweight.log_weight(conn, 60 + back, TODAY - timedelta(days=back), TODAY)
    assert "average says a lot" in progress.overview(conn, TODAY, False)["weight"]["words"]


def test_long_term_weight_needs_a_month(conn):
    for back in range(30, -1, -1):
        bodyweight.log_weight(conn, 60 if back > 15 else 61, TODAY - timedelta(days=back), TODAY)
    assert progress.overview(conn, TODAY, False)["weight"]["long_term"] == {"from_kg": 60, "to_kg": 61, "since": "2026-12-01"}


# --- food and the routes ---------------------------------------------------------------------------------

def test_food_only_for_people_who_track_it(conn):
    food.create_entries(conn, [{"name": "Rice", "grams": 100, "kcal": 130, "protein": 3, "carbs": 28, "fat": 0, "meal": "lunch",
                                "date": str(TODAY - timedelta(days=1)), "source": "quick"}], today=TODAY)
    assert progress.overview(conn, TODAY, False)["food"]["days_logged"] == 1
    profile.save(conn, {"track_food": False})
    assert progress.overview(conn, TODAY, False)["food"] is None


def test_routes_and_the_page(conn, monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    monkeypatch.setenv("ACCOUNTS_DEV_EMAIL", "ruth@example.com")
    profile.save(conn, {"setup_done": True})
    client = TestClient(app, base_url="http://127.0.0.1")
    assert client.get("/api/progress/overview").json()["exercises"] == []
    assert client.get("/api/progress/history", params={"exercise": "Nope"}).status_code == 404
    assert "progress.css" in client.get("/progress").text
