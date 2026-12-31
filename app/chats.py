"""Which old conversations the coach gets to see again.

Every coach call is a new chat, so old answers have to be sent along. Sending all of them costs
tokens and buries the useful one. What goes in:

  a question   your last two chats if they're recent ("what about tomorrow instead?" needs them),
               and older ones about the same thing.
  a review     the chats of the past week, shortened: what you agreed on, not every word.
  both         the last review in full, and one line about the two before it.

Anything that has to last (injuries, wishes, experiments) lives in the notebook, not here.
"""

import json
import re
import sqlite3
from datetime import date, timedelta

RECENT_DAYS = 7             # a follow-up question comes within days
RECENT_CHATS = 2
LOOK_BACK_DAYS = 90
MAX_CHATS = 4
MAX_CHARS = 6000            # all old answers together
MAX_ANSWER = 2000
MAX_ANSWER_IN_REVIEW = 500

# Different words for one subject. A chat matches when it's about the same subject.
TOPICS = {
    "bench": ("bench", "chest", "fly", "dip", "incline"),
    "shoulders": ("shoulder", "overhead", "ohp", "lateral", "delt", "handstand"),
    "back": ("pull-up", "pullup", "pull up", "row", "lat ", "pulldown", "chin"),
    "biceps": ("bicep", "curl", "arm"),
    "triceps": ("tricep",),
    "legs": ("leg", "squat", "quad", "hamstring", "calf", "calves", "knee"),
    "lower back": ("lower back", "deadlift", "spine", "back pain", "back hurt", "back is", "sore back"),
    "running": ("run", "tempo", "5k", "jog", "zone 2", "pace", "cardio", "bpm"),
    "food": ("eat", "food", "protein", "kcal", "calorie", "meal", "yogurt", "carb", "creatine", "shake", "hungry"),
    "weight": ("bodyweight", "weigh", "scale", "gain", "bulk", "fat"),
    "sleep": ("sleep", "slept", "tired", "night", "hrv", "body battery", "recover", "exhaust", "nap"),
    "health": ("pain", "hurt", "injur", "sore", "sick", "ill", "fever", "doctor", "dizzy", "elbow", "wrist"),
    "schedule": ("travel", "away", "holiday", "missed", "skip", "swap", "reschedule", "busy"),
}


def topics(text: str) -> set[str]:
    """What a text is about. Words only have to start like this: "slept" yes, "early" isn't "ear"."""
    t = f" {text.lower()} "
    return {topic for topic, words in TOPICS.items() if any(re.search(rf"\b{re.escape(w)}", t) for w in words)}


def pick(question: str, chats: list[dict], today: date) -> list[dict]:
    """The old chats worth showing for this question, newest first.
    chats = [{date, question, answer, …}], newest first."""
    recent_from = (today - timedelta(days=RECENT_DAYS)).isoformat()
    recent = [c for c in chats[:RECENT_CHATS] if c["date"] >= recent_from]
    about = topics(question)
    # The question says what a chat was about; the answer often mentions half of everything.
    same = [c for c in chats if c not in recent and about & topics(c["question"])]
    same.sort(key=lambda c: len(about & topics(c["question"])), reverse=True)      # ties stay newest first
    picked, room = [], MAX_CHARS
    for c in (recent + same)[:MAX_CHATS]:
        if len(c["answer"]) <= room:
            picked.append(c)
            room -= len(c["answer"])
    return sorted(picked, key=lambda c: chats.index(c))


def _rows(conn: sqlite3.Connection, kind: str, since: date, limit: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT created_at, question, response_json, plan_status FROM coach_runs "
        "WHERE status = 'done' AND kind = ? AND created_at >= ? ORDER BY id DESC LIMIT ?",
        (kind, since.isoformat(), limit)).fetchall()


def _reviews(conn: sqlite3.Connection) -> list[dict]:
    out = []
    for r in _rows(conn, "review", date.min, 3):
        resp = json.loads(r["response_json"])
        full = ("headline", "focus", "slacking", "plan_changes") if not out else ("headline",)
        out.append({"date": r["created_at"][:10], **{k: resp.get(k) for k in full},
                    "his_answer_to_the_plan": r["plan_status"]})
    return out


def for_coach(conn: sqlite3.Connection, today: date, question: str | None = None) -> dict:
    """question = None: a weekly review."""
    since = today - timedelta(days=LOOK_BACK_DAYS if question else 7)
    chats = []
    for r in _rows(conn, "ask", since, 100):
        resp = json.loads(r["response_json"])
        chats.append({"date": r["created_at"][:10], "question": r["question"] or "",
                      "answer": (resp.get("answer") or "")[:MAX_ANSWER if question else MAX_ANSWER_IN_REVIEW],
                      "plan_changes": [c["change"] for c in resp.get("plan_changes") or []],
                      "his_answer_to_the_plan": r["plan_status"]})
    chats = pick(question, chats, today) if question else chats[:8]
    return {"previous_reviews": _reviews(conn), "previous_questions": chats}
