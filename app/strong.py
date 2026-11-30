"""Import workouts from the Strong app's CSV export."""

import argparse
import csv
import sys
from pathlib import Path

from app import db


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

def import_sets(conn, sets: list[dict]) -> int:
    """Save parsed sets into strong_sets. Returns how many were saved.

    Deletes every old Strong set first, then inserts the new ones. Why: sets have
    no unique ID (two drop sets share date + exercise + "D"), so old rows can't be
    matched and updated. Strong's export always holds the full history, so the
    newest export simply replaces everything. One commit at the end makes the
    delete + inserts all-or-nothing: a crash halfway keeps the old data.
    """

    conn.execute("DELETE FROM strong_sets")
    
    conn.executemany(
        """INSERT INTO strong_sets (workout_start, date, workout_name, exercise, set_order, weight_kg, reps, rpe) 
        VALUES (:workout_start, :date, :workout_name, :exercise, :set_order, :weight_kg, :reps, :rpe)""",
        sets,
    )

    conn.commit()

    return len(sets)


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

    sets = parse_strong_csv(args.path)
    conn = db.connect()
    try:
        import_sets(conn, sets)
        # Record when, like the upload button does, so the app and coach know how fresh it is.
        db.kv_set(conn, "strong_imported_at", db.now_iso())
    finally:
        conn.close()  # runs even if the import crashes, so the DB is never left open

    workouts = set(row["workout_start"] for row in sets)
    print(f"Imported {len(sets)} sets, from {len(workouts)} workouts")
    return 0  # exit code 0 = success


if __name__ == "__main__":
    sys.exit(main())
