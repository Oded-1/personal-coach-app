"""Which notifications are due right now. YOURS: see tasks/10-notification-rules.md.

`due(facts)` gets plain values from notify.facts() (the hour, today's plan, what's logged,
backup and login state) and returns a list of messages, each:
    {"kind": "evening", "title": "...", "body": "...", "url": "/"}
kind is one of notify.KINDS ("broke", "saturday", "evening").

You don't need to remember what was already sent: notify.run() sends each kind at most
once a day, and skips kinds switched off in Settings. Just say what *should* be shown now.
"""


def due(facts: dict) -> list[dict]:
    # TODO (task 10): the three rules. Until then, nothing is sent automatically
    # (the "Send test" button in Settings still works).
    return []
