"""Push notifications: keys, subscriptions, sending (to a fake push service), the daily
once-per-kind rule, settings, and the routes. The rules themselves: test_notify_rules.py."""

import json
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from pywebpush import WebPushException

from app import db, notify

SUB = {"endpoint": "https://web.push.apple.com/abc", "keys": {"p256dh": "pk", "auth": "au"}}
NOW = datetime(2026, 12, 5, 21, 15)          # a Saturday evening


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setenv("COACH_DB", str(tmp_path / "coach.db"))
    monkeypatch.setattr(notify, "_contact", lambda: "mailto:test@example.com")
    c = db.connect()
    yield c
    c.close()


class FakePush:
    """Stands in for pywebpush.webpush: records messages, or fails with a status code."""

    def __init__(self, status=None):
        self.messages, self.status = [], status

    def __call__(self, subscription_info, data, **kw):
        if self.status:
            resp = type("R", (), {"status_code": self.status})()
            raise WebPushException("push failed", response=resp)
        assert kw["vapid_private_key"] and kw["vapid_claims"]["sub"]
        self.messages.append(json.loads(data))


def test_keys_are_made_once_and_kept(conn):
    pub, priv = notify.keys(conn)
    assert len(pub) == 87 and notify.keys(conn) == (pub, priv)


def test_only_real_subscriptions_are_stored(conn):
    with pytest.raises(notify.PushError):
        notify.subscribe(conn, {"endpoint": "nope"})
    notify.subscribe(conn, SUB, "iPhone")
    notify.subscribe(conn, SUB, "iPhone")                # same phone again: still one
    assert notify.status(conn)["devices"] == ["iPhone"]


def test_send_reaches_every_device_and_forgets_gone_ones(conn):
    notify.subscribe(conn, SUB)
    fake = FakePush()
    assert notify.send(conn, "Hi", "there", sender=fake)["sent"] == 1
    assert fake.messages == [{"title": "Hi", "body": "there", "url": "/"}]
    r = notify.send(conn, "Hi", "there", sender=FakePush(status=410))      # phone unsubscribed
    assert r["removed"] == 1 and notify.status(conn)["devices"] == []


def test_run_sends_each_kind_once_a_day_and_respects_settings(conn, monkeypatch):
    notify.subscribe(conn, SUB)
    monkeypatch.setattr(notify.notify_rules, "due", lambda f: [
        {"kind": "evening", "title": "Did you train?", "body": "b"},
        {"kind": "saturday", "title": "Review day", "body": "b"},
    ])
    notify.set_prefs(conn, {"saturday": False})
    fake = FakePush()
    first = notify.run(NOW, sender=fake)
    assert [m["kind"] for m in first["sent"]] == ["evening"]               # saturday is switched off
    assert notify.run(NOW.replace(minute=30), sender=fake)["sent"] == []   # already sent today
    assert len(fake.messages) == 1


def test_run_without_devices_does_nothing(conn):
    assert notify.run(NOW)["sent"] == []


def test_facts_describe_today(conn):
    conn.execute("INSERT INTO strong_sets (date, workout_start, exercise, set_order, weight_kg, reps) "
                 "VALUES ('2026-12-05', '2026-12-05 18:00:00', 'Bench Press (Barbell)', '1', 80, 6)")
    conn.commit()
    f = notify.facts(conn, NOW)
    assert (f["weekday"], f["hour"], f["lifted_today"], f["checkin_today"]) == ("Saturday", 21, True, None)
    assert f["backup_stale"] is False and f["claude_login_days_left"] is None


def test_routes(conn):
    from app.main import app
    client = TestClient(app)
    assert "showNotification" in client.get("/sw.js").text
    assert len(client.get("/api/push").json()["public_key"]) == 87
    assert client.post("/api/push/subscribe", json={"subscription": {"endpoint": "x"}}).status_code == 400
    assert client.post("/api/push/subscribe", json={"subscription": SUB, "device": "iPhone"}).json()["devices"] == ["iPhone"]
    assert client.post("/api/push/prefs", json={"evening": False, "nonsense": True}).json()["prefs"] == \
        {"broke": True, "saturday": True, "evening": False}
    assert client.post("/api/push/unsubscribe", json={"endpoint": SUB["endpoint"]}).json()["devices"] == []
    assert client.post("/api/push/test").status_code == 502                 # nobody to send to


def test_no_review_reminder_in_the_first_days():
    f = {"weekday": "Saturday", "hour": 10, "today_title": "Rest", "lift_planned_today": False, "lifted_today": False, "checkin_today": None,
         "backup_stale": False, "backup_error": None, "accounts": True, "has_plan": True, "claude_login_days_left": None}
    from app import notify_rules
    assert not notify_rules.due({**f, "days_here": 2})
    assert [m["kind"] for m in notify_rules.due({**f, "days_here": 9})] == ["saturday"]
    assert [m["kind"] for m in notify_rules.due(f)] == ["saturday"]             # the single-person app
