"""Apple Watch: an iPhone app called Health Auto Export sends Apple Health data to us.

A web page can't read Apple Health; only an app on the phone can. Health Auto Export can post
JSON to an address by itself ("REST API" automation). Its format is described at
https://help.healthyapps.dev/en/health-auto-export/export-format/health-metrics

What we take: sleep, HRV, resting heart rate, steps and workouts. Everything else in the message
is ignored and never stored. Apple has no Body Battery. The phone has to be unlocked for it to
send, so a night can arrive some time after waking up.
"""

import json
import math
import sqlite3
from collections import defaultdict
from datetime import datetime

from app import db

MAX_BYTES = 20 * 1024 * 1024
MAX_WORKOUTS = 2000
RUNNING = {"running": "running", "outdoor run": "running", "indoor run": "treadmill_running", "trail running": "trail_running"}
UNIT_M = {"km": 1000.0, "m": 1.0, "mi": 1609.344, "yd": 0.9144}
UNIT_KCAL = {"kcal": 1.0, "cal": 1.0, "kj": 1 / 4.184}


class AppleError(ValueError):
    """str(e) is fit to show."""


def _when(text) -> datetime | None:
    """"2026-02-06 14:30:00 -0800" → the time on their clock, without the zone."""
    try:
        return datetime.strptime(str(text), "%Y-%m-%d %H:%M:%S %z").replace(tzinfo=None)
    except ValueError:
        return None


def _num(v) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _qty(obj, units: dict) -> float | None:
    if not isinstance(obj, dict) or _num(obj.get("qty")) is None:
        return None
    factor = units.get(str(obj.get("units", "")).lower())
    return _num(obj["qty"]) * factor if factor else None


def _nights(points: list[dict]) -> dict[str, dict]:
    """Sleep per morning. Two shapes: one line per night (Summarize Data on), or loose pieces."""
    nights: dict[str, dict] = {}
    pieces = []
    for p in points:
        if "totalSleep" in p or "sleepEnd" in p:
            end, total = _when(p.get("sleepEnd")) or _when(p.get("date")), _num(p.get("totalSleep"))
            if end and total and 0 < total < 24:
                hours = {k: _num(p.get(k)) or 0 for k in ("deep", "core", "rem", "awake", "asleep")}
                nights[end.date().isoformat()] = {"sleep_s": total * 3600, "deep_s": hours["deep"] * 3600, "rem_s": hours["rem"] * 3600,
                                                  "light_s": (hours["core"] + hours["asleep"]) * 3600, "awake_s": hours["awake"] * 3600}
        else:
            start, end = _when(p.get("startDate") or p.get("start")), _when(p.get("endDate") or p.get("end"))
            if start and end and end > start:
                pieces.append((start, end, str(p.get("value", "")).lower()))
    # Pieces less than 3 hours apart are one night; it belongs to the day it ends.
    column = {"deep": "deep_s", "core": "light_s", "asleep": "light_s", "unspecified": "light_s", "rem": "rem_s", "awake": "awake_s"}
    group: list = []

    def close():
        if not group:
            return
        row = dict.fromkeys(("deep_s", "light_s", "rem_s", "awake_s"), 0.0)
        for s, e, kind in group:
            if kind in column:
                row[column[kind]] += (e - s).total_seconds()
        row["sleep_s"] = row["deep_s"] + row["light_s"] + row["rem_s"]
        day = max(e for _, e, _ in group).date().isoformat()
        if row["sleep_s"] and row["sleep_s"] > nights.get(day, {"sleep_s": 0})["sleep_s"]:       # not a nap
            nights[day] = row
        group.clear()
    for piece in sorted(pieces):
        if group and (piece[0] - max(e for _, e, _ in group)).total_seconds() > 3 * 3600:
            close()
        group.append(piece)
    close()
    return nights


def _per_day(points: list[dict]) -> dict[str, list[float]]:
    out = defaultdict(list)
    for p in points:
        when, qty = _when(p.get("date")), _num(p.get("qty"))
        if when and qty is not None:
            out[when.date().isoformat()].append(qty)
    return out


def workout_row(w: dict) -> dict | None:
    start, end = _when(w.get("start")), _when(w.get("end"))
    if not start or not end or end <= start:
        return None
    name = str(w.get("name") or "Workout")[:80]
    low = name.lower()
    kind = RUNNING.get(low) or ("strength_training" if "strength" in low else low.replace(" ", "_"))
    if kind == "running" and w.get("isIndoor") is True:
        kind = "treadmill_running"
    seconds = _num(w.get("duration")) or (end - start).total_seconds()
    metres = _qty(w.get("distance"), UNIT_M)
    hr = w.get("heartRate") if isinstance(w.get("heartRate"), dict) else {}

    def beats(short: str, long: str):
        for obj in (hr.get(short), w.get(long)):
            if isinstance(obj, dict) and _num(obj.get("qty")):
                return _num(obj["qty"])
        return None
    return {"activity_id": db.stable_id(str(w.get("id") or w["start"])), "date": start.date().isoformat(),
            "start_local": start.strftime("%Y-%m-%d %H:%M:%S"), "type_key": kind, "name": name, "distance_m": metres,
            "duration_s": seconds, "avg_speed_mps": metres / seconds if metres and seconds else None,
            "avg_hr": beats("avg", "avgHeartRate"), "max_hr": beats("max", "maxHeartRate"),
            "calories": _qty(w.get("activeEnergyBurned"), UNIT_KCAL), "raw": '{"source": "apple"}'}


def save(conn: sqlite3.Connection, body: bytes) -> dict:
    """Store one message from the phone. Sending the same days again just updates them."""
    if len(body) > MAX_BYTES:
        raise AppleError("That's too much at once. Turn off 'Include Route Data' or send fewer days.")
    try:
        data = json.loads(body)["data"]
        metrics, workouts = data.get("metrics") or [], data.get("workouts") or []
        points = {m["name"]: [p for p in m.get("data") or [] if isinstance(p, dict)] for m in metrics}
        if not isinstance(workouts, list):
            raise TypeError
    except (ValueError, KeyError, TypeError, AttributeError):
        raise AppleError("That isn't Health Auto Export's JSON. Set Export Format to JSON.") from None
    at, mark = db.now_iso(), '{"source": "apple"}'
    counts = {"sleep": 0, "hrv": 0, "daily": 0, "activities": 0}
    for day, n in _nights(points.get("sleep_analysis", [])).items():
        db.merge(conn, "garmin_sleep", "date", {"date": day, **{k: round(v) for k, v in n.items()}, "raw": mark, "synced_at": at})
        counts["sleep"] += 1
    for day, values in _per_day(points.get("heart_rate_variability", [])).items():
        db.merge(conn, "garmin_hrv", "date", {"date": day, "last_night_avg": round(sum(values) / len(values)), "raw": mark, "synced_at": at})
        counts["hrv"] += 1
    daily: dict[str, dict] = defaultdict(dict)
    for day, values in _per_day(points.get("resting_heart_rate", [])).items():
        daily[day]["resting_hr"] = round(sum(values) / len(values))
    for day, values in _per_day(points.get("step_count", [])).items():
        daily[day]["steps"] = round(sum(values))
    for day, row in daily.items():
        db.merge(conn, "garmin_daily", "date", {"date": day, **row, "raw": mark, "synced_at": at})
        counts["daily"] += 1
    for w in workouts[:MAX_WORKOUTS]:
        row = workout_row(w) if isinstance(w, dict) else None
        if row:
            db.merge(conn, "garmin_activities", "activity_id", {**row, "synced_at": at})
            counts["activities"] += 1
    conn.commit()
    if any(counts.values()):
        db.set_last_synced(conn, "apple", at[:10])
    return {"counts": counts}
