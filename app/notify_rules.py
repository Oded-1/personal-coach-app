"""Which notifications are due right now (tasks/10-notification-rules.md).

`due(facts)` gets plain values from notify.facts() (the hour, today's plan, what's logged,
backup and login state) and returns a list of messages, each:
    {"kind": "evening", "title": "...", "body": "...", "url": "/"}
kind is one of notify.KINDS ("broke", "saturday", "evening").

You don't need to remember what was already sent: notify.run() sends each kind at most
once a day, and skips kinds switched off in Settings. This only says what *should* show now.
"""

EVENING_FROM = 21      # late enough that you'd have trained by now
SATURDAY_FROM = 9      # review-day reminder
BROKE_FROM = 10        # bad news waits for daytime, not 03:00
LOGIN_WARN_DAYS = 7    # same week of warning as the app's Coach tab


def ends_text(days: int) -> str:
    """"has ended", "ends today", "ends in 1 day", "ends in 5 days"."""
    if days < 0:
        return "has ended"
    if days == 0:
        return "ends today"
    return f"ends in {days} day{'s' if days != 1 else ''}"


def due(facts: dict) -> list[dict]:
    msgs = []
    hour = facts["hour"]
    people = facts.get("accounts", False)            # the app with accounts: other words, no Strong

    # Evening: a lift day was planned, and neither Strong nor a check-in says anything about it.
    if (hour >= EVENING_FROM and facts["lift_planned_today"]
            and not facts["lifted_today"] and not facts["checkin_today"]):
        msgs.append({
            "kind": "evening",
            "title": f"{facts['today_title']}: nothing logged",
            "body": ("Did you do it? Log it in a minute. If not, that's fine: tell your coach why." if people
                     else "Trained? Strong → Share → Send to Coach. Skipped? Mark it, with the reason."),
            "url": "/",
        })

    # Saturday: review day.
    here = facts.get("days_here")           # joined on Thursday: there's no week to look back on yet
    if facts["weekday"] == "Saturday" and hour >= SATURDAY_FROM and facts.get("has_plan", True) and (here is None or here >= 4):
        msgs.append({
            "kind": "saturday",
            "title": "Time for your weekly review" if people else "Review day",
            "body": ("See how your week went and get next week's plan." if people
                     else "Sync Garmin, send your last Strong workout, then run the weekly review."),
            "url": "/coach",
        })

    # Something broke: collect every problem, send them as ONE message.
    if hour >= BROKE_FROM:
        problems = []
        if facts["backup_stale"]:
            reason = f" ({facts['backup_error']})" if facts["backup_error"] else ""
            problems.append(f"No backup has worked for 2+ days{reason}.")
        days = facts["claude_login_days_left"]
        if days is not None and days <= LOGIN_WARN_DAYS:
            problems.append(f"The coach's Claude login {ends_text(days)}: "
                            "run claude setup-token and update the server's .env.")
        if problems:
            msgs.append({"kind": "broke", "title": "Something needs fixing",
                         "body": " ".join(problems), "url": "/settings"})

    return msgs
