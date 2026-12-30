"""The notification rules (app/notify_rules.py, tasks/10). They *are* the spec:
e.g. 20:59 is too early for the evening reminder, and a "skipped" check-in counts."""

import pytest

from app.notify_rules import due, ends_text

def facts(**changes):
    """A normal Tuesday evening: Pull A planned, nothing logged, nothing broken."""
    base = {"weekday": "Tuesday", "hour": 21, "today_title": "Pull A", "lift_planned_today": True,
            "lifted_today": False, "checkin_today": None, "backup_stale": False, "backup_error": None,
            "claude_login_days_left": 200}
    return {**base, **changes}


def kinds(f):
    return [m["kind"] for m in due(f)]


# --- evening: planned workout, nothing logged ---------------------------------------------------

def test_evening_reminder_when_nothing_is_logged():
    msgs = due(facts())
    assert kinds(facts()) == ["evening"]
    assert "Pull A" in msgs[0]["title"] + msgs[0]["body"]          # says which workout


@pytest.mark.parametrize("change", [
    {"hour": 20},                         # too early: you might still be training
    {"lifted_today": True},               # Strong has it
    {"checkin_today": "done"},            # you marked it done (or skipped, or swapped)
    {"checkin_today": "skipped"},
    {"lift_planned_today": False, "today_title": "Rest"},    # nothing was planned
])
def test_no_evening_reminder_when(change):
    assert "evening" not in kinds(facts(**change))


# --- Saturday: review day ------------------------------------------------------------------------

def test_saturday_morning_review_reminder():
    sat = facts(weekday="Saturday", hour=9, lift_planned_today=False, today_title="Rest")
    assert kinds(sat) == ["saturday"]
    assert due(sat)[0].get("url") == "/coach"                       # tapping opens the Coach tab


def test_no_review_reminder_before_9_or_on_other_days():
    assert kinds(facts(weekday="Saturday", hour=7, lift_planned_today=False)) == []
    assert "saturday" not in kinds(facts(weekday="Friday", hour=10))


# --- something broke ---------------------------------------------------------------------------------

def test_failing_backups_are_reported_with_the_reason():
    msgs = due(facts(hour=10, backup_stale=True, backup_error="permission denied"))
    broke = [m for m in msgs if m["kind"] == "broke"]
    assert len(broke) == 1 and "permission denied" in broke[0]["body"]


def test_claude_login_ending_within_a_week():
    assert "broke" in kinds(facts(hour=10, claude_login_days_left=5))
    assert "broke" not in kinds(facts(hour=10, claude_login_days_left=30))
    assert "broke" not in kinds(facts(hour=10, claude_login_days_left=None))     # Mac login: renews itself


def test_both_problems_come_as_one_message():
    assert kinds(facts(hour=10, backup_stale=True, claude_login_days_left=3)).count("broke") == 1


def test_no_broken_news_at_night():
    assert "broke" not in kinds(facts(hour=3, backup_stale=True))   # it waits until 10:00


# --- every message is complete -------------------------------------------------------------------------

def test_every_message_has_kind_title_and_body():
    everything = facts(weekday="Saturday", hour=21, backup_stale=True, claude_login_days_left=2)
    for m in due(everything):
        assert m["kind"] in {"broke", "saturday", "evening"} and m["title"] and m["body"]


def test_login_wording_never_counts_below_zero():
    assert [ends_text(d) for d in (5, 1, 0, -1)] == ["ends in 5 days", "ends in 1 day", "ends today", "has ended"]
