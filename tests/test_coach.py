"""Tests for the coach (app/coach.py).

The real `claude` never runs here: it would be slow, cost Pro usage and give
different answers each time. Instead:
  - a fake "runner" returns a canned answer, to test everything around the call;
  - a fake `claude` program (a tiny shell script) prints canned CLI output, to test
    how run_claude() reads success, errors and missing answers.
"""

import json
import stat
import time
from datetime import date

import pytest

from app import coach, db, plan

SATURDAY = date(2026, 12, 5)
WEDNESDAY = date(2026, 12, 2)
FRIDAY = date(2026, 12, 4)
SUNDAY = date(2026, 12, 6)


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setenv("COACH_DB", str(tmp_path / "test.db"))
    monkeypatch.setattr(coach, "_maybe_sync", lambda: None)   # never call real Garmin
    db.connect().close()


def plan_body(**day0_changes) -> dict:
    """A valid 7-day plan in the coach's answer shape (the seed plan)."""
    data = plan.load_seed(SATURDAY).model_dump(mode="json")
    body = {"notes": data["notes"], "days": data["days"]}
    body["days"][0].update(day0_changes)
    return body


def review_answer(next_week_plan=None) -> dict:
    return {
        "headline": "You skipped legs again.", "verdict": "mixed", "did_vs_plan": "4 of 6 sessions.",
        "working": {"answer": "partly", "why": "Bench up, legs missing."},
        "slacking": ["Missed Legs B"], "recovery": "Fine.", "food": "Eat 300 kcal more.",
        "data_issues": [], "plan_changes": [{"change": "Leg press 75 kg", "why": "Hit 12 reps"}],
        "next_week_plan": next_week_plan, "focus": ["Do both leg days"],
    }


def run_and_wait(kind, answer, today, question=None) -> dict:
    """Start a coach run with a fake runner and wait for its background thread."""
    run_id = coach.start(kind, question, today=today, runner=lambda *a: answer)
    for _ in range(100):
        conn = db.connect()
        row = coach.get_run(conn, run_id, today)
        conn.close()
        if row["status"] != "running":
            return row
        time.sleep(0.02)
    raise AssertionError("coach run never finished")


# --- answer shapes ------------------------------------------------------------------------------

def test_schemas_are_self_contained():
    for model in (coach.ReviewOut, coach.AskOut):
        assert "$ref" not in json.dumps(coach.json_schema(model))


# --- snapshot ------------------------------------------------------------------------------------

def test_snapshot_builds_on_an_empty_database():
    conn = db.connect()
    s = coach.build_snapshot(conn, SATURDAY, "review")
    for key in ("data_freshness", "today", "this_week", "training_log_last_28_days", "lift_progress",
                "stalled_lifts", "bodyweight", "recovery_last_14_days", "coach_history", "next_week_current_plan"):
        assert key in s
    assert s["review"]["writes_plan"] is True
    assert (s["review"]["week_reviewed"], s["review"]["plan_week_start"]) == ("2026-11-29", "2026-12-06")


def test_snapshot_mid_week_has_no_next_week_plan():
    conn = db.connect()
    assert "next_week_current_plan" not in coach.build_snapshot(conn, WEDNESDAY, "review")


def test_question_goes_into_the_snapshot():
    conn = db.connect()
    assert coach.build_snapshot(conn, WEDNESDAY, "ask", "Back's tight")["question"] == "Back's tight"


def test_freshness_warns_about_everything_missing():
    conn = db.connect()
    warnings = " ".join(coach.freshness(conn, WEDNESDAY)["warnings"])
    assert "Garmin" in warnings and "Strong" in warnings and "weigh-in" in warnings


# --- reviews ----------------------------------------------------------------------------------------

def test_saturday_review_proposes_next_weeks_plan():
    row = run_and_wait("review", review_answer(plan_body()), SATURDAY)
    assert row["status"] == "done"
    assert row["plan_status"] == "proposed"
    assert row["plan_week"] == "2026-12-06"            # the Sunday after Saturday Dec 5
    assert row["response"]["headline"] == "You skipped legs again."


def test_mid_week_review_never_writes_a_plan():
    row = run_and_wait("review", review_answer(plan_body()), WEDNESDAY)
    assert row["status"] == "done"
    assert row["plan_status"] is None


def test_friday_review_plans_next_week():
    row = run_and_wait("review", review_answer(plan_body()), FRIDAY)
    assert (row["plan_status"], row["plan_week"]) == ("proposed", "2026-12-06")


def test_sunday_review_plans_the_week_that_starts_today():
    s = coach.build_snapshot(db.connect(), SUNDAY, "review")
    assert (s["review"]["week_reviewed"], s["review"]["plan_week_start"]) == ("2026-11-29", "2026-12-06")
    assert s["next_week_current_plan"]["week_start"] == "2026-12-06"
    row = run_and_wait("review", review_answer(plan_body()), SUNDAY)
    assert (row["plan_status"], row["plan_week"]) == ("proposed", "2026-12-06")
    conn = db.connect()
    coach.apply_plan(conn, row["id"], SUNDAY)
    assert plan.get_week(conn, SUNDAY).source == "coach"


def test_your_rest_day_from_settings_is_the_one_checked():
    body = coach.PlanBody.model_validate(plan_body())                  # the seed plan rests on Saturday
    assert not any("rest day" in w for w in coach.check_plan(body, SUNDAY)[1])
    assert "Friday isn't a rest day." in coach.check_plan(body, SUNDAY, "Friday")[1]


def test_plan_with_a_deadlift_is_rejected():
    bad = plan_body(lifts=[{"exercise": "Romanian Deadlift", "sets": 3, "reps": "8-10"}])
    row = run_and_wait("review", review_answer(bad), SATURDAY)
    assert row["status"] == "error"
    assert "deadlift" in row["error"].lower()


def test_answer_in_the_wrong_shape_is_an_error():
    row = run_and_wait("review", {"headline": "hi"}, SATURDAY)
    assert row["status"] == "error"
    assert "validation" in row["error"]


def test_soft_rule_breaks_become_warnings():
    body = plan_body()
    body["days"][6]["runs"] = [{"kind": "easy", "title": "Jog", "duration_min": 30, "heart_rate": "under 145"}]
    row = run_and_wait("review", review_answer(body), SATURDAY)
    assert any("Saturday" in w for w in row["response"]["warnings"])


def test_one_leg_day_is_enough_but_zero_is_flagged():
    one = plan_body()
    one["days"][5] = {"title": "Rest", "focus": "", "lifts": [], "runs": [], "notes": ""}   # drop Legs B
    row = run_and_wait("review", review_answer(one), SATURDAY)
    assert not any("leg day" in w for w in row["response"]["warnings"])

    none = plan_body(title="Push C")                   # Legs A renamed: no leg day left
    none["days"][5] = {"title": "Rest", "focus": "", "lifts": [], "runs": [], "notes": ""}
    row = run_and_wait("review", review_answer(none), SATURDAY)
    assert any("No leg day" in w for w in row["response"]["warnings"])


def test_only_one_coach_call_at_a_time():
    started = coach._lock.acquire()
    try:
        with pytest.raises(coach.CoachError, match="already"):
            coach.start("review", today=SATURDAY, runner=lambda *a: review_answer())
    finally:
        if started:
            coach._lock.release()


# --- ask + apply ------------------------------------------------------------------------------------

def ask_answer(updated=None):
    return {"answer": "Swap today for Pull B.", "plan_changes": [], "updated_week_plan": updated}


def test_ask_on_saturday_can_change_next_week():
    """26 Dec 2026: "bench first on Push B next week" had nowhere to go and was lost."""
    conn = db.connect()
    assert "next_week_current_plan" in coach.build_snapshot(conn, SATURDAY, "ask", "x")
    row = run_and_wait("ask", {**ask_answer(plan_body(title="Bench first")), "plan_week": "next_week"}, SATURDAY, "x")
    assert (row["plan_status"], row["plan_week"]) == ("proposed", "2026-12-06")
    # until it's applied, the next question sees it and can build on it
    waiting = coach.build_snapshot(conn, SATURDAY, "ask", "y")["plan_waiting_for_apply"]
    assert (waiting["week_start"], waiting["plan"]["days"][0]["title"]) == ("2026-12-06", "Bench first")
    coach.apply_plan(conn, row["id"], SATURDAY)
    assert plan.get_week(conn, SUNDAY).days[0].title == "Bench first"
    assert plan.get_week(conn, SATURDAY).days[0].title != "Bench first"       # this week untouched


def test_ask_mid_week_cannot_change_next_week():
    row = run_and_wait("ask", {**ask_answer(plan_body()), "plan_week": "next_week"}, WEDNESDAY, "x")
    assert row["status"] == "error" and "Friday" in row["error"]


def test_ask_without_changes_has_no_plan():
    row = run_and_wait("ask", ask_answer(), WEDNESDAY, "Back's tight, swap today?")
    assert (row["status"], row["plan_status"], row["question"]) == ("done", None, "Back's tight, swap today?")


def test_applying_an_ask_plan_keeps_past_days():
    body = plan_body()
    for d in body["days"]:
        d["title"] = "Changed"
    row = run_and_wait("ask", ask_answer(body), WEDNESDAY, "Change my week")
    conn = db.connect()
    coach.apply_plan(conn, row["id"], WEDNESDAY)
    titles = [d.title for d in plan.get_week(conn, WEDNESDAY).days]
    # Sun, Mon, Tue are already past on Wednesday: unchanged. Wed onwards: the coach's plan.
    assert titles[:3] == ["Legs A", "Push A", "Pull A"]
    assert titles[3:] == ["Changed"] * 4
    assert plan.get_week(conn, WEDNESDAY).source == "coach"


def test_a_plan_can_only_be_applied_once():
    row = run_and_wait("review", review_answer(plan_body()), SATURDAY)
    conn = db.connect()
    coach.apply_plan(conn, row["id"], SATURDAY)
    with pytest.raises(coach.CoachError, match="already"):
        coach.apply_plan(conn, row["id"], SATURDAY)


def test_applied_saturday_plan_becomes_next_week():
    row = run_and_wait("review", review_answer(plan_body()), SATURDAY)
    conn = db.connect()
    coach.apply_plan(conn, row["id"], SATURDAY)
    assert plan.get_week(conn, date(2026, 12, 6)).source == "coach"
    assert plan.get_week(conn, SATURDAY).source != "coach"     # this week untouched


def test_dismiss():
    row = run_and_wait("review", review_answer(plan_body()), SATURDAY)
    conn = db.connect()
    coach.dismiss_plan(conn, row["id"])
    assert coach.get_run(conn, row["id"], SATURDAY)["plan_status"] == "dismissed"


def test_coach_history_feeds_the_next_call():
    run_and_wait("ask", ask_answer(), WEDNESDAY, "Eat more?")
    conn = db.connect()
    history = coach.build_snapshot(conn, WEDNESDAY, "ask", "x")["coach_history"]
    assert history["previous_questions"][0]["question"] == "Eat more?"


def test_the_coach_writes_in_its_notebook():
    answer = {**ask_answer(), "notebook": [{"action": "add", "kind": "preference", "text": "Pull-ups first on pull days"}]}
    row = run_and_wait("ask", answer, WEDNESDAY, "Pull-ups first from now on")
    assert row["response"]["noted"][0]["can_undo"] is True
    conn = db.connect()
    snap = coach.build_snapshot(conn, WEDNESDAY, "ask", "x")
    assert snap["notebook"]["standing_notes"][0]["text"] == "Pull-ups first on pull days"


def test_many_questions_dont_push_out_the_reviews():
    run_and_wait("review", review_answer(plan_body()), SATURDAY)
    for i in range(13):
        run_and_wait("ask", ask_answer(), SATURDAY, f"Question {i}")
    conn = db.connect()
    history = coach.build_snapshot(conn, SATURDAY, "ask", "x")["coach_history"]
    assert history["previous_reviews"][0]["his_answer_to_the_plan"] == "proposed"
    assert [c["question"] for c in history["previous_questions"]] == ["Question 12", "Question 11"]


# --- reading the real CLI's output (with a fake `claude`) --------------------------------------------

@pytest.fixture
def fake_claude(tmp_path, monkeypatch):
    script = tmp_path / "claude"
    script.write_text('#!/bin/sh\ncat > /dev/null\nprintf \'%s\' "$FAKE_OUT"\nexit "${FAKE_CODE:-0}"\n')
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setattr(coach, "claude_path", lambda: str(script))

    def set_output(payload, code=0):
        monkeypatch.setenv("FAKE_OUT", payload if isinstance(payload, str) else json.dumps(payload))
        monkeypatch.setenv("FAKE_CODE", str(code))
    return set_output


def call():
    return coach.run_claude("task", {"a": 1}, {"type": "object"}, timeout=20)


def test_cli_success_returns_structured_output(fake_claude):
    fake_claude({"type": "result", "is_error": False, "result": "", "structured_output": {"answer": "ok"}})
    assert call() == {"answer": "ok"}


def test_cli_usage_limit_gets_a_clear_message(fake_claude):
    fake_claude({"type": "result", "is_error": True, "result": "Claude usage limit reached. Resets at 5pm."}, code=1)
    with pytest.raises(coach.CoachError, match="usage limit"):
        call()


def test_cli_not_logged_in_gets_a_clear_message(fake_claude):
    fake_claude({"type": "result", "is_error": True, "result": "Not logged in · Please run /login"}, code=1)
    with pytest.raises(coach.CoachError, match="logged in"):
        call()


def test_cli_answer_without_structured_output(fake_claude):
    fake_claude({"type": "result", "is_error": False, "result": "I can't do that."})
    with pytest.raises(coach.CoachError, match="required format"):
        call()


def test_cli_not_installed(monkeypatch):
    monkeypatch.setattr(coach, "claude_path", lambda: None)
    with pytest.raises(coach.CoachError, match="isn't installed"):
        call()


# --- login status (normal login vs the server's 1-year token) ----------------------------------

def _fake_status(monkeypatch, tmp_path, payload):
    import subprocess
    from app import coach as c
    monkeypatch.setenv("COACH_DB", str(tmp_path / "t.db"))
    monkeypatch.setattr(c, "claude_path", lambda: "/fake/claude")
    monkeypatch.setattr(c, "_auth_cache", {"at": 0.0, "value": None})
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, json.dumps(payload), ""))
    return c


def test_a_normal_login_reports_its_end_date(monkeypatch, tmp_path):
    c = _fake_status(monkeypatch, tmp_path, {"loggedIn": True, "loginExpiresAt": "2099-01-01T00:00:00Z"})
    s = c.coach_available()
    assert s["ready"] and s["login_expires_at"].startswith("2099") and "warning" not in s


def test_a_token_login_counts_a_year_from_when_it_was_first_seen(monkeypatch, tmp_path):
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "token-one")
    c = _fake_status(monkeypatch, tmp_path, {"loggedIn": True, "authMethod": "oauth_token", "loginExpiresAt": None})
    s = c.coach_available()
    assert s["ready"] and 363 <= s["login_days_left"] <= 365
    stored = c.db.kv_get(c.db.connect(), "claude_token_seen")
    assert "token-one" not in stored                       # only a fingerprint is stored


def test_an_old_token_warns_to_make_a_new_one(monkeypatch, tmp_path):
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "token-one")
    c = _fake_status(monkeypatch, tmp_path, {"loggedIn": True, "authMethod": "oauth_token", "loginExpiresAt": None})
    import hashlib
    fp = hashlib.sha256(b"token-one").hexdigest()[:12]
    conn = c.db.connect()
    c.db.kv_set(conn, "claude_token_seen", json.dumps({"fingerprint": fp, "at": "2025-12-04T00:00:00+00:00"}))
    s = c.coach_available()
    assert "setup-token" in s["warning"]
