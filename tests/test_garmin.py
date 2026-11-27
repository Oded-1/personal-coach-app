"""Tests for Garmin sync logic. They use a fake Garmin (httpx.MockTransport),
so they never call the real API or need your key."""

import base64
import json
import time
from datetime import date

import httpx
import pytest

from app import db, garmin

TODAY = date(2026, 11, 27)


def make_jwt(exp: float) -> str:
    """A fake JWT with only an `exp` claim (enough for token_expiry)."""
    def b64(obj):
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).decode().rstrip("=")
    return f"{b64({'alg': 'none'})}.{b64({'exp': exp})}.sig"


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setattr(garmin, "REQUEST_PAUSE_S", 0)  # keep tests fast
    c = db.connect(tmp_path / "test.db")
    yield c
    c.close()


class FakeGarmin:
    """Answers like Garmin does, and records every request it gets."""

    def __init__(self):
        self.calls: list[httpx.Request] = []
        self.token_calls = 0
        self.reject_next_data_call = False

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        path = request.url.path
        if path == garmin.TOKEN_PATH:
            self.token_calls += 1
            assert request.headers["Authorization"] == "ApiKey test-key"
            return httpx.Response(200, text=make_jwt(time.time() + 86400))
        assert request.headers["Authorization"].startswith("Bearer ")
        if self.reject_next_data_call:
            self.reject_next_data_call = False
            return httpx.Response(401)
        if path.startswith("/activitylist-service"):
            return httpx.Response(200, json=[{
                "activityId": 1, "activityName": "Easy run", "startTimeLocal": "2026-11-25 07:00:00",
                "activityType": {"typeKey": "running"}, "distance": 5000.0, "duration": 1800.0,
                "averageSpeed": 2.78, "averageHR": 145.0,
            }])
        if path.startswith("/sleep-service"):
            return httpx.Response(200, json=[{
                "calendarDate": "2026-11-26", "sleepTimeSeconds": 27000,
                "sleepScores": {"overall": {"value": 81}},
            }])
        if path.startswith("/hrv-service"):
            return httpx.Response(200, json={"hrvSummaries": [
                {"calendarDate": "2026-11-26", "lastNightAvg": 62, "weeklyAvg": 58, "status": "BALANCED"},
            ]})
        if path.startswith("/usersummary-service"):
            return httpx.Response(200, json={"data": [{
                "calendarDate": "2026-11-26", "heartRate": {"restingValue": 52},
                "bodyBattery": {"minValue": 15, "maxValue": 88}, "stress": {"avgLevel": 30},
                # real Garmin shape: steps is an object, not a number
                "movement": {"steps": {"value": 9500, "goal": 8000}},
            }]})
        return httpx.Response(404)

    def client(self, conn) -> garmin.GarminClient:
        http = httpx.Client(base_url=garmin.BASE_URL, transport=httpx.MockTransport(self.handler))
        return garmin.GarminClient("test-key", conn, http=http)


# --- pure helpers --------------------------------------------------------------

def test_first_sync_pulls_30_days():
    assert garmin.sync_window(None, TODAY) == (date(2026, 10, 29), TODAY)


def test_later_sync_pulls_from_last_sync_minus_overlap():
    assert garmin.sync_window(date(2026, 11, 25), TODAY) == (date(2026, 11, 22), TODAY)


def test_forced_days():
    assert garmin.sync_window(date(2026, 11, 25), TODAY, days=7) == (date(2026, 11, 21), TODAY)


def test_catchup_is_capped_at_a_year():
    start, _ = garmin.sync_window(date(2020, 1, 1), TODAY)
    assert (TODAY - start).days == garmin.MAX_CATCHUP_DAYS - 1


def test_chunk_ranges_splits_inclusive_ranges():
    chunks = list(garmin.chunk_ranges(date(2026, 1, 1), date(2026, 3, 5), 31))
    assert chunks == [
        (date(2026, 1, 1), date(2026, 1, 31)),
        (date(2026, 2, 1), date(2026, 3, 3)),
        (date(2026, 3, 4), date(2026, 3, 5)),
    ]


def test_token_expiry_reads_jwt_exp():
    assert garmin.token_expiry(make_jwt(1_800_000_000)) == 1_800_000_000


def test_token_expiry_falls_back_for_weird_tokens():
    assert garmin.token_expiry("not-a-jwt") > time.time() + 22 * 3600


# --- sync against the fake Garmin -------------------------------------------------

def test_sync_stores_rows(conn):
    fake = FakeGarmin()
    result = garmin.sync(conn, fake.client(conn), today=TODAY)

    assert result["counts"] == {"activities": 1, "sleep": 1, "hrv": 1, "daily": 1}
    run = conn.execute("SELECT * FROM garmin_activities").fetchone()
    assert (run["type_key"], run["distance_m"], run["date"]) == ("running", 5000.0, "2026-11-25")
    assert conn.execute("SELECT sleep_score FROM garmin_sleep").fetchone()[0] == 81
    assert tuple(conn.execute("SELECT resting_hr, bb_max, steps FROM garmin_daily").fetchone()) == (52, 88, 9500)
    assert db.get_last_synced(conn, "sleep") == TODAY.isoformat()


def test_syncing_twice_makes_no_duplicates(conn):
    fake = FakeGarmin()
    garmin.sync(conn, fake.client(conn), today=TODAY)
    garmin.sync(conn, fake.client(conn), today=TODAY)
    assert conn.execute("SELECT COUNT(*) FROM garmin_activities").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM garmin_sleep").fetchone()[0] == 1


def test_token_is_reused_across_syncs(conn):
    fake = FakeGarmin()
    garmin.sync(conn, fake.client(conn), today=TODAY)
    garmin.sync(conn, fake.client(conn), today=TODAY)
    assert fake.token_calls == 1  # second sync reused the stored token


def test_expired_token_is_replaced(conn):
    db.kv_set(conn, "garmin_token", make_jwt(time.time() - 10))
    db.kv_set(conn, "garmin_token_exp", str(time.time() - 10))
    fake = FakeGarmin()
    garmin.sync(conn, fake.client(conn), today=TODAY)
    assert fake.token_calls == 1


def test_401_gets_new_token_and_retries_once(conn):
    fake = FakeGarmin()
    fake.reject_next_data_call = True
    result = garmin.sync(conn, fake.client(conn), today=TODAY)
    assert fake.token_calls == 2
    assert result["counts"]["activities"] == 1


def test_bad_api_key_gives_clear_error(conn):
    http = httpx.Client(base_url=garmin.BASE_URL, transport=httpx.MockTransport(lambda r: httpx.Response(401)))
    client = garmin.GarminClient("bad-key", conn, http=http)
    with pytest.raises(garmin.GarminAuthError, match="new one"):
        garmin.sync(conn, client, today=TODAY)


def test_first_sync_uses_few_requests(conn):
    fake = FakeGarmin()
    garmin.sync(conn, fake.client(conn), today=TODAY)
    # 1 token + activities + sleep + hrv + daily (30 days fits in one call each)
    assert len(fake.calls) == 5
