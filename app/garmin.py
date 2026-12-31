"""Garmin Connect Personal API client + sync into SQLite.

Docs: https://developer.garmin.com/gc-developer-program/personal/
  - Your API key is traded for an access token (POST .../personal-api-key/token,
    header `Authorization: ApiKey <key>`). The reply is the token as plain text (a JWT).
  - Tokens last 24h. There are no refresh tokens: when one expires, ask for a new one.
  - Data calls send `Authorization: Bearer <token>` (confirmed against the live API).

Pull-only and read-only. Never prints the key or token.

CLI:
  uv run python -m app.garmin sync            # incremental sync (30 days the first time)
  uv run python -m app.garmin sync --days 30  # force re-pull of the last N days
  uv run python -m app.garmin status          # what's stored + last sync
"""

import argparse
import base64
import json
import os
import sqlite3
import sys
import time
from collections.abc import Iterator
from datetime import date, timedelta

import httpx
from dotenv import load_dotenv

from app import accounts, db

BASE_URL = "https://personal.connectapi.garmin.com"
TOKEN_PATH = "/personalapitoken-service/personal-api/personal-api-key/token"
API_KEY_PAGE = "https://connect.garmin.com/app/settings/personalApiToken"

DEFAULT_DAYS = 30      # how far back the first sync goes
OVERLAP_DAYS = 3       # re-pull the last few days every sync (see sync_window)
MAX_CATCHUP_DAYS = 365 # never pull more than a year in one go
REQUEST_PAUSE_S = 0.3  # small pause between calls so we don't hammer the API
TOKEN_MARGIN_S = 300   # treat a token as expired 5 min early

# Max days per request, from the Swagger docs. HRV has no documented limit,
# so we use 31 to be safe.
MAX_RANGE = {"sleep": 31, "hrv": 31, "daily": 365}


class GarminError(Exception):
    """Something went wrong talking to Garmin. The message is safe to show."""


class GarminAuthError(GarminError):
    pass


class GarminRateLimited(GarminError):
    pass


# --- date helpers (pure functions, easy to test) -----------------------------

def sync_window(last_synced: date | None, today: date, days: int | None = None) -> tuple[date, date]:
    """Decide which dates to pull.

    - First sync (nothing stored yet): the last DEFAULT_DAYS days.
    - Later syncs: from a few days *before* the last sync up to today. The overlap
      matters because recent days keep changing after the fact: last night's sleep
      shows up once your watch syncs, today's summary is still filling in, HRV
      status gets recalculated.
    - `days` forces a full re-pull of the last N days.
    """
    if days is not None:
        start = today - timedelta(days=days - 1)
    elif last_synced is None:
        start = today - timedelta(days=DEFAULT_DAYS - 1)
    else:
        start = last_synced - timedelta(days=OVERLAP_DAYS)
    start = max(start, today - timedelta(days=MAX_CATCHUP_DAYS - 1))
    return min(start, today), today


def chunk_ranges(start: date, end: date, max_days: int) -> Iterator[tuple[date, date]]:
    """Split [start, end] (inclusive) into pieces of at most max_days days."""
    while start <= end:
        piece_end = min(start + timedelta(days=max_days - 1), end)
        yield start, piece_end
        start = piece_end + timedelta(days=1)


def token_expiry(token: str) -> float:
    """Read the `exp` (expiry, unix seconds) claim from the JWT.

    A JWT is three base64 parts joined by dots; the middle one is JSON. We only
    read it to know when to fetch a new token; we don't verify it (Garmin does).
    Falls back to "23h from now" if the token isn't shaped as expected.
    """
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)  # restore stripped base64 padding
        return float(json.loads(base64.urlsafe_b64decode(payload))["exp"])
    except Exception:
        return time.time() + 23 * 3600


# --- API client --------------------------------------------------------------

class GarminClient:
    def __init__(self, api_key: str, conn: sqlite3.Connection, http: httpx.Client | None = None):
        if not api_key:
            raise GarminAuthError("GARMIN_API_KEY is empty. Put your key in .env.")
        self._api_key = api_key
        self._conn = conn
        self._http = http or httpx.Client(base_url=BASE_URL, timeout=30)
        self.requests_made = 0

    def _fetch_new_token(self) -> str:
        r = self._http.post(TOKEN_PATH, headers={"Authorization": f"ApiKey {self._api_key}"})
        self.requests_made += 1
        if r.status_code in (400, 401, 403):
            raise GarminAuthError(
                f"Garmin rejected your API key (HTTP {r.status_code}). It may be expired or "
                f"deleted. Create a new one at {API_KEY_PAGE} and "
                + ("connect Garmin again in Settings." if accounts.enabled() else "update .env.")
            )
        if r.status_code == 429:
            raise GarminRateLimited("Garmin says too many requests. Try again later.")
        if r.status_code != 200:
            raise GarminError(f"Token request failed (HTTP {r.status_code}).")
        token = r.text.strip().strip('"')
        db.kv_set(self._conn, "garmin_token", token)
        db.kv_set(self._conn, "garmin_token_exp", str(token_expiry(token)))
        return token

    def _token(self) -> str:
        """Reuse the stored token until it's about to expire."""
        token = db.kv_get(self._conn, "garmin_token")
        exp = float(db.kv_get(self._conn, "garmin_token_exp") or 0)
        if token and exp - time.time() > TOKEN_MARGIN_S:
            return token
        return self._fetch_new_token()

    def get(self, path: str, params: dict | None = None):
        """GET a data endpoint. Returns parsed JSON, or None for 'no data' (204)."""
        for attempt in (1, 2):
            if self.requests_made:
                time.sleep(REQUEST_PAUSE_S)
            r = self._http.get(path, params=params, headers={"Authorization": f"Bearer {self._token()}"})
            self.requests_made += 1
            if r.status_code == 401 and attempt == 1:
                # Token was revoked or expired early: forget it, get a new one, retry once.
                db.kv_delete(self._conn, "garmin_token")
                continue
            if r.status_code == 401:
                raise GarminAuthError(f"Garmin refused access. Check your API key at {API_KEY_PAGE}.")
            if r.status_code == 429:
                raise GarminRateLimited("Garmin says too many requests. Stopped syncing; try again later.")
            if r.status_code == 204:
                return None
            if r.status_code != 200:
                raise GarminError(f"GET {path} failed (HTTP {r.status_code}).")
            return r.json()
        raise GarminError("unreachable")


# --- turning Garmin replies into rows -----------------------------------------

def _dig(d: dict | None, *keys):
    """Safe nested lookup: _dig(x, "a", "b") is x["a"]["b"] or None."""
    for k in keys:
        if not isinstance(d, dict):
            return None
        d = d.get(k)
    return d


def _value(v):
    """Some fields come back as {"value": 1234, "goal": ...} instead of a plain
    number (e.g. movement.steps, despite what the Swagger docs suggest). Accept both."""
    return v.get("value") if isinstance(v, dict) else v


def activity_row(a: dict, synced_at: str) -> dict:
    start = a.get("startTimeLocal") or ""
    return {
        "activity_id": a["activityId"],
        "date": start[:10],
        "start_local": start,
        "type_key": _dig(a, "activityType", "typeKey"),
        "name": a.get("activityName"),
        "distance_m": a.get("distance"),
        "duration_s": a.get("duration"),
        "avg_speed_mps": a.get("averageSpeed"),
        "avg_hr": a.get("averageHR"),
        "max_hr": a.get("maxHR"),
        "calories": a.get("calories"),
        "raw": json.dumps(a),
        "synced_at": synced_at,
    }


def sleep_row(s: dict, synced_at: str) -> dict:
    return {
        "date": s["calendarDate"],
        "sleep_s": s.get("sleepTimeSeconds"),
        "deep_s": s.get("deepSleepSeconds"),
        "light_s": s.get("lightSleepSeconds"),
        "rem_s": s.get("remSleepSeconds"),
        "awake_s": s.get("awakeSleepSeconds"),
        "sleep_score": _dig(s, "sleepScores", "overall", "value"),
        "avg_hr": s.get("avgHeartRate"),
        "avg_stress": s.get("avgSleepStress"),
        "raw": json.dumps(s),
        "synced_at": synced_at,
    }


def hrv_row(h: dict, synced_at: str) -> dict:
    return {
        "date": h["calendarDate"],
        "last_night_avg": h.get("lastNightAvg"),
        "weekly_avg": h.get("weeklyAvg"),
        "status": h.get("status"),
        "raw": json.dumps(h),
        "synced_at": synced_at,
    }


def daily_row(d: dict, synced_at: str) -> dict:
    return {
        "date": d["calendarDate"],
        "resting_hr": _dig(d, "heartRate", "restingValue"),
        "steps": _value(_dig(d, "movement", "steps")),
        "stress_avg": _dig(d, "stress", "avgLevel"),
        "stress_max": _dig(d, "stress", "maxLevel"),
        "bb_min": _dig(d, "bodyBattery", "minValue"),
        "bb_max": _dig(d, "bodyBattery", "maxValue"),
        "bb_charged": _dig(d, "bodyBattery", "chargedValue"),
        "bb_drained": _dig(d, "bodyBattery", "drainedValue"),
        "calories_total": _dig(d, "calories", "burnedTotal"),
        "raw": json.dumps(d),
        "synced_at": synced_at,
    }


# --- sync --------------------------------------------------------------------

def _sync_activities(client: GarminClient, conn, start: date, end: date, synced_at: str) -> int:
    page_size, offset, count = 100, 0, 0
    for _ in range(20):  # hard stop: at most 2000 activities per sync
        items = client.get(
            "/activitylist-service/activities/search/activities",
            {"startDate": start.isoformat(), "endDate": end.isoformat(), "start": offset, "limit": page_size},
        ) or []
        for a in items:
            db.upsert(conn, "garmin_activities", activity_row(a, synced_at))
        count += len(items)
        if len(items) < page_size:
            break
        offset += page_size
    return count


def _sync_sleep(client, conn, start, end, synced_at) -> int:
    count = 0
    for a, b in chunk_ranges(start, end, MAX_RANGE["sleep"]):
        items = client.get(
            "/sleep-service/sleep/dailySleepSummariesByDate",
            {"startDate": a.isoformat(), "endDate": b.isoformat()},
        ) or []
        for s in items:
            if s.get("calendarDate"):
                db.upsert(conn, "garmin_sleep", sleep_row(s, synced_at))
                count += 1
    return count


def _sync_hrv(client, conn, start, end, synced_at) -> int:
    count = 0
    for a, b in chunk_ranges(start, end, MAX_RANGE["hrv"]):
        reply = client.get(f"/hrv-service/hrv/daily/{a.isoformat()}/{b.isoformat()}") or {}
        for h in reply.get("hrvSummaries") or []:
            if h.get("calendarDate"):
                db.upsert(conn, "garmin_hrv", hrv_row(h, synced_at))
                count += 1
    return count


def _sync_daily(client, conn, start, end, synced_at) -> int:
    count = 0
    for a, b in chunk_ranges(start, end, MAX_RANGE["daily"]):
        reply = client.get(
            "/usersummary-service/v2/dailysummaries",
            {"startDate": a.isoformat(), "endDate": b.isoformat()},
        ) or {}
        for d in reply.get("data") or []:
            if d.get("calendarDate"):
                db.upsert(conn, "garmin_daily", daily_row(d, synced_at))
                count += 1
    return count


SOURCES = {
    "activities": _sync_activities,
    "sleep": _sync_sleep,
    "hrv": _sync_hrv,
    "daily": _sync_daily,
}


def sync(conn: sqlite3.Connection, client: GarminClient, today: date | None = None,
         days: int | None = None) -> dict:
    """Sync every source. Returns {"counts": {...}, "ranges": {...}, "requests": n}.

    Each source is committed separately, so if Garmin fails halfway, what was
    already pulled is kept and the next sync picks up from there.
    """
    today = today or date.today()
    synced_at = db.now_iso()
    counts, ranges = {}, {}
    for name, fn in SOURCES.items():
        last = db.get_last_synced(conn, name)
        start, end = sync_window(date.fromisoformat(last) if last else None, today, days)
        counts[name] = fn(client, conn, start, end, synced_at)
        conn.commit()
        db.set_last_synced(conn, name, end.isoformat())
        ranges[name] = f"{start} → {end}"
    return {"counts": counts, "ranges": ranges, "requests": client.requests_made}


def api_key(conn: sqlite3.Connection) -> str:
    """My key from .env; with accounts on, the key this person saved in the app."""
    if accounts.enabled():
        return db.kv_get(conn, "garmin_api_key") or ""
    return os.getenv("GARMIN_API_KEY", "").strip()


def connect_key(conn: sqlite3.Connection, key: str, http: httpx.Client | None = None) -> None:
    """Save someone's key, after Garmin accepted it."""
    key = "".join(key.split())
    if not 8 <= len(key) <= 4000:
        raise GarminAuthError("That doesn't look like a Garmin key. Copy all of it.")
    GarminClient(key, conn, http)._fetch_new_token()
    db.kv_set(conn, "garmin_api_key", key)


def disconnect(conn: sqlite3.Connection) -> None:
    for k in ("garmin_api_key", "garmin_token", "garmin_token_exp"):
        db.kv_delete(conn, k)


def run_sync(days: int | None = None) -> dict:
    """Load .env, open the DB and sync. Used by the CLI and the /api/sync route."""
    load_dotenv()
    conn = db.connect()
    try:
        client = GarminClient(api_key(conn), conn)
        return sync(conn, client, days=days)
    finally:
        conn.close()


# --- CLI ---------------------------------------------------------------------

def _print_status() -> None:
    conn = db.connect()
    try:
        print(f"DB: {db.db_path()}")
        for s in db.table_stats(conn):
            span = f"{s['first']} → {s['last']}" if s["rows"] else "empty"
            print(f"  {s['table']:<18} {s['rows']:>4} rows   {span}")
        for source in SOURCES:
            print(f"  last synced {source:<10} {db.get_last_synced(conn, source) or 'never'}")
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.garmin", description="Garmin sync")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_sync = sub.add_parser("sync", help="pull new Garmin data into SQLite")
    p_sync.add_argument("--days", type=int, help="force re-pull of the last N days")
    sub.add_parser("status", help="show what's stored")
    args = parser.parse_args(argv)

    if args.cmd == "status":
        _print_status()
        return 0

    try:
        result = run_sync(days=args.days)
    except GarminError as e:
        print(f"Sync failed: {e}", file=sys.stderr)
        return 1
    except httpx.HTTPError as e:
        print(f"Sync failed: couldn't reach Garmin ({type(e).__name__}). Check your internet.", file=sys.stderr)
        return 1
    print(f"Synced ({result['requests']} requests to Garmin):")
    for name, n in result["counts"].items():
        print(f"  {name:<10} {n:>4}   {result['ranges'][name]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
