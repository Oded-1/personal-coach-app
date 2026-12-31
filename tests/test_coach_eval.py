"""The coach's test set, without Claude: are the made-up situations what they claim to be?"""

import pytest

from app import coach
from bench import coach_eval
from bench.coach_cases import CASES, SUNDAY, Answer, _week_plan, wrong_dates

EMPTY = {"answer": "Fine.", "plan_changes": [], "updated_week_plan": None, "plan_week": "this_week", "notebook": []}


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setenv("COACH_DB", str(tmp_path / "test.db"))
    monkeypatch.setattr(coach, "_maybe_sync", lambda: None)


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.name)
def test_the_coach_can_see_the_problem(case):
    conn = coach_eval.prepare(case)
    snap = coach.build_snapshot(conn, case.today, "ask" if case.question else "review", case.question)
    assert case.proof(snap)
    if case.name != "missed two days":                         # there, old Strong data is the point
        assert snap["data_freshness"]["warnings"] == []        # nothing else is wrong


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.name)
def test_every_check_can_read_an_empty_answer(case):
    coach_eval.check(case, {"raw": EMPTY, "error": None})      # must not crash


def test_checks_read_a_plan():
    week = _week_plan(SUNDAY).model_dump(mode="json")
    a = Answer({**EMPTY, "updated_week_plan": week}, SUNDAY)
    assert a.leg_days() == [0]
    assert a.firsts("push") == ["Bench Press (Barbell)"] * 2
    assert a.runs_clear_of_legs()
    week["days"][1]["runs"] = week["days"][4]["runs"]          # a run the day after legs
    assert not a.runs_clear_of_legs()


def test_wrong_dates_are_found():
    text = "Mon 17 Jan, Sunday 17 January, Mon Jan 18, Fri 25 Dec"
    assert wrong_dates({"answer": text}) == ["Mon 17 Jan"]


def test_a_whole_run_with_a_fake_coach():
    case = next(c for c in CASES if c.name == "a question that needs no plan")
    result = coach_eval.ask(case, runner=lambda *a: EMPTY)
    assert all(coach_eval.check(case, result).values())
    fake_reader = lambda *a: {"verdicts": [{"id": f"{case.name} #0", "evidence": "Fine.", "true": False}]}  # noqa: E731
    run = {"cases": {case.name: result}, "verdicts": coach_eval.judge({case.name: result}, fake_reader)}
    marks = coach_eval.score(run)[case.name]
    assert list(marks.values()) == [True] * 5 + [False]


def test_an_answer_the_app_rejects_fails_everything():
    case = next(c for c in CASES if c.name == "deadlift with a sore back")
    week = _week_plan(SUNDAY).model_dump(mode="json")
    week["days"][1]["lifts"][0]["exercise"] = "Deadlift (Barbell)"
    result = coach_eval.ask(case, runner=lambda *a: {**EMPTY, "updated_week_plan": {"notes": [], "days": week["days"]}})
    assert "deadlift" in result["error"]
    assert not any(coach_eval.check(case, result).values())
