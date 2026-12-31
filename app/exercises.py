"""The built-in exercise list: for adding or swapping an exercise while tracking a workout, and
the names the coach picks from (so what's planned and what's logged are called the same).

Each one: name, the part of the body, and where you can do it: "gym" (machines, cables, racks),
"home" (dumbbells, a band or a bench) or "none" (just you). Names are written the way the Strong
app writes them, so both kinds of history fit together.
"""

import re
import sqlite3

G, H, N = "gym", "home", "none"

# Movements that replace each other well share a group.
LIST: dict[str, list[tuple[str, str]]] = {
    "chest press": [("Bench Press (Barbell)", G), ("Bench Press (Dumbbell)", H), ("Chest Press (Machine)", G),
                    ("Incline Bench Press (Dumbbell)", H), ("Incline Bench Press (Barbell)", G),
                    ("Incline Chest Press (Machine)", G), ("Push Up", N), ("Incline Push Up", N), ("Knee Push Up", N),
                    ("Wall Push Up", N), ("Floor Press (Dumbbell)", H), ("Chest Dip", G)],
    "chest fly": [("Chest Fly (Machine)", G), ("Cable Crossover", G), ("Chest Fly (Dumbbell)", H)],
    "shoulder press": [("Overhead Press (Dumbbell)", H), ("Shoulder Press (Machine)", G), ("Overhead Press (Barbell)", G),
                       ("Arnold Press (Dumbbell)", H), ("Pike Push Up", N)],
    "side shoulders": [("Lateral Raise (Dumbbell)", H), ("Lateral Raise (Cable)", G), ("Lateral Raise (Machine)", G),
                       ("Lateral Raise (Band)", H)],
    "rear shoulders": [("Reverse Fly (Machine)", G), ("Reverse Fly (Dumbbell)", H), ("Face Pull (Cable)", G),
                       ("Band Pull Apart", H)],
    "triceps": [("Triceps Pushdown (Cable)", G), ("Triceps Extension (Dumbbell)", H), ("Triceps Extension (Cable)", G),
                ("Triceps Dip", G), ("Bench Dip", N), ("Skullcrusher (Dumbbell)", H), ("Diamond Push Up", N)],
    "back pull down": [("Lat Pulldown (Cable)", G), ("Lat Pulldown (Machine)", G), ("Pull Up", G), ("Chin Up", G),
                       ("Pull Up (Assisted)", G), ("Lat Pulldown (Band)", H), ("Pullover (Cable)", G)],
    "back row": [("Seated Row (Cable)", G), ("Seated Row (Machine)", G), ("Bent Over One Arm Row (Dumbbell)", H),
                 ("Chest Supported Row (Dumbbell)", H), ("T Bar Row", G), ("Seated Row (Band)", H), ("Inverted Row (Bodyweight)", G)],
    "biceps": [("Bicep Curl (Dumbbell)", H), ("Bicep Curl (Cable)", G), ("Hammer Curl (Dumbbell)", H), ("Hammer Curl (Cable)", G),
               ("Bicep Curl (Machine)", G), ("Preacher Curl (Machine)", G), ("Incline Curl (Dumbbell)", H), ("Bicep Curl (Band)", H)],
    "legs press and squat": [("Leg Press", G), ("Goblet Squat (Dumbbell)", H), ("Squat (Bodyweight)", N), ("Sit to Stand (Chair)", N),
                             ("Hack Squat (Machine)", G), ("Squat (Smith Machine)", G), ("Squat (Barbell)", G), ("Wall Sit", N)],
    "single leg": [("Step Up (Bodyweight)", N), ("Step Up (Dumbbell)", H), ("Lunge (Bodyweight)", N), ("Reverse Lunge (Dumbbell)", H),
                   ("Bulgarian Split Squat (Dumbbell)", H), ("Split Squat (Bodyweight)", N), ("Single Leg Balance", N)],
    "front of the legs": [("Leg Extension (Machine)", G)],
    "back of the legs": [("Seated Leg Curl (Machine)", G), ("Lying Leg Curl (Machine)", G), ("Romanian Deadlift (Dumbbell)", H),
                         ("Hamstring Walkout (Bodyweight)", N)],
    "glutes and hips": [("Glute Bridge (Bodyweight)", N), ("Hip Thrust (Machine)", G), ("Hip Thrust (Dumbbell)", H),
                        ("Hip Abductor (Machine)", G), ("Hip Adductor (Machine)", G), ("Glute Kickback (Cable)", G),
                        ("Side Lying Leg Raise", N), ("Clamshell (Band)", H), ("Glute Kickback (Bodyweight)", N)],
    "calves": [("Seated Calf Raise (Machine)", G), ("Standing Calf Raise (Machine)", G), ("Standing Calf Raise (Dumbbell)", H),
               ("Standing Calf Raise (Bodyweight)", N)],
    "core": [("Plank", N), ("Side Plank", N), ("Dead Bug", N), ("Bird Dog", N), ("Crunch", N), ("Crunch (Machine)", G),
             ("Cable Crunch", G), ("Leg Raise", N), ("Knee Raise (Captain's Chair)", G), ("Pallof Press (Cable)", G)],
    "whole body": [("Farmer's Walk (Dumbbell)", H), ("Kettlebell Swing", H), ("Bear Crawl", N), ("Mountain Climber", N)],
}
GROUP = {name.lower(): group for group, items in LIST.items() for name, _ in items}
PLACE = {name.lower(): place for items in LIST.values() for name, place in items}
FITS = {G: {G, H, N}, H: {H, N}, N: {N}, None: {G, H, N}}       # a gym also has dumbbells and a floor

# For names that aren't in the list ("Seated Leg Press"): the group by words, most telling first.
_WORDS = [("leg press", "legs press and squat"), ("leg extension", "front of the legs"), ("leg curl", "back of the legs"),
          ("calf", "calves"), ("split squat", "single leg"), ("lunge", "single leg"), ("step up", "single leg"), ("squat", "legs press and squat"),
          ("glute", "glutes and hips"), ("hip ", "glutes and hips"), ("reverse fly", "rear shoulders"), ("face pull", "rear shoulders"),
          ("lateral raise", "side shoulders"), ("overhead press", "shoulder press"), ("shoulder press", "shoulder press"),
          ("tricep", "triceps"), ("dip", "triceps"), ("crunch", "core"), ("plank", "core"), ("leg raise", "core"),
          ("pulldown", "back pull down"), ("pull down", "back pull down"), ("pull up", "back pull down"), ("chin up", "back pull down"),
          ("row", "back row"), ("curl", "biceps"), ("fly", "chest fly"), ("bench press", "chest press"), ("chest press", "chest press"),
          ("push up", "chest press")]


def group_of(name: str) -> str | None:
    n = name.lower().replace("-", " ")
    return GROUP.get(name.lower()) or next((g for word, g in _WORDS if word in f"{n} "), None)


# Held for a time instead of counted, and how long when nobody said (seconds).
HOLDS = {"plank": 20, "side plank": 20, "wall sit": 20, "single leg balance": 30}
_LOADED = re.compile(r"\((machine|cable|barbell|dumbbell|smith machine)\)|leg press|t bar row|cable|kettlebell")


def load_of(name: str) -> str:
    """"weight" = you pick a weight, "body" = just you, "either" = a pull-up, or something we don't know."""
    n = name.lower()
    return "body" if PLACE.get(n) == N or "(bodyweight)" in n else "weight" if _LOADED.search(n) else "either"


def hold_seconds(name: str, reps: str = "", notes: str = "") -> int | None:
    """How long to hold, or None for something you count. A plan writes a hold as reps "1" with
    the seconds in the notes ("Hold 20 seconds")."""
    usual = HOLDS.get(name.lower())
    if reps and reps != "1":
        return None
    said = re.search(r"(\d+)(?:\s*[-–]\s*\d+)?\s*(?:s|sec|secs|seconds?)\b", notes.lower())
    return int(said[1]) if said and (usual or reps == "1") else usual


def names_for(equipment: str | None) -> list[str]:
    ok = FITS[equipment]
    return [name for items in LIST.values() for name, place in items if place in ok]


def alternatives(name: str, equipment: str | None = None, limit: int = 6) -> list[str]:
    """What to do instead when the machine is taken: same muscles, same kind of movement."""
    group = group_of(name)
    ok = FITS[equipment]
    return [n for n, place in LIST.get(group, []) if n.lower() != name.lower() and place in ok][:limit]


def known(conn: sqlite3.Connection, equipment: str | None) -> list[dict]:
    """For the "Add exercise" search: what you did before first (newest first), then the list."""
    mine = [r["exercise"] for r in conn.execute(
        "SELECT exercise, MAX(workout_start) AS last FROM strong_sets GROUP BY exercise ORDER BY last DESC LIMIT 100")]
    seen = {m.lower() for m in mine}
    return ([{"name": m, "group": group_of(m), "mine": True} for m in mine]
            + [{"name": n, "group": group_of(n), "mine": False} for n in names_for(equipment) if n.lower() not in seen])
