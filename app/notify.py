"""Push notifications to your phone (a home-screen web app, iOS 16.4+).

How a notification reaches the iPhone:
  1. Settings → "Turn on": the phone asks Apple for a *subscription*: a private URL on
     Apple's push service plus two keys. The page sends it to us (`subscribe`).
  2. To notify, we encrypt the message with those keys and POST it to that URL, signed
     with our own key pair ("VAPID", made once and kept in the kv table). Apple delivers it.
  3. On the phone, `static/sw.js` (the service worker) shows it, even with the app closed.
Apple carries it, so it arrives even when the phone can't reach our server.

Which notifications are due is decided by `notify_rules.due()` (yours: tasks/10) from the
`facts()` below. A systemd timer runs `python -m app.notify run` every 15 minutes; each kind
is sent at most once a day, so the rules only say *when*, never "did I already send it".
No AI here: nothing in this file calls the coach.
"""

import argparse
import base64
import json
import sqlite3
import sys
from datetime import datetime, timedelta, timezone

from app import week as week_view
from app import accounts, backup, db, notify_rules, plan

# The kinds you can switch on/off in Settings. Each rule in notify_rules returns one of these.
KINDS = {
    "broke": "Something broke (backups failing, Claude login ending)",
    "saturday": "Saturday: review day",
    "evening": "Evening: planned workout not logged",
}


class PushError(Exception):
    pass


# --- our key pair (VAPID) --------------------------------------------------------------------

def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def keys(conn: sqlite3.Connection) -> tuple[str, str]:
    """(public, private), made on first use. The public key goes to the phone when it
    subscribes; the private one signs every message (never leaves the server or the DB)."""
    pub, priv = db.kv_get(conn, "vapid_public"), db.kv_get(conn, "vapid_private")
    if not (pub and priv):
        from cryptography.hazmat.primitives import serialization
        from py_vapid import Vapid01
        v = Vapid01()
        v.generate_keys()
        priv = _b64(v.private_key.private_numbers().private_value.to_bytes(32, "big"))
        pub = _b64(v.public_key.public_bytes(serialization.Encoding.X962,
                                             serialization.PublicFormat.UncompressedPoint))
        db.kv_set(conn, "vapid_private", priv)
        db.kv_set(conn, "vapid_public", pub)
        conn.commit()
    return pub, priv


# --- subscriptions + settings ------------------------------------------------------------------

def subscribe(conn: sqlite3.Connection, sub: dict, device: str | None = None) -> None:
    endpoint, k = sub.get("endpoint"), sub.get("keys") or {}
    if not (isinstance(endpoint, str) and endpoint.startswith("https://") and k.get("p256dh") and k.get("auth")):
        raise PushError("That isn't a push subscription.")
    conn.execute("INSERT OR REPLACE INTO push_subs (endpoint, keys, device, created_at) VALUES (?, ?, ?, ?)",
                 (endpoint, json.dumps({"p256dh": k["p256dh"], "auth": k["auth"]}), device, db.now_iso()))
    conn.commit()


def unsubscribe(conn: sqlite3.Connection, endpoint: str) -> None:
    conn.execute("DELETE FROM push_subs WHERE endpoint = ?", (endpoint,))
    conn.commit()


def prefs(conn: sqlite3.Connection) -> dict[str, bool]:
    saved = json.loads(db.kv_get(conn, "notify_prefs") or "{}")
    return {k: bool(saved.get(k, True)) for k in KINDS}          # all on until you switch one off


def set_prefs(conn: sqlite3.Connection, changes: dict) -> dict[str, bool]:
    current = prefs(conn)
    current.update({k: bool(v) for k, v in changes.items() if k in KINDS})
    db.kv_set(conn, "notify_prefs", json.dumps(current))
    conn.commit()
    return current


def _kinds() -> dict[str, str]:
    """What this person can switch on and off. Server trouble only concerns the owner."""
    if not accounts.enabled():
        return KINDS
    out = {"saturday": "Saturday: your weekly review", "evening": "Evening: today's workout isn't logged"}
    me = accounts.current_person()
    return {**out, "broke": "Something broke (backups)"} if me and me["owner"] else out


def status(conn: sqlite3.Connection) -> dict:
    devices = [r["device"] or "A device" for r in conn.execute("SELECT device FROM push_subs ORDER BY created_at")]
    return {"devices": devices, "prefs": prefs(conn), "kinds": _kinds(),
            "last_sent": json.loads(db.kv_get(conn, "notify_sent") or "{}")}


# --- sending ---------------------------------------------------------------------------------------

def _contact() -> str:
    """Apple wants a contact in every signature (`sub`): a mailto: or https: address. We use
    the app's own address, so no personal email goes to Apple."""
    from app.main import _tailscale_name, public_url
    if public_url():
        return public_url()
    name = _tailscale_name()
    return f"https://{name}" if name else "mailto:coach-app@example.com"


def send(conn: sqlite3.Connection, title: str, body: str, url: str = "/", sender=None) -> dict:
    """Send one notification to every subscribed device. A device that unsubscribed (the push
    service answers 404/410) is removed. `sender` is swapped for a fake in tests."""
    from pywebpush import WebPushException, webpush
    sender = sender or webpush
    _, priv = keys(conn)
    payload = json.dumps({"title": title, "body": body, "url": url})
    sent, removed, errors = 0, 0, []
    for r in conn.execute("SELECT endpoint, keys FROM push_subs").fetchall():
        info = {"endpoint": r["endpoint"], "keys": json.loads(r["keys"])}
        try:
            sender(subscription_info=info, data=payload, vapid_private_key=priv,
                   vapid_claims={"sub": _contact()}, ttl=12 * 3600, timeout=15)
            sent += 1
        except WebPushException as e:
            code = getattr(e.response, "status_code", None)
            if code in (404, 410):
                unsubscribe(conn, r["endpoint"])
                removed += 1
            else:
                errors.append(f"{code or ''} {e}".strip()[:200])
    return {"sent": sent, "removed": removed, "errors": errors}


# --- what the rules look at ---------------------------------------------------------------------

def _days_here(conn: sqlite3.Connection, today) -> int | None:
    started = week_view.plan_started(conn)
    return (today - datetime.fromisoformat(started).date()).days if started else None


def facts(conn: sqlite3.Connection, now: datetime) -> dict:
    """Everything notify_rules.due() needs, as plain values (so your rules are easy to test)."""
    today = now.date()
    week = plan.get_week(conn, today)
    day = week.days[(today - week.week_start).days]
    strong_sets = conn.execute("SELECT COUNT(*) FROM strong_sets WHERE date = ?", (today.isoformat(),)).fetchone()[0]
    checkin = conn.execute("SELECT status FROM checkins WHERE date = ?", (today.isoformat(),)).fetchone()
    bk = backup.status(conn, now)
    seen = json.loads(db.kv_get(conn, "claude_token_seen") or "{}")
    login_days = None
    if seen.get("at"):
        ends = datetime.fromisoformat(seen["at"]) + timedelta(days=365)
        login_days = (ends - datetime.now(timezone.utc)).days
    return {
        "weekday": today.strftime("%A"),             # "Saturday"
        "hour": now.hour,                            # 0-23, server time (Israel)
        "today_title": day.title,                    # "Push A", "Rest"
        "lift_planned_today": bool(day.lifts),
        "lifted_today": strong_sets > 0,             # Strong has sets for today
        "checkin_today": checkin["status"] if checkin else None,   # "done" / "skipped" / "swapped" / None
        "backup_stale": bool(bk["stale"]),           # no good backup for 2+ days (server only)
        "backup_error": (bk["last"] or {}).get("error"),
        "accounts": accounts.enabled(),
        "has_plan": not accounts.enabled() or week.source != "seed",
        "days_here": _days_here(conn, today),        # with accounts: days since their first plan, else None
        "claude_login_days_left": login_days,        # None on a Mac login (it renews itself)
    }


# --- the 15-minute run ---------------------------------------------------------------------------

def run(now: datetime | None = None, sender=None) -> dict:
    """Ask the rules what's due, drop kinds you switched off or already got today, send the rest."""
    now = now or datetime.now()
    conn = db.connect()
    try:
        if not conn.execute("SELECT 1 FROM push_subs LIMIT 1").fetchone():
            return {"sent": [], "note": "no device has notifications on"}
        f = facts(conn, now)
        on = prefs(conn)
        sent_log = json.loads(db.kv_get(conn, "notify_sent") or "{}")      # {kind: "YYYY-MM-DD"}
        today = now.date().isoformat()
        out = []
        for msg in notify_rules.due(f):
            kind = msg.get("kind")
            if kind not in _kinds() or not on[kind] or sent_log.get(kind) == today:
                continue
            result = send(conn, msg["title"], msg["body"], msg.get("url", "/"), sender)
            if result["sent"]:
                sent_log[kind] = today
            out.append({"kind": kind, **result})
        db.kv_set(conn, "notify_sent", json.dumps(sent_log))
        conn.commit()
        return {"sent": out}
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    from dotenv import load_dotenv
    load_dotenv()
    p = argparse.ArgumentParser(prog="python -m app.notify", description="Push notifications")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("run", help="send whatever is due now (the timer runs this every 15 min)")
    sub.add_parser("facts", help="print what the rules see right now")
    sub.add_parser("test", help="send a test notification to every device")
    args = p.parse_args(argv)
    if args.cmd == "run":
        failed = False
        for person in accounts.everyone():               # just once, for me, without accounts
            try:
                print(json.dumps(run()))
            except Exception as e:                       # one person's trouble isn't everybody's
                failed = True
                print(f"Notifications for {person or 'the app'} failed: {e.__class__.__name__}: {e}", file=sys.stderr)
        return 1 if failed else 0
    conn = db.connect()
    try:
        if args.cmd == "facts":
            f = facts(conn, datetime.now())
            print(json.dumps({"facts": f, "due": notify_rules.due(f)}, indent=1))
            return 0
        r = send(conn, "Coach", "Test notification. If you see this, it works.")
        print(json.dumps(r))
        return 0 if r["sent"] else 1
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
