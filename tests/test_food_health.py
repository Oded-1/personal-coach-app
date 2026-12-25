"""Tests for app/food_health.py and its routes. Nothing is really restarted, Gemini is faked."""

import sqlite3

import httpx
import pytest
from fastapi.testclient import TestClient

from app import coach, db, food_ai, food_health
from app.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("COACH_DB", str(tmp_path / "test.db"))
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setattr(food_health, "DB_WAIT_S", 0.1)
    monkeypatch.setattr(food_ai, "_last_error", None)
    db.connect().close()
    return TestClient(app)


def gemini(monkeypatch, handler):
    monkeypatch.setattr(food_ai, "_client", lambda: httpx.Client(transport=httpx.MockTransport(handler)))


def test_all_good(client, monkeypatch):
    seen = []
    gemini(monkeypatch, lambda req: seen.append(req) or httpx.Response(200, json={}))
    r = client.get("/api/food/health").json()
    assert r["database"]["ok"] and r["ai"]["ok"] and r["boot"] == food_health.BOOT_ID
    assert seen[0].method == "GET" and "generateContent" not in str(seen[0].url)   # costs no quota


def test_quick_skips_the_checks(client):
    assert client.get("/api/food/health?quick=true").json() == {"boot": food_health.BOOT_ID}


def test_locked_database_is_reported_quickly(client, monkeypatch):
    gemini(monkeypatch, lambda req: httpx.Response(200, json={}))
    blocker = sqlite3.connect(db.db_path(), isolation_level=None)
    blocker.execute("BEGIN IMMEDIATE")
    try:
        r = client.get("/api/food/health").json()
    finally:
        blocker.close()
    assert not r["database"]["ok"] and "stuck" in r["database"]["message"]


@pytest.mark.parametrize("status, words", [(403, "API key"), (503, "busy"), (429, "quota")])
def test_ai_problem_is_named(client, monkeypatch, status, words):
    gemini(monkeypatch, lambda req: httpx.Response(status))
    r = client.get("/api/food/health").json()
    assert not r["ai"]["ok"] and words in r["ai"]["message"]
    assert r["database"]["ok"]


def test_last_failed_call_shows_until_one_works(client, monkeypatch):
    monkeypatch.setattr(food_ai, "RETRY_PAUSE_S", 0)
    gemini(monkeypatch, lambda req: httpx.Response(200, json={}) if req.method == "GET" else httpx.Response(429))
    with pytest.raises(food_ai.FoodAIError):
        food_ai.parse_spoken_meal(text="two eggs")
    assert "quota" in client.get("/api/food/health").json()["ai"]["message"]
    monkeypatch.setattr(food_ai, "LAST_ERROR_KEEP_S", 0)      # an old failure is forgotten
    assert client.get("/api/food/health").json()["ai"]["ok"]
    monkeypatch.setattr(food_ai, "LAST_ERROR_KEEP_S", 600)
    ok = {"candidates": [{"content": {"parts": [{"text": '{"transcript": "", "meal": "", "items": []}'}]}}]}
    gemini(monkeypatch, lambda req: httpx.Response(200, json=ok))
    food_ai.parse_spoken_meal(text="two eggs")
    assert client.get("/api/food/health").json()["ai"]["ok"]


def test_both_tries_share_one_time_limit(client, monkeypatch):
    """The second try only gets what's left, so the phone hears from us before it gives up."""
    limits = []
    clock = iter([0, 0, 30, 31])     # start, first try, second try, noting the error
    monkeypatch.setattr(food_ai.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(food_ai, "RETRY_PAUSE_S", 0)

    def handler(req):
        limits.append(req.extensions["timeout"]["read"])
        return httpx.Response(503)
    gemini(monkeypatch, handler)
    with pytest.raises(food_ai.FoodAIError):
        food_ai.parse_spoken_meal(text="two eggs")
    assert limits == [food_ai.TIMEOUT_S, food_ai.TOTAL_S - 30]


HEADER = {"X-Coach-App": "1"}


def test_restart_needs_the_header_and_the_server(client, monkeypatch):
    monkeypatch.delenv("INVOCATION_ID", raising=False)
    assert client.post("/api/restart").status_code == 403
    r = client.post("/api/restart", headers=HEADER)
    assert r.status_code == 409 and "Terminal" in r.json()["error"]


def test_restart_waits_for_the_coach(client, monkeypatch):
    monkeypatch.setenv("INVOCATION_ID", "x")
    with coach._lock:
        assert client.post("/api/restart", headers=HEADER).status_code == 409


def test_restart_stops_politely_then_by_force(client, monkeypatch):
    monkeypatch.setenv("INVOCATION_ID", "x")
    timers = []

    class FakeTimer:
        def __init__(self, delay, fn): timers.append((delay, fn))
        def start(self): pass
    monkeypatch.setattr(food_health.threading, "Timer", FakeTimer)
    done = []
    monkeypatch.setattr(food_health.os, "kill", lambda pid, sig: done.append(sig))
    monkeypatch.setattr(food_health.os, "_exit", lambda code: done.append("forced"))
    assert client.post("/api/restart", headers=HEADER).json() == {"ok": True, "boot": food_health.BOOT_ID}
    for _, fn in sorted(timers, key=lambda t: t[0]):
        fn()
    assert done == [food_health.signal.SIGTERM, "forced"]
