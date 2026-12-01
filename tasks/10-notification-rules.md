# Task 10: the notification rules (done: Claude wrote it, at your request)

## Goal
Decide **which notifications are due right now**. Everything else is built: the phone
subscription, sending through Apple, the 15-minute timer, the on/off switches in Settings, and
"each kind at most once a day". Your function only answers: *given the situation right now,
what should the phone show?*

File: `app/notify_rules.py`, function `due(facts) -> list[dict]`.

## What you get: `facts`
A plain dict (made by `notify.facts()`), for example:
```python
{"weekday": "Tuesday", "hour": 21, "today_title": "Pull A", "lift_planned_today": True,
 "lifted_today": False, "checkin_today": None, "backup_stale": False, "backup_error": None,
 "claude_login_days_left": 200}
```
See what it says on the server right now: `python -m app.notify facts` (it also prints what
your `due()` returns).

## What you return
A list of messages (empty list = nothing to send):
```python
{"kind": "evening", "title": "...", "body": "...", "url": "/"}
```
`kind` must be `"broke"`, `"saturday"` or `"evening"`. `url` is the page that opens when you tap it.

## The three rules
1. **evening**: from **21:00**, a lift day was planned, Strong has nothing for today, and there's
   no check-in (done, skipped or swapped all count). Say which workout. Tell me what to do about it
   (share it from Strong, or mark it skipped). Blunt, like the coach.
2. **saturday**: on **Saturday from 09:00**: review day. Sync Garmin, send Strong, run the review.
   Tapping it opens `/coach`.
3. **broke**: from **10:00** (nobody wants bad news at 03:00): backups failing (`backup_stale`,
   include `backup_error` if there is one) and/or the Claude login ending in **7 days or less**
   (`claude_login_days_left`, which is `None` on a Mac login). Both problems → **one** message.

## Hints (not the solution)
- Start with `msgs = []`, one `if` block per rule that appends, `return msgs`.
- `facts["checkin_today"]` is `None` when there's no check-in. In Python, `None` is "falsy",
  so `not facts["checkin_today"]` reads nicely. Same for `lifted_today`.
- For "broke", collect the problems in a list of strings first, then make one message if the
  list isn't empty: `" ".join(problems)`.
- f-strings for the text: `f"{facts['today_title']} was planned..."`.
- Don't worry about "did I already send it": `notify.run()` handles that.

## Test it
1. Open `tests/test_notify_rules.py` and delete the `pytestmark = ...` line.
2. `uv run pytest tests/test_notify_rules.py -v`. All 13 should pass. Read the tests: they *are*
   the exact rules (e.g. 20:59 is too early, a "skipped" check-in counts).
3. Ship it (`bash deploy/update.sh`), then on the server see what's due right now:
   `ssh coach-vm 'cd coach-app && UV_PYTHON_DOWNLOADS=never ~/.local/bin/uv run --no-dev python -m app.notify facts'`

## When you're done
Ask Claude to review it. You'll get comments, not a rewrite.
