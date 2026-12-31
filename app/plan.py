"""Weekly training plan: its shape (Pydantic models), storage, and lookups.

A week's plan is nested data (7 days → lifts and runs → sets/reps/targets), so each
week is stored as ONE JSON document in the `plans` table, keyed by its Sunday.

The models below are the single definition of what a plan looks like. They matter
twice: the seed plan is checked against them when the app loads it, and in
milestone 6 the coach's output must match them exactly before it's saved.
"""

import json
import sqlite3
from datetime import date, timedelta
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app import accounts, db

SEED_PATH = Path(__file__).with_name("seed_plan.json")
WEEKDAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]


def week_start(day: date) -> date:
    """The Sunday that starts the week containing `day` (weeks run Sunday → Saturday).

    Python's weekday() counts Monday=0 … Sunday=6, so (weekday + 1) % 7 is
    "days since the last Sunday": Sunday → 0, Monday → 1, …, Saturday → 6.
    """
    return day - timedelta(days=(day.weekday() + 1) % 7)


# --- the shape of a plan --------------------------------------------------------------

class Lift(BaseModel):
    exercise: str                      # use Strong's exact name, so planned vs done can be matched
    sets: int = Field(ge=1, le=10)
    reps: str                          # a range like "8-12", or "max" for AMRAP
    weight_kg: float | None = None     # None = pick a weight that fits the rep range
    # "failure": every set as close to failure as possible (the normal way).
    # "last_set_failure": stop 1 rep short on early sets, last set to failure (an easier day).
    effort: Literal["failure", "last_set_failure"] = "failure"
    notes: str = ""


class RunStep(BaseModel):
    """One step the watch guides you through, e.g. 5 min at 175-185 bpm."""
    label: str                         # "Warmup", "Tempo", "Easy jog", "Cooldown"
    minutes: float = Field(gt=0, le=240)
    hr_low: int | None = Field(default=None, ge=60, le=230)    # bpm
    hr_high: int | None = Field(default=None, ge=60, le=230)   # bpm


class RunBlock(BaseModel):
    """Steps done `repeat` times in a row (repeat = 1 for a normal step)."""
    name: str = ""                     # e.g. "Main set"; shown on the watch for repeats
    repeat: int = Field(default=1, ge=1, le=30)
    steps: list[RunStep] = Field(min_length=1)


class Run(BaseModel):
    kind: Literal["easy", "quality", "long"]
    title: str
    duration_min: int = Field(ge=5, le=240)
    heart_rate: str                    # e.g. "under 145" or "175-185 on the hard parts"
    details: str = ""                  # the structure in words, for reading
    blocks: list[RunBlock] = []        # the structure as steps, for the watch (see app/watch.py)


class Day(BaseModel):
    title: str                         # "Push A", "Legs B", "Rest"
    focus: str = ""                    # one line on what the day is for
    lifts: list[Lift] = []
    runs: list[Run] = []
    notes: str = ""


class WeekPlan(BaseModel):
    week_start: date
    source: Literal["seed", "coach", "manual", "carried"] = "manual"
    notes: list[str] = []              # weekly focus points: food targets, effort rules…
    days: list[Day] = Field(min_length=7, max_length=7)   # Sunday … Saturday, in order

    @field_validator("week_start")
    @classmethod
    def must_be_sunday(cls, v: date) -> date:
        if week_start(v) != v:
            raise ValueError(f"week_start must be a Sunday, got {v} ({WEEKDAYS[(v.weekday() + 1) % 7]})")
        return v

    def date_of(self, index: int) -> date:
        return self.week_start + timedelta(days=index)


# --- loading and saving -------------------------------------------------------------------

def load_seed(for_week: date) -> WeekPlan:
    """The starting plan (app/seed_plan.json) dated for a given week.

    The JSON file has no week_start: it's a template that fits any week.
    model_validate checks every field; a typo in the file gives a clear error.
    """
    if accounts.enabled():           # that file is one person's plan; somebody new starts empty
        return WeekPlan(week_start=week_start(for_week), source="seed", days=[Day(title="Rest")] * 7)
    data = json.loads(SEED_PATH.read_text(encoding="utf-8"))
    return WeekPlan.model_validate({**data, "week_start": week_start(for_week), "source": "seed"})


def save_plan(conn: sqlite3.Connection, plan: WeekPlan) -> None:
    db.upsert(conn, "plans", {
        "week_start": plan.week_start.isoformat(),
        "source": plan.source,
        "plan_json": plan.model_dump_json(),
        "saved_at": db.now_iso(),
    })
    conn.commit()


def get_week(conn: sqlite3.Connection, day: date) -> WeekPlan:
    """The plan for the week containing `day`.

    1. A plan saved for that exact week (by the coach, or by you).
    2. Otherwise the most recent earlier plan, carried over. A plan keeps
       applying until a new one is written, so the app never shows an empty week.
    3. Otherwise the seed plan.
    """
    ws = week_start(day).isoformat()
    row = conn.execute("SELECT plan_json FROM plans WHERE week_start = ?", (ws,)).fetchone()
    if row:
        return WeekPlan.model_validate_json(row["plan_json"])
    row = conn.execute(
        "SELECT plan_json FROM plans WHERE week_start < ? ORDER BY week_start DESC LIMIT 1", (ws,)
    ).fetchone()
    if row:
        earlier = WeekPlan.model_validate_json(row["plan_json"])
        return earlier.model_copy(update={"week_start": date.fromisoformat(ws), "source": "carried"})
    return load_seed(day)


def remember_week(conn: sqlite3.Connection, today: date) -> None:
    """Save this week's plan if it isn't saved yet (a carried-over or seed plan).

    Why: an unsaved week is computed from whatever the latest plan is. Without this,
    once you change the plan, past weeks would be judged against the new plan instead
    of the one you were actually following. Saving it as the week starts freezes it.
    """
    ws = week_start(today).isoformat()
    if conn.execute("SELECT 1 FROM plans WHERE week_start = ?", (ws,)).fetchone():
        return
    current = get_week(conn, today)
    if accounts.enabled() and current.source == "seed":
        return                       # no plan yet: an empty week isn't worth remembering
    save_plan(conn, current)


def week_view(plan: WeekPlan, today: date) -> dict:
    """The plan as JSON for the page: each day gets its date, weekday and an is_today flag."""
    return {
        "week_start": plan.week_start.isoformat(),
        "source": plan.source,
        "notes": plan.notes,
        "days": [
            {**d.model_dump(), "date": plan.date_of(i).isoformat(), "weekday": WEEKDAYS[i],
             "is_today": plan.date_of(i) == today}
            for i, d in enumerate(plan.days)
        ],
    }


def today_view(conn: sqlite3.Connection, today: date) -> dict:
    plan = get_week(conn, today)
    i = (today - plan.week_start).days
    return {
        "date": today.isoformat(),
        "weekday": WEEKDAYS[i],
        "week_start": plan.week_start.isoformat(),
        "source": plan.source,
        "day": plan.days[i].model_dump(),
        "notes": plan.notes,
    }
