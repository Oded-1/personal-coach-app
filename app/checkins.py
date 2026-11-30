"""Check-ins: "did I do today's workout?" One per day: done, skipped (with a reason) or
swapped (did something else).

Why: Strong data only arrives when you upload it, so without a check-in a day you
trained looks missed until then. And a skipped day with a reason ("sick") is a very
different story for the coach than a silent no-show.
"""

import sqlite3
from datetime import date

from app import db

STATUSES = ("done", "skipped", "swapped")
REASONS = ("tired", "sick", "no_time", "sore", "injury", "other")


class CheckinError(ValueError):
    """Bad input. The message is safe to show."""


def set_checkin(conn: sqlite3.Connection, day: date, status: str, reason: str | None = None,
                note: str | None = None, today: date | None = None) -> dict:
    today = today or date.today()
    if status not in STATUSES:
        raise CheckinError(f"Status must be one of: {', '.join(STATUSES)}.")
    if day > today:
        raise CheckinError("You can't check in for a day that hasn't happened yet.")
    if reason is not None and reason not in REASONS:
        raise CheckinError(f"Reason must be one of: {', '.join(REASONS)}.")
    row = {"date": day.isoformat(), "status": status, "reason": reason if status == "skipped" else None,
           "note": (note or "").strip()[:500] or None, "created_at": db.now_iso()}
    db.upsert(conn, "checkins", row)
    conn.commit()
    return row


def clear_checkin(conn: sqlite3.Connection, day: date) -> None:
    conn.execute("DELETE FROM checkins WHERE date = ?", (day.isoformat(),))
    conn.commit()


def between(conn: sqlite3.Connection, first: date, last: date) -> dict[str, dict]:
    """Check-ins keyed by date."""
    return {r["date"]: dict(r) for r in conn.execute(
        "SELECT date, status, reason, note FROM checkins WHERE date BETWEEN ? AND ?",
        (first.isoformat(), last.isoformat()))}
