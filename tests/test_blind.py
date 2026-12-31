"""Tests written by another AI (bench/blind.py): does the file turn into data, and is grading fair?"""

import json
import re
from datetime import timedelta

import pytest

from app import coach, db
from bench import blind, coach_eval
from bench.coach_cases import SUNDAY


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setenv("COACH_DB", str(tmp_path / "test.db"))
    monkeypatch.setattr(coach, "_maybe_sync", lambda: None)


def example() -> dict:
    """The example in the prompt we send to the other AI."""
    text = (coach_eval.ROOT / "bench" / "blind-prompt.md").read_text()
    return json.loads(re.search(r"```json\n(.*?)```", text, re.S)[1])


def snapshot(changes: list[dict], today="Wednesday") -> dict:
    data = example()["cases"][0] | {"changes": changes, "today": today}
    case = blind.as_case(blind.BlindCase.model_validate(data))
    conn = coach_eval.prepare(case)
    return coach.build_snapshot(conn, case.today, "ask", case.question)


def test_the_example_in_the_prompt_works(tmp_path):
    file = tmp_path / "cases.json"
    file.write_text(json.dumps(example()))
    case = blind.load_cases(file)[0]
    snap = snapshot([c.model_dump() for c in case.changes])
    curls = next(x for x in snap["lift_progress"] if x["exercise"] == "Bicep Curl (Cable)")["last_sessions"]
    assert "25x7" in curls[-1]
    assert "elbow" in json.dumps(snap["training_log_last_28_days"][-1])
    assert "situation" not in snap and "must" not in json.dumps(list(snap))


def test_the_prompt_lists_every_change():
    text = (coach_eval.ROOT / "bench" / "blind-prompt.md").read_text()
    kinds = {c.model_fields["change"].annotation.__args__[0] for c in blind.Change.__args__[0].__args__}
    assert all(f"| `{k}` |" in text for k in kinds) and len(kinds) == 11


def test_each_change_reaches_the_coach():
    s = snapshot([
        {"change": "no_workout", "days_ago": [3], "reason": "sick"},
        {"change": "night", "days_ago": [0, 1], "sleep_hours": 4, "hrv": 50, "body_battery": 20, "resting_hr": 60},
        {"change": "bodyweight", "days_ago": 0, "kg": 71},
        {"change": "no_weigh_ins", "days_ago": [1, 2]},
        {"change": "food", "days_ago": [1], "kcal": 1500, "protein_g": 60},
        {"change": "food", "days_ago": [2]},
        {"change": "run", "days_ago": 1, "km": 5, "minutes": 27, "avg_hr": 165},
        {"change": "workout", "days_ago": 2, "lifts": [{"exercise": "Bench Press (Barbell)", "sets": [[70, 5]]}]},
        {"change": "remembered", "days_ago": 9, "kind": "injury", "text": "Left knee"},
        {"change": "earlier_chat", "days_ago": 4, "question": "Swap?", "answer": "No."},
    ])
    assert s["checkins_last_14_days"][0]["reason"] == "sick"
    assert s["recovery_last_14_days"][-1]["sleep_h"] == 4 and s["recovery_last_14_days"][-1]["hrv"] == 50
    assert s["data_freshness"]["weighins_last_7_days"] == 5
    by_day = {d["date"]: d["kcal"] for d in s["nutrition"]["logged_days"]}
    tuesday = SUNDAY + timedelta(days=2)
    assert by_day[tuesday.isoformat()] == 1500 and (tuesday - timedelta(days=1)).isoformat() not in by_day
    assert s["runs_last_28_days"][-1]["too_hard"] is True
    assert [w["exercises"] for w in s["training_log_last_28_days"]][-2] == {"Bench Press (Barbell)": "70x5"}
    assert s["notebook"]["standing_notes"][0]["text"] == "Left knee"
    assert s["coach_history"]["previous_questions"][0]["answer"] == "No."


def test_changing_one_lift_keeps_the_order():
    s = snapshot([{"change": "lift_result", "days_ago": 2, "exercise": "Bench Press (Barbell)", "sets": [[80, 4]]}])
    monday = s["training_log_last_28_days"][-2]["exercises"]
    assert list(monday)[0] == "Bench Press (Barbell)" and monday["Bench Press (Barbell)"] == "80x4"


@pytest.mark.parametrize("text, problem", [("not json", "valid JSON"), ('{"cases": [{"id": "a"}]}', "problems")])
def test_a_broken_file_says_what_to_send_back(tmp_path, text, problem):
    file = tmp_path / "cases.json"
    file.write_text(text)
    with pytest.raises(SystemExit, match=problem):
        blind.load_cases(file)


def test_a_typo_in_a_change_is_an_error():
    with pytest.raises(ValueError):
        snapshot([{"change": "night", "days_ago": [1], "sleep": 4}])


def test_must_not_counts_the_other_way_round():
    case = blind.BlindCase.model_validate(example()["cases"][0])          # 2 must, 1 must_not
    answered = {"raw": {"answer": "."}, "error": None}
    reply = {"verdicts": [{"item": 0, "number": n, "evidence": "x", "is_true": True} for n in range(3)]}
    assert [g["ok"] for g in blind.grade([(case, answered)], lambda *a: reply)[0].values()] == [True, True, False]
    missing = blind.grade([(case, answered)], lambda *a: {"verdicts": []})[0]
    assert not any(g["ok"] for g in missing.values())                     # not graded never counts as passed


def test_grades_land_on_the_right_situation():
    a, b, c = (blind.BlindCase.model_validate(example()["cases"][0] | {"id": f"case-{x}"}) for x in "abc")
    answered, failed = {"raw": {"answer": "."}, "error": None}, {"raw": None, "error": "limit reached"}
    sent = {}

    def asker(task, data):
        sent.update(data)
        return {"verdicts": [{"item": 1, "number": 0, "evidence": "c did it", "is_true": True}]}

    grades = blind.grade([(a, answered), (b, failed), (c, answered)], asker)
    assert len(sent["items"]) == 2                                        # nothing to grade without an answer
    assert [list(g.values())[0]["ok"] for g in grades] == [False, False, True]
    assert list(grades[1].values())[0]["evidence"] == "limit reached"


def test_the_report_never_names_a_hidden_case(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(blind, "RESULTS", tmp_path)
    cases = [blind.BlindCase.model_validate(example()["cases"][0] | {"id": f"case-{i}"}) for i in range(4)]
    hidden = blind.hidden_ids(cases)
    assert len(hidden) == 2 and hidden == blind.hidden_ids(cases)
    for c in cases:
        blind.save("r", c.id, {"raw": {}, "error": None, "grades": {"must: x": {"ok": False, "evidence": f"secret {c.id}"}}})
    blind.report("r", cases)
    out = capsys.readouterr().out
    assert not any(i in out for i in hidden)
    assert "hidden 0/2" in out


def test_compare_counts_only_what_both_runs_have(tmp_path, monkeypatch):
    monkeypatch.setattr(blind, "RESULTS", tmp_path)
    cases = [blind.BlindCase.model_validate(example()["cases"][0] | {"id": f"case-{i}"}) for i in range(4)]
    for run, graded in (("a", 4), ("b", 3)):
        for c in cases[:graded]:
            blind.save(run, c.id, {"raw": {}, "error": None, "grader": blind.GRADER, "grades": {"must: x": {"ok": True, "evidence": ""}}})
    text = blind.compare("a", "b", cases)
    assert "3 of 4" in text
    totals = [sum(int(x) for x in re.findall(r"/(\d+)", line)) for line in text.splitlines()[1:]]
    assert totals == [3, 3]


def test_the_daily_limit_stops_right_away(monkeypatch):
    calls = []
    reply = blind.httpx.Response(429, text='{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}')
    monkeypatch.setattr(blind.httpx, "post", lambda *a, **k: calls.append(1) or reply)
    with pytest.raises(RuntimeError, match="tomorrow"):
        blind.ask_gemini("task", {})
    assert len(calls) == 1


def test_unanswered_questions_are_mentioned():
    case = blind.BlindCase.model_validate(example()["cases"][0])
    assert "1 got no answer" in blind._summary({case.id: {"raw": None, "error": "limit", "grades": {}}}, [case])


def test_plain_claude_gets_none_of_our_rules(monkeypatch):
    monkeypatch.setattr(coach, "PROMPTS_DIR", coach.PROMPTS_DIR)           # put back after the test
    blind.use_plain_claude()
    seen = {}
    case = blind.as_case(blind.BlindCase.model_validate(example()["cases"][0]))
    coach_eval.ask(case, runner=lambda task, *a: seen.setdefault("task", task) and
                   {"answer": "x", "plan_changes": [], "updated_week_plan": None})
    assert seen["task"] == blind.PLAIN_TASK
    assert db.connect() is not None
