"""Is food logging working? The checks behind "Check food logging" on the Food tab, plus the
restart button. Each check says what's wrong in words, and is quick: this runs exactly when
something is already broken, so it must not hang too."""

import os
import signal
import sqlite3
import threading
import uuid

from app import coach, db, food_ai

# A new id every time the app starts. The phone compares it before and after a restart:
# a different id means the *new* process answered, not the old one on its way out.
BOOT_ID = uuid.uuid4().hex
DB_WAIT_S = 3          # normal requests wait 15 s for a busy database; a check shouldn't
FORCE_EXIT_S = 4       # how long a clean shutdown gets before we pull the plug


class RestartError(Exception):
    """Can't restart now; str(e) is fit for the UI."""


def check_database() -> dict:
    """Can we write? BEGIN IMMEDIATE takes the write lock like a real save, then we let go
    without changing anything. Reading alone would look fine while every save hangs."""
    try:
        conn = sqlite3.connect(db.db_path(), timeout=DB_WAIT_S, isolation_level=None)
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("SELECT COUNT(*) FROM food_entries").fetchone()
            conn.execute("ROLLBACK")
        finally:
            conn.close()
    except sqlite3.Error as e:
        if "locked" in str(e):
            return {"ok": False, "message": "The database is stuck: something else is holding it."}
        return {"ok": False, "message": f"The database has a problem ({e})."}
    return {"ok": True, "message": "Working"}


def check_ai() -> dict:
    try:
        food_ai.ping()
    except food_ai.FoodAIError as e:
        return {"ok": False, "message": str(e)}
    # ping() can't see a used-up quota, but the last real photo/voice call can.
    if failed := food_ai.last_error():
        return {"ok": False, "message": f"Reachable, but the last try failed: {failed}"}
    return {"ok": True, "message": "Working"}


def restart() -> None:
    """Stop this process; systemd (Restart=always in deploy/coach.service) starts a new one
    about 5 seconds later. Only on the server: elsewhere nothing would start it again."""
    if not os.getenv("INVOCATION_ID"):          # systemd sets this for everything it runs
        raise RestartError("This copy isn't running on the server, so it can't restart itself. "
                           "Stop it in the Terminal and start it again.")
    if coach._lock.any_locked():
        raise RestartError("The coach is working on an answer. Wait for it, then restart.")
    # Short delay so the answer reaches the phone first. SIGTERM = polite stop; but a polite
    # stop waits for running requests, and a stuck one may be why we're here, so force it after.
    for delay, stop in ((0.5, lambda: os.kill(os.getpid(), signal.SIGTERM)),
                        (0.5 + FORCE_EXIT_S, lambda: os._exit(1))):
        timer = threading.Timer(delay, stop)
        timer.daemon = True
        timer.start()
