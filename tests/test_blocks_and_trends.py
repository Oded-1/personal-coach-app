"""Tests for training blocks (app/blocks.py) and the long view (app/trends.py)."""

import json
from datetime import timedelta

import pytest
from pydantic import ValidationError

from app import blocks, coach, db, plan, trends
from bench.coach_cases import BENCH, SUNDAY, perfect_athlete

SATURDAY = SUNDAY + timedelta(days=6)
NEXT = SUNDAY + timedelta(days=7)


def block(goal="Bench", weeks=4) -> blocks.Block:
    return blocks.Block(goal=goal, weekly=[f"Week {n + 1}" for n in range(weeks)], targets=["80 kg x 12"])


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setenv("COACH_DB", str(tmp_path / "test.db"))
    c = db.connect()
    yield c
    c.close()


@pytest.mark.parametrize("weeks", [3, 7])
def test_a_block_is_four_to_six_weeks(weeks):
    with pytest.raises(ValidationError):
        block(weeks=weeks)


def test_which_week_it_is(conn):
    blocks.save(conn, block(weeks=5), SUNDAY)
    assert blocks.current(conn, SUNDAY - timedelta(days=1)) is None
    assert blocks.current(conn, SUNDAY)["week"] == 1 and blocks.current(conn, SATURDAY)["week"] == 1
    third = blocks.current(conn, SUNDAY + timedelta(days=15))
    assert (third["week"], third["weeks"], third["this_week"], third["over"]) == (3, 5, "Week 3", False)
    after = blocks.current(conn, SUNDAY + timedelta(weeks=5))
    assert after["over"] and after["this_week"] is None


def test_the_next_block_waits_for_its_sunday_and_closes_the_one_before(conn):
    blocks.save(conn, block("Bench"), SUNDAY - timedelta(weeks=3))
    blocks.save(conn, block("Biceps"), NEXT, last_result="80 x 12: done")
    assert blocks.current(conn, SATURDAY)["goal"] == "Bench"
    assert blocks.current(conn, NEXT)["goal"] == "Biceps"
    assert blocks.for_coach(conn, SATURDAY, None)["earlier"][0]["result"] == "80 x 12: done"


def test_applying_a_newer_review_replaces_the_block(conn):
    blocks.save(conn, block("Bench"), NEXT)
    blocks.save(conn, block("Biceps"), NEXT)
    assert conn.execute("SELECT COUNT(*) FROM training_blocks").fetchone()[0] == 1


def test_the_coach_is_told_when_to_write_one(conn):
    assert blocks.for_coach(conn, SATURDAY, NEXT)["write_a_new_block"] is True          # there is none
    blocks.save(conn, block(), SUNDAY)
    told = blocks.for_coach(conn, SATURDAY, NEXT)
    assert told["write_a_new_block"] is False and told["week_to_plan"] == "week 2 of 4: Week 2"
    last_saturday = SUNDAY + timedelta(weeks=4, days=-1)
    assert blocks.for_coach(conn, last_saturday, last_saturday + timedelta(days=1))["write_a_new_block"] is True
    assert "write_a_new_block" not in blocks.for_coach(conn, SUNDAY, None)              # a question writes none


def _review_with_block(conn) -> int:
    """A finished review that proposes next week's plan and a block."""
    week = plan.load_seed(NEXT).model_copy(update={"source": "coach"})
    answer = {"headline": "H", "training_block": block().model_dump(), "last_block_result": None}
    cur = conn.execute("INSERT INTO coach_runs (kind, created_at, status, response_json, plan_json, plan_week, plan_status) "
                       "VALUES ('review', ?, 'done', ?, ?, ?, 'proposed')",
                       (db.now_iso(), json.dumps(answer),
                        week.model_dump_json(), NEXT.isoformat()))
    conn.commit()
    return cur.lastrowid


def test_a_block_starts_with_apply_and_never_by_itself(conn):
    run_id = _review_with_block(conn)
    assert blocks.current(conn, NEXT) is None
    coach.apply_plan(conn, run_id, SATURDAY)
    assert blocks.current(conn, NEXT)["goal"] == "Bench"


def test_dismissing_the_plan_drops_the_block(conn):
    coach.dismiss_plan(conn, _review_with_block(conn))
    assert blocks.current(conn, NEXT) is None


# --- the long view

def test_months_say_unknown_instead_of_zero(conn):
    assert trends.months(conn, SUNDAY) == []
    conn.execute("INSERT INTO bodyweight VALUES ('2026-12-05', 72, 'x'), ('2026-12-06', 73, 'x')")
    (december,) = trends.months(conn, SUNDAY)
    assert december["month"] == "2026-12" and december["bodyweight_kg"] == 72.5
    assert december["nights_under_6h"] is None and december["kcal"] is None and december["sleep_h"] is None and december["lifting_days_per_week"] == 0


def test_months_of_the_made_up_athlete(conn):
    perfect_athlete(conn, SATURDAY)
    months = trends.months(conn, SATURDAY)
    assert [m["month"] for m in months] == ["2026-11", "2026-12", "2027-01"]
    december, january = months[1:]
    assert december["days_so_far"] == 31 and january["days_so_far"] == 16
    assert 4.5 <= december["lifting_days_per_week"] <= 5.5
    assert january["bodyweight_kg"] > december["bodyweight_kg"]
    assert 2700 < december["kcal"] < 2900 and december["nights_under_6h"] == 0
    assert december["easy_run_m_per_beat"] == pytest.approx(2.78 * 60 / 141, abs=0.01)      # not the tempo runs


def test_best_lifts_by_month_go_up(conn):
    perfect_athlete(conn, SATURDAY)
    bench = next(x for x in trends.lifts_by_month(conn, SATURDAY) if x["exercise"] == BENCH)
    best = list(bench["best_e1rm"].values())
    assert list(bench["best_e1rm"]) == ["2026-11", "2026-12", "2027-01"] and best == sorted(best)


def test_sets_per_week(conn):
    perfect_athlete(conn, SUNDAY + timedelta(days=3))
    weeks = trends.weekly_sets(conn, SUNDAY + timedelta(days=3))
    assert len(weeks) == trends.WEEKS and weeks[-1]["so_far"] and not weeks[-2]["so_far"]
    assert {k: weeks[-2][k] for k in ("push", "pull", "biceps", "legs")} == {"push": 24, "pull": 21, "biceps": 6, "legs": 9}
    assert weeks[-1]["push"] == 12                                       # only Monday so far


def test_a_leg_curl_is_not_biceps(conn):
    conn.execute("INSERT INTO strong_sets (date, workout_start, exercise, set_order, weight_kg, reps) VALUES "
                 "(?, 'a', 'Lying Leg Curl (Machine)', '1', 50, 10), (?, 'a', 'Bicep Curl (Cable)', 'W', 10, 10)",
                 (SUNDAY.isoformat(), SUNDAY.isoformat()))
    now = trends.weekly_sets(conn, SUNDAY)[-1]
    assert now["biceps"] == 0 and now["legs"] == 1                       # and warm-ups don't count
