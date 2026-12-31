"""Daily readiness: should I train as planned, go lighter, or swap/rest?

Rule-based on purpose (see CLAUDE.md): instant, free, and the same numbers always
give the same answer. The AI coach is for nuance, on a click (milestone 6).

HOW IT DECIDES
Each of last night's numbers is checked against YOUR OWN normal (your last 30 days),
not against population averages, and gets a level:
    "good", "warn" (yellow flag) or "bad" (red flag).
Then (deliberately hard to trigger: rest is for rare, clearly bad mornings):
    3+ red flags                                         → SWAP OR REST
    2 red flags, or 1 red + 2 yellow,
      or a "severe" flag on its own                      → GO LIGHTER
    otherwise (yellow flags alone, or a single red)      → TRAIN AS PLANNED

Two things count as "severe" and are enough to go lighter by themselves:
  - Body Battery under 20: it already blends sleep, HRV and stress into one number.
  - Sleep under 4 h: too little to train hard on safely, whatever the other numbers say.

Why HRV is compared to your 30-day average instead of Garmin's status: Garmin said
"LOW" on 24 of 27 nights in November. A signal that's always on tells you nothing
about *today*. A drop versus your own recent average does.

All thresholds are the named numbers right below. Change them here, and the tests
in tests/test_readiness.py show what each change does.
"""

import sqlite3
from datetime import date, timedelta

from app import accounts

# --- thresholds (tune these) -------------------------------------------------------------

SLEEP_SEVERE_H = 4.0      # under 4 h sleep: severe, enough to go lighter on its own
SLEEP_BAD_H = 5.0         # under 5 h sleep: red flag
SLEEP_WARN_H = 6.5        # under 6.5 h: yellow flag
SLEEP_SCORE_WARN = 60     # Garmin sleep score under 60: yellow flag (if hours look fine)

HRV_WARN_DROP = 0.12      # last night's HRV 12%+ below your 30-day average: yellow
HRV_BAD_DROP = 0.25       # 25%+ below: red

BB_BAD = 20               # morning Body Battery under 20: red, and enough to go lighter on its own
BB_WARN = 40              # under 40: yellow

RHR_WARN_UP = 4           # resting HR 4+ bpm above your 30-day average: yellow
RHR_BAD_UP = 8            # 8+ bpm above: red

BASELINE_DAYS = 30        # "your normal" = the average of this many days before today

REST_MIN_REDS = 3         # red flags needed for "swap or rest"
LIGHTER_MIN_REDS = 2      # red flags needed for "go lighter" (or 1 red + LIGHTER_YELLOWS_WITH_RED)
LIGHTER_YELLOWS_WITH_RED = 2

CALLS = {
    "train": ("Train as planned", "Recovery looks normal. Push the last sets."),
    "lighter": ("Go lighter", "Do the session, but stop every set 2 reps short of failure and skip the last set of each exercise."),
    "rest": ("Swap or rest", "Take today off or swap it for a 30-min easy walk. Don't double up tomorrow to make up for it."),
    "rest_day": ("Rest day", "It's a planned rest day. Eat well and sleep early. The numbers are just for info."),
    "unknown": ("No data from last night yet", "Open Garmin Connect on your phone so your watch uploads last night, then tap Sync. Until then, go by feel."),
}


# --- the decision (pure function: numbers in, answer out) ------------------------------------

def check_metrics(m: dict) -> list[dict]:
    """Rate each available number. `m` holds any of:
    sleep_h, sleep_score, hrv, hrv_avg, hrv_status, body_battery, rhr, rhr_avg."""
    out = []

    if m.get("sleep_h") is not None:
        h, score = m["sleep_h"], m.get("sleep_score")
        if h < SLEEP_BAD_H:
            level, why = "bad", f"slept only {h:.1f} h"
        elif h < SLEEP_WARN_H:
            level, why = "warn", f"slept {h:.1f} h"
        elif score is not None and score < SLEEP_SCORE_WARN:
            level, why = "warn", f"poor sleep quality (score {score})"
        else:
            level, why = "good", None
        detail = f"score {score}" if score is not None else ""
        out.append({"key": "sleep", "label": "Sleep", "value": f"{h:.1f}", "unit": "h",
                    "detail": detail, "level": level, "why": why, "severe": h < SLEEP_SEVERE_H})

    if m.get("hrv") is not None:
        hrv, avg = m["hrv"], m.get("hrv_avg")
        level, why, detail = "good", None, "no average yet"
        if avg:
            drop = (avg - hrv) / avg
            detail = f"avg {avg:.0f}"
            if drop >= HRV_BAD_DROP:
                level, why = "bad", f"HRV {drop:.0%} below your normal"
            elif drop >= HRV_WARN_DROP:
                level, why = "warn", f"HRV {drop:.0%} below your normal"
        out.append({"key": "hrv", "label": "HRV", "value": f"{hrv:.0f}", "unit": "ms",
                    "detail": detail, "level": level, "why": why})

    if m.get("body_battery") is not None:
        bb = m["body_battery"]
        if bb < BB_BAD:
            level, why = "bad", f"Body Battery only {bb}"
        elif bb < BB_WARN:
            level, why = "warn", f"Body Battery {bb}"
        else:
            level, why = "good", None
        out.append({"key": "body_battery", "label": "Body Battery", "value": f"{bb}", "unit": "",
                    "detail": "this morning", "level": level, "why": why, "severe": bb < BB_BAD})

    if m.get("rhr") is not None:
        rhr, avg = m["rhr"], m.get("rhr_avg")
        level, why, detail = "good", None, "no average yet"
        if avg:
            up = rhr - avg
            detail = f"avg {avg:.0f}"
            if up >= RHR_BAD_UP:
                level, why = "bad", f"resting HR {up:.0f} bpm above normal"
            elif up >= RHR_WARN_UP:
                level, why = "warn", f"resting HR {up:.0f} bpm above normal"
        out.append({"key": "rhr", "label": "Resting HR", "value": f"{rhr:.0f}", "unit": "bpm",
                    "detail": detail, "level": level, "why": why})

    return out


def decide(metrics: list[dict], rest_day: bool = False) -> str:
    """Turn rated metrics into a call: train / lighter / rest / rest_day / unknown."""
    if rest_day:
        return "rest_day"
    # Sleep or HRV from last night is the core; without either, don't pretend to know.
    if not any(x["key"] in ("sleep", "hrv") for x in metrics):
        return "unknown"
    reds = sum(x["level"] == "bad" for x in metrics)
    yellows = sum(x["level"] == "warn" for x in metrics)
    severe = any(x.get("severe") for x in metrics)   # Body Battery < 20 or sleep < 4 h
    if reds >= REST_MIN_REDS:
        return "rest"
    if (reds >= LIGHTER_MIN_REDS
            or (reds == 1 and yellows >= LIGHTER_YELLOWS_WITH_RED)
            or severe):
        return "lighter"
    return "train"


def readiness(m: dict, rest_day: bool = False) -> dict:
    """The full answer for the page: call, title, one-line reason, advice, metrics."""
    metrics = check_metrics(m)
    call = decide(metrics, rest_day)
    title, advice = CALLS[call]
    # One-line reason: red flags first, then yellow, at most two.
    flagged = sorted((x for x in metrics if x["why"]), key=lambda x: x["level"] != "bad")
    if flagged:
        reason = " and ".join(x["why"] for x in flagged[:2])
        reason = reason[0].upper() + reason[1:] + "."
    elif call in ("train", "rest_day") and metrics:
        names = [x["label"] if x["key"] != "rhr" else "resting HR" for x in metrics]
        reason = (f"{', '.join(names[:-1])} and {names[-1]} are all in your normal range." if len(names) > 1
                  else f"{names[0]} is in your normal range.")
    else:
        reason = ""
    return {"call": call, "title": title, "reason": reason, "advice": advice, "metrics": metrics}


# --- gathering last night's numbers from the database ---------------------------------------

def last_night(conn: sqlite3.Connection, today: date) -> dict:
    """Last night's numbers. Garmin dates a night by the morning you wake up, so
    "last night" is the row dated today. Nothing older is used for the call:
    yesterday's sleep says nothing about today."""
    t = today.isoformat()
    since = (today - timedelta(days=BASELINE_DAYS)).isoformat()
    m: dict = {}

    row = conn.execute("SELECT sleep_s, sleep_score FROM garmin_sleep WHERE date = ?", (t,)).fetchone()
    if row and row["sleep_s"]:
        m["sleep_h"] = row["sleep_s"] / 3600
        m["sleep_score"] = row["sleep_score"]

    row = conn.execute("SELECT last_night_avg, status FROM garmin_hrv WHERE date = ?", (t,)).fetchone()
    if row and row["last_night_avg"]:
        m["hrv"] = row["last_night_avg"]
        m["hrv_status"] = row["status"]
    m["hrv_avg"] = conn.execute(
        "SELECT AVG(last_night_avg) FROM garmin_hrv WHERE date >= ? AND date < ?", (since, t)
    ).fetchone()[0]

    row = conn.execute("SELECT resting_hr, bb_max FROM garmin_daily WHERE date = ?", (t,)).fetchone()
    if row:
        # Today's highest Body Battery so far is the morning charge after sleep.
        if row["bb_max"] is not None:
            m["body_battery"] = row["bb_max"]
        if row["resting_hr"]:
            m["rhr"] = row["resting_hr"]
    m["rhr_avg"] = conn.execute(
        "SELECT AVG(resting_hr) FROM garmin_daily WHERE date >= ? AND date < ?", (since, t)
    ).fetchone()[0]
    return m


def latest_night(conn: sqlite3.Connection) -> str | None:
    """Date of the most recent night Garmin has, to tell you what's missing."""
    return conn.execute("SELECT MAX(date) FROM garmin_sleep").fetchone()[0]


def today_readiness(conn: sqlite3.Connection, today: date, rest_day: bool) -> dict:
    from app import devices                      # here, because devices imports half the app
    result = readiness(last_night(conn, today), rest_day=rest_day)
    result["date"] = today.isoformat()
    result["latest_night"] = latest_night(conn)
    if accounts.enabled() and result["call"] in ("unknown", "train", "lighter"):
        device = devices.connected(conn)
        if result["call"] == "unknown":
            result["advice"] = ((devices.LATE_NIGHT[device] + " Until then, go by how you feel.") if device
                                else "Go by how you feel. Tired or sore? Make it lighter.")
            result["title"] = result["title"] if device else "How do you feel today?"
            result["no_watch"] = device is None
        elif result["call"] == "train":                  # "push the last sets" isn't for everybody
            result["advice"] = "Recovery looks normal. Enjoy your workout."
        else:
            result["advice"] = "Do the workout, but lighter: skip the last set of each exercise and stop well before it gets heavy."
    return result
