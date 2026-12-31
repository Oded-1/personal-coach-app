"""Training blocks: 4 to 6 weeks with one goal, so the coach plans further than next week.

The coach writes a block together with a week's plan in the weekly review. Applying that plan
starts the block; dismissing it doesn't. Every later review plans the next week of it, and when
it's over the coach says how it went and writes a new one.

A block is one row, keyed by the Sunday it starts. The one that counts on a given day is the
latest that has started, so a new block takes over without anything to switch off.
"""

import json
import sqlite3
from datetime import date, timedelta

from pydantic import BaseModel, Field

from app import db, plan


class Block(BaseModel):
    """What the coach writes. The number of weeks = the number of lines in `weekly`."""
    goal: str                                                   # "Bench: 85 kg x 8, done first"
    weekly: list[str] = Field(min_length=4, max_length=6)       # what each week is for
    targets: list[str] = Field(min_length=1, max_length=4)      # how you'll know it worked


def save(conn: sqlite3.Connection, block: Block, start_week: date, last_result: str | None = None,
         run_id: int | None = None) -> None:
    """Start a block. The same Sunday again replaces it (you applied a newer review)."""
    if last_result:
        previous = current(conn, start_week - timedelta(days=1))
        if previous:
            conn.execute("UPDATE training_blocks SET result = ? WHERE start_week = ?", (last_result, previous["start_week"]))
    db.upsert(conn, "training_blocks", {
        "start_week": start_week.isoformat(), "goal": block.goal, "weekly_json": json.dumps(block.weekly),
        "targets_json": json.dumps(block.targets), "result": None, "run_id": run_id, "created_at": db.now_iso()})
    conn.commit()


def current(conn: sqlite3.Connection, day: date) -> dict | None:
    """The block `day` falls in, and which week of it. `over` = its last week has passed."""
    row = conn.execute("SELECT * FROM training_blocks WHERE start_week <= ? ORDER BY start_week DESC LIMIT 1",
                       (day.isoformat(),)).fetchone()
    if not row:
        return None
    weekly = json.loads(row["weekly_json"])
    week = (plan.week_start(day) - date.fromisoformat(row["start_week"])).days // 7 + 1
    over = week > len(weekly)
    return {"goal": row["goal"], "start_week": row["start_week"], "week": week, "weeks": len(weekly), "over": over,
            "this_week": None if over else weekly[week - 1], "weekly": weekly, "targets": json.loads(row["targets_json"])}


def for_coach(conn: sqlite3.Connection, today: date, plan_week: date | None) -> dict:
    """plan_week = the Sunday of the week a review is about to plan (None: no plan now)."""
    out = {"current": current(conn, today), "earlier": [
        {"goal": r["goal"], "start_week": r["start_week"], "targets": json.loads(r["targets_json"]), "result": r["result"]}
        for r in conn.execute("SELECT * FROM training_blocks WHERE result IS NOT NULL ORDER BY start_week DESC LIMIT 3")]}
    if plan_week:
        then = current(conn, plan_week)
        out["week_to_plan"] = f"week {then['week']} of {then['weeks']}: {then['this_week']}" if then and not then["over"] else None
        out["write_a_new_block"] = out["week_to_plan"] is None
    return out
