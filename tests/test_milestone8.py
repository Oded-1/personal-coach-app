"""Tests for check-ins, smarter planned-vs-done, PRs, profile, plan memory and the
new routes (milestone 8)."""

from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import checkins, coach, db, plan, profile, progress, week
from app.main import app

SUNDAY = date(2026, 11, 29)
WEDNESDAY = date(2026, 12, 2)
FIX = Path(__file__).parent / "fixtures"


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


# --- check-ins --------------------------------------------------------------------------------

def test_checkin_saves_and_clears(conn):
    checkins.set_checkin(conn, SUNDAY, "skipped", "sick", "fever", today=SUNDAY)
    assert checkins.between(conn, SUNDAY, SUNDAY)["2026-11-29"]["reason"] == "sick"
    checkins.clear_checkin(conn, SUNDAY)
    assert checkins.between(conn, SUNDAY, SUNDAY) == {}


@pytest.mark.parametrize("status, reason, day", [
    ("maybe", None, SUNDAY),                  # unknown status
    ("skipped", "lazy", SUNDAY),              # unknown reason
    ("done", None, date(2026, 12, 25)),       # in the future
])
def test_bad_checkins_are_rejected(conn, status, reason, day):
    with pytest.raises(checkins.CheckinError):
        checkins.set_checkin(conn, day, status, reason, today=SUNDAY)


def test_skipped_checkin_shows_on_the_week(conn):
    checkins.set_checkin(conn, date(2026, 11, 30), "skipped", "sick", today=WEDNESDAY)
    monday = week.week_summary(conn, WEDNESDAY, WEDNESDAY)["days"][1]
    assert (monday["status"], monday["checkin"]["reason"]) == ("skipped", "sick")


def test_marked_done_counts_before_strong_is_uploaded(conn):
    checkins.set_checkin(conn, date(2026, 11, 30), "done", today=WEDNESDAY)
    s = week.week_summary(conn, WEDNESDAY, WEDNESDAY)
    assert s["days"][1]["status"] == "done" and s["days"][1]["marked_only"] is True
    assert s["lifts"]["done"] == 1


def test_strong_data_beats_a_checkin(conn):
    checkins.set_checkin(conn, date(2026, 11, 30), "skipped", "tired", today=WEDNESDAY)
    add_set(conn, "2026-11-30", "Bench Press (Barbell)", 80, 6)        # Monday = Push A
    assert week.week_summary(conn, WEDNESDAY, WEDNESDAY)["days"][1]["status"] == "done"


# --- smarter planned vs done ---------------------------------------------------------------------

@pytest.mark.parametrize("name, kind", [
    ("Seated Leg Press (Machine)", "legs"), ("Leg Raise", "core"), ("Lying Leg Curl (Machine)", "legs"),
    ("Reverse Fly (Machine)", "pull"), ("Chest Fly", "push"), ("Shoulder Press (Machine)", "push"),
    ("Preacher curl (Plate Loaded)", "pull"), ("Farmers Walk", None),
])
def test_exercise_kind(name, kind):
    assert week.exercise_kind(name) == kind


def test_a_similar_workout_counts_as_the_planned_one(conn):
    # Planned Legs A has "Leg Press"; you did the seated version and abductors: still leg day.
    add_set(conn, "2026-11-29", "Seated Leg Press (Machine)", 100, 12)
    add_set(conn, "2026-11-29", "Hip Abductor (Machine)", 60, 15)
    assert week.week_summary(conn, SUNDAY, SUNDAY)["days"][0]["status"] == "done"


def test_push_work_on_a_leg_day_is_still_swapped(conn):
    add_set(conn, "2026-11-29", "Shoulder Press (Machine)", 60, 8)
    add_set(conn, "2026-11-29", "Chest Fly", 60, 12)
    assert week.week_summary(conn, SUNDAY, SUNDAY)["days"][0]["status"] == "swapped"


# --- PRs ------------------------------------------------------------------------------------------

def test_a_session_beating_every_earlier_one_is_a_pr(conn):
    add_set(conn, "2026-11-01", "Bench Press (Barbell)", 80, 6)
    add_set(conn, "2026-11-08", "Bench Press (Barbell)", 77.5, 6)        # not better
    add_set(conn, "2026-11-15", "Bench Press (Barbell)", 82.5, 6)        # new best
    prs = progress.personal_records(conn, date(2026, 11, 1))
    assert [(p["date"], p["set"]) for p in prs] == [("2026-11-15", "82.5 kg × 6")]
    assert prs[0]["previous_set"] == "80 kg × 6"


def test_the_first_session_is_not_a_pr(conn):
    add_set(conn, "2026-11-01", "Bench Press (Barbell)", 80, 6)
    assert progress.personal_records(conn, date(2026, 1, 1)) == []


def test_workout_summary_marks_prs_and_carries_notes(conn):
    add_set(conn, "2026-11-01", "Bench Press (Barbell)", 80, 6)
    add_set(conn, "2026-11-30", "Bench Press (Barbell)", 85, 6, time="18:14:30")
    conn.execute("INSERT INTO strong_notes (workout_start, exercise, note) VALUES ('2026-11-30 18:14:30', 'Bench Press (Barbell)', 'felt strong')")
    conn.commit()
    s = progress.workout_summary(conn, date(2026, 11, 30))
    assert s["exercises"][0]["pr"]["set"] == "85 kg × 6"
    assert s["notes"] == [{"exercise": "Bench Press (Barbell)", "note": "felt strong"}]


# --- profile ------------------------------------------------------------------------------------------

def test_profile_defaults_and_save(conn):
    assert profile.get(conn).height_cm == 175
    p = profile.save(conn, {"height_cm": 176, "rest_day": "Friday"})
    assert (p.height_cm, p.rest_day, p.gain_max_kg_week) == (176, "Friday", 0.4)


@pytest.mark.parametrize("changes", [{"height_cm": 50}, {"rest_day": "Someday"},
                                     {"gain_min_kg_week": 0.6, "gain_max_kg_week": 0.3}])
def test_bad_profile_values_are_rejected(conn, changes):
    with pytest.raises(profile.ProfileError):
        profile.save(conn, changes)


def test_coach_gets_age_from_birth_year(conn):
    # Only the birth year is known: on 1 January you don't suddenly turn 19.
    assert profile.for_coach(conn, date(2027, 1, 1))["age"] == "18 or 19 (turns 19 in 2027)"


def test_age_is_exact_once_the_birth_date_is_known(conn):
    profile.save(conn, {"birth_date": "2008-03-14"})
    assert profile.for_coach(conn, date(2027, 3, 13))["age"] == 18
    assert profile.for_coach(conn, date(2027, 3, 14))["age"] == 19
    assert "birth_date" not in profile.for_coach(conn, date(2027, 3, 14))     # the coach only needs the age


# --- remembering each week's plan ------------------------------------------------------------------------

def test_a_week_keeps_its_plan_after_the_plan_changes(conn):
    plan.remember_week(conn, SUNDAY)                                        # week starts: frozen
    newer = plan.load_seed(date(2026, 12, 6)).model_copy(update={"notes": ["new plan"], "source": "coach"})
    plan.save_plan(conn, newer)
    assert plan.get_week(conn, SUNDAY).notes != ["new plan"]               # last week unchanged
    assert plan.get_week(conn, date(2026, 12, 6)).notes == ["new plan"]


# --- coach sees the new data --------------------------------------------------------------------------------

def test_coach_snapshot_has_notes_checkins_prs_and_profile(conn, tmp_path, monkeypatch):
    monkeypatch.setenv("COACH_DB", str(tmp_path / "test.db"))
    add_set(conn, "2026-11-29", "Leg Press", 70, 10)
    conn.execute("INSERT INTO strong_notes (workout_start, exercise, note) VALUES ('2026-11-29 18:00:00', NULL, 'Feeling - 6')")
    conn.commit()
    checkins.set_checkin(conn, date(2026, 11, 30), "skipped", "tired", today=WEDNESDAY)
    s = coach.build_snapshot(conn, WEDNESDAY, "ask", "x")
    assert s["training_log_last_28_days"][0]["notes"] == ["Feeling - 6"]
    assert s["checkins_last_14_days"][0]["reason"] == "tired"
    assert "18" in s["profile"]["age"]
    assert s["notebook"]["standing_notes"] == []
    assert "personal_records_last_28_days" in s


# --- routes -------------------------------------------------------------------------------------------------

@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("COACH_DB", str(tmp_path / "test.db"))
    monkeypatch.delenv("GARMIN_API_KEY", raising=False)
    return TestClient(app)


def test_checkin_route(client):
    assert client.post("/api/checkin", json={"status": "done"}).status_code == 200
    assert client.get("/api/today/log").json()["checkin"]["status"] == "done"
    assert client.post("/api/checkin", json={"status": "nope"}).status_code == 400


def test_a_wrongly_shaped_request_explains_itself(client):
    r = client.post("/api/bodyweight", json={"weight": 75.3})        # wrong key, e.g. a shortcut typo
    assert r.status_code == 422
    assert r.json()["message"].startswith("Not saved: weight_kg: Field required") and "Got fields: weight" in r.json()["message"]
    assert client.post("/api/bodyweight", json={"weight_kg": 75.3}).json()["message"] == "Weighed in: 75.3 kg"


def test_today_log_includes_todays_run(client):
    from datetime import date
    from app import db
    assert client.get("/api/today/log").json()["runs"] == []
    conn = db.connect()
    today = date.today().isoformat()
    conn.execute("INSERT INTO garmin_activities (activity_id, date, start_local, type_key, distance_m, duration_s, "
                 "avg_speed_mps, avg_hr, raw, synced_at) VALUES (1, ?, ?, 'running', 5200, 1800, 2.9, 140, '{}', 'x')",
                 (today, today + " 07:00:00"))
    conn.commit()
    conn.close()
    run = client.get("/api/today/log").json()["runs"][0]
    assert run["km"] == 5.2 and run["minutes"] == 30 and run["avg_hr"] == 140


def test_preview_and_save_a_shared_workout(client):
    text = (FIX / "strong_shared_workout.txt").read_text()
    preview = client.post("/api/strong/preview", json={"text": text}).json()
    assert (preview["name"], preview["set_count"], len(preview["exercises"])) == ("Pull", 8, 3)
    saved = client.post("/api/strong/workout", json={"text": text}).json()
    assert saved["sets"] == 8 and saved["notes"] == 1


def test_sharing_a_workout_counts_as_fresh_strong_data(client):
    client.post("/api/strong/import", content=(FIX / "strong_sample_with_notes.csv").read_bytes())
    assert client.get("/api/strong").json()["updated"]["how"] == "export"
    saved = client.post("/api/strong/workout", json={"text": (FIX / "strong_shared_workout.txt").read_text()}).json()
    assert saved["message"].startswith("Saved Pull (") and "8 sets" in saved["message"]   # the phone notification
    status = client.get("/api/strong").json()
    assert status["updated"]["how"] == "workout:Pull"
    assert status["imported_at"] <= status["updated"]["at"]         # the export time stays for the Downloads check
    bad = client.post("/api/strong/workout", json={"text": "hello"})
    assert bad.status_code == 400 and bad.json()["message"].startswith("Not saved:")


def test_upload_detects_a_shared_workout_txt(client):
    r = client.post("/api/strong/import", content=(FIX / "strong_shared_workout.txt").read_bytes()).json()
    assert r["result"]["kind"] == "workout" and r["sets"] == 8


def test_upload_of_an_export_with_notes(client):
    r = client.post("/api/strong/import", content=(FIX / "strong_sample_with_notes.csv").read_bytes()).json()
    assert (r["result"]["kind"], r["notes"]) == ("export", 2)


def test_profile_route(client):
    assert client.post("/api/profile", json={"height_cm": 177}).json()["height_cm"] == 177
    assert client.post("/api/profile", json={"height_cm": 5}).status_code == 400


def test_backup_downloads_a_database_file(client):
    r = client.get("/api/backup")
    assert r.status_code == 200
    import gzip
    assert gzip.decompress(r.content).startswith(b"SQLite format 3")
    assert "coach-backup-" in r.headers["content-disposition"]


def test_auto_sync_does_nothing_without_a_garmin_key(client):
    assert client.post("/api/sync/auto").json()["started"] is False


def test_network_route(client):
    assert set(client.get("/api/network").json()) == {"lan_enabled", "ip", "url", "tailscale_url", "public_url"}


def test_the_public_address_comes_from_env(client, monkeypatch):
    from app import notify
    monkeypatch.setenv("PUBLIC_URL", "https://coach.example.app/")
    assert client.get("/api/network").json()["public_url"] == "https://coach.example.app"
    assert notify._contact() == "https://coach.example.app"
    monkeypatch.delenv("PUBLIC_URL")
    assert client.get("/api/network").json()["public_url"] is None


def test_other_websites_cannot_change_anything(client):
    weigh = lambda site: client.post("/api/bodyweight", json={"weight_kg": 74.5},
                                     headers={"Sec-Fetch-Site": site} if site else {}).status_code
    assert weigh("cross-site") == 403
    assert client.get("/api/bodyweight").json()["entries"] == []       # nothing was saved
    assert weigh("same-origin") == 200 and weigh(None) == 200          # the app, and an iPhone shortcut


@pytest.mark.parametrize("https, lan, expected", [
    (True, False, "https://coach-vm.tail1.ts.net"),        # server: tailscale serve, app on localhost
    (False, True, "http://coach-vm.tail1.ts.net:8000"),    # listening on every address
    (False, False, None),                                  # localhost only: the phone can't reach it
])
def test_the_phone_address_matches_how_the_app_is_reachable(client, monkeypatch, https, lan, expected):
    monkeypatch.setattr("app.main._tailscale_name", lambda: "coach-vm.tail1.ts.net")
    monkeypatch.setattr("app.main._tailscale_https", lambda name: https)
    monkeypatch.setenv("ALLOW_LAN", "true" if lan else "false")
    monkeypatch.delenv("PORT", raising=False)
    assert client.get("/api/network").json()["tailscale_url"] == expected


def test_unexpected_errors_come_back_as_readable_json(client, monkeypatch):
    monkeypatch.setattr("app.main.profile.get", lambda conn: 1 / 0)
    r = TestClient(app, raise_server_exceptions=False).get("/api/profile")
    assert r.status_code == 500 and "ZeroDivisionError" in r.json()["error"]
