"""Tests for readiness (app/readiness.py).

Read the test names as the rules: if you change a threshold in readiness.py,
these show exactly which situations change their answer.
"""

from datetime import date

import pytest

from app import db, readiness

# A normal night: everything in range. Each test changes one or two numbers.
NORMAL = {"sleep_h": 8.0, "sleep_score": 80, "hrv": 64, "hrv_avg": 64,
          "body_battery": 90, "rhr": 52, "rhr_avg": 52}


def call(**changes):
    return readiness.readiness({**NORMAL, **changes})["call"]


# --- the decision ------------------------------------------------------------------------

def test_normal_night_means_train():
    assert call() == "train"


def test_one_yellow_flag_still_trains():
    assert call(sleep_h=6.0) == "train"            # short-ish sleep alone isn't enough


def test_yellow_flags_alone_never_change_the_plan():
    # all four numbers a bit off, but none badly: still train
    assert call(sleep_h=6.0, hrv=55, body_battery=35, rhr=57) == "train"


def test_one_red_flag_alone_still_trains():
    assert call(sleep_h=4.5) == "train"            # one bad night's sleep: train anyway


def test_body_battery_under_20_alone_goes_lighter():
    # Body Battery gets extra say: a nearly empty battery is enough by itself.
    assert call(body_battery=18) == "lighter"


def test_body_battery_of_20_is_not_red():
    assert call(body_battery=20) == "train"


def test_sleep_under_4_hours_alone_goes_lighter():
    # Nov 17, 2026: 3.2 h of sleep. Too little to train hard, whatever else says.
    assert call(sleep_h=3.2) == "lighter"


def test_sleep_of_4_to_5_hours_alone_still_trains():
    assert call(sleep_h=4.5) == "train"            # red flag, but not severe


def test_two_red_flags_go_lighter():
    assert call(sleep_h=4.5, hrv=45) == "lighter"


def test_one_red_plus_two_yellow_goes_lighter():
    assert call(sleep_h=4.5, body_battery=35, rhr=57) == "lighter"


def test_two_red_flags_are_not_enough_for_rest():
    assert call(sleep_h=4.5, body_battery=15) != "rest"


def test_three_red_flags_mean_rest():
    # rest is for rare, clearly bad mornings: three of four numbers far off
    assert call(sleep_h=4.5, hrv=45, body_battery=15) == "rest"


def test_planned_rest_day_is_always_rest_day():
    assert readiness.readiness({**NORMAL, "sleep_h": 3.0}, rest_day=True)["call"] == "rest_day"


def test_no_sleep_and_no_hrv_means_unknown():
    # Body Battery and resting HR alone aren't enough to judge last night.
    assert readiness.readiness({"body_battery": 90, "rhr": 52})["call"] == "unknown"


def test_empty_data_means_unknown():
    assert readiness.readiness({})["call"] == "unknown"


# --- each metric's thresholds ---------------------------------------------------------------

def _level(key, **m):
    return next(x["level"] for x in readiness.check_metrics(m) if x["key"] == key)


@pytest.mark.parametrize("hours, level", [(8.0, "good"), (6.5, "good"), (6.4, "warn"), (5.0, "warn"), (4.9, "bad")])
def test_sleep_hours(hours, level):
    assert _level("sleep", sleep_h=hours) == level


def test_poor_sleep_score_is_a_yellow_flag_even_with_enough_hours():
    assert _level("sleep", sleep_h=8.0, sleep_score=55) == "warn"


@pytest.mark.parametrize("hrv, level", [(64, "good"), (57, "good"), (56, "warn"), (48, "bad")])
def test_hrv_compared_to_your_own_average(hrv, level):
    # average 64: 12% drop ≈ 56.3, 25% drop = 48
    assert _level("hrv", hrv=hrv, hrv_avg=64) == level


def test_hrv_is_never_flagged_without_an_average():
    assert _level("hrv", hrv=30, hrv_avg=None) == "good"


@pytest.mark.parametrize("bb, level", [(90, "good"), (40, "good"), (39, "warn"), (20, "warn"), (19, "bad")])
def test_body_battery(bb, level):
    assert _level("body_battery", body_battery=bb) == level


@pytest.mark.parametrize("rhr, level", [(52, "good"), (55, "good"), (56, "warn"), (60, "bad")])
def test_resting_hr_above_your_average(rhr, level):
    assert _level("rhr", rhr=rhr, rhr_avg=52) == level


# --- the reason line ------------------------------------------------------------------------

def test_reason_lists_red_flags_first():
    r = readiness.readiness({**NORMAL, "body_battery": 35, "sleep_h": 4.5})
    assert r["reason"].startswith("Slept only 4.5 h")
    assert "Body Battery 35" in r["reason"]


def test_reason_for_a_good_night():
    assert "normal range" in readiness.readiness(NORMAL)["reason"]


# --- reading last night from the database ------------------------------------------------------

@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "test.db")
    yield c
    c.close()


def _add_night(conn, day, sleep_h=8.0, hrv=64, rhr=52, bb=90):
    db.upsert(conn, "garmin_sleep", {"date": day, "sleep_s": int(sleep_h * 3600), "sleep_score": 80,
                                     "raw": "{}", "synced_at": "x"})
    db.upsert(conn, "garmin_hrv", {"date": day, "last_night_avg": hrv, "status": "BALANCED",
                                   "raw": "{}", "synced_at": "x"})
    db.upsert(conn, "garmin_daily", {"date": day, "resting_hr": rhr, "bb_max": bb, "raw": "{}", "synced_at": "x"})
    conn.commit()


def test_last_night_uses_todays_row_and_30_day_averages(conn):
    for d in ("2026-11-26", "2026-11-27", "2026-11-28"):
        _add_night(conn, d, hrv=60, rhr=50)
    _add_night(conn, "2026-11-29", sleep_h=7.5, hrv=45, rhr=58)
    m = readiness.last_night(conn, date(2026, 11, 29))
    assert (round(m["sleep_h"], 1), m["hrv"], m["hrv_avg"], m["rhr"], m["rhr_avg"]) == (7.5, 45, 60, 58, 50)


def test_yesterdays_night_is_not_used_for_today(conn):
    # Garmin dates a night by the morning you wake up. If today's isn't synced
    # yet, the answer is "unknown", not yesterday's numbers.
    _add_night(conn, "2026-11-28")
    r = readiness.today_readiness(conn, date(2026, 11, 29), rest_day=False)
    assert r["call"] == "unknown"
    assert r["latest_night"] == "2026-11-28"
