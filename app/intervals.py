"""Send the week's plan to intervals.icu, which passes it on to Garmin Connect → your watch.

Why intervals.icu: Garmin's Personal API is read-only, so the app can't write to the
watch itself. intervals.icu is an official Garmin partner; with "upload workouts" on in
its Garmin settings, every planned workout on its calendar is sent to Garmin.

API (docs: https://intervals.icu/api/v1/docs, guide "Uploading planned workouts"):
  - Basic auth, username "API_KEY", password = your key (INTERVALS_API_KEY in .env).
  - Athlete id 0 = "the athlete this key belongs to".
  - POST /api/v1/athlete/0/events/bulk?upsert=true  creates or updates workouts.
    Each carries OUR id in `external_id`, so sending again updates instead of duplicating.
  - PUT  /api/v1/athlete/0/events/bulk-delete       removes workouts by external_id.

What gets sent: runs as structured workouts (steps + heart-rate targets, see watch.py);
gym days as named strength workouts with the exercises in the notes (Garmin can't take
structured strength steps through intervals.icu). Rest days: nothing. Days already
past are left alone.
"""

import hashlib
import os
import sqlite3
from datetime import date, timedelta

import httpx

from app import accounts, db, plan, watch, zones

BASE_URL = "https://intervals.icu"
EXTERNAL_PREFIX = "coachapp-"      # marks events this app created; never touch anything else
DEFAULT_MAX_HR = 206


class IntervalsError(Exception):
    """Something went wrong talking to intervals.icu. The message is safe to show."""


# --- settings ------------------------------------------------------------------------------

def max_hr(conn: sqlite3.Connection) -> int:
    value = db.kv_get(conn, "max_hr")
    return int(value) if value else DEFAULT_MAX_HR


def set_max_hr(conn: sqlite3.Connection, value: int) -> int:
    if not 150 <= value <= 230:
        raise IntervalsError("Max heart rate should be between 150 and 230.")
    db.kv_set(conn, "max_hr", str(value))
    return value


def api_key() -> str:
    # The key belongs to one person's watch, so with accounts on nobody gets to use it.
    return "" if accounts.enabled() else os.getenv("INTERVALS_API_KEY", "").strip()


def client(http: httpx.Client | None = None) -> httpx.Client:
    if http:
        return http
    if not api_key():
        raise IntervalsError("No intervals.icu key. Add INTERVALS_API_KEY to .env and restart the app.")
    # intervals.icu sits behind Cloudflare, which can block default library user agents.
    return httpx.Client(base_url=BASE_URL, auth=("API_KEY", api_key()), timeout=30,
                        headers={"User-Agent": "Mozilla/5.0 (personal coach app)"})


def _check(r: httpx.Response, what: str) -> None:
    if r.status_code in (401, 403):
        raise IntervalsError("intervals.icu rejected the API key. Generate a new one in intervals.icu → "
                             "Settings → Developer Settings and update .env.")
    if r.status_code == 429:
        raise IntervalsError("intervals.icu says too many requests. Try again in a few minutes.")
    if r.status_code >= 400:
        raise IntervalsError(f"intervals.icu {what} failed (HTTP {r.status_code}).")


# --- building the week's events ------------------------------------------------------------------

def week_events(p: plan.WeekPlan, today: date, lthr: int) -> list[dict]:
    """The calendar events for a week's plan: today and later days only."""
    events = []
    for i, day in enumerate(p.days):
        d = p.date_of(i)
        if d < today:
            continue                                    # never rewrite the past
        start = f"{d.isoformat()}T00:00:00"
        if day.lifts:
            events.append({
                "category": "WORKOUT",
                "type": "WeightTraining",
                "start_date_local": start,
                "name": day.title,
                "description": watch.strength_text(day),
                "moving_time": watch.strength_minutes(day) * 60,
                "external_id": f"{EXTERNAL_PREFIX}{d.isoformat()}-lift",
            })
        for n, run in enumerate(day.runs):
            events.append({
                "category": "WORKOUT",
                "type": "Run",
                "target": "HR",
                "start_date_local": start,
                "name": run.title,
                "description": watch.run_text(run, lthr),
                "external_id": f"{EXTERNAL_PREFIX}{d.isoformat()}-run{n}",
            })
    return events


def plan_fingerprint(p: plan.WeekPlan, lthr: int) -> str:
    """Changes whenever the plan (or LTHR) changes: tells us if Garmin is out of date."""
    return hashlib.sha256(f"lthr{lthr}|{p.model_dump_json(exclude={'source'})}".encode()).hexdigest()[:16]


# --- talking to intervals.icu ----------------------------------------------------------------------

def test_connection(http: httpx.Client | None = None) -> dict:
    """Read-only check: is the key valid, is Garmin connected with workout upload on?"""
    c = client(http)
    r = c.get("/api/v1/athlete/0")
    _check(r, "connection test")
    a = r.json()
    run = next((s for s in a.get("sportSettings", []) if "Run" in (s.get("types") or [])), {})
    return {
        "ok": True,
        "garmin_connected": bool(a.get("icu_garmin_training") or a.get("icu_garmin_health")),
        "garmin_upload_workouts": bool(a.get("icu_garmin_upload_workouts")),
        "run_max_hr": run.get("max_hr"),
        "run_lthr": run.get("lthr"),
    }


def send_week(conn: sqlite3.Connection, day: date, today: date, http: httpx.Client | None = None) -> dict:
    """Send the week containing `day` to intervals.icu (create/update), and delete
    workouts this app sent earlier for that week that are no longer in the plan."""
    p = plan.get_week(conn, day)
    lthr = zones.lthr(conn)
    events = week_events(p, today, lthr)
    c = client(http)

    first = max(p.week_start, today)
    last = p.week_start + timedelta(days=6)
    deleted = 0
    if first <= last:
        r = c.get("/api/v1/athlete/0/events.json", params={"oldest": first.isoformat(), "newest": last.isoformat()})
        _check(r, "reading the calendar")
        wanted = {e["external_id"] for e in events}
        stale = [{"external_id": e["external_id"]} for e in r.json()
                 if (e.get("external_id") or "").startswith(EXTERNAL_PREFIX) and e["external_id"] not in wanted]
        if stale:
            r = c.put("/api/v1/athlete/0/events/bulk-delete", json=stale)
            _check(r, "removing old workouts")
            deleted = len(stale)

    sent = []
    if events:
        r = c.post("/api/v1/athlete/0/events/bulk",
                   params={"upsert": "true", "upsertOnUid": "false", "updatePlanApplied": "false"},
                   json=events)
        _check(r, "sending workouts")
        sent = r.json()

    db.kv_set(conn, f"watch_sent:{p.week_start.isoformat()}", plan_fingerprint(p, lthr))
    db.kv_set(conn, "watch_last_sent_at", db.now_iso())
    problems = [f"{e.get('name')}: {e['push_errors']}" for e in sent if e.get("push_errors")]
    return {
        "week_start": p.week_start.isoformat(),
        "sent": len(events),
        "runs": sum(e["type"] == "Run" for e in events),
        "lifts": sum(e["type"] == "WeightTraining" for e in events),
        "deleted": deleted,
        "garmin_problems": problems,
        "last_sent_at": db.kv_get(conn, "watch_last_sent_at"),
    }


def status(conn: sqlite3.Connection, day: date, today: date) -> dict:
    """Is the app set up to send, and is the week containing `day` on the watch, up to date?"""
    p = plan.get_week(conn, day)
    sent = db.kv_get(conn, f"watch_sent:{p.week_start.isoformat()}")
    return {
        "configured": bool(api_key()),
        "max_hr": max_hr(conn),
        "lthr": zones.lthr(conn),
        "week_start": p.week_start.isoformat(),
        "week_is_past": p.week_start + timedelta(days=6) < today,
        "last_sent_at": db.kv_get(conn, "watch_last_sent_at"),
        "week_sent": sent is not None,
        "week_up_to_date": sent == plan_fingerprint(p, zones.lthr(conn)),
    }


def previews(conn: sqlite3.Connection, day: date) -> list[dict]:
    """The text each day would send, for the "Copy workout" fallback in the app."""
    p = plan.get_week(conn, day)
    lthr = zones.lthr(conn)
    out = []
    for i, d in enumerate(p.days):
        for n, run in enumerate(d.runs):
            out.append({"date": p.date_of(i).isoformat(), "kind": "run", "index": n, "name": run.title,
                        "text": watch.run_text(run, lthr)})
    return out
