"""Backups: the files, what's inside, uploading (to a fake Google Cloud Storage), restoring,
and the status that drives the Settings card and the Today warning."""

import gzip
import json
import sqlite3
from datetime import datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from app import backup, db

NOW = datetime(2026, 12, 2, 4, 0)


@pytest.fixture
def setup(tmp_path, monkeypatch):
    path = tmp_path / "coach.db"
    monkeypatch.setenv("COACH_DB", str(path))
    monkeypatch.delenv("BACKUP_BUCKET", raising=False)
    monkeypatch.delenv("BACKUP_DIR", raising=False)
    conn = db.connect(path)
    conn.execute("INSERT INTO bodyweight VALUES ('2026-12-01', 74.3, 'x')")
    conn.execute("INSERT INTO checkins VALUES ('2026-12-01', 'skipped', 'tired', 'long day', 'x')")
    conn.execute("INSERT INTO coach_runs (kind, created_at, status, question, response_json) "
                 "VALUES ('ask', 'x', 'done', 'swap today?', '{\"answer\": \"No. Train.\"}')")
    conn.execute("INSERT INTO strong_sets (date, workout_start, exercise, set_order, weight_kg, reps) "
                 "VALUES ('2026-12-01', '2026-12-01 18:00:00', 'Bench Press (Barbell)', '1', 80, 6)")
    db.kv_set(conn, "garmin_token", "SECRET-TOKEN")
    db.kv_set(conn, "profile_json", json.dumps({"height_cm": 175}))
    conn.commit()
    yield conn, tmp_path
    conn.close()


class FakeGoogle:
    """Pretends to be the VM's metadata server + Cloud Storage, and remembers uploads."""

    def __init__(self, upload_status=200):
        self.uploaded = {}
        self.upload_status = upload_status

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.host == "metadata.google.internal":
            assert request.headers["Metadata-Flavor"] == "Google"
            return httpx.Response(200, json={"access_token": "t", "expires_in": 3599})
        assert request.headers["Authorization"] == "Bearer t"
        if request.url.path.startswith("/upload/"):
            if self.upload_status != 200:
                return httpx.Response(self.upload_status, text="nope")
            self.uploaded[request.url.params["name"]] = request.content
            return httpx.Response(200, json={})
        if request.url.params.get("alt") == "media":
            name = request.url.path.split("/o/")[1].replace("%2F", "/")
            return httpx.Response(200, content=self.uploaded[name])
        return httpx.Response(200, json={"items": [
            {"name": n, "size": str(len(c)), "updated": "2026-12-02T02:00:00Z"} for n, c in self.uploaded.items()]})

    def client(self):
        return httpx.Client(transport=httpx.MockTransport(self))


# --- the files --------------------------------------------------------------------------------

def test_a_backup_makes_a_full_db_copy_and_a_readable_json(setup):
    conn, tmp = setup
    r = backup.run(now=NOW)
    assert r["ok"] and r["uploaded"] is False
    names = sorted(f.name for f in (tmp / "backups").iterdir())
    assert names == ["coach-2026-12-02-0400.db.gz", "coach-2026-12-02-0400.json"]
    assert backup.check(tmp / "backups" / names[0])["counts"]["strong_sets"] == 1


def test_the_json_has_everything_only_the_app_has_and_no_secrets(setup):
    _, tmp = setup
    backup.run(now=NOW)
    data = json.loads((tmp / "backups" / "coach-2026-12-02-0400.json").read_text())
    assert data["tables"]["bodyweight"][0]["weight_kg"] == 74.3
    assert data["tables"]["checkins"][0]["reason"] == "tired"
    assert data["tables"]["coach_runs"][0]["response_json"] == {"answer": "No. Train."}   # decoded
    assert data["settings"]["profile_json"] == {"height_cm": 175}
    assert "garmin_token" not in data["settings"]
    assert "SECRET-TOKEN" not in json.dumps(data)


def test_old_local_backups_are_pruned_and_new_ones_kept(setup):
    _, tmp = setup
    folder = tmp / "backups"
    folder.mkdir()
    old, other = folder / "coach-2026-11-01-0400.db.gz", folder / "notes.txt"
    old.write_text("x"), other.write_text("mine")
    t = (NOW - timedelta(days=20)).timestamp()
    import os
    os.utime(old, (t, t)), os.utime(other, (t, t))
    r = backup.run(now=NOW)
    assert r["pruned"] == ["coach-2026-11-01-0400.db.gz"]
    assert other.exists()                       # never touches files that aren't ours


# --- uploading ----------------------------------------------------------------------------------

def test_with_a_bucket_both_files_are_uploaded(setup, monkeypatch):
    monkeypatch.setenv("BACKUP_BUCKET", "gs://my-coach-backups")
    google = FakeGoogle()
    r = backup.run(now=NOW, http=google.client())
    assert r["uploaded"] is True
    assert sorted(google.uploaded) == ["coach-backups/coach-2026-12-02-0400.db.gz",
                                       "coach-backups/coach-2026-12-02-0400.json"]


def test_a_failed_upload_is_recorded_not_hidden(setup, monkeypatch):
    conn, _ = setup
    monkeypatch.setenv("BACKUP_BUCKET", "my-coach-backups")
    r = backup.run(now=NOW, http=FakeGoogle(upload_status=403).client())
    assert r["ok"] is False and "permission denied" in r["error"]
    assert backup.status(conn, NOW)["stale"] is True            # never worked → warn


def test_fetch_downloads_a_backup_from_the_bucket(setup, monkeypatch, tmp_path):
    monkeypatch.setenv("BACKUP_BUCKET", "b")
    google = FakeGoogle()
    backup.run(now=NOW, http=google.client())
    dest = backup.fetch("coach-2026-12-02-0400.db.gz", tmp_path / "got.db.gz", google.client())
    assert backup.check(dest)["ok"]
    assert [o["name"] for o in backup.list_remote(google.client())][0].startswith("coach-")


# --- status ---------------------------------------------------------------------------------------

def test_status_is_only_stale_on_the_server_and_after_two_days(setup, monkeypatch):
    conn, _ = setup
    backup.run(now=NOW)
    assert backup.status(conn, NOW + timedelta(days=5))["stale"] is False     # Mac: no bucket, no nagging
    monkeypatch.setenv("BACKUP_BUCKET", "b")
    assert backup.status(conn, NOW + timedelta(days=1))["stale"] is False
    assert backup.status(conn, NOW + timedelta(days=3))["stale"] is True


# --- checking and restoring ------------------------------------------------------------------------

def test_restore_brings_the_data_back_and_keeps_the_old_db(setup):
    conn, tmp = setup
    backup.run(now=NOW)
    conn.execute("DELETE FROM bodyweight")
    conn.commit()
    kept = backup.restore(tmp / "backups" / "coach-2026-12-02-0400.db.gz")
    again = sqlite3.connect(tmp / "coach.db")
    assert again.execute("SELECT weight_kg FROM bodyweight").fetchone()[0] == 74.3
    assert sqlite3.connect(kept).execute("SELECT COUNT(*) FROM bodyweight").fetchone()[0] == 0


@pytest.mark.parametrize("content, message", [
    (b"not a database at all", "Not a readable backup"),
    (gzip.compress(b"also not a database"), "Not a readable backup"),
])
def test_a_broken_backup_is_refused(setup, content, message):
    _, tmp = setup
    bad = tmp / "bad.db.gz"
    bad.write_bytes(content)
    with pytest.raises(backup.BackupError, match=message):
        backup.restore(bad)
    assert sqlite3.connect(tmp / "coach.db").execute("SELECT COUNT(*) FROM bodyweight").fetchone()[0] == 1


def test_another_apps_database_is_refused(setup):
    _, tmp = setup
    other = tmp / "other.db"
    sqlite3.connect(other).execute("CREATE TABLE stuff (x)").connection.commit()
    assert backup.check(other)["error"] == "That's a database, but not this app's."


# --- routes -----------------------------------------------------------------------------------------

def test_backup_routes(setup):
    from app.main import app
    client = TestClient(app)
    assert client.post("/api/backup/run").json()["ok"] is True
    s = client.get("/api/backup/status").json()
    assert s["last"]["ok"] and s["downloaded_at"] is None
    r = client.get("/api/backup")
    assert gzip.decompress(r.content).startswith(b"SQLite format 3")
    assert client.get("/api/backup/status").json()["downloaded_at"] is not None


def test_wal_mode_backups_include_fresh_writes_and_restore_clears_side_files(setup):
    conn, tmp = setup
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    conn.execute("INSERT INTO bodyweight VALUES ('2026-12-02', 74.6, 'x')")   # still in coach.db-wal
    conn.commit()
    backup.run(now=NOW)
    copy = tmp / "backups" / "coach-2026-12-02-0400.db.gz"
    assert backup.check(copy)["counts"]["bodyweight"] == 2                     # the copy has it
    assert gzip.decompress(copy.read_bytes())[18:20] == b"\x01\x01"          # a plain file, no WAL
    conn.close()
    (tmp / "coach.db-wal").write_bytes(b"stale")                              # leftover from the old DB
    kept = backup.restore(copy)
    assert not (tmp / "coach.db-wal").exists()
    assert sqlite3.connect(tmp / "coach.db").execute("SELECT COUNT(*) FROM bodyweight").fetchone()[0] == 2
    assert sqlite3.connect(kept).execute("SELECT COUNT(*) FROM bodyweight").fetchone()[0] == 2
