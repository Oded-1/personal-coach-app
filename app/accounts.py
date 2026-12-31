"""Who is using the app, and which database is theirs.

Off by default: with ACCOUNTS unset the app is the single-person app it always was, with one
database. With ACCOUNTS=true (the beta):

- every person has their own folder and SQLite file: data/users/<id>/coach.db
- one small extra database, data/accounts.db, only knows who exists (email, name, folder).
  No health data is in there.
- the person comes from Cloudflare's login. Cloudflare adds a signed note (a JWT) to every
  request; we check the signature ourselves, so a request that didn't come through the login
  is nobody, even from inside the server.
- `current` remembers the person for as long as one request runs. db.db_path() asks it, and
  when nobody is known it raises NoPerson. So a forgotten check means an error, never
  somebody else's data.

    python -m app.accounts list
    python -m app.accounts add dana@example.com "Dana"
    python -m app.accounts usage
    python -m app.accounts import-db you@example.com backup.db.gz    # stop the app first
    python -m app.accounts foods-from backup.db.gz                   # the shared food table
"""

import argparse
import contextlib
import contextvars
import hashlib
import os
import re
import secrets
import shutil
import sqlite3
import sys
import threading
from datetime import date, datetime, timezone
from functools import lru_cache
from http.cookies import CookieError, SimpleCookie
from pathlib import Path

import jwt
from starlette.concurrency import run_in_threadpool
from starlette.responses import HTMLResponse, JSONResponse

ROOT_DIR = Path(__file__).resolve().parent.parent

SCHEMA = """
CREATE TABLE IF NOT EXISTS people (
    id          TEXT PRIMARY KEY,       -- random; also the folder name
    email       TEXT NOT NULL UNIQUE,   -- lower case, the one they log in with
    name        TEXT NOT NULL,
    owner       INTEGER NOT NULL DEFAULT 0,
    active      INTEGER NOT NULL DEFAULT 1,     -- 0 = can't log in, the data stays
    upload_hash TEXT UNIQUE,            -- fingerprint of their upload key (Apple Health)
    created_at  TEXT NOT NULL,
    last_seen   TEXT,                   -- a date, so the owner sees who uses it. Nothing more.
    demo        INTEGER NOT NULL DEFAULT 0      -- 1 = the owner's pretend new person (see "the demo")
);
"""

EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]+$")


class NoPerson(RuntimeError):
    """Something asked for a database while nobody is logged in."""


class AccountError(ValueError):
    """str(e) is fit to show."""


class NotLoggedIn(Exception):
    """No valid login on this request."""


def enabled() -> bool:
    return (os.getenv("ACCOUNTS") or "").strip().lower() in {"1", "true", "yes", "on"}


def data_dir() -> Path:
    return Path(os.getenv("ACCOUNTS_DIR") or ROOT_DIR / "data")


# --- the current person ------------------------------------------------------------------------

_current: contextvars.ContextVar[str | None] = contextvars.ContextVar("person", default=None)


def current_id() -> str | None:
    return _current.get()


@contextlib.contextmanager
def as_person(person_id: str):
    """Everything inside this block works on that person's database."""
    token = _current.set(person_id)
    try:
        yield
    finally:
        _current.reset(token)


def person_dir(person_id: str) -> Path:
    # Ids come from our own table, but a folder name is worth checking twice.
    if not re.fullmatch(r"[0-9a-f]{16}", person_id):
        raise NoPerson("That isn't a person id.")
    return data_dir() / "users" / person_id


def current_db_path() -> Path:
    pid = _current.get()
    if pid is None:
        raise NoPerson("Nobody is logged in, so there is no database to open.")
    return person_dir(pid) / "coach.db"


def background(fn, *args) -> threading.Thread:
    """Start a thread that still knows who the current person is. (A plain Thread starts with
    an empty context, so it wouldn't.)"""
    t = threading.Thread(target=contextvars.copy_context().run, args=(fn, *args), daemon=True)
    t.start()
    return t


class PersonLock:
    """A lock per person: my running sync doesn't block yours. Used like threading.Lock."""

    def __init__(self):
        self._locks: dict[str | None, threading.Lock] = {}
        self._guard = threading.Lock()

    def _mine(self) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(current_id(), threading.Lock())

    def acquire(self, blocking: bool = True, timeout: float = -1) -> bool:
        return self._mine().acquire(blocking=blocking, timeout=timeout)

    def release(self) -> None:
        self._mine().release()

    def locked(self) -> bool:
        return self._mine().locked()

    def any_locked(self) -> bool:
        with self._guard:
            return any(lock.locked() for lock in self._locks.values())

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *exc):
        self.release()


# --- the list of people ---------------------------------------------------------------------------

def _connect() -> sqlite3.Connection:
    data_dir().mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(data_dir() / "accounts.db", timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    if "demo" not in {r["name"] for r in conn.execute("PRAGMA table_info(people)")}:
        conn.execute("ALTER TABLE people ADD COLUMN demo INTEGER NOT NULL DEFAULT 0")      # lists from before the demo
    return conn


@contextlib.contextmanager
def _db():
    conn = _connect()
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def _clean_email(email: str) -> str:
    email = (email or "").strip().lower()
    if not EMAIL.match(email):
        raise AccountError("That doesn't look like an email address.")
    return email


def owner_email() -> str:
    return (os.getenv("OWNER_EMAIL") or "").strip().lower()


def people(include_inactive: bool = False) -> list[dict]:
    """Everybody with an account. The demo isn't a person: no backups, reminders or place in the list."""
    with _db() as conn:
        rows = conn.execute("SELECT id, email, name, owner, active, created_at, last_seen FROM people "
                            "WHERE demo = 0 ORDER BY owner DESC, created_at").fetchall()
    return [{**dict(r), "owner": bool(r["owner"]), "active": bool(r["active"])}
            for r in rows if include_inactive or r["active"]]


def get(person_id: str | None) -> dict | None:
    return next((p for p in people(True) if p["id"] == person_id), None) or _demo(person_id)


def by_email(email: str) -> dict | None:
    email = (email or "").strip().lower()
    return next((p for p in people(True) if p["email"] == email), None)


def current_person() -> dict | None:
    return get(current_id()) if current_id() else None


def everyone():
    """For jobs that run for each person: `for _ in everyone(): ...`, with that person's
    database in use inside the loop. Without accounts it runs once, for the one database."""
    if not enabled():
        yield None
        return
    for p in people():
        with as_person(p["id"]):
            yield p["id"]


def add(email: str, name: str, owner: bool = False) -> dict:
    """Add someone, or let someone back in who was switched off (with their old data)."""
    email, name = _clean_email(email), " ".join((name or "").split())[:40]
    if not name:
        raise AccountError("Type their name.")
    old = by_email(email)
    if old and old["active"]:
        raise AccountError(f"{old['name']} already has an account.")
    pid = old["id"] if old else secrets.token_hex(8)
    with _db() as conn:
        if old:
            conn.execute("UPDATE people SET active = 1, name = ? WHERE id = ?", (name, pid))
        else:
            conn.execute("INSERT INTO people (id, email, name, owner, created_at) VALUES (?, ?, ?, ?, ?)",
                         (pid, email, name, int(owner), datetime.now(timezone.utc).isoformat(timespec="seconds")))
    _make_database(pid)
    return get(pid)


def set_active(person_id: str, active: bool) -> dict:
    p = get(person_id)
    if not p:
        raise AccountError("No such person.")
    if p["owner"] and not active:
        raise AccountError("You can't switch off your own account.")
    with _db() as conn:
        conn.execute("UPDATE people SET active = ? WHERE id = ?", (int(active), person_id))
    return get(person_id)


def _seen(person_id: str) -> None:
    today = date.today().isoformat()
    with _db() as conn:
        conn.execute("UPDATE people SET last_seen = ? WHERE id = ? AND COALESCE(last_seen, '') != ?",
                     (today, person_id, today))


def _leave_behind() -> None:
    """A copy of another app's data shouldn't bring its logins, or its notification sign-ups
    (your phone would get everything twice)."""
    from app import backup, db
    conn = db.connect()
    try:
        for key in backup.SECRET_KEYS | {"vapid_public"}:
            db.kv_delete(conn, key)
        conn.execute("DELETE FROM push_subs")
        conn.commit()
    finally:
        conn.close()


def _make_database(person_id: str) -> None:
    from app import db, usda                                # here, because db.py imports this file
    folder = person_dir(person_id)
    folder.mkdir(parents=True, exist_ok=True)
    folder.chmod(0o700)
    with as_person(person_id):
        conn = db.connect()
        try:
            _copy_foods(conn)
            usda.ensure(conn)
        finally:
            conn.close()


# --- the demo: the owner looks at the app as somebody new -----------------------------------------------
# A pretend person with a database of its own, so trying the sign-up can't touch the owner's data.
# A cookie says "show me the demo", and only the owner's login gives that cookie any meaning.

DEMO_COOKIE = "coach_demo"
DEMO_PATH = "/api/demo"                # always runs as the owner, or there would be no way out


def _demo(person_id: str | None = None) -> dict | None:
    with _db() as conn:
        r = conn.execute("SELECT id, email, name, created_at FROM people WHERE demo = 1 AND id = COALESCE(?, id)", (person_id,)).fetchone()
    return {**dict(r), "owner": False, "active": True, "last_seen": None, "demo": True} if r else None


def demo() -> dict | None:
    return _demo()


def is_demo() -> bool:
    return bool(current_id() and _demo(current_id()))


def new_demo() -> dict:
    """Throw the last demo away and start with an empty one."""
    old, pid = _demo(), secrets.token_hex(8)
    with _db() as conn:
        conn.execute("DELETE FROM people WHERE demo = 1")
        conn.execute("INSERT INTO people (id, email, name, demo, created_at) VALUES (?, 'demo@demo.invalid', 'Demo', 1, ?)",
                     (pid, datetime.now(timezone.utc).isoformat(timespec="seconds")))
    if old:
        shutil.rmtree(person_dir(old["id"]), ignore_errors=True)
    _make_database(pid)
    return _demo(pid)


def _wants_demo(headers) -> bool:
    try:
        cookie = SimpleCookie(headers.get("cookie", "")).get(DEMO_COOKIE)
    except CookieError:
        return False
    return bool(cookie and cookie.value == "1")


# --- the shared food table -----------------------------------------------------------------------------
# Israel's national food table (~4,600 foods) is public. It's kept once in data/foods.db and copied
# into each new database, so food search works from the first minute.

FOOD_COLS = "name, name_en, brand, barcode, source, source_ref, kcal, protein, carbs, fat, serving_g, units, created_at"


def _copy_foods(conn: sqlite3.Connection) -> int:
    shared = data_dir() / "foods.db"
    if not shared.exists() or conn.execute("SELECT 1 FROM foods WHERE source = 'tzameret' LIMIT 1").fetchone():
        return 0
    conn.execute("ATTACH DATABASE ? AS shared", (str(shared),))
    try:
        n = conn.execute(f"INSERT OR IGNORE INTO foods ({FOOD_COLS}) SELECT {FOOD_COLS} FROM shared.foods").rowcount
        conn.commit()
    finally:
        conn.execute("DETACH DATABASE shared")
    return n


def foods_from(source: Path) -> int:
    """Build data/foods.db from any database of the app. Only the public table is taken, and
    portions that somebody used are reset, so nothing personal comes along."""
    from app import db
    data_dir().mkdir(parents=True, exist_ok=True)
    dest = data_dir() / "foods.db"
    dest.unlink(missing_ok=True)
    out = db.connect(dest)
    try:
        out.execute("ATTACH DATABASE ? AS src", (str(source),))
        cols = FOOD_COLS.replace("serving_g", "NULL")
        n = out.execute(f"INSERT INTO foods ({FOOD_COLS}) SELECT {cols} FROM src.foods WHERE source = 'tzameret'").rowcount
        out.commit()
        out.execute("DETACH DATABASE src")
        out.execute("PRAGMA journal_mode=DELETE")            # one plain file: easy to read and copy
    finally:
        out.close()
    return n


# --- upload keys (an iPhone sending Apple Health data by itself) ----------------------------------------

def _fingerprint(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def new_upload_key(person_id: str) -> str:
    """Make a new key; the old one stops working. Only its fingerprint is kept, so it can be
    shown once and never again."""
    key = secrets.token_urlsafe(24)
    with _db() as conn:
        conn.execute("UPDATE people SET upload_hash = ? WHERE id = ?", (_fingerprint(key), person_id))
    return key


def forget_upload_key(person_id: str) -> None:
    with _db() as conn:
        conn.execute("UPDATE people SET upload_hash = NULL WHERE id = ?", (person_id,))


def has_upload_key(person_id: str) -> bool:
    with _db() as conn:
        row = conn.execute("SELECT upload_hash FROM people WHERE id = ?", (person_id,)).fetchone()
    return bool(row and row["upload_hash"])


def by_upload_key(key: str) -> dict | None:
    if not key:
        return None
    with _db() as conn:
        row = conn.execute("SELECT id FROM people WHERE upload_hash = ? AND active = 1", (_fingerprint(key),)).fetchone()
    return get(row["id"]) if row else None


# --- the login --------------------------------------------------------------------------------------

UPLOAD_PATHS = {"/api/apple/health"}               # the only thing a phone without a login may do
OPEN_PATHS = {"/api/health", "/sw.js", "/favicon.ico"}
OWNER_PATHS = (DEMO_PATH, "/api/people", "/api/restart", "/api/strong/import-download", "/api/network")


@lru_cache(maxsize=2)
def _keys_client(team: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(f"https://{team}.cloudflareaccess.com/cdn-cgi/access/certs", cache_keys=True,
                           lifespan=3600, timeout=10)


def _signing_key(token: str, team: str):
    """Cloudflare's public key for this token (fetched once an hour)."""
    return _keys_client(team).get_signing_key_from_jwt(token).key


def read_login(token: str | None) -> dict:
    """Check Cloudflare's signed note and return what it says. Raises NotLoggedIn."""
    team, aud = os.getenv("CF_ACCESS_TEAM", "").strip(), os.getenv("CF_ACCESS_AUD", "").strip()
    if not (team and aud):
        raise NotLoggedIn("The login isn't set up.")
    if not token:
        raise NotLoggedIn("No login on this request.")
    try:
        return jwt.decode(token, _signing_key(token, team), algorithms=["RS256"], audience=aud,
                          issuer=f"https://{team}.cloudflareaccess.com",
                          options={"require": ["exp", "iat", "aud", "iss"]})
    except jwt.PyJWTError as e:
        raise NotLoggedIn(f"The login isn't valid ({e.__class__.__name__}).") from None


def dev_email() -> str | None:
    """On my Mac there's no Cloudflare, so ACCOUNTS_DEV_EMAIL says who I am. It does nothing as
    soon as any sign of the real thing is configured."""
    if os.getenv("CF_ACCESS_AUD") or os.getenv("CF_ACCESS_TEAM") or os.getenv("PUBLIC_URL"):
        return None
    return (os.getenv("ACCOUNTS_DEV_EMAIL") or "").strip().lower() or None


def _find_person(path: str, headers) -> tuple[dict | None, str | None]:
    """(person, None), or (None, why not)."""
    dev = dev_email()
    login = {"email": dev} if dev else read_login(headers.get("cf-access-jwt-assertion"))
    email = (login.get("email") or "").strip().lower()
    if path in UPLOAD_PATHS:
        p = by_upload_key(headers.get("x-upload-key", ""))
        return (p, None) if p else (None, "That upload key isn't valid. Make a new one in the app.")
    if not email:                                   # a service token: a machine, not a person
        return None, "That login can only send Apple Health data."
    person = by_email(email)
    if not person and email == owner_email():
        person = add(email, os.getenv("OWNER_NAME") or email.split("@")[0].split(".")[0].title(), owner=True)
    if not person or not person["active"]:
        return None, "You're logged in, but you don't have an account here yet. Ask the person who invited you."
    _seen(person["id"])
    if person["owner"] and path != DEMO_PATH and _wants_demo(headers):
        return _demo() or person, None
    return person, None


class PersonMiddleware:
    """The first thing every request goes through: find the person, or stop here."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "websocket" and enabled():
            await send({"type": "websocket.close", "code": 1008})        # we have none
            return
        path = scope.get("path", "")
        if scope["type"] != "http" or not enabled() or path in OPEN_PATHS or path.startswith("/static/"):
            await self.app(scope, receive, send)
            return
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        try:
            person, problem = await run_in_threadpool(_find_person, path, headers)
            status = 403
        except NotLoggedIn as e:
            person, problem, status = None, str(e), 401
        if person and not person["owner"] and any(path == p or path.startswith(p + "/") for p in OWNER_PATHS):
            person, problem, status = None, "Only the owner of this app can do that.", 403
        if not person:
            await _refuse(path, problem, status)(scope, receive, send)
            return
        with as_person(person["id"]):
            await self.app(scope, receive, send)


def _refuse(path: str, problem: str, status: int):
    if path.startswith("/api/"):
        return JSONResponse({"error": problem, "message": problem}, status_code=status)
    return HTMLResponse(f"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Coach</title><body style="font: 17px/1.5 -apple-system, system-ui, sans-serif; max-width: 26em; margin: 20vh auto; padding: 0 24px">
<h1 style="font-size: 24px">Can't open the app</h1><p>{problem}</p>""", status_code=status)


# --- command line -------------------------------------------------------------------------------------

def _plain_copy(path: Path, tmp: Path) -> Path:
    from app import backup
    return backup._open_copy(path, tmp)


def main(argv: list[str] | None = None) -> int:
    import tempfile

    from dotenv import load_dotenv
    load_dotenv()
    p = argparse.ArgumentParser(prog="python -m app.accounts", description="People who use the app")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="everyone, with their folder")
    a = sub.add_parser("add", help="add someone")
    a.add_argument("email")
    a.add_argument("name")
    sub.add_parser("usage", help="AI use this month, per person")
    i = sub.add_parser("import-db", help="put a backup in as someone's database (stop the app first)")
    i.add_argument("email")
    i.add_argument("file", type=Path)
    f = sub.add_parser("foods-from", help="build the shared food table from a database or backup")
    f.add_argument("file", type=Path)
    args = p.parse_args(argv)
    if not enabled():
        print("Accounts are off (ACCOUNTS=true turns them on).", file=sys.stderr)
        return 1
    try:
        if args.cmd == "list":
            for x in people(True):
                print(f"{x['id']}  {x['name']:16} {x['email']:32} {'owner' if x['owner'] else ''}"
                      f"{'' if x['active'] else ' OFF'}  last seen {x['last_seen'] or 'never'}")
        elif args.cmd == "add":
            x = add(args.email, args.name, owner=_clean_email(args.email) == owner_email())
            print(f"Added {x['name']}. Also add their email to the login in Cloudflare, or they can't get in.")
        elif args.cmd == "usage":
            from app import db, usage
            for x in people(True):
                with as_person(x["id"]):
                    conn = db.connect()
                    t = usage.totals(conn, date.today().replace(day=1))
                    conn.close()
                print(f"{x['name']:16} {t['calls']:4} answers  {t['tokens']:9,} tokens  ${t['cost_usd']:.2f}")
        elif args.cmd == "import-db":
            from app import backup
            x = by_email(args.email)
            if not x:
                raise AccountError("Add them first.")
            with as_person(x["id"]):
                kept = backup.restore(args.file)
                _leave_behind()
            print(f"Done. The database that was there is kept as {kept.name}.")
        elif args.cmd == "foods-from":
            with tempfile.TemporaryDirectory() as tmp:
                print(f"Shared food table: {foods_from(_plain_copy(args.file, Path(tmp)))} foods.")
    except AccountError as e:
        print(e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    # `python -m app.accounts` loads this file as "__main__", and db.py loads it again as
    # "app.accounts": two copies that each remember their own current person. Use the shared one.
    from app import accounts
    sys.exit(accounts.main())
