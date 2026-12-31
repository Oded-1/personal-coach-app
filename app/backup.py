"""Backups: a full copy of the database plus a readable JSON of everything only the app has.

Why two files:
- `coach-<when>.db.gz` is the whole database (Garmin, Strong, everything). Restoring it
  brings the app back exactly as it was. Compressed: SQLite files shrink a lot.
- `coach-<when>.json` holds only what exists nowhere else: coach answers, plans and plan
  history, check-ins, bodyweight, the food log + my own foods, and your settings. You can
  open it in any text editor, even if the app is gone. Garmin and Strong data can be pulled or exported again.

Where they go:
- always into data/backups/ on the machine itself (the last KEEP_LOCAL_DAYS days),
- and, when BACKUP_BUCKET is set (on the server), into that Google Cloud Storage bucket,
  so the backups survive even if the VM is deleted. The bucket's lifecycle rule deletes
  copies older than 30 days, which keeps it inside the free 5 GB.

Uploading uses the VM's own Google identity: Google's "metadata server" (only reachable from
inside the VM) hands out a short-lived token, so no key file has to live on the server.

Run it (the server's daily timer does `run`):
    uv run python -m app.backup run              # make a backup now
    uv run python -m app.backup list             # backups in the bucket
    uv run python -m app.backup fetch NAME       # download one from the bucket into data/backups/
    uv run python -m app.backup check FILE       # is this backup OK? what's inside?
    uv run python -m app.backup restore FILE     # put it back (stop the app first)
"""

import argparse
import contextlib
import gzip
import json
import os
import shutil
import sqlite3
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

import httpx

from app import accounts, db

# Tables that only this app has. Garmin/Strong tables are in the .db.gz copy, but they
# can also be pulled from Garmin or re-exported from Strong, so the JSON skips them.
PERSONAL_TABLES = ["coach_runs", "plans", "checkins", "bodyweight", "coach_notes", "training_blocks", "food_entries", "foods"]
# Rows to skip in the readable JSON: the public lists can be imported again any time
# (python -m app.fooddb import-tzameret; app/usda.py does it by itself); my own foods (label, custom, barcode hits) can't.
ROW_FILTERS = {"foods": "WHERE source NOT IN ('tzameret', 'usda')"}
# Columns that hold JSON text: decoded in the JSON backup so it's readable, not "{\"a\":..."
JSON_COLUMNS = {"response_json", "plan_json", "units"}
# Never write secrets into the readable file. (The Garmin token is short-lived anyway.)
SECRET_KEYS = {"garmin_token", "garmin_token_exp", "vapid_private", "garmin_api_key",
               "fitbit_refresh", "fitbit_access", "fitbit_access_exp", "fitbit_state"}

KEEP_LOCAL_DAYS = 14
STALE_AFTER = timedelta(days=2)       # warn when the last good backup is older than this

METADATA_TOKEN_URL = ("http://metadata.google.internal/computeMetadata/v1/"
                      "instance/service-accounts/default/token")
GCS = "https://storage.googleapis.com"
PREFIX = "coach-backups/"             # folder inside the bucket; see prefix()


class BackupError(Exception):
    """A backup step failed, with a message that says what to do."""


def bucket() -> str | None:
    return (os.getenv("BACKUP_BUCKET") or "").strip().removeprefix("gs://").strip("/") or None


def prefix() -> str:
    """With accounts on, every person has their own folder, away from the single-person app's."""
    return f"coach-beta-backups/{accounts.current_id()}/" if accounts.enabled() else PREFIX


def backup_dir() -> Path:
    if accounts.enabled():                       # one shared folder would mix people up
        return db.db_path().parent / "backups"
    return Path(os.getenv("BACKUP_DIR") or db.db_path().parent / "backups")


# --- making the files ---------------------------------------------------------------------------

def copy_database(src: Path, dest_gz: Path) -> None:
    """A consistent copy even while the app is writing: sqlite's backup() copies page by
    page under a read lock, unlike copying the file, which can catch it mid-write."""
    with tempfile.TemporaryDirectory() as tmp:
        plain = Path(tmp) / "copy.db"
        _sqlite_copy(src, plain)
        with open(plain, "rb") as f_in, gzip.open(dest_gz, "wb") as f_out:
            shutil.copyfileobj(f_in, f_out)


def _sqlite_copy(src: Path, dest: Path) -> None:
    """Copy a database through sqlite (includes changes still in the -wal file), and make the
    copy a plain single file: no -wal/-shm needed next to it."""
    source, target = sqlite3.connect(src, timeout=15), sqlite3.connect(dest)
    try:
        source.backup(target)
        target.execute("PRAGMA journal_mode=DELETE")
    finally:
        target.close()
        source.close()


def personal_data(conn: sqlite3.Connection, made_at: str) -> dict:
    """Everything only the app has, as plain JSON."""
    tables = {}
    for table in PERSONAL_TABLES:
        rows = []
        where = ROW_FILTERS.get(table, "")
        for row in conn.execute(f"SELECT * FROM {table} {where}"):   # table names are our constants
            item = dict(row)
            for col in JSON_COLUMNS & item.keys():
                if item[col]:
                    try:
                        item[col] = json.loads(item[col])
                    except ValueError:
                        pass                                       # keep the text as it is
            rows.append(item)
        tables[table] = rows
    settings = {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM kv")
                if r["key"] not in SECRET_KEYS}
    if "profile_json" in settings:
        settings["profile_json"] = json.loads(settings["profile_json"])
    return {"made_at": made_at, "what": "Personal coach app: data that exists only in the app",
            "tables": tables, "settings": settings}


def row_counts(conn: sqlite3.Connection) -> dict:
    names = [r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")]
    return {n: conn.execute(f"SELECT COUNT(*) FROM {n}").fetchone()[0] for n in names}


def prune_local(folder: Path, now: datetime) -> list[str]:
    """Delete local backups older than KEEP_LOCAL_DAYS. Only touches our own files."""
    removed = []
    cutoff = (now - timedelta(days=KEEP_LOCAL_DAYS)).timestamp()
    for f in folder.glob("coach-*"):
        if f.suffix in {".gz", ".json"} and f.stat().st_mtime < cutoff:
            f.unlink()
            removed.append(f.name)
    return removed


# --- Google Cloud Storage -----------------------------------------------------------------------

def _token(http: httpx.Client) -> str:
    try:
        r = http.get(METADATA_TOKEN_URL, headers={"Metadata-Flavor": "Google"}, timeout=5)
    except httpx.HTTPError:
        raise BackupError("Can't reach Google's metadata server. Uploading to the bucket only "
                          "works on the Google Cloud VM.")
    if r.status_code != 200:
        raise BackupError(f"The VM didn't get a Google token (HTTP {r.status_code}).")
    return r.json()["access_token"]


def _check(r: httpx.Response, what: str) -> httpx.Response:
    if r.status_code == 403:
        raise BackupError(f"{what}: permission denied. Give the VM's service account "
                          "'Storage Object Admin' on the bucket (see docs/server-setup.md).")
    if r.status_code == 404:
        raise BackupError(f"{what}: bucket or file not found. Check BACKUP_BUCKET in .env.")
    if r.status_code >= 300:
        raise BackupError(f"{what} failed (HTTP {r.status_code}): {r.text[:200]}")
    return r


def upload(name: str, path: Path, http: httpx.Client) -> None:
    auth = {"Authorization": f"Bearer {_token(http)}"}
    with open(path, "rb") as f:
        _check(http.post(f"{GCS}/upload/storage/v1/b/{bucket()}/o",
                         params={"uploadType": "media", "name": prefix() + name},
                         content=f.read(), headers=auth, timeout=120), f"Uploading {name}")


def list_remote(http: httpx.Client) -> list[dict]:
    auth = {"Authorization": f"Bearer {_token(http)}"}
    r = _check(http.get(f"{GCS}/storage/v1/b/{bucket()}/o", params={"prefix": prefix()},
                        headers=auth, timeout=30), "Listing backups")
    return [{"name": o["name"].removeprefix(prefix()), "size": int(o["size"]), "updated": o["updated"]}
            for o in r.json().get("items", [])]


def fetch(name: str, dest: Path, http: httpx.Client) -> Path:
    auth = {"Authorization": f"Bearer {_token(http)}"}
    r = _check(http.get(f"{GCS}/storage/v1/b/{bucket()}/o/{(prefix() + name).replace('/', '%2F')}",
                        params={"alt": "media"}, headers=auth, timeout=120), f"Downloading {name}")
    dest.write_bytes(r.content)
    return dest


# --- the daily run --------------------------------------------------------------------------------

def run(reason: str = "daily", now: datetime | None = None, http: httpx.Client | None = None) -> dict:
    """Make both files, upload them if a bucket is set, prune old local copies and record
    the result in the DB (Settings shows it). Never raises: a failed backup is recorded too,
    so the app can warn you."""
    now = now or datetime.now()
    stamp = now.strftime("%Y-%m-%d-%H%M")
    folder = backup_dir()
    folder.mkdir(parents=True, exist_ok=True)
    result = {"at": now.isoformat(timespec="seconds"), "reason": reason, "ok": False,
              "files": [], "uploaded": False, "bucket": bucket(), "error": None}
    conn = db.connect()
    try:
        db_file, json_file = folder / f"coach-{stamp}.db.gz", folder / f"coach-{stamp}.json"
        copy_database(db.db_path(), db_file)
        json_file.write_text(json.dumps(personal_data(conn, result["at"]), indent=1, ensure_ascii=False))
        result["files"] = [{"name": f.name, "bytes": f.stat().st_size} for f in (db_file, json_file)]
        result["counts"] = {t: n for t, n in row_counts(conn).items() if t in PERSONAL_TABLES
                            or t in {"strong_sets", "garmin_sleep", "garmin_activities"}}
        if bucket():
            # Our own client gets closed when done (the app keeps running, so an unclosed
            # one would hold a connection open); a client passed in (tests) is the caller's.
            with (contextlib.nullcontext(http) if http else httpx.Client()) as client:
                for f in (db_file, json_file):
                    upload(f.name, f, client)
            result["uploaded"] = True
        result["pruned"] = prune_local(folder, now)
        result["ok"] = True
    except (BackupError, OSError, sqlite3.Error, httpx.HTTPError) as e:
        result["error"] = str(e)
    finally:
        db.kv_set(conn, "backup_last", json.dumps(result))
        if result["ok"]:
            db.kv_set(conn, "backup_last_ok", result["at"])
        conn.close()
    return result


def run_everyone(reason: str) -> int:
    """A backup per person, plus the small list of who's who (without it, nobody could tell
    whose folder is whose). One that fails doesn't stop the others."""
    failed = 0
    for pid in accounts.everyone():
        res = run(reason)
        failed += not res["ok"]
        print(f"{pid}: " + (f"OK, {'uploaded' if res['uploaded'] else 'saved here'}" if res["ok"] else f"FAILED: {res['error']}"))
    folder = accounts.data_dir() / "backups"
    folder.mkdir(parents=True, exist_ok=True)
    copy = folder / f"coach-accounts-{datetime.now():%Y-%m-%d-%H%M}.db.gz"
    try:
        copy_database(accounts.data_dir() / "accounts.db", copy)
        prune_local(folder, datetime.now())
        if bucket():
            with httpx.Client() as http:
                auth = {"Authorization": f"Bearer {_token(http)}"}
                _check(http.post(f"{GCS}/upload/storage/v1/b/{bucket()}/o", headers=auth, content=copy.read_bytes(), timeout=120,
                                 params={"uploadType": "media", "name": f"coach-beta-backups/{copy.name}"}), "Uploading the accounts list")
    except (BackupError, OSError, sqlite3.Error, httpx.HTTPError) as e:
        failed += 1
        print(f"The accounts list: FAILED: {e}")
    return 1 if failed else 0


def status(conn: sqlite3.Connection, now: datetime | None = None) -> dict:
    """For Settings and the Today warning."""
    now = now or datetime.now()
    last = json.loads(db.kv_get(conn, "backup_last") or "null")
    last_ok = db.kv_get(conn, "backup_last_ok")
    automatic = bucket() is not None            # backups run by themselves only on the server
    stale = automatic and (last_ok is None or now - datetime.fromisoformat(last_ok) > STALE_AFTER)
    return {"automatic": automatic, "bucket": bucket(), "last": last, "last_ok": last_ok,
            "stale": stale, "downloaded_at": db.kv_get(conn, "backup_downloaded_at")}


# --- checking and restoring -----------------------------------------------------------------------

def _open_copy(path: Path, tmp: Path) -> Path:
    """Backups are gzipped; unpack to a temp file so sqlite can open it."""
    if path.suffix == ".gz":
        plain = tmp / "check.db"
        with gzip.open(path, "rb") as f_in, open(plain, "wb") as f_out:
            shutil.copyfileobj(f_in, f_out)
        return plain
    return path


def check(path: Path) -> dict:
    """Open a backup and prove it's usable: SQLite's own integrity check + row counts."""
    with tempfile.TemporaryDirectory() as tmp:
        try:
            plain = _open_copy(Path(path), Path(tmp))
            conn = sqlite3.connect(plain)
            try:
                ok = conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
                counts = row_counts(conn)
            finally:
                conn.close()
        except (OSError, sqlite3.DatabaseError, gzip.BadGzipFile) as e:
            return {"ok": False, "error": f"Not a readable backup: {e}"}
    if "bodyweight" not in counts:
        return {"ok": False, "error": "That's a database, but not this app's."}
    return {"ok": ok, "counts": counts, "error": None if ok else "The integrity check failed."}


def restore(path: Path, target: Path | None = None) -> Path:
    """Replace the database with a backup. The current DB is kept next to it first, so a
    restore can itself be undone. Stop the app before running this."""
    target = target or db.db_path()
    result = check(path)
    if not result["ok"]:
        raise BackupError(result["error"])
    kept = target.with_name(f"{target.name}.before-restore-{datetime.now():%Y%m%d-%H%M%S}")
    if target.exists():
        # Through sqlite, not a file copy: with WAL, recent changes may still sit in
        # coach.db-wal, and a plain copy of coach.db alone would miss them.
        _sqlite_copy(target, kept)
    # Leftover side files belong to the OLD database. If they stayed, sqlite would replay
    # them onto the restored file and mix old changes into it.
    for side in (target.with_name(target.name + "-wal"), target.with_name(target.name + "-shm")):
        side.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copyfile(_open_copy(Path(path), Path(tmp)), target)
    return kept


# --- command line --------------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    from dotenv import load_dotenv
    load_dotenv()
    p = argparse.ArgumentParser(prog="python -m app.backup", description="Backups")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="make a backup now")
    r.add_argument("--reason", default="manual")
    sub.add_parser("list", help="backups in the bucket")
    f = sub.add_parser("fetch", help="download a backup from the bucket")
    f.add_argument("name")
    c = sub.add_parser("check", help="check a backup file")
    c.add_argument("file", type=Path)
    s = sub.add_parser("restore", help="replace the database with a backup (stop the app first)")
    s.add_argument("file", type=Path)
    args = p.parse_args(argv)

    try:
        if accounts.enabled():
            if args.cmd == "run":
                return run_everyone(args.reason)
            if args.cmd != "check":
                print("With accounts on, use: python -m app.accounts import-db EMAIL FILE", file=sys.stderr)
                return 1
        if args.cmd == "run":
            res = run(args.reason)
            where = f"uploaded to gs://{res['bucket']}" if res["uploaded"] else f"saved in {backup_dir()}"
            if res["ok"]:
                print(f"Backup OK, {where}: " + ", ".join(f["name"] for f in res["files"]))
                print("Rows: " + ", ".join(f"{t} {n}" for t, n in res["counts"].items()))
                return 0
            print(f"Backup FAILED: {res['error']}", file=sys.stderr)
            return 1
        if args.cmd == "list":
            with httpx.Client() as client:
                objects = list_remote(client)
            for o in objects:
                print(f"{o['name']:40} {o['size'] / 1024:8.0f} KB  {o['updated'][:16]}")
            return 0
        if args.cmd == "fetch":
            backup_dir().mkdir(parents=True, exist_ok=True)
            with httpx.Client() as client:
                dest = fetch(args.name, backup_dir() / args.name, client)
            print(f"Saved {dest}")
            return 0
        if args.cmd == "check":
            res = check(args.file)
            print("OK" if res["ok"] else f"NOT OK: {res['error']}")
            for t, n in (res.get("counts") or {}).items():
                print(f"  {t:20} {n}")
            return 0 if res["ok"] else 1
        if args.cmd == "restore":
            kept = restore(args.file)
            print(f"Restored. Your previous database is kept as {kept.name}. Start the app again.")
            return 0
    except BackupError as e:
        print(e, file=sys.stderr)
        return 1
    return 1


if __name__ == "__main__":
    sys.exit(main())
