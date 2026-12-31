"""Tests for lift progress (app/progress.py) and the week summary (app/week.py)."""

from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import db, progress, week
from app.main import app

TODAY = date(2026, 11, 29)   # a Sunday


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "test.db")
    yield c
    c.close()


def add_set(conn, day, exercise, weight, reps, order="1", time="18:00:00"):
    conn.execute(
        "INSERT INTO strong_sets (workout_start, date, workout_name, exercise, set_order, weight_kg, reps, rpe) "
        "VALUES (?, ?, 'W', ?, ?, ?, ?, NULL)", (f"{day} {time}", day, exercise, order, weight, reps))
    conn.commit()


# --- best_sets -------------------------------------------------------------------------------

def test_best_set_per_session_uses_est_1rm(conn):
    add_set(conn, "2026-11-01", "Bench", 80, 8)      # best of the session
    add_set(conn, "2026-11-01", "Bench", 85, 3)
    add_set(conn, "2026-11-01", "Bench", 40, 10, order="W")   # warm-up: ignored
    s = progress.best_sets(conn, "Bench")
    assert len(s) == 1
    assert (s[0]["weight_kg"], s[0]["reps"]) == (80, 8)


def test_bodyweight_sets_are_skipped(conn):
    add_set(conn, "2026-11-01", "Pull Up", 0, 10)
    assert progress.best_sets(conn, "Pull Up") == []


def test_sessions_come_oldest_first(conn):
    add_set(conn, "2026-11-08", "Bench", 82.5, 6)
    add_set(conn, "2026-11-01", "Bench", 80, 6)
    assert [s["date"] for s in progress.best_sets(conn, "Bench")] == ["2026-11-01", "2026-11-08"]


# --- stalled_lifts ------------------------------------------------------------------------------

def test_lift_with_no_new_best_for_3_weeks_is_stalled(conn):
    add_set(conn, "2026-11-01", "Bench", 90, 3)      # best
    add_set(conn, "2026-11-12", "Bench", 85, 3)
    add_set(conn, "2026-11-25", "Bench", 85, 3)
    stalled = progress.stalled_lifts(conn, TODAY)
    assert [s["exercise"] for s in stalled] == ["Bench"]
    assert stalled[0]["days_since_best"] == 28


def test_lift_with_a_recent_best_is_not_stalled(conn):
    add_set(conn, "2026-11-01", "Bench", 80, 6)
    add_set(conn, "2026-11-12", "Bench", 80, 7)
    add_set(conn, "2026-11-25", "Bench", 82.5, 7)    # new best 4 days ago
    assert progress.stalled_lifts(conn, TODAY) == []


def test_more_reps_at_the_same_top_weight_is_progress(conn):
    # 50x8,6,5 → 50x8,8,7: same best set, but that's double progression working
    for day, reps in (("2026-11-01", (8, 6, 5)), ("2026-11-12", (8, 6, 5)), ("2026-11-25", (8, 8, 7))):
        for i, r in enumerate(reps, 1):
            add_set(conn, day, "Curl", 50, r, order=str(i))
    assert progress.stalled_lifts(conn, TODAY) == []


def test_repeating_the_same_session_is_stalled(conn):
    for day in ("2026-11-01", "2026-11-12", "2026-11-25"):
        for i, r in enumerate((8, 6, 5), 1):
            add_set(conn, day, "Curl", 50, r, order=str(i))
    assert [s["days_since_best"] for s in progress.stalled_lifts(conn, TODAY)] == [28]


def test_lifts_you_stopped_doing_are_not_listed(conn):
    for d in ("2026-10-01", "2026-10-08", "2026-10-15"):
        add_set(conn, d, "Old Lift", 50, 8)
    assert progress.stalled_lifts(conn, TODAY) == []


def test_too_few_sessions_to_judge(conn):
    add_set(conn, "2026-11-01", "Bench", 90, 3)
    add_set(conn, "2026-11-25", "Bench", 85, 3)
    assert progress.stalled_lifts(conn, TODAY) == []


# --- week summary -------------------------------------------------------------------------------

def test_week_summary_marks_done_missed_and_upcoming(conn):
    # Seed plan: Sun Legs A, Mon Push A, Tue Pull A + easy run, Wed Push B + tempo, Thu Pull B, Fri Legs B, Sat rest
    add_set(conn, "2026-11-29", "Leg Press", 70, 10)           # Sunday done
    conn.execute("INSERT INTO garmin_activities (activity_id, date, start_local, type_key, distance_m, "
                 "duration_s, avg_speed_mps, avg_hr, raw, synced_at) VALUES (1, '2026-12-01', '2026-12-01 07:00', "
                 "'running', 5000, 1800, 2.78, 140, '{}', 'x')")
    conn.commit()
    s = week.week_summary(conn, date(2026, 12, 2), date(2026, 12, 2))   # viewed on Wednesday
    status = {d["weekday"]: d["status"] for d in s["days"]}
    assert status["Sunday"] == "done"
    assert status["Monday"] == "missed"
    assert status["Tuesday"] == "missed"           # ran, but the planned lift wasn't logged
    assert status["Wednesday"] == "today"
    assert status["Thursday"] == "upcoming"
    assert status["Saturday"] == "rest"
    assert s["lifts"] == {"done": 1, "planned": 6}
    assert s["runs"] == {"done": 1, "planned": 2}
    assert s["days"][2]["runs"][0]["pace"] == "6:00"


def test_missed_days_after_the_last_strong_upload_are_flagged(conn):
    add_set(conn, "2026-11-29", "Leg Press", 70, 10)
    s = week.week_summary(conn, date(2026, 12, 2), date(2026, 12, 2))
    assert s["maybe_not_uploaded"] is True         # Mon/Tue missed, but Strong ends Sunday


def test_a_different_workout_on_a_planned_day_is_swapped_not_done(conn):
    # Bug the coach spotted: bench + fly on a Legs A day counted as "Legs A done".
    add_set(conn, "2026-11-29", "Bench Press (Barbell)", 80, 6)      # Sunday = Legs A
    add_set(conn, "2026-11-29", "Chest Fly", 60, 12)
    s = week.week_summary(conn, date(2026, 11, 30), date(2026, 11, 30))
    sunday = s["days"][0]
    assert sunday["status"] == "swapped"
    assert sunday["lifted"]["exercise_names"] == ["Bench Press (Barbell)", "Chest Fly"]
    assert s["lifts"]["done"] == 0                     # legs were not trained


def test_one_matching_exercise_counts_as_the_planned_session(conn):
    add_set(conn, "2026-11-29", "Leg Press", 70, 10)
    add_set(conn, "2026-11-29", "Hip Abductor (Machine)", 50, 15)   # extra, not in plan
    s = week.week_summary(conn, date(2026, 11, 30), date(2026, 11, 30))
    assert s["days"][0]["status"] == "done"
    assert s["lifts"]["done"] == 1


def test_viewing_last_week_marks_its_past_days_missed_not_upcoming(conn):
    # Bug found in the browser: the week being viewed was also used as "today",
    # so last week's empty days showed as upcoming instead of missed.
    s = week.week_summary(conn, date(2026, 11, 22), today=date(2026, 11, 29))
    assert {d["status"] for d in s["days"] if d["title"] != "Rest"} == {"missed"}


def test_pace_format():
    assert week.pace(2.78) == "6:00"
    assert week.pace(None) is None


# --- routes ---------------------------------------------------------------------------------------

@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("COACH_DB", str(tmp_path / "test.db"))
    return TestClient(app)


def test_new_routes_answer(client):
    for path in ("/api/readiness", "/api/week-summary", "/api/recovery", "/api/progress/exercises",
                 "/api/progress/stalled", "/api/progress/lift?exercise=Bench", "/progress"):
        assert client.get(path).status_code == 200, path


def test_week_route_says_what_you_actually_lifted(client):
    from app import db
    c = db.connect()
    add_set(c, "2026-11-01", "Leg Press", 60, 10)
    add_set(c, "2026-11-29", "Leg Press", 70, 10)
    c.commit()
    c.close()
    days = client.get("/api/week-summary?day=2026-11-29").json()["days"]
    sunday = days[0]["workout"]
    assert sunday["set_count"] == 1 and sunday["exercises"][0]["exercise"] == "Leg Press"
    assert "70" in sunday["exercises"][0]["sets"][0]
    assert sunday["prs"]                                  # beat the 60 kg session
    assert not days[1].get("workout")                     # nothing on Monday


def test_readiness_route_with_no_data_is_unknown_or_rest_day(client):
    assert client.get("/api/readiness").json()["call"] in ("unknown", "rest_day")


# --- progress start date (Settings → "Progress counts from") ---------------------------------------

def test_start_date_hides_older_sets_everywhere(conn):
    add_set(conn, "2026-10-01", "Bench", 100, 5)     # old: before the start date
    add_set(conn, "2026-10-01", "Old Lift", 50, 8)
    add_set(conn, "2026-11-08", "Bench", 80, 6)
    add_set(conn, "2026-11-15", "Bench", 82.5, 6)
    progress.set_start_date(conn, date(2026, 11, 1))
    assert [s["date"] for s in progress.best_sets(conn, "Bench")] == ["2026-11-08", "2026-11-15"]
    assert [e["exercise"] for e in progress.exercises(conn)] == ["Bench"]
    # The old 100 kg × 5 doesn't count, so 82.5 kg beats 80 kg: a PR.
    assert [p["date"] for p in progress.personal_records(conn, date(2026, 11, 1), TODAY)] == ["2026-11-15"]


def test_a_since_later_than_the_start_date_still_wins(conn):
    add_set(conn, "2026-11-02", "Bench", 80, 6)
    add_set(conn, "2026-11-20", "Bench", 80, 6)
    progress.set_start_date(conn, date(2026, 11, 1))
    assert [s["date"] for s in progress.best_sets(conn, "Bench", date(2026, 11, 10))] == ["2026-11-20"]


def test_no_start_date_means_all_history(conn):
    add_set(conn, "2025-01-01", "Bench", 80, 6)
    progress.set_start_date(conn, date(2026, 11, 1))
    progress.set_start_date(conn, None)
    assert progress.start_date(conn) is None
    assert len(progress.best_sets(conn, "Bench")) == 1


def test_start_date_route(tmp_path, monkeypatch):
    monkeypatch.setenv("COACH_DB", str(tmp_path / "test.db"))
    with TestClient(app) as client:
        r = client.post("/api/progress/start", json={"start": "2026-11-01"})
        assert r.status_code == 200 and r.json() == {"progress_from": "2026-11-01"}
        assert client.get("/api/strong").json()["progress_from"] == "2026-11-01"
        assert client.post("/api/progress/start", json={"start": "2999-01-01"}).status_code == 400
        assert client.post("/api/progress/start", json={"start": None}).json() == {"progress_from": None}


# --- exercise order -------------------------------------------------------------------------------

BENCH, INCLINE, CURL = "Bench Press (Barbell)", "Incline Bench Press (Dumbbell)", "Bicep Curl (Cable)"


def test_only_lifts_for_the_same_muscles_count_as_before(conn):
    add_set(conn, "2026-11-01", CURL, 30, 10)        # pull: doesn't tire the bench
    add_set(conn, "2026-11-01", BENCH, 80, 8)
    add_set(conn, "2026-11-01", INCLINE, 30, 8)
    assert progress.best_sets(conn, BENCH)[0]["spot"] == "first"
    incline = progress.best_sets(conn, INCLINE)[0]
    assert (incline["spot"], incline["lifts_before"]) == ("later", 1)


def test_a_best_for_its_spot_is_a_pr_of_its_own(conn):
    add_set(conn, "2026-11-01", BENCH, 90, 5)                                  # done first
    for day, reps in (("2026-11-08", 5), ("2026-11-15", 7)):                   # done after incline
        add_set(conn, day, INCLINE, 30, 8)
        add_set(conn, day, BENCH, 80, reps)
    prs = [p for p in progress.personal_records(conn, date(2026, 11, 1)) if p["exercise"] == BENCH]
    assert [(p["date"], p["kind"], p["previous_set"]) for p in prs] == [("2026-11-15", "spot", "80 kg × 5")]


def test_moving_a_lift_to_the_front_is_flagged(conn):
    add_set(conn, "2026-11-01", BENCH, 80, 8)
    add_set(conn, "2026-11-01", INCLINE, 30, 8)
    add_set(conn, "2026-11-08", INCLINE, 34, 8)                                # first this time
    pr = progress.personal_records(conn, date(2026, 11, 1))[0]
    assert (pr["kind"], pr["order_changed"]) == ("best", True)


def test_a_lift_moved_later_is_not_stalled_by_its_old_numbers(conn):
    add_set(conn, "2026-11-01", BENCH, 90, 5)                                  # best, done first
    for day, reps in (("2026-11-12", 5), ("2026-11-19", 6), ("2026-11-25", 7)):
        add_set(conn, day, INCLINE, 30, 8)
        add_set(conn, day, BENCH, 80, reps)                                    # weaker, but climbing
    assert BENCH not in [s["exercise"] for s in progress.stalled_lifts(conn, TODAY)]
