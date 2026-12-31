"""What every AI call costs in tokens.

One row per call in `ai_usage`: the coach (Claude) and the food AI (Gemini). Never the
question or the answer, only the counts.

`cost_usd` is what a Claude call would cost at Anthropic's API prices; Claude Code works it out
itself. On your own Claude plan you don't pay it. It's the number to look at before other
people use the app. Gemini doesn't report a price, so its cost stays empty (free tier today).

`version` is the commit that was running, so a change that makes answers more expensive shows.

    python -m app.usage          # this month, per kind, per version
    python -m app.usage parts    # which parts of the coach's data are the big ones
"""

import json
import logging
import os
import sqlite3
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

from app import db

ROOT_DIR = Path(__file__).resolve().parent.parent
NAMES = {"ask": "Questions", "review": "Weekly reviews", "food": "Food photos and voice", "test": "Coach tests"}
log = logging.getLogger(__name__)


@lru_cache
def version() -> str:
    """The commit this app is running, e.g. "a1b2c3d". (The test folder has no git, so
    deploy/coach-test.sh passes it in.)"""
    if os.getenv("COACH_VERSION"):
        return os.environ["COACH_VERSION"]
    try:
        r = subprocess.run(["git", "log", "-1", "--format=%h"], cwd=ROOT_DIR, capture_output=True, text=True, timeout=5)
        return r.stdout.strip() or "unknown"
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"


def _save(kind: str, model: str, tokens: tuple, cost: float | None, seconds: float | None) -> None:
    """Counting must never break the thing being counted, so a failure here only gets logged."""
    try:
        conn = db.connect()
        try:
            conn.execute(
                "INSERT INTO ai_usage (created_at, kind, model, input_tokens, cached_tokens, output_tokens, cost_usd, seconds, version) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (db.now_iso(), kind, model, *tokens, cost, seconds, version()))
            conn.commit()
        finally:
            conn.close()
    except sqlite3.Error as e:
        log.warning("Couldn't save AI usage: %s", e)


def record_claude(kind: str, out: dict) -> None:
    """`out` = the JSON `claude -p --output-format json` prints. Failed calls count too: they used tokens."""
    models = out.get("modelUsage") or {}
    if not models:
        return
    used = list(models.values())
    # Usually one model; a helper model's tokens are added in, and the busiest one gives the name.
    main = max(models, key=lambda m: models[m].get("costUSD") or 0)
    fresh = sum((u.get("inputTokens") or 0) + (u.get("cacheCreationInputTokens") or 0) for u in used)
    _save(kind, main, (fresh, sum(u.get("cacheReadInputTokens") or 0 for u in used),
                       sum(u.get("outputTokens") or 0 for u in used)),
          out.get("total_cost_usd"), round((out.get("duration_ms") or 0) / 1000, 1))


def record_gemini(kind: str, model: str, reply: dict) -> None:
    u = reply.get("usageMetadata") or {}
    if u:
        cached = u.get("cachedContentTokenCount") or 0
        _save(kind, model, ((u.get("promptTokenCount") or 0) - cached, cached,
                            (u.get("candidatesTokenCount") or 0) + (u.get("thoughtsTokenCount") or 0)), None, None)


# --- reading it back -----------------------------------------------------------------------------

_SUMS = ("COUNT(*) AS calls, SUM(input_tokens + cached_tokens) AS input, SUM(output_tokens) AS output, "
         "SUM(cost_usd) AS cost, AVG(seconds) AS seconds")


def _start_of(day: date) -> str:
    """Midnight here, the way created_at is saved (UTC): a call at 00:30 on the 1st is this month's."""
    return datetime.combine(day, datetime.min.time()).astimezone(timezone.utc).isoformat(timespec="seconds")


def totals(conn: sqlite3.Connection, since: date) -> dict:
    """Everything since a day: in all, and per kind."""
    start = since.isoformat()
    kinds = [dict(r) for r in conn.execute(
        f"SELECT kind, {_SUMS} FROM ai_usage WHERE created_at >= ? GROUP BY kind ORDER BY SUM(input_tokens + cached_tokens) DESC", (_start_of(since),))]
    return {"since": start, "calls": sum(k["calls"] for k in kinds),
            "tokens": sum(k["input"] + k["output"] for k in kinds),
            "cost_usd": round(sum(k["cost"] or 0 for k in kinds), 2), "kinds": kinds}


def per_version(conn: sqlite3.Connection) -> list[dict]:
    """Averages per call for every version of the app, newest first: did a change cost tokens?"""
    return [dict(r) for r in conn.execute(
        "SELECT version, kind, model, MIN(created_at) AS first, COUNT(*) AS calls, AVG(input_tokens + cached_tokens) AS input, "
        "AVG(output_tokens) AS output, AVG(cost_usd) AS cost FROM ai_usage GROUP BY version, kind, model "
        "ORDER BY first DESC LIMIT 20")]


def parts(conn: sqlite3.Connection, today: date) -> list[tuple[str, int]]:
    """What one question sends to the coach, biggest part first, in characters."""
    from app import coach                                   # here, because coach.py imports this file
    snap = coach.build_snapshot(conn, today, "ask", "How should today go?")
    sizes = {name: len(json.dumps(value, separators=(',', ':'), ensure_ascii=False, default=str)) for name, value in snap.items()}
    for f in ("coaching_rules.md", "ask_coach.md"):
        sizes[f"rules: {f}"] = len((coach.PROMPTS_DIR / f).read_text(encoding="utf-8"))
    sizes["rules: answer format"] = len(json.dumps(coach.json_schema(coach.AskOut)))
    return sorted(sizes.items(), key=lambda x: -x[1])


def _what_changed(commit: str) -> str:
    try:
        r = subprocess.run(["git", "log", "-1", "--format=%s", commit], cwd=ROOT_DIR, capture_output=True, text=True, timeout=5)
        return r.stdout.strip()[:60]
    except (OSError, subprocess.TimeoutExpired):
        return ""


def _money(x: float | None) -> str:
    return "-" if x is None else f"${x:.3f}"


def main() -> None:
    conn = db.connect()
    if sys.argv[1:] == ["parts"]:
        sizes = parts(conn, date.today())
        total = sum(n for _, n in sizes)
        print(f"One question sends about {total:,} characters:")
        for name, n in sizes:
            print(f"  {n / total:5.1%}  {n:7,}  {name}")
        return
    now = datetime.now(timezone.utc).date()
    for label, since in (("This month", now.replace(day=1)), ("Last 30 days", now - timedelta(days=29))):
        t = totals(conn, since)
        print(f"\n{label}: {t['calls']} calls, {t['tokens']:,} tokens, {_money(t['cost_usd'])} at API prices")
        for k in t["kinds"]:
            print(f"  {NAMES.get(k['kind'], k['kind']):24}{k['calls']:4} calls  {k['input']:9,} in  {k['output']:7,} out  {_money(k['cost'])}")
    print("\nAverage per call, per version of the app (newest first):")
    for v in per_version(conn):
        print(f"  {v['first'][:10]}  {v['version']:8} {v['kind']:7}{v['calls']:4} x  {v['input']:8,.0f} in  {v['output']:6,.0f} out  "
              f"{_money(v['cost'])}  {v['model']}  {_what_changed(v['version'])}")


if __name__ == "__main__":
    main()
