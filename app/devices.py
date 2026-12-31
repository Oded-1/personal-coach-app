"""Which watch somebody has, and getting its data. Garmin and Fitbit are fetched by us; an
Apple Watch's data is sent by the phone. All three fill the same tables."""

import os
import sqlite3
from datetime import date, datetime, timedelta, timezone

from app import accounts, apple_health, db, fitbit, garmin, profile

NAMES = {"garmin": "Garmin", "fitbit": "Fitbit", "apple": "Apple Watch"}
# How to get last night into the app, per watch.
LATE_NIGHT = {
    "garmin": "Open Garmin Connect on your phone so your watch uploads last night, then tap Sync.",
    "fitbit": "Open the Google Health app on your phone so your Fitbit uploads last night, then tap Sync.",
    "apple": "Unlock your iPhone and open Health Auto Export, so it can send last night.",
}


def connected(conn: sqlite3.Connection) -> str | None:
    """"garmin", "fitbit", "apple" or None. One at a time: two watches would mix two sets of numbers."""
    return db.kv_get(conn, "device") if accounts.enabled() else "garmin"


def set_device(conn: sqlite3.Connection, device: str | None) -> None:
    old = connected(conn)
    if old == "garmin" and device != "garmin":
        garmin.disconnect(conn)
    elif old == "fitbit" and device != "fitbit":
        fitbit.disconnect(conn)
    elif old == "apple" and device != "apple":
        accounts.forget_upload_key(accounts.current_id())
    if old != device:
        conn.execute("DELETE FROM sync_state")               # a new watch starts with its own 30 days
        conn.commit()
    if device:
        db.kv_set(conn, "device", device)
    else:
        db.kv_delete(conn, "device")


def can_sync() -> bool:
    """Is there something we can fetch right now?"""
    if not accounts.enabled():
        return bool(os.getenv("GARMIN_API_KEY"))
    conn = db.connect()
    try:
        return connected(conn) in ("garmin", "fitbit")
    finally:
        conn.close()


def run_sync() -> dict:
    if not accounts.enabled():
        return garmin.run_sync()
    conn = db.connect()
    try:
        device = connected(conn)
        if device == "garmin":
            return garmin.sync(conn, garmin.GarminClient(garmin.api_key(conn), conn))
        if device == "fitbit":
            return fitbit.sync(conn)
    finally:
        conn.close()
    if device == "apple":
        raise fitbit.FitbitError("Your iPhone sends this by itself. " + LATE_NIGHT["apple"])
    raise fitbit.FitbitError("Connect a watch in Settings first.")


def status(conn: sqlite3.Connection) -> dict:
    """For Settings and the setup."""
    device = connected(conn)
    return {"device": device, "name": NAMES.get(device), "last_synced": conn.execute("SELECT MAX(last_run_at) FROM sync_state").fetchone()[0],
            "fitbit_ready": fitbit.configured(), "apple_ready": bool(os.getenv("UPLOAD_CLIENT_ID") and os.getenv("UPLOAD_CLIENT_SECRET") and os.getenv("PUBLIC_URL")),
            "garmin_key_page": garmin.API_KEY_PAGE}


def freshness(conn: sqlite3.Connection, today: date) -> dict:
    """coach.freshness for the app with accounts: only ask for what this person has."""
    p, device = profile.get(conn), connected(conn)
    last = conn.execute("SELECT MAX(last_run_at) FROM sync_state").fetchone()[0]
    hours = round((datetime.now(timezone.utc) - datetime.fromisoformat(last)).total_seconds() / 3600, 1) if last else None
    night = conn.execute("SELECT MAX(date) FROM garmin_sleep").fetchone()[0]
    workout = conn.execute("SELECT MAX(date) FROM strong_sets").fetchone()[0]
    weighins = conn.execute("SELECT COUNT(*) FROM bodyweight WHERE date >= ?", ((today - timedelta(days=6)).isoformat(),)).fetchone()[0]
    warnings = []
    if device and night != today.isoformat():
        warnings.append(f"Last night's sleep isn't here yet. {LATE_NIGHT[device]}")
    if device and (hours is None or hours > 48):
        warnings.append(f"Nothing has come in from your {NAMES[device]} for over 2 days.")
    if p.uses_strong and workout and (today - date.fromisoformat(workout)).days >= 4:
        warnings.append(f"Your newest workout from Strong is from {workout}. If you trained since, add it.")
    if p.gain_min_kg_week != -0.1 and weighins < 2:          # -0.1 = just staying the same: weighing is optional
        warnings.append("Weigh in at least twice a week, so your coach can see where your weight is going.")
    return {"watch": NAMES.get(device), "last_sync": last, "hours_since_sync": hours, "latest_night": night,
            "last_night_synced": night == today.isoformat(), "last_logged_workout": workout,
            "weighins_last_7_days": weighins, "warnings": warnings}
