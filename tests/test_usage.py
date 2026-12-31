"""Tests for the AI token counter (app/usage.py)."""

from datetime import date, datetime, timedelta, timezone

from app import db, usage

REPLY = {"total_cost_usd": 0.12, "duration_ms": 9000, "modelUsage": {
    "claude-sonnet-5-5": {"inputTokens": 1000, "cacheCreationInputTokens": 500, "cacheReadInputTokens": 200, "outputTokens": 80, "costUSD": 0.11},
    "claude-haiku-5-5": {"inputTokens": 10, "outputTokens": 1, "costUSD": 0.01}}}


def test_a_claude_call_is_counted():
    usage.record_claude("ask", REPLY)
    conn = db.connect()
    row = dict(conn.execute("SELECT * FROM ai_usage").fetchone())
    assert (row["model"], row["input_tokens"], row["cached_tokens"], row["output_tokens"]) == ("claude-sonnet-5-5", 1510, 200, 81)
    t = usage.totals(conn, date(2020, 1, 1))
    assert (t["calls"], t["tokens"], t["cost_usd"]) == (1, 1791, 0.12)


def test_gemini_thinking_counts_as_output_and_has_no_price():
    usage.record_gemini("food", "gemini", {"usageMetadata": {"promptTokenCount": 300, "candidatesTokenCount": 40, "thoughtsTokenCount": 10}})
    row = usage.totals(db.connect(), date(2020, 1, 1))["kinds"][0]
    assert (row["input"], row["output"], row["cost"]) == (300, 50, None)


def test_a_reply_without_numbers_is_fine():
    usage.record_claude("ask", {})
    usage.record_gemini("food", "gemini", {})
    assert usage.totals(db.connect(), date(2020, 1, 1))["calls"] == 0


def test_the_report_and_the_parts_run(monkeypatch, capsys):
    usage.record_claude("ask", REPLY)
    monkeypatch.setattr("sys.argv", ["usage"])
    usage.main()
    assert "Questions" in capsys.readouterr().out
    monkeypatch.setattr("sys.argv", ["usage", "parts"])
    usage.main()
    assert "rules: coaching_rules.md" in capsys.readouterr().out


def test_a_call_just_after_midnight_counts_in_the_new_month(tmp_path, monkeypatch):
    """created_at is saved in UTC, and in Israel the 1st starts when it's still the 31st there."""
    monkeypatch.setenv("COACH_DB", str(tmp_path / "t.db"))
    conn = db.connect()
    at = datetime(2027, 1, 1, 0, 30).astimezone(timezone.utc)
    for when in (at, at - timedelta(hours=1)):
        conn.execute("INSERT INTO ai_usage (created_at, kind, model, input_tokens, cached_tokens, output_tokens, cost_usd, version) VALUES (?, 'ask', 'm', 1, 0, 1, 1, 'v')",
                     (when.isoformat(timespec="seconds"),))
    assert usage.totals(conn, date(2027, 1, 1))["calls"] == 1
    conn.close()
