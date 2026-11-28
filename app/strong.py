"""Import workouts from the Strong app's CSV export."""

import sys
import csv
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
    """Save parsed sets into strong_sets. Returns how many were saved."""

    conn.execute("DELETE FROM strong_sets")
    
    conn.executemany(
        """INSERT INTO strong_sets (workout_start, date, workout_name, exercise, set_order, weight_kg, reps, rpe) 
        VALUES (:workout_start, :date, :workout_name, :exercise, :set_order, :weight_kg, :reps, :rpe)""",
        sets,
    )

    conn.commit()

    return len(sets)


def main(argv: list[str] | None = None) -> int:
    conn = db.connect()
    sets = parse_strong_csv("data/strong_workouts.csv")

    import_sets(conn, sets)
    workouts = set(row["workout_start"] for row in sets)
    print(f"Imported {len(sets)} sets, from {len(workouts)} workouts")
    


if __name__ == "__main__":
    sys.exit(main())
