"""Fitbit (Fitbit Air and the others) through the Google Health API.

Docs: https://developers.google.com/health. Google's normal "Sign in and allow" flow (OAuth 2):

  1. connect_url(): we send the person to Google with a random `state` and a PKCE challenge.
  2. Google sends them back to /connect/fitbit/callback with a one-time code.
  3. finish(): we swap the code for a refresh token (kept in that person's own database) and
     use that to get one-hour access tokens from then on.

Read only: sleep, heart measurements and activity. The numbers go into the same tables Garmin's
do, so readiness, charts and the coach work the same. Fitbit has no Body Battery.

In .env: GOOGLE_HEALTH_CLIENT_ID, GOOGLE_HEALTH_CLIENT_SECRET, PUBLIC_URL.
"""

import base64
import hashlib
import json
import os
import secrets
import sqlite3
import time
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlencode

import httpx

from app import accounts, db

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
API = "https://health.googleapis.com/v4/users/me"
SCOPE = "https://www.googleapis.com/auth/googlehealth."
SCOPES = [SCOPE + s for s in ("sleep.readonly", "health_metrics_and_measurements.readonly", "activity_and_fitness.readonly")]
CALLBACK = "/connect/fitbit/callback"
FIRST_DAYS, OVERLAP_DAYS = 30, 3
MAX_PAGES = 20
RUNS = {"RUNNING": "running", "TREADMILL": "treadmill_running", "TREADMILL_RUN": "treadmill_running", "INCLINE_RUN": "treadmill_running",
        "TRAIL_RUN": "trail_running", "TRACK_RUN": "track_running", "STROLLER_RUN": "running"}
LIFTING = {"STRENGTH_TRAINING", "FREE_WEIGHTS", "WEIGHTLIFTING", "WEIGHTS", "FUNCTIONAL_STRENGTH_TRAINING", "OLYMPIC_WEIGHTLIFTING", "BODY_WEIGHT"}


class FitbitError(Exception):
    """str(e) is fit to show."""


def configured() -> bool:
    return all(os.getenv(k) for k in ("GOOGLE_HEALTH_CLIENT_ID", "GOOGLE_HEALTH_CLIENT_SECRET", "PUBLIC_URL"))


def connected(conn: sqlite3.Connection) -> bool:
    return bool(db.kv_get(conn, "fitbit_refresh"))


def _redirect_uri() -> str:
    return os.environ["PUBLIC_URL"].strip().rstrip("/") + CALLBACK


def _http(http: httpx.Client | None) -> httpx.Client:
    return http or httpx.Client(timeout=30)


# --- connecting ------------------------------------------------------------------------------------

def connect_url(conn: sqlite3.Connection) -> str:
    if not configured():
        raise FitbitError("Fitbit isn't switched on in this app yet.")
    state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(48)
    db.kv_set(conn, "fitbit_state", json.dumps({"state": state, "verifier": verifier, "until": time.time() + 900}))
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return AUTH_URL + "?" + urlencode({
        "client_id": os.environ["GOOGLE_HEALTH_CLIENT_ID"], "redirect_uri": _redirect_uri(), "response_type": "code",
        "scope": " ".join(SCOPES), "access_type": "offline", "prompt": "consent", "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256"})


def finish(conn: sqlite3.Connection, code: str | None, state: str | None, http: httpx.Client | None = None) -> None:
    """The person came back from Google. `state` proves that this is the visit we started, for
    this person: without it, somebody could hang their own Fitbit on your account."""
    saved = json.loads(db.kv_get(conn, "fitbit_state") or "{}")
    db.kv_delete(conn, "fitbit_state")                       # works once
    if not (state and saved.get("state") and secrets.compare_digest(state, saved["state"]) and time.time() < saved["until"]):
        raise FitbitError("That took too long, or it was started somewhere else. Tap Connect again.")
    if not code:
        raise FitbitError("Google didn't give access. Tap Connect again and allow it.")
    r = _token_call(_http(http), {"grant_type": "authorization_code", "code": code, "redirect_uri": _redirect_uri(),
                                  "code_verifier": saved["verifier"]})
    if r.status_code != 200 or not r.json().get("refresh_token"):
        raise FitbitError("Google didn't accept the connection. Try again.")
    data = r.json()
    if not set(SCOPES) <= set((data.get("scope") or "").split()):
        raise FitbitError("Google needs all three boxes ticked (sleep, health and activity). Tap Connect again.")
    me = _http(http).get(f"{API}/identity", headers={"Authorization": f"Bearer {data['access_token']}"})
    if me.status_code != 200:
        raise FitbitError("That Google account has no Google Health profile. Open the Google Health app, sign in with the "
                          "account your Fitbit uses, and then tap Connect again.")
    _remember(conn, data)
    db.kv_set(conn, "fitbit_refresh", data["refresh_token"])


def disconnect(conn: sqlite3.Connection, http: httpx.Client | None = None) -> None:
    token = db.kv_get(conn, "fitbit_refresh")
    for k in ("fitbit_refresh", "fitbit_access", "fitbit_access_exp", "fitbit_state"):
        db.kv_delete(conn, k)
    # Google has one permission per Google account, so taking it back in the demo would also cut
    # off the owner's own Fitbit.
    if token and not accounts.is_demo():
        try:
            _http(http).post(REVOKE_URL, data={"token": token})       # tell Google too
        except httpx.HTTPError:
            pass                                                      # we forgot it, that's what counts


def _token_call(http: httpx.Client, fields: dict) -> httpx.Response:
    return http.post(TOKEN_URL, data={**fields, "client_id": os.environ["GOOGLE_HEALTH_CLIENT_ID"],
                                      "client_secret": os.environ["GOOGLE_HEALTH_CLIENT_SECRET"]})


def _remember(conn: sqlite3.Connection, data: dict) -> None:
    db.kv_set(conn, "fitbit_access", data["access_token"])
    db.kv_set(conn, "fitbit_access_exp", str(time.time() + int(data.get("expires_in", 3600))))


def _access(conn: sqlite3.Connection, http: httpx.Client) -> str:
    token = db.kv_get(conn, "fitbit_access")
    if token and float(db.kv_get(conn, "fitbit_access_exp") or 0) - time.time() > 60:
        return token
    r = _token_call(http, {"grant_type": "refresh_token", "refresh_token": db.kv_get(conn, "fitbit_refresh") or ""})
    if r.status_code in (400, 401):
        raise FitbitError("Your Fitbit connection ended. Connect it again in Settings.")
    if r.status_code != 200:
        raise FitbitError("Google isn't answering right now. Try again later.")
    _remember(conn, r.json())
    return r.json()["access_token"]


# --- reading ---------------------------------------------------------------------------------------------

def _points(conn, http, data_type: str, condition: str) -> list[dict]:
    out, page = [], None
    for _ in range(MAX_PAGES):
        r = http.get(f"{API}/dataTypes/{data_type}/dataPoints", headers={"Authorization": f"Bearer {_access(conn, http)}"},
                     params={"filter": condition, **({"pageToken": page} if page else {})})
        _check(r)
        data = r.json()
        out += data.get("dataPoints") or []
        page = data.get("nextPageToken")
        if not page:
            break
    return out


def _check(r: httpx.Response) -> None:
    if r.status_code == 429:
        raise FitbitError("Google says too many requests. Try again in a few minutes.")
    if r.status_code in (401, 403):
        raise FitbitError("Google doesn't give access to your Fitbit any more. Connect it again in Settings.")
    if r.status_code != 200:
        raise FitbitError(f"Google Health gave an error ({r.status_code}). Try again later.")


def _civil(when: str, offset: str | None) -> datetime:
    """A UTC time and an offset like "7200s" → the time on the person's clock."""
    utc = datetime.fromisoformat(when.replace("Z", "+00:00")).astimezone(timezone.utc)
    return (utc + timedelta(seconds=float((offset or "0s").rstrip("s")))).replace(tzinfo=None)


def _seconds(text: str | None) -> float | None:
    return float(text.rstrip("s")) if text else None


def _day(d: dict) -> str:
    return date(d["year"], d["month"], d["day"]).isoformat()


def _num(v) -> float | None:
    return float(v) if v is not None else None


def sleep_row(p: dict) -> dict | None:
    s = p.get("sleep") or {}
    if not s.get("interval") or (s.get("metadata") or {}).get("nap"):
        return None
    span = s["interval"]
    stages = {"DEEP": 0.0, "LIGHT": 0.0, "REM": 0.0, "AWAKE": 0.0}
    for st in s.get("stages") or []:
        if st.get("type") in stages:
            stages[st["type"]] += (_civil(st["endTime"], "0s") - _civil(st["startTime"], "0s")).total_seconds()
    asleep = (s.get("summary") or {}).get("minutesAsleep")
    total = int(asleep) * 60 if asleep is not None else sum(v for k, v in stages.items() if k != "AWAKE")
    if not total:
        return None
    return {"date": _civil(span["endTime"], span.get("endUtcOffset")).date().isoformat(), "sleep_s": round(total),
            "deep_s": round(stages["DEEP"]), "light_s": round(stages["LIGHT"]), "rem_s": round(stages["REM"]),
            "awake_s": round(stages["AWAKE"]), "raw": json.dumps({"source": "fitbit", "sleep": {k: s[k] for k in ("interval", "type", "summary") if k in s}})}


def activity_row(p: dict) -> dict | None:
    e = p.get("exercise") or {}
    if not e.get("interval"):
        return None
    start = _civil(e["interval"]["startTime"], e["interval"].get("startUtcOffset"))
    end = _civil(e["interval"]["endTime"], e["interval"].get("endUtcOffset"))
    m = e.get("metricsSummary") or {}
    kind = e.get("exerciseType") or "OTHER"
    seconds = _seconds(e.get("activeDuration")) or (end - start).total_seconds()
    metres = (_num(m.get("distanceMillimeters")) or 0) / 1000 or None
    return {"activity_id": db.stable_id(p.get("name") or e["interval"]["startTime"]), "date": start.date().isoformat(),
            "start_local": start.strftime("%Y-%m-%d %H:%M:%S"),
            "type_key": RUNS.get(kind) or ("strength_training" if kind in LIFTING else kind.lower()),
            "name": e.get("displayName") or kind.replace("_", " ").title(), "distance_m": metres, "duration_s": seconds,
            "avg_speed_mps": metres / seconds if metres and seconds else None,
            "avg_hr": _num(m.get("averageHeartRateBeatsPerMinute")), "calories": _num(m.get("caloriesKcal")),
            "raw": json.dumps({"source": "fitbit", "exerciseType": kind, "metricsSummary": m})}


def _steps(conn, http, start: date, today: date) -> dict[str, int]:
    def civil(d: date) -> dict:
        return {"date": {"year": d.year, "month": d.month, "day": d.day}}
    r = http.post(f"{API}/dataTypes/steps/dataPoints:dailyRollUp", headers={"Authorization": f"Bearer {_access(conn, http)}"},
                  json={"range": {"start": civil(start), "end": civil(today + timedelta(days=1))}, "windowSizeDays": 1})
    _check(r)
    out = {}
    for p in r.json().get("rollupDataPoints") or []:
        count = (p.get("steps") or {}).get("countSum")
        if count is not None and (p.get("civilStartTime") or {}).get("date"):
            out[_day(p["civilStartTime"]["date"])] = int(count)
    return out


def sync(conn: sqlite3.Connection, today: date | None = None, http: httpx.Client | None = None) -> dict:
    today, http = today or date.today(), _http(http)
    last = db.get_last_synced(conn, "fitbit")
    start = date.fromisoformat(last) - timedelta(days=OVERLAP_DAYS) if last else today - timedelta(days=FIRST_DAYS)
    start = max(start, today - timedelta(days=FIRST_DAYS))       # back after months: a month is enough
    at, since = db.now_iso(), start.isoformat()

    nights: dict[str, dict] = {}
    for p in _points(conn, http, "sleep", f'sleep.interval.end_time >= "{since}T00:00:00Z"'):
        row = sleep_row(p)
        if row and row["sleep_s"] > nights.get(row["date"], {"sleep_s": 0})["sleep_s"]:     # the longest one is the night
            nights[row["date"]] = row
    activities = [a for p in _points(conn, http, "exercise", f'exercise.interval.civil_start_time >= "{since}"') if (a := activity_row(p))]
    hrv, rhr = {}, {}
    for p in _points(conn, http, "daily-heart-rate-variability", f'daily_heart_rate_variability.date >= "{since}"'):
        d = p.get("dailyHeartRateVariability") or {}
        if d.get("averageHeartRateVariabilityMilliseconds") and d.get("date"):
            hrv[_day(d["date"])] = round(d["averageHeartRateVariabilityMilliseconds"])
    for p in _points(conn, http, "daily-resting-heart-rate", f'daily_resting_heart_rate.date >= "{since}"'):
        d = p.get("dailyRestingHeartRate") or {}
        if d.get("beatsPerMinute") and d.get("date"):
            rhr[_day(d["date"])] = int(d["beatsPerMinute"])
    steps = _steps(conn, http, start, today)

    # Everything arrived: now save, all in one go.
    for row in nights.values():
        db.merge(conn, "garmin_sleep", "date", {**row, "synced_at": at})
    for a in activities:
        db.merge(conn, "garmin_activities", "activity_id", {**a, "synced_at": at})
    for d, v in hrv.items():
        db.merge(conn, "garmin_hrv", "date", {"date": d, "last_night_avg": v, "raw": '{"source": "fitbit"}', "synced_at": at})
    for d in rhr.keys() | steps.keys():
        row = {"date": d, "raw": '{"source": "fitbit"}', "synced_at": at}
        db.merge(conn, "garmin_daily", "date", {**row, **({"resting_hr": rhr[d]} if d in rhr else {}), **({"steps": steps[d]} if d in steps else {})})
    conn.commit()
    db.set_last_synced(conn, "fitbit", today.isoformat())
    return {"counts": {"activities": len(activities), "sleep": len(nights), "hrv": len(hrv), "daily": len(rhr.keys() | steps.keys())}}
