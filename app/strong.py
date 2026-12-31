"""Import workouts from the Strong app: the full CSV export, or one shared workout.

Two ways in:
  - Full CSV export (Settings → Export Data): your whole history. Replaces everything.
    With notes turned on it has two extra columns: "Notes" (on an exercise) and
    "Workout Notes" (on the whole workout). Older exports without them still work.
  - One workout's shared text (Strong → workout → Share → text): adds or replaces
    just that workout. See parse_strong_text() for the format.
"""

import argparse
import csv
import json
import re
import sys
from datetime import datetime
from pathlib import Path

from app import accounts, db


def parse_strong_csv(path) -> list[dict]:
    """Read a Strong export and return one dict per set."""
    sets = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            sets.append({
                # need to turn all values from strings into the right type in strong_sets schema
                "workout_start": row["Date"],
                "date": row["Date"][:10],           
                "workout_name": row["Workout Name"],
                "exercise": row["Exercise Name"],
                "set_order": row["Set Order"],      
                "weight_kg": float(row["Weight"]),    
                "reps": int(float(row["Reps"])),           
                "rpe": float(row["RPE"]) if row["RPE"] else None,            
            })

    return sets

def _clean_note(text: str) -> str:
    # Strong writes line breaks inside notes as a literal backslash-n.
    return text.replace("\\n", "\n").strip()


def parse_strong_notes(path) -> list[dict]:
    """The notes in a Strong export (empty list for exports without note columns).

    "Workout Notes" repeats on every row of a workout, "Notes" on every row of an
    exercise, so each note is kept once.
    """
    notes, seen = [], set()
    with open(path, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            for exercise, text in ((None, row.get("Workout Notes", "")), (row["Exercise Name"], row.get("Notes", ""))):
                note = _clean_note(text or "")
                key = (row["Date"], exercise, note)
                if note and key not in seen:
                    seen.add(key)
                    notes.append({"workout_start": row["Date"], "exercise": exercise, "note": note})
    return notes


def import_sets(conn, sets: list[dict], notes: list[dict] | None = None) -> int:
    """Save parsed sets into strong_sets. Returns how many were saved.

    Deletes every old Strong set first, then inserts the new ones. Why: sets have
    no unique ID (two drop sets share date + exercise + "D"), so old rows can't be
    matched and updated. Strong's export always holds the full history, so the
    newest export simply replaces everything. One commit at the end makes the
    delete + inserts all-or-nothing: a crash halfway keeps the old data.

    If `notes` is given (exports with notes turned on), the notes are replaced the
    same way, in the same all-or-nothing commit.
    """

    # Only what came from Strong: workouts tracked in this app aren't in the export.
    conn.execute("DELETE FROM strong_sets WHERE source = 'strong'")

    conn.executemany(
        """INSERT INTO strong_sets (workout_start, date, workout_name, exercise, set_order, weight_kg, reps, rpe)
        VALUES (:workout_start, :date, :workout_name, :exercise, :set_order, :weight_kg, :reps, :rpe)""",
        sets,
    )

    if notes is not None:
        conn.execute("DELETE FROM strong_notes WHERE source = 'strong'")
        conn.executemany("INSERT INTO strong_notes (workout_start, exercise, note) VALUES (:workout_start, :exercise, :note)",
                         notes)

    conn.commit()

    return len(sets)


def csv_has_notes(path) -> bool:
    with open(path, newline="", encoding="utf-8-sig") as f:
        header = next(csv.reader(f), [])
    return "Notes" in header or "Workout Notes" in header


def mark_updated(conn, how: str) -> None:
    """Remember when Strong data last came in, and how: a full export, or one shared workout.
    Settings and the coach show this, so a workout shared right after training counts as
    fresh even if the last full export is weeks old."""
    db.kv_set(conn, "strong_updated", json.dumps({"at": db.now_iso(), "how": how}))


def last_updated(conn) -> dict | None:
    """{"at", "how"} of the newest Strong data, or None. Older databases only have the export time."""
    raw = db.kv_get(conn, "strong_updated")
    if raw:
        return json.loads(raw)
    at = db.kv_get(conn, "strong_imported_at")
    return {"at": at, "how": "export"} if at else None


def import_csv_file(conn, path) -> dict:
    """Full export → database (sets, and notes if the export has them)."""
    sets = parse_strong_csv(path)
    notes = parse_strong_notes(path) if csv_has_notes(path) else None
    import_sets(conn, sets, notes)
    db.kv_set(conn, "strong_imported_at", db.now_iso())
    mark_updated(conn, "export")
    return {"kind": "export", "sets": len(sets), "workouts": len({s["workout_start"] for s in sets}),
            "notes": len(notes) if notes is not None else None}


# --- one shared workout (text) ------------------------------------------------------------------

LB_TO_KG = 0.45359237
TAGS = {"drop set": "D", "warm-up": "W", "warmup": "W", "warm up": "W", "failure": "F"}

# "Set 1: 30 kg × 8", "Set 1: +12 kg × 6 [Drop Set]", "Set 2: 135 lb x 5", "Set 1: 12 reps"
SET_LINE = re.compile(
    r"^Set\s+(?P<num>\w+)\s*:\s*"
    r"(?:(?P<sign>[+-])?\s*(?P<weight>\d+(?:[.,]\d+)?)\s*(?P<unit>kg|lbs?)\s*[×xX*]\s*)?"
    r"(?P<reps>\d+)(?:\s*reps?)?"
    r"\s*(?:\[(?P<tag>[^\]]+)\])?\s*$",
    re.IGNORECASE,
)


class StrongTextError(ValueError):
    """The text isn't a Strong workout. The message is safe to show."""


def parse_strong_text(text: str) -> dict:
    """Read one workout as shared from Strong (Share → text), e.g.

        Push
        Monday, November 30, 2026 at 6:14 PM

        Incline Bench Press (Dumbbell)
        Set 1: 30 kg × 8
        Set 2: 30 kg × 6
        Notes: Did incline dumbbell before bench since all benches were taken

        Triceps Dip
        Set 1: +12 kg × 6 [Drop Set]
        https://link.strong.app/...

    Returns {workout_name, workout_start, sets, notes, problems}. Lines it can't
    read (e.g. cardio sets) are listed in `problems` instead of silently dropped.
    """
    lines = [ln.strip() for ln in text.replace("\r\n", "\n").split("\n")]
    content = [ln for ln in lines if ln]
    if len(content) < 3:
        raise StrongTextError("That's too short to be a Strong workout. Share it from Strong as text.")
    name = content[0]
    try:
        # "Monday, November 30, 2026 at 6:14 PM" (the weekday is optional)
        when_text = re.sub(r"^[A-Za-z]+,\s*", "", content[1])
        when = datetime.strptime(when_text, "%B %d, %Y at %I:%M %p")
    except ValueError:
        raise StrongTextError(f"Couldn't read the date line: \"{content[1]}\". Share the workout from Strong as text.")
    start = when.strftime("%Y-%m-%d %H:%M:00")
    base = {"workout_start": start, "date": start[:10], "workout_name": name}

    sets, notes, problems = [], [], []
    exercise = None
    for line in content[2:]:
        if line.lower().startswith("http"):
            continue                                            # the link.strong.app share link
        if line.lower().startswith("notes:"):
            note = _clean_note(line.split(":", 1)[1])
            if note:
                notes.append({"workout_start": start, "exercise": exercise, "note": note})
            continue
        m = SET_LINE.match(line)
        if m and exercise:
            tag = TAGS.get((m["tag"] or "").strip().lower())
            num = m["num"]
            set_order = tag or ({"w": "W", "d": "D", "f": "F"}.get(num.lower(), num))
            weight = float(m["weight"].replace(",", ".")) if m["weight"] else 0.0
            if m["unit"] and m["unit"].lower().startswith("lb"):
                weight = round(weight * LB_TO_KG, 2)
            if m["sign"] == "-":
                weight = -weight                                # assisted (e.g. assisted pull-up)
            sets.append({**base, "exercise": exercise, "set_order": set_order,
                         "weight_kg": weight, "reps": int(m["reps"]), "rpe": None})
        elif line.lower().startswith("set "):
            problems.append(f"{exercise or '?'}: couldn't read \"{line}\"")
        else:
            exercise = line                                     # any other line starts a new exercise
    if not sets:
        raise StrongTextError("No sets found. Share the workout from Strong as text.")
    return {"workout_name": name, "workout_start": start, "sets": sets, "notes": notes, "problems": problems}


def import_workout(conn, parsed: dict) -> dict:
    """Add one workout, replacing any workout that started in the same minute (the shared
    text only has minutes; the CSV has seconds), so adding it twice never duplicates."""
    minute = parsed["workout_start"][:16]
    old = [r[0] for r in conn.execute("SELECT DISTINCT workout_start FROM strong_sets WHERE workout_start LIKE ?",
                                      (minute + "%",))]
    for start in old:
        conn.execute("DELETE FROM strong_sets WHERE workout_start = ?", (start,))
        conn.execute("DELETE FROM strong_notes WHERE workout_start = ?", (start,))
    conn.execute("DELETE FROM strong_notes WHERE workout_start = ?", (parsed["workout_start"],))
    conn.executemany(
        "INSERT INTO strong_sets (workout_start, date, workout_name, exercise, set_order, weight_kg, reps, rpe) "
        "VALUES (:workout_start, :date, :workout_name, :exercise, :set_order, :weight_kg, :reps, :rpe)",
        parsed["sets"])
    conn.executemany("INSERT INTO strong_notes (workout_start, exercise, note) VALUES (:workout_start, :exercise, :note)",
                     parsed["notes"])
    mark_updated(conn, f"workout:{parsed['workout_name']}")
    conn.commit()
    return {"kind": "workout", "name": parsed["workout_name"], "date": parsed["workout_start"][:10],
            "sets": len(parsed["sets"]), "exercises": len({s["exercise"] for s in parsed["sets"]}),
            "notes": len(parsed["notes"]), "replaced": bool(old), "problems": parsed["problems"]}


def looks_like_csv(text: str) -> bool:
    return text.lstrip("﻿").startswith("Date,Workout Name")


def summarize(parsed: dict) -> dict:
    """A short preview of a parsed workout, for the "Log a workout" sheet."""
    by_ex: dict[str, list] = {}
    for s in parsed["sets"]:
        by_ex.setdefault(s["exercise"], []).append(s)
    return {
        "name": parsed["workout_name"], "workout_start": parsed["workout_start"],
        "exercises": [{"exercise": ex, "sets": len(ss),
                       "top": max(ss, key=lambda s: s["weight_kg"] * (1 + s["reps"] / 30))} for ex, ss in by_ex.items()],
        "notes": parsed["notes"], "problems": parsed["problems"],
        "set_count": len(parsed["sets"]),
    }


# --- noticing new exports by themselves ----------------------------------------------------------------

DOWNLOADS = Path.home() / "Downloads"


def newest_download() -> Path | None:
    """The newest Strong export in ~/Downloads (AirDrop from the phone lands there)."""
    if accounts.enabled() or not DOWNLOADS.is_dir():     # the server's folder is nobody's phone
        return None
    files = [p for p in DOWNLOADS.glob("strong_workouts*.csv") if p.is_file()]
    return max(files, key=lambda p: p.stat().st_mtime) if files else None


def remember_file(conn, path: Path) -> None:
    """Note the exact modification time of the export we just imported.

    Comparing the file's time with the import time isn't enough: the import time is
    saved in whole seconds, the file time has fractions, so a file saved at 12:00:00.7
    would always look newer than an import at 12:00:00 and be re-imported forever.
    """
    db.kv_set(conn, "strong_file_mtime", repr(path.stat().st_mtime))


def maybe_autoimport(conn, data_dir: Path) -> dict | None:
    """If data/strong_workouts.csv changed since we last imported it (you copied a new
    export there), import it. Returns the result, or None if there was nothing new."""
    path = data_dir / "strong_workouts.csv"
    if not path.is_file():
        return None
    if path.stat().st_mtime <= float(db.kv_get(conn, "strong_file_mtime") or 0):
        return None
    result = import_csv_file(conn, path)
    remember_file(conn, path)
    return result


def main(argv: list[str] | None = None) -> int:
    # argparse reads the words typed after the command (sys.argv) and gives
    # --help and clear errors for free. Same structure as app/garmin.py.
    parser = argparse.ArgumentParser(prog="python -m app.strong", description="Strong CSV import")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_import = sub.add_parser("import", help="replace all Strong sets with a CSV export")
    p_import.add_argument("path", help="path to the Strong CSV, e.g. data/strong_workouts.csv")
    args = parser.parse_args(argv)

    if not Path(args.path).is_file():
        print(f"File not found: {args.path}", file=sys.stderr)
        return 1

    conn = db.connect()
    try:
        text = Path(args.path).read_text(encoding="utf-8-sig", errors="replace")
        if looks_like_csv(text):
            # Full export: sets + notes; also records the import time like the upload button.
            r = import_csv_file(conn, args.path)
            data_file = db.db_path().parent / "strong_workouts.csv"
            if data_file.exists() and Path(args.path).resolve() == data_file.resolve():
                remember_file(conn, data_file)        # so the app's auto-import won't redo it
            notes = f", {r['notes']} notes" if r["notes"] is not None else ""
            print(f"Imported {r['sets']} sets, from {r['workouts']} workouts{notes}")
        else:
            r = import_workout(conn, parse_strong_text(text))
            print(f"Added {r['name']} ({r['date']}): {r['sets']} sets, {r['exercises']} exercises, {r['notes']} notes")
            for p in r["problems"]:
                print(f"  skipped: {p}")
    except StrongTextError as e:
        print(f"Couldn't import: {e}", file=sys.stderr)
        return 1
    finally:
        conn.close()  # runs even if the import crashes, so the DB is never left open
    return 0  # exit code 0 = success


if __name__ == "__main__":
    sys.exit(main())
