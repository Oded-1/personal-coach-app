"""Your profile and app preferences (Settings), stored in the kv table.

The coach reads the profile, so numbers like your height or gain target live here instead of
being hard-coded in the prompt. In the single-person app the defaults are what you told the
coach at the start (see CLAUDE.md). With accounts on, a new person starts from `blank()` and
fills it in during the setup (static/welcome.js).
"""

import json
import os
import sqlite3
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from app import accounts, db

GOALS = {
    "muscle": "Build muscle", "strength": "Get stronger", "fat_loss": "Lose fat",
    "running": "Run better", "health": "Feel fit and healthy",
}
# Things a doctor should hear about before somebody starts training.
HEALTH = {
    "heart": "Heart condition or chest pain", "pressure": "High blood pressure",
    "dizzy": "Dizziness or fainting", "diabetes": "Diabetes",
    "pregnant": "Pregnant or gave birth in the last 6 months", "surgery": "Surgery in the last 6 months",
    "other": "Something else a doctor follows",
}


Weekday = Literal["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]


class Profile(BaseModel):
    height_cm: int | None = Field(default=175, ge=120, le=230)
    birth_date: date | None = Field(default=None, ge=date(1930, 1, 1), le=date(2020, 12, 31))
    birth_year: int | None = Field(default=2008, ge=1930, le=2020)   # until you fill in the full date
    gain_min_kg_week: float = Field(default=0.25, ge=-1, le=1.5)     # below 0 = losing weight
    gain_max_kg_week: float = Field(default=0.4, ge=-1, le=1.5)
    rest_day: str = Field(default="Saturday", pattern="^(Sunday|Monday|Tuesday|Wednesday|Thursday|Friday|Saturday)$")
    goal: str = Field(default="Bigger and stronger: bench, pull-ups, biceps most of all", max_length=200)
    auto_send_garmin: bool = False     # send the week to Garmin automatically after applying a coach plan

    # Asked in the setup; only used with accounts on.
    sex: Literal["female", "male"] | None = None
    goal_kind: Literal["muscle", "strength", "fat_loss", "running", "health"] | None = None
    experience: Literal["new", "some", "experienced"] | None = None
    days_per_week: int | None = Field(default=None, ge=1, le=6)
    session_minutes: int | None = Field(default=None, ge=10, le=180)
    equipment: Literal["gym", "home", "none"] | None = None
    equipment_notes: str = Field(default="", max_length=300)
    activity: Literal["sitting", "standing", "physical"] | None = None      # the rest of the day
    likes: str = Field(default="", max_length=300)
    dislikes: str = Field(default="", max_length=300)
    limits: str = Field(default="", max_length=400)                 # injuries, pain, in their own words
    health: list[Literal["heart", "pressure", "dizzy", "diabetes", "pregnant", "surgery", "other"]] = []
    doctor_ok: bool = False                                         # a doctor said training is fine
    tone: Literal["gentle", "direct", "strict"] | None = None
    track_food: bool = True
    uses_strong: bool = False                                       # logs lifts in the Strong app
    rest_days: list[Weekday] = []                                   # would rather rest then; a wish, not a rule
    setup_done: bool = False


class ProfileError(ValueError):
    pass


KEY = "profile_json"


def blank() -> Profile:
    return Profile(height_cm=None, birth_year=None, gain_min_kg_week=0, gain_max_kg_week=0, goal="")


def get(conn: sqlite3.Connection) -> Profile:
    raw = db.kv_get(conn, KEY)
    if raw:
        saved = json.loads(raw)
        if accounts.enabled() and "rest_days" not in saved:           # from when it was one fixed day
            saved["rest_days"] = [saved.get("rest_day", "Saturday")]
        return Profile.model_validate(saved)
    return blank() if accounts.enabled() else Profile()


def check(conn: sqlite3.Connection, changes: dict) -> Profile:
    """The profile with these changes, or a ProfileError. Saves nothing."""
    try:
        known = {k: v for k, v in changes.items() if k in Profile.model_fields}
        p = Profile.model_validate({**get(conn).model_dump(), **known})
    except ValidationError as e:
        problems = "; ".join(f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}" for err in e.errors())
        raise ProfileError(problems)
    if p.gain_min_kg_week > p.gain_max_kg_week:
        raise ProfileError("The minimum weekly gain can't be bigger than the maximum.")
    return p


def save(conn: sqlite3.Connection, changes: dict) -> Profile:
    p = check(conn, changes)
    db.kv_set(conn, KEY, p.model_dump_json())
    return p


def years_old(born: date, today: date) -> int:
    # One less until this year's birthday has passed (True counts as 1).
    return today.year - born.year - ((today.month, today.day) < (born.month, born.day))


def min_age() -> int:
    """The youngest somebody may be. MIN_AGE in .env changes it (18 = adults only)."""
    try:
        return int(os.getenv("MIN_AGE") or 12)
    except ValueError:
        return 12


def check_age(born: date, today: date) -> int:
    years = years_old(born, today)
    if years < min_age():
        raise ProfileError(f"You need to be at least {min_age()} to use this app. Check your date of birth.")
    if born.year < 1930:
        raise ProfileError("Check your date of birth.")
    return years


def age(p: Profile, today: date) -> int | None:
    if p.birth_date:
        return years_old(p.birth_date, today)
    return today.year - p.birth_year if p.birth_year else None


def needs_doctor(p: Profile) -> bool:
    return bool(p.health) and not p.doctor_ok


def for_coach(conn: sqlite3.Connection, today: date) -> dict:
    p = get(conn)
    if accounts.enabled():
        out = p.model_dump(exclude={"auto_send_garmin", "birth_date", "birth_year", "rest_day", "rest_days", "setup_done", "health", "goal_kind"})
        me = accounts.current_person()
        return {"name": me["name"] if me else None, "age": age(p, today),
                "main_goal": GOALS.get(p.goal_kind), "preferred_rest_days": p.rest_days, **out,
                "health_conditions": [HEALTH[h] for h in p.health],
                "must_see_a_doctor_first": needs_doctor(p)}
    out = p.model_dump(include={"height_cm", "gain_min_kg_week", "gain_max_kg_week", "rest_day", "goal"})
    if p.birth_date:
        out["age"] = age(p, today)
    elif p.birth_year:
        # Only the year is known, so until your birthday you're still the younger number.
        turning = today.year - p.birth_year
        out["age"] = f"{turning - 1} or {turning} (turns {turning} in {today.year})"
    return out


# --- a starting point for food and weight -------------------------------------------------------------

MOVING = {"sitting": 1.35, "standing": 1.5, "physical": 1.65}     # how much you move outside training
PER_TRAINING_DAY = 0.03
PROTEIN_PER_KG = {"muscle": 1.8, "strength": 1.8, "fat_loss": 2.0, "running": 1.5, "health": 1.4}
KCAL_CHANGE = {"muscle": 300, "strength": 150, "fat_loss": -400, "running": 0, "health": 0}
WEEKLY_CHANGE = {"muscle": (0.1, 0.3), "strength": (0.0, 0.2), "fat_loss": (-0.6, -0.3)}
LOWEST_KCAL = {"female": 1400, "male": 1600, None: 1500}
GROWN_UP = 18
UNDERWEIGHT_BMI, HEALTHY_BMI = 18.5, 25


def suggest(sex: str | None, years: int, height_cm: float, weight_kg: float, goal_kind: str,
            days_per_week: int = 3, activity: str = "sitting", health: list[str] | None = None) -> dict:
    """Calories, protein and a weekly weight change to start from. Everyone can edit them, and
    the coach corrects them later from the real bodyweight trend.

    Resting use is the Mifflin-St Jeor formula (the usual one). Without a sex it takes the
    middle of the two. Under 18 it's Schofield's formula for ages 10-18, because the usual one is
    made from adults, and nobody that's still growing gets fewer calories than they use:
    `lowest_kcal` is where that line is. Nobody underweight, pregnant or just after giving birth
    gets a plan to lose weight, and the calories never go under a floor."""
    rest = 10 * weight_kg + 6.25 * height_cm - 5 * years + {"male": 5, "female": -161, None: -78}[sex]
    growing = years < GROWN_UP
    if growing:
        girl, boy = 13.384 * weight_kg + 692.6, 17.686 * weight_kg + 658.2
        rest = {"female": girl, "male": boy, None: (girl + boy) / 2}[sex]
    burn = rest * (MOVING[activity] + PER_TRAINING_DAY * days_per_week)
    bmi = weight_kg / (height_cm / 100) ** 2
    note = None
    kind = goal_kind
    if goal_kind == "fat_loss" and growing:
        kind = "health"
        note = "You're still growing, so this is enough food to grow and train on, without a diet. Want to lose weight? Talk to a parent and a doctor first."
    elif goal_kind == "fat_loss" and bmi < UNDERWEIGHT_BMI:
        kind = "health"
        note = "You're already light for your height, so this keeps your weight where it is. Talk to a doctor before losing any."
    if "pregnant" in (health or []):
        kind = "health" if goal_kind == "fat_loss" else kind
        note = "This is an estimate without a diet. When you're pregnant or breastfeeding you may need more, so ask your doctor or midwife what's right for you."
    kcal = burn + KCAL_CHANGE[kind] if growing else max(burn + KCAL_CHANGE[kind], LOWEST_KCAL[sex])
    # Protein goes by a healthy weight for the height: extra fat doesn't need extra protein.
    base = min(weight_kg, HEALTHY_BMI * (height_cm / 100) ** 2)
    low, high = WEEKLY_CHANGE.get(kind, (-0.1, 0.1))
    if kind == "fat_loss" and burn - kcal < 200:             # the floor leaves little to lose weight on: expect less
        low, high = -0.3, 0.0
    return {"kcal": round(kcal / 50) * 50, "protein": round(base * PROTEIN_PER_KG[kind] / 5) * 5,
            "gain_min_kg_week": low, "gain_max_kg_week": high, "maintenance_kcal": round(burn / 50) * 50, "note": note,
            "lowest_kcal": round(burn * 0.9 / 50) * 50 if growing else None}


def _last_weight(conn: sqlite3.Connection) -> float | None:
    row = conn.execute("SELECT weight_kg FROM bodyweight ORDER BY date DESC LIMIT 1").fetchone()
    return row[0] if row else None


def check_food_target(conn: sqlite3.Connection, kcal: float, today: date) -> None:
    """Somebody who's still growing can't set themselves a diet."""
    p = get(conn)
    weight = _last_weight(conn)
    years = age(p, today)
    if weight and years is not None and years < GROWN_UP and p.height_cm and p.activity:
        _enough(kcal, suggest(p.sex, years, p.height_cm, weight, p.goal_kind or "health", p.days_per_week or 3, p.activity))


def _enough(kcal: float, s: dict) -> None:
    if s["lowest_kcal"] and kcal < s["lowest_kcal"]:
        raise ProfileError(f"That's too little while you're still growing. Take at least {s['lowest_kcal']:,} calories a day.")


def suggest_heart_rates(years: int) -> dict:
    """Max HR ≈ 208 − 0.7 × age, threshold ≈ 88% of it. Rough, but a start until a watch knows better."""
    top = 208 - 0.7 * years
    return {"max_hr": max(150, min(230, round(top))), "lthr": max(130, min(215, round(top * 0.88)))}


def finish_setup(conn: sqlite3.Connection, answers: dict, today: date) -> Profile:
    """Save everything from the setup in one go."""
    from app import bodyweight, food, intervals, zones       # here: they import this file's neighbours
    changes = {k: v for k, v in answers.items() if k in Profile.model_fields}
    missing = [k for k in ("height_cm", "birth_date", "goal_kind", "experience", "days_per_week", "equipment", "activity", "tone")
               if not changes.get(k)]
    if missing:
        raise ProfileError("Still missing: " + ", ".join(m.replace("_", " ") for m in missing) + ".")
    try:
        born = date.fromisoformat(str(changes["birth_date"]))
    except ValueError:
        raise ProfileError("Check your date of birth.")
    years = check_age(born, today)
    try:
        weight = float(answers.get("weight_kg"))
    except (TypeError, ValueError):
        raise ProfileError("Fill in your weight.")
    if not 30 <= weight <= 250:                              # also refuses "nan"
        raise ProfileError("Check your weight, in kg.")
    try:                                                     # checked before anything gets saved
        changes["height_cm"] = round(float(changes["height_cm"]))
        s = suggest(changes.get("sex"), years, changes["height_cm"], weight, changes["goal_kind"],
                    int(changes["days_per_week"]), changes["activity"], changes.get("health"))
        kcal, protein = float(answers.get("kcal") or s["kcal"]), float(answers.get("protein") or s["protein"])
    except (KeyError, TypeError, ValueError):
        raise ProfileError("One of the answers isn't right. Go back and check them.")
    food.check_targets(kcal, protein)
    _enough(kcal, s)
    if len(changes.get("rest_days") or []) + int(changes["days_per_week"]) > 7:
        raise ProfileError("Your training days and rest days don't fit in one week. Take one off.")
    changes |= {"gain_min_kg_week": s["gain_min_kg_week"], "gain_max_kg_week": s["gain_max_kg_week"], "setup_done": True}
    check(conn, changes)
    if weight != _last_weight(conn):                         # changing your answers later isn't a weigh-in
        bodyweight.log_weight(conn, weight, today)
    p = save(conn, changes)
    food.set_targets(conn, kcal, protein)
    hr = suggest_heart_rates(years)
    if not db.kv_get(conn, "max_hr"):
        intervals.set_max_hr(conn, hr["max_hr"])
        zones.set_lthr(conn, hr["lthr"])
    return p


SETUP_ANSWERS = ("birth_date", "height_cm", "sex", "activity", "goal_kind", "goal", "experience", "days_per_week", "session_minutes",
                 "equipment", "equipment_notes", "rest_days", "likes", "dislikes", "limits", "health", "doctor_ok", "tone",
                 "track_food", "uses_strong")


def draft(conn: sqlite3.Connection) -> dict:
    """Half-finished setup answers, so closing the app in the middle loses nothing. After the
    setup it's what counts now: your weight, calories and settings may have changed since."""
    from app import food
    out = json.loads(db.kv_get(conn, "setup_draft") or "{}")
    p = get(conn)
    if p.setup_done:
        out |= p.model_dump(mode="json", include=set(SETUP_ANSWERS))
        out |= {"sex": p.sex or "", **food.targets(conn)}
        out.pop("born", None)                                # the date as it was typed; birth_date is the real one
        if weight := _last_weight(conn):
            out["weight_kg"] = weight
    return out


def save_draft(conn: sqlite3.Connection, answers: dict) -> None:
    raw = json.dumps(answers)
    if len(raw) > 10_000:
        raise ProfileError("That's too much text.")
    db.kv_set(conn, "setup_draft", raw)
