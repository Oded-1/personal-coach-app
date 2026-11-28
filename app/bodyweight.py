"""Bodyweight log: save, list and delete daily weigh-ins.

Kept separate from main.py so the logic can be tested without a web server,
and so main.py stays a thin layer of routes.
"""

import sqlite3
from datetime import date, timedelta

from app import db

# Sanity limits. Anything outside is almost certainly a typo (e.g. 7.5 instead of 75).
MIN_KG = 30.0
MAX_KG = 250.0


class BodyweightError(ValueError):
    """Bad input. The message is safe to show in the app."""


def log_weight(conn: sqlite3.Connection, weight_kg: float, day: date | None = None,
               today: date | None = None) -> dict:
    """Save one weigh-in. Logging the same day twice keeps the latest value."""
    today = today or date.today()
    day = day or today
    if not MIN_KG <= weight_kg <= MAX_KG:
        raise BodyweightError(f"{weight_kg} kg looks like a typo. Enter {MIN_KG:g}–{MAX_KG:g} kg.")
    if day > today:
        raise BodyweightError("Can't log a weigh-in in the future.")
    weight_kg = round(weight_kg, 1)  # scales show one decimal; more is fake precision
    db.upsert(conn, "bodyweight", {"date": day.isoformat(), "weight_kg": weight_kg, "logged_at": db.now_iso()})
    conn.commit()
    return {"date": day.isoformat(), "weight_kg": weight_kg}


def recent(conn: sqlite3.Connection, days: int = 30, today: date | None = None) -> dict:
    """Weigh-ins from the last `days` days (newest first), plus simple trend numbers.

    Daily weight jumps around by ±1 kg from water and food, so single days mean
    little. The 7-day average is the number to watch, and comparing it with the
    7 days before tells you whether you're actually gaining.
    """
    today = today or date.today()
    since = (today - timedelta(days=days - 1)).isoformat()
    rows = conn.execute(
        "SELECT date, weight_kg FROM bodyweight WHERE date >= ? ORDER BY date DESC", (since,)
    ).fetchall()
    entries = [{"date": r["date"], "weight_kg": r["weight_kg"]} for r in rows]
    this_week = _average(conn, today - timedelta(days=6), today)
    last_week = _average(conn, today - timedelta(days=13), today - timedelta(days=7))
    change = round(this_week - last_week, 2) if this_week is not None and last_week is not None else None
    return {"entries": entries, "avg_7d": this_week, "avg_prev_7d": last_week, "change_7d": change}


def delete_weight(conn: sqlite3.Connection, day: date) -> bool:
    """Remove one day's weigh-in. Returns False if there was nothing to delete."""
    cur = conn.execute("DELETE FROM bodyweight WHERE date = ?", (day.isoformat(),))
    conn.commit()
    return cur.rowcount > 0


def _average(conn, start: date, end: date) -> float | None:
    """Average weight between two dates (inclusive), or None if no weigh-ins."""
    value = conn.execute(
        "SELECT AVG(weight_kg) FROM bodyweight WHERE date BETWEEN ? AND ?",
        (start.isoformat(), end.isoformat()),
    ).fetchone()[0]
    return round(value, 2) if value is not None else None
