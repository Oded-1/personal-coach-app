"""What's new with accounts: the setup, the Gemini coach, tracking a workout, and the watches."""

import json
from datetime import date, datetime, timedelta

import httpx
import pytest

from app import accounts, apple_health, bodyweight, coach, db, devices, exercises, fitbit, food, gemini_coach, plan, problems, profile, readiness, strong, tracker, week

TODAY = date(2026, 12, 31)
ANSWERS = {"sex": "female", "birth_date": "1974-05-02", "height_cm": 163, "weight_kg": 70, "goal_kind": "health", "experience": "new",
           "days_per_week": 3, "session_minutes": 40, "equipment": "gym", "activity": "sitting", "tone": "gentle"}


@pytest.fixture(autouse=True)
def beta(tmp_path, monkeypatch):
    for k in ("ACCOUNTS_DEV_EMAIL", "COACH_GEMINI_MODEL", "COACH_GEMINI_THINKING", "GEMINI_PAID"):
        monkeypatch.delenv(k, raising=False)
    for k, v in {"ACCOUNTS": "true", "ACCOUNTS_DIR": str(tmp_path / "beta"), "OWNER_EMAIL": "o@example.com", "GEMINI_API_KEY": "k",
                 "PUBLIC_URL": "https://beta.example.com", "GOOGLE_HEALTH_CLIENT_ID": "id", "GOOGLE_HEALTH_CLIENT_SECRET": "sec"}.items():
        monkeypatch.setenv(k, v)


@pytest.fixture
def conn():
    p = accounts.add("ruth@example.com", "Ruth")
    with accounts.as_person(p["id"]):
        c = db.connect()
        yield c
        c.close()


@pytest.fixture
def client_for(monkeypatch):
    from fastapi.testclient import TestClient
    from app import main

    def make(name):
        email = f"{name}@example.com"
        accounts.by_email(email) or accounts.add(email, name.title())
        monkeypatch.delenv("PUBLIC_URL", raising=False)
        monkeypatch.setenv("ACCOUNTS_DEV_EMAIL", email)
        return TestClient(main.app)
    return make


# --- the setup ----------------------------------------------------------------------------------------

def test_finishing_the_setup_saves_everything(conn):
    p = profile.finish_setup(conn, ANSWERS, TODAY)
    assert p.setup_done and p.goal_kind == "health"
    assert conn.execute("SELECT weight_kg FROM bodyweight").fetchone()[0] == 70
    assert 1500 <= food.targets(conn)["kcal"] <= 2100
    told = profile.for_coach(conn, TODAY)
    assert told["name"] == "Ruth" and told["age"] == 52 and "birth_date" not in told


@pytest.mark.parametrize("change", [{"birth_date": "2015-01-01"}, {"birth_date": "2026-12-31"}, {"birth_date": "x"}, {"rest_days": ["Someday"]},
                                    {"rest_days": ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday"]}, {"weight_kg": 7}, {"weight_kg": None},
                                    {"height_cm": None}, {"goal_kind": "abs"}, {"days_per_week": 9}, {"activity": "flying"}, {"kcal": 300}])
def test_a_wrong_answer_saves_nothing(conn, change):
    with pytest.raises((profile.ProfileError, food.FoodError)):
        profile.finish_setup(conn, {**ANSWERS, **change}, TODAY)
    assert not profile.get(conn).setup_done
    assert conn.execute("SELECT COUNT(*) FROM bodyweight").fetchone()[0] == 0


def test_the_suggestion_is_careful():
    thin = profile.suggest("female", 30, 170, 50, "fat_loss")
    assert thin["gain_min_kg_week"] > -0.3 and "doctor" in thin["note"]
    small = profile.suggest("female", 80, 150, 45, "health", 1)
    assert small["kcal"] >= 1400
    heavy, normal = profile.suggest("male", 40, 175, 130, "fat_loss"), profile.suggest("male", 40, 175, 76, "fat_loss")
    assert heavy["protein"] - normal["protein"] <= 5


def test_any_birthday_gets_a_clear_answer_and_never_a_crash(client_for):
    ask = {k: ANSWERS[k] for k in ("sex", "height_cm", "weight_kg", "goal_kind", "days_per_week", "activity")}
    today = date.today()
    for born in (today, today - timedelta(days=11 * 365), today + timedelta(days=400), date(1900, 1, 1)):     # today: this used to crash
        r = client_for("ruth").post("/api/setup/suggest", json={**ask, "birth_date": born.isoformat()})
        assert r.status_code == 400 and "date of birth" in r.json()["error"]
    assert client_for("ruth").post("/api/setup/suggest", json={**ask, "birth_date": f"{today.year - 14}-01-01"}).status_code == 200


def test_the_minimum_age_can_be_changed(monkeypatch):
    assert profile.check_age(date(2014, 12, 31), TODAY) == 12                  # turns 12 today
    with pytest.raises(profile.ProfileError, match="at least 12"):
        profile.check_age(date(2015, 1, 1), TODAY)
    monkeypatch.setenv("MIN_AGE", "18")
    with pytest.raises(profile.ProfileError, match="at least 18"):
        profile.check_age(date(2010, 1, 1), TODAY)


@pytest.mark.parametrize("sex", ["female", "male", None])
def test_nobody_who_is_growing_gets_a_diet(conn, sex):
    s = profile.suggest(sex, 14, 162, 70, "fat_loss")
    assert s["kcal"] == s["maintenance_kcal"] and s["gain_min_kg_week"] > -0.2 and "growing" in s["note"]
    teen = {**ANSWERS, "sex": sex, "birth_date": "2012-05-02", "goal_kind": "fat_loss"}
    with pytest.raises(profile.ProfileError, match="too little"):
        profile.finish_setup(conn, {**teen, "kcal": 1200}, TODAY)
    profile.finish_setup(conn, teen, TODAY)
    with pytest.raises(profile.ProfileError, match="too little"):
        profile.check_food_target(conn, 1200, TODAY)
    profile.check_food_target(conn, s["kcal"], TODAY)


def test_an_adult_can_still_pick_their_own_calories(conn):
    profile.finish_setup(conn, {**ANSWERS, "kcal": 1300}, TODAY)
    profile.check_food_target(conn, 1200, TODAY)


def test_rest_days_are_a_wish(conn):
    profile.finish_setup(conn, {**ANSWERS, "rest_days": ["Friday", "Saturday"]}, TODAY)
    p = profile.get(conn)
    assert profile.for_coach(conn, TODAY)["preferred_rest_days"] == ["Friday", "Saturday"]
    wp = lambda *d: plan.WeekPlan(week_start=date(2026, 12, 27), source="coach", days=answer_with(d)["updated_week_plan"]["days"])
    assert coach.check_for_person(wp("Sunday", "Tuesday"), p) == []
    assert "Saturday" in coach.check_for_person(wp("Sunday", "Saturday"), p)[0]


def test_a_profile_from_before_keeps_its_rest_day(conn):
    db.kv_set(conn, profile.KEY, json.dumps({"rest_day": "Friday", "adult": True, "setup_done": True}))
    assert profile.get(conn).rest_days == ["Friday"]


# --- the coach ------------------------------------------------------------------------------------------------

def day(name, lifts=(), runs=()):
    return {"weekday": name, "title": "T", "focus": "f", "lifts": list(lifts), "runs": list(runs), "notes": ""}


LIFT = {"exercise": "Leg Press", "sets": 3, "reps": "8-12", "weight_kg": None, "effort": "last_set_failure", "notes": ""}


def answer_with(training_days):
    days = [day(d, [LIFT] if d in training_days else []) for d in plan.WEEKDAYS]
    return {"answer": "Welcome", "plan_changes": [], "plan_week": "this_week", "notebook": [],
            "updated_week_plan": {"days": days, "notes": []}}


def run_first(conn, answer):
    assert coach._lock.acquire(blocking=False)
    conn.execute("INSERT INTO coach_runs (kind, status, created_at) VALUES ('first', 'running', ?)", (db.now_iso(),))
    conn.commit()
    rid = conn.execute("SELECT MAX(id) FROM coach_runs").fetchone()[0]
    coach._execute(rid, "first", None, TODAY, lambda *a: answer)
    return coach.get_run(conn, rid, TODAY)


def test_changing_the_first_plan_starts_from_the_one_they_saw(conn, monkeypatch):
    profile.finish_setup(conn, ANSWERS, TODAY)
    before = run_first(conn, answer_with(["Monday", "Wednesday"]))
    seen = {}

    def runner(task, snapshot, schema, timeout):
        seen.update(snapshot, task=task)
        return {**answer_with(["Sunday", "Wednesday"]), "plan_changes": [{"change": "Monday moved to Sunday", "why": "You asked"}]}
    monkeypatch.setattr(accounts, "background", lambda fn, *args: fn(*args))
    after = coach.get_run(conn, coach.start("first", "Sunday instead of Monday", TODAY, runner), TODAY)
    assert seen["question"] == "Sunday instead of Monday" and "snapshot.question" in seen["task"]
    assert [d["weekday"] for d in seen["plan_waiting_for_apply"]["plan"]["days"] if d["lifts"]] == ["Monday", "Wednesday"]
    assert after["question"] and after["response"]["plan_changes"]
    coach.apply_plan(conn, after["id"], TODAY)
    assert coach.get_run(conn, before["id"], TODAY)["plan_status"] == "dismissed"


def test_first_plan_is_used_this_week_and_next(conn):
    profile.finish_setup(conn, ANSWERS, TODAY)
    run = run_first(conn, answer_with(["Monday", "Wednesday", "Friday"]))
    assert run["status"] == "done", run["error"]
    coach.apply_plan(conn, run["id"], TODAY)
    def days(d):
        return [i for i, x in enumerate(plan.get_week(conn, d).days) if x.lifts]
    assert days(TODAY) == [5]                                   # it's Thursday: only Friday is left this week
    assert days(TODAY + timedelta(days=7)) == [1, 3, 5]


def test_no_training_before_a_doctor_said_yes(conn):
    profile.finish_setup(conn, {**ANSWERS, "health": ["heart"]}, TODAY)
    run = run_first(conn, answer_with(["Monday"]))
    assert run["status"] == "error" and "doctor" in run["error"]
    profile.save(conn, {"doctor_ok": True})
    assert run_first(conn, answer_with(["Monday"]))["status"] == "done"


def gemini(monkeypatch, handler):
    monkeypatch.setattr(gemini_coach, "_client", lambda: httpx.Client(transport=httpx.MockTransport(handler)))


def test_gemini_gets_the_key_in_a_header_and_the_answer_comes_back(conn, monkeypatch):
    seen = {}

    def handler(req):
        seen.update(url=str(req.url), key=req.headers["x-goog-api-key"], body=json.loads(req.content))
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "hm", "thought": True}, {"text": '{"answer": "hi"}'}]}}],
                                         "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 5}})
    gemini(monkeypatch, handler)
    out = gemini_coach.run("rules", "task", {"review": {"kind": "ask"}}, coach.json_schema(coach.AskOut), 5)
    assert out == {"answer": "hi"} and seen["key"] == "k" and "key=" not in seen["url"]
    assert "title" not in json.dumps(list(seen["body"]["generationConfig"]["responseJsonSchema"]))
    assert conn.execute("SELECT cost_usd FROM ai_usage").fetchone()[0] > 0


@pytest.mark.parametrize("status,words", [(429, "too many"), (503, "busy"), (400, "isn't working"), (200, "didn't make sense")])
def test_gemini_trouble_is_explained(conn, monkeypatch, status, words):
    gemini(monkeypatch, lambda req: httpx.Response(status, json={}))
    with pytest.raises(coach.CoachError, match=words):
        gemini_coach.run("r", "t", {}, {}, 5)


# --- the rules without AI ------------------------------------------------------------------------------------------

def weigh(conn, first, second):
    """A week of weigh-ins now, and a week of them two weeks ago."""
    for i in range(7):
        bodyweight.log_weight(conn, second, TODAY - timedelta(days=i), TODAY)
        bodyweight.log_weight(conn, first, TODAY - timedelta(days=14 + i), TODAY)


@pytest.mark.parametrize("goal,first,second,key", [
    ((-0.6, -0.3), 80, 80, "flat_weight"), ((-0.6, -0.3), 80, 79, None), ((-0.6, -0.3), 80, 77, "fast_loss"),
    ((0.1, 0.3), 80, 80, "flat_weight"), ((0.1, 0.3), 80, 81, None), ((-0.1, 0.1), 80, 80, None)])
def test_weight_is_judged_by_your_own_goal(conn, goal, first, second, key):
    profile.save(conn, {"gain_min_kg_week": goal[0], "gain_max_kg_week": goal[1]})
    weigh(conn, first, second)
    p = problems.flat_weight(conn, TODAY)
    assert (p.key if p else None) == key


def test_no_watch_is_not_a_problem(conn):
    r = readiness.today_readiness(conn, TODAY, rest_day=False)
    assert r["no_watch"] and "Garmin" not in json.dumps(r)
    assert not any("sleep" in w for w in devices.freshness(conn, TODAY)["warnings"])


# --- tracking a workout ----------------------------------------------------------------------------------------------------

def workout(**kw):
    return tracker.Workout(**{"started_at": "2026-12-31T18:00:00", "name": "Full body", "exercises": [
        {"name": "Leg Press", "sets": [{"weight_kg": 40, "reps": 10}, {"weight_kg": 40, "reps": 9}]}, {"name": "Plank", "sets": []}], **kw})


NOW = datetime(2026, 12, 31, 19)


def test_a_tracked_workout_shows_up_everywhere(conn):
    r = tracker.save(conn, workout(), NOW)
    assert (r["sets"], r["exercises"], r["volume_kg"]) == (2, 1, 760)
    assert tracker.last_sets(conn, "leg press") == [{"weight_kg": 40, "reps": 10}, {"weight_kg": 40, "reps": 9}]
    tracker.save(conn, workout(), NOW)                       # sent twice: still one workout
    assert conn.execute("SELECT COUNT(*) FROM strong_sets").fetchone()[0] == 2
    assert tracker.tracked(conn, TODAY)[0]["exercises"][0]["name"] == "Leg Press"
    assert tracker.delete(conn, "2026-12-31 18:00:00") and not tracker.tracked(conn, TODAY)


def test_a_strong_import_leaves_tracked_workouts_alone(conn, tmp_path):
    tracker.save(conn, workout(), NOW)
    csv = ("Date,Workout Name,Duration,Exercise Name,Set Order,Weight,Reps,Distance,Seconds,RPE\n"
           "2026-12-30 18:00:00,Push,1h,Bench Press (Barbell),1,50,8,0,0,\n")
    f = tmp_path / "s.csv"
    f.write_text(csv)
    strong.import_csv_file(conn, f)
    assert {r[0] for r in conn.execute("SELECT source FROM strong_sets")} == {"app", "strong"}


@pytest.mark.parametrize("kw", [{"started_at": "2020-01-01T10:00:00"}, {"started_at": "2027-02-01T10:00:00"}, {"exercises": []}])
def test_nonsense_workouts_are_refused(conn, kw):
    with pytest.raises(tracker.TrackError):
        tracker.save(conn, workout(**kw), NOW)


def test_swaps_work_the_same_muscles():
    assert "Goblet Squat (Dumbbell)" in exercises.alternatives("Leg Press")
    assert "Leg Press" not in exercises.alternatives("Leg Press")
    assert exercises.alternatives("Seated Leg Press", "none") and all(exercises.PLACE[n.lower()] == "none" for n in exercises.alternatives("Leg Press", "none"))
    assert exercises.alternatives("Something odd") == []
    names = [n for items in exercises.LIST.values() for n, _ in items]
    assert len(names) == len({n.lower() for n in names})


def test_the_planned_workout_counts_even_with_everything_swapped(conn):
    profile.finish_setup(conn, ANSWERS, TODAY)
    days = answer_with(["Thursday"])
    days["updated_week_plan"]["days"][4]["title"] = "Full body C"
    coach.apply_plan(conn, run_first(conn, days)["id"], TODAY)
    swapped = [{"name": "Odd Machine", "sets": [{"weight_kg": 8, "reps": 10}]}]
    tracker.save(conn, workout(name="Workout", exercises=swapped), NOW)
    assert week.week_summary(conn, TODAY, TODAY)["lifts"]["done"] == 0        # something else
    tracker.save(conn, workout(name="Full body C", exercises=swapped), NOW)
    assert week.week_summary(conn, TODAY, TODAY)["lifts"]["done"] == 1


# --- Fitbit ---------------------------------------------------------------------------------------------------------------------

def google(req):
    path = req.url.path
    if path == "/token":
        return httpx.Response(200, json={"access_token": "at", "refresh_token": "rt", "expires_in": 3600, "scope": " ".join(fitbit.SCOPES)})
    if path.endswith("/identity"):
        return httpx.Response(200, json={})
    if "steps" in path:
        return httpx.Response(200, json={"rollupDataPoints": [{"civilStartTime": {"date": {"year": 2026, "month": 12, "day": 30}}, "steps": {"countSum": "8123"}}]})
    points = {
        "sleep": [{"sleep": {"interval": {"startTime": "2026-12-30T21:30:00Z", "startUtcOffset": "7200s", "endTime": "2026-12-31T05:00:00Z", "endUtcOffset": "7200s"},
                             "summary": {"minutesAsleep": "420"}, "stages": [{"type": "DEEP", "startTime": "2026-12-30T22:00:00Z", "endTime": "2026-12-30T23:00:00Z"}]}},
                  {"sleep": {"interval": {"startTime": "2026-12-31T11:00:00Z", "endTime": "2026-12-31T11:30:00Z"}, "summary": {"minutesAsleep": "30"}, "metadata": {"nap": True}}}],
        "exercise": [{"name": "users/1/x/abc", "exercise": {"exerciseType": "RUNNING", "displayName": "Run", "activeDuration": "1800s", "interval": {
            "startTime": "2026-12-30T22:30:00Z", "startUtcOffset": "7200s", "endTime": "2026-12-30T23:00:00Z", "endUtcOffset": "7200s"},
            "metricsSummary": {"distanceMillimeters": 5000000, "averageHeartRateBeatsPerMinute": "140"}}}],
        "daily-heart-rate-variability": [{"dailyHeartRateVariability": {"date": {"year": 2026, "month": 12, "day": 31}, "averageHeartRateVariabilityMilliseconds": 41.6}}],
        "daily-resting-heart-rate": [{"dailyRestingHeartRate": {"date": {"year": 2026, "month": 12, "day": 31}, "beatsPerMinute": "58"}}],
    }[path.split("/dataTypes/")[1].split("/")[0]]
    return httpx.Response(200, json={"dataPoints": points})


def test_fitbit_connects_and_fills_the_same_tables(conn):
    http = httpx.Client(transport=httpx.MockTransport(google))
    url = httpx.URL(fitbit.connect_url(conn))
    assert url.params["redirect_uri"] == "https://beta.example.com/connect/fitbit/callback" and url.params["code_challenge_method"] == "S256"
    with pytest.raises(fitbit.FitbitError):
        fitbit.finish(conn, "code", "somebody-elses-state", http)
    with pytest.raises(fitbit.FitbitError):
        fitbit.finish(conn, "code", url.params["state"], http)                # used up by the wrong try
    fitbit.finish(conn, "code", httpx.URL(fitbit.connect_url(conn)).params["state"], http)
    assert fitbit.connected(conn)
    for _ in range(2):                                                          # twice: no duplicates
        fitbit.sync(conn, TODAY, http)
    night = conn.execute("SELECT * FROM garmin_sleep").fetchall()
    assert [(n["date"], n["sleep_s"], n["deep_s"]) for n in night] == [("2026-12-31", 25200, 3600)]
    run = conn.execute("SELECT * FROM garmin_activities").fetchall()
    assert [(r["date"], r["type_key"], r["distance_m"], r["avg_hr"]) for r in run] == [("2026-12-31", "running", 5000, 140)]   # half past midnight here
    assert conn.execute("SELECT last_night_avg FROM garmin_hrv").fetchone()[0] == 42
    assert dict(conn.execute("SELECT date, steps FROM garmin_daily WHERE steps IS NOT NULL").fetchall()) == {"2026-12-30": 8123}


def test_fitbit_needs_all_the_boxes(conn):
    def some(req):
        return httpx.Response(200, json={"access_token": "a", "refresh_token": "r", "scope": fitbit.SCOPES[0]}) if req.url.path == "/token" else google(req)
    state = httpx.URL(fitbit.connect_url(conn)).params["state"]
    with pytest.raises(fitbit.FitbitError, match="boxes"):
        fitbit.finish(conn, "code", state, httpx.Client(transport=httpx.MockTransport(some)))
    assert not fitbit.connected(conn)


# --- Apple Watch --------------------------------------------------------------------------------------------------------------------------

def apple(metrics=(), workouts=()):
    return json.dumps({"data": {"metrics": list(metrics), "workouts": list(workouts)}}).encode()


def test_apple_health_message_is_stored(conn):
    body = apple([
        {"name": "sleep_analysis", "units": "hr", "data": [{"date": "2026-12-31 00:00:00 +0200", "totalSleep": 7.5, "deep": 1, "core": 5, "rem": 1.5, "awake": 0.2,
                                                             "sleepStart": "2026-12-30 23:00:00 +0200", "sleepEnd": "2026-12-31 06:45:00 +0200"}]},
        {"name": "heart_rate_variability", "units": "ms", "data": [{"date": "2026-12-31 00:00:00 +0200", "qty": 38.4}]},
        {"name": "step_count", "units": "count", "data": [{"date": "2026-12-30 00:00:00 +0200", "qty": 9000.4}]},
        {"name": "blood_glucose", "units": "x", "data": [{"date": "2026-12-30 00:00:00 +0200", "qty": 1}]}],
        [{"id": "A", "name": "Outdoor Run", "start": "2026-12-30 18:00:00 +0200", "end": "2026-12-30 18:30:00 +0200", "duration": 1800,
          "distance": {"qty": 5, "units": "km"}, "heartRate": {"avg": {"qty": 150}, "max": {"qty": 171}}}])
    for _ in range(2):
        assert apple_health.save(conn, body)["counts"] == {"sleep": 1, "hrv": 1, "daily": 1, "activities": 1}
    apple_health.save(conn, apple([{"name": "resting_heart_rate", "units": "bpm", "data": [{"date": "2026-12-30 00:00:00 +0200", "qty": 57}]}]))
    d = conn.execute("SELECT * FROM garmin_daily").fetchall()
    assert [(x["steps"], x["resting_hr"]) for x in d] == [(9000, 57)]                        # the second message kept the steps
    assert conn.execute("SELECT sleep_s, light_s FROM garmin_sleep").fetchone()[:] == (27000, 18000)
    assert conn.execute("SELECT type_key, distance_m, avg_hr FROM garmin_activities").fetchone()[:] == ("running", 5000, 150)


def test_loose_sleep_pieces_make_one_night(conn):
    def piece(start, end, value):
        return {"startDate": f"2026-12-{start} +0200", "endDate": f"2026-12-{end} +0200", "value": value}
    apple_health.save(conn, apple([{"name": "sleep_analysis", "data": [
        piece("30 23:00:00", "31 02:00:00", "Core"), piece("31 02:00:00", "31 02:10:00", "Awake"), piece("31 02:10:00", "31 06:10:00", "Deep"),
        piece("30 22:50:00", "31 06:20:00", "In Bed"), piece("31 14:00:00", "31 14:30:00", "Core")]}]))
    assert [tuple(r) for r in conn.execute("SELECT date, sleep_s, awake_s FROM garmin_sleep")] == [("2026-12-31", 7 * 3600, 600)]


@pytest.mark.parametrize("body", [b"", b"[]", b"{}", b'{"data": []}', b'{"data": {"metrics": [1]}}', b"\xff\xfe", b'{"data": {"metrics": [], "workouts": 5}}'])
def test_garbage_from_a_phone_is_refused(conn, body):
    with pytest.raises(apple_health.AppleError):
        apple_health.save(conn, body)


def test_odd_values_dont_break_a_good_message(conn):
    body = apple([{"name": "step_count", "data": [{"date": "yesterday", "qty": 5}, {"date": "2026-12-30 00:00:00 +0200", "qty": "NaN"}, 7]}],
                 [{"name": "Run"}, 3, {"start": "2026-12-30 18:00:00 +0200", "end": "2026-12-30 17:00:00 +0200"}])
    assert sum(apple_health.save(conn, body)["counts"].values()) == 0
