"""Tests for which old conversations the coach sees (app/chats.py)."""

import json
from datetime import date, timedelta

import pytest

from app import chats, db

TODAY = date(2026, 12, 31)


def chat(days_ago: int, question: str, answer: str = "Yes.") -> dict:
    return {"date": (TODAY - timedelta(days=days_ago)).isoformat(), "question": question, "answer": answer}


def questions(question: str, old: list[dict]) -> list[str]:
    return [c["question"] for c in chats.pick(question, old, TODAY)]


@pytest.mark.parametrize("text, expected", [
    ("Why is my bench stuck?", {"bench"}),
    ("I slept badly", {"sleep"}),
    ("My elbow hurts on curls", {"health", "biceps"}),
    ("What do you think of the early bird?", set()),        # no "ear", no "arm", no "ill" inside other words
    ("still thinking about it", set()),
])
def test_topics(text, expected):
    assert chats.topics(text) == expected


def test_a_follow_up_gets_the_last_chats():
    old = [chat(0, "Swap today?"), chat(1, "Am I eating enough?"), chat(2, "Bench stuck?")]
    assert questions("And tomorrow instead?", old) == ["Swap today?", "Am I eating enough?"]


def test_an_old_chat_comes_back_when_its_the_same_subject():
    old = [chat(20, "Am I eating enough?"), chat(30, "Why is my bench stuck?"), chat(40, "How are my runs?")]
    assert questions("Bench again: 3 weeks no progress", old) == ["Why is my bench stuck?"]
    assert questions("Good morning", old) == []


def test_only_the_question_decides_the_subject():
    assert questions("Bench stuck?", [chat(20, "Rate my week", "Your bench is up. Eat more.")]) == []


def test_never_more_than_the_limits():
    many = [chat(i + 10, f"Bench question {i}") for i in range(9)]
    assert len(questions("Bench?", many)) == chats.MAX_CHATS
    long = [chat(i + 10, f"Bench question {i}", "x" * 2000) for i in range(4)]
    assert len(questions("Bench?", long)) == chats.MAX_CHARS // 2000


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setenv("COACH_DB", str(tmp_path / "test.db"))
    c = db.connect()
    yield c
    c.close()


def save(conn, kind, days_ago, response, question=None, status="done"):
    conn.execute("INSERT INTO coach_runs (kind, created_at, status, question, response_json, plan_status) VALUES (?, ?, ?, ?, ?, 'applied')",
                 (kind, f"{TODAY - timedelta(days=days_ago)}T10:00:00+00:00", status, question, json.dumps(response)))
    conn.commit()


def test_a_question_gets_the_last_review_in_full_and_older_ones_in_one_line(conn):
    for days_ago in (19, 12, 5):
        save(conn, "review", days_ago, {"headline": f"H{days_ago}", "focus": ["Eat"], "slacking": ["Legs"], "plan_changes": []})
    reviews = chats.for_coach(conn, TODAY, "Hi")["previous_reviews"]
    assert [r["headline"] for r in reviews] == ["H5", "H12", "H19"]
    assert reviews[0]["slacking"] == ["Legs"] and "slacking" not in reviews[1]
    assert reviews[1]["his_answer_to_the_plan"] == "applied"


def test_a_review_gets_this_weeks_chats_shortened(conn):
    save(conn, "ask", 20, {"answer": "Old"}, "Long ago")
    save(conn, "ask", 3, {"answer": "y" * 3000, "plan_changes": [{"change": "Legs to Friday", "why": "Missed"}]}, "Missed legs")
    save(conn, "ask", 1, {}, "Failed one", status="error")
    got = chats.for_coach(conn, TODAY)["previous_questions"]
    assert [c["question"] for c in got] == ["Missed legs"]
    assert len(got[0]["answer"]) == chats.MAX_ANSWER_IN_REVIEW and got[0]["plan_changes"] == ["Legs to Friday"]
