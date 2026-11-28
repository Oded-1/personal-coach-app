"""Tests for the bodyweight log (app/bodyweight.py)."""

from datetime import date, timedelta

import pytest

from app import bodyweight, db

TODAY = date(2026, 11, 28)


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "test.db")
    yield c
    c.close()


def test_log_saves_todays_weight(conn):
    saved = bodyweight.log_weight(conn, 72.4, today=TODAY)
    assert saved == {"date": "2026-11-28", "weight_kg": 72.4}


def test_logging_twice_same_day_keeps_the_latest(conn):
    bodyweight.log_weight(conn, 72.4, today=TODAY)
    bodyweight.log_weight(conn, 72.9, today=TODAY)   # fixed a typo
    entries = bodyweight.recent(conn, today=TODAY)["entries"]
    assert entries == [{"date": "2026-11-28", "weight_kg": 72.9}]


def test_weight_is_rounded_to_one_decimal(conn):
    assert bodyweight.log_weight(conn, 72.456, today=TODAY)["weight_kg"] == 72.5


@pytest.mark.parametrize("kg", [7.2, 0, -70, 720])
def test_typo_weights_are_rejected(conn, kg):
    # parametrize = run this same test once per value in the list
    with pytest.raises(bodyweight.BodyweightError):
        bodyweight.log_weight(conn, kg, today=TODAY)


def test_future_dates_are_rejected(conn):
    with pytest.raises(bodyweight.BodyweightError):
        bodyweight.log_weight(conn, 72.0, day=TODAY + timedelta(days=1), today=TODAY)


def test_recent_is_newest_first_and_limited_to_the_window(conn):
    for days_ago, kg in [(0, 72.0), (1, 71.8), (40, 70.0)]:
        bodyweight.log_weight(conn, kg, day=TODAY - timedelta(days=days_ago), today=TODAY)
    dates = [e["date"] for e in bodyweight.recent(conn, days=30, today=TODAY)["entries"]]
    assert dates == ["2026-11-28", "2026-11-27"]     # 40 days ago is outside the window


def test_weekly_averages_and_change(conn):
    # last week: 70.0 every day. This week: 70.5 every day → +0.5 kg/week
    for i in range(14):
        kg = 70.5 if i < 7 else 70.0
        bodyweight.log_weight(conn, kg, day=TODAY - timedelta(days=i), today=TODAY)
    r = bodyweight.recent(conn, today=TODAY)
    assert (r["avg_7d"], r["avg_prev_7d"], r["change_7d"]) == (70.5, 70.0, 0.5)


def test_change_is_none_without_last_weeks_data(conn):
    bodyweight.log_weight(conn, 72.0, today=TODAY)
    assert bodyweight.recent(conn, today=TODAY)["change_7d"] is None


def test_delete_removes_a_day(conn):
    bodyweight.log_weight(conn, 72.0, today=TODAY)
    assert bodyweight.delete_weight(conn, TODAY) is True
    assert bodyweight.recent(conn, today=TODAY)["entries"] == []
    assert bodyweight.delete_weight(conn, TODAY) is False   # nothing left to delete
