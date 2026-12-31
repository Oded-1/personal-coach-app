"""Your profile and app preferences (Settings), stored in the kv table.

The coach reads the profile, so numbers like your height or gain target live here
instead of being hard-coded in the prompt. Defaults come from what you told the coach
at the start (see CLAUDE.md).
"""

import sqlite3
from datetime import date

from pydantic import BaseModel, Field, ValidationError

from app import db


class Profile(BaseModel):
    height_cm: int | None = Field(default=175, ge=120, le=230)
    birth_date: date | None = Field(default=None, ge=date(1940, 1, 1), le=date(2020, 12, 31))
    birth_year: int | None = Field(default=2008, ge=1940, le=2020)   # until you fill in the full date
    gain_min_kg_week: float = Field(default=0.25, ge=0, le=1.5)
    gain_max_kg_week: float = Field(default=0.4, ge=0, le=1.5)
    rest_day: str = Field(default="Saturday", pattern="^(Friday|Saturday|Sunday)$")
    goal: str = Field(default="Bigger and stronger: bench, pull-ups, biceps most of all", max_length=200)
    auto_send_garmin: bool = False     # send the week to Garmin automatically after applying a coach plan


class ProfileError(ValueError):
    pass


KEY = "profile_json"


def get(conn: sqlite3.Connection) -> Profile:
    raw = db.kv_get(conn, KEY)
    return Profile.model_validate_json(raw) if raw else Profile()


def save(conn: sqlite3.Connection, changes: dict) -> Profile:
    try:
        known = {k: v for k, v in changes.items() if k in Profile.model_fields}
        p = Profile.model_validate({**get(conn).model_dump(), **known})
    except ValidationError as e:
        problems = "; ".join(f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}" for err in e.errors())
        raise ProfileError(problems)
    if p.gain_min_kg_week > p.gain_max_kg_week:
        raise ProfileError("The minimum weekly gain can't be bigger than the maximum.")
    db.kv_set(conn, KEY, p.model_dump_json())
    return p


def for_coach(conn: sqlite3.Connection, today: date) -> dict:
    p = get(conn)
    out = p.model_dump(exclude={"auto_send_garmin", "birth_date", "birth_year"})
    if p.birth_date:
        b = p.birth_date
        # One less until this year's birthday has passed (True counts as 1).
        out["age"] = today.year - b.year - ((today.month, today.day) < (b.month, b.day))
    elif p.birth_year:
        # Only the year is known, so until your birthday you're still the younger number.
        turning = today.year - p.birth_year
        out["age"] = f"{turning - 1} or {turning} (turns {turning} in {today.year})"
    return out
