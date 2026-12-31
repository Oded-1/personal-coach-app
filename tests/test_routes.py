"""Tests for the web routes, using FastAPI's TestClient.

TestClient sends fake HTTP requests straight into the app (no real server, no
network), so we test exactly what the browser would get back.
COACH_DB points the app at a temp database, so your real data is never touched.
"""

from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app

SAMPLE = Path(__file__).parent / "fixtures" / "strong_sample.csv"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("COACH_DB", str(tmp_path / "test.db"))
    # Never look at the real ~/Downloads from a test.
    monkeypatch.setattr("app.strong.DOWNLOADS", tmp_path / "Downloads")
    return TestClient(app)


# --- bodyweight ------------------------------------------------------------------

def test_weigh_in_saves_and_returns_the_list(client):
    r = client.post("/api/bodyweight", json={"weight_kg": 72.4})
    assert r.status_code == 200
    assert r.json()["saved"] == {"date": date.today().isoformat(), "weight_kg": 72.4}
    assert len(r.json()["entries"]) == 1


def test_typo_weight_gets_a_clear_400(client):
    r = client.post("/api/bodyweight", json={"weight_kg": 7.2})
    assert r.status_code == 400
    assert "typo" in r.json()["error"]


def test_missing_weight_is_rejected_by_fastapi(client):
    # Never reaches our code: the WeighIn model requires weight_kg.
    assert client.post("/api/bodyweight", json={}).status_code == 422


def test_delete_weigh_in(client):
    client.post("/api/bodyweight", json={"weight_kg": 72.4, "date": "2026-11-20"})
    assert client.delete("/api/bodyweight/2026-11-20").status_code == 200
    assert client.delete("/api/bodyweight/2026-11-20").status_code == 404


# --- Strong upload -----------------------------------------------------------------

def test_upload_imports_the_csv(client, tmp_path):
    r = client.post("/api/strong/import", content=SAMPLE.read_bytes())
    assert r.status_code == 200
    body = r.json()
    assert (body["sets"], body["workouts"], body["last_workout"]) == (8, 2, "2026-01-07")
    assert body["imported_at"] is not None
    # the export is kept next to the DB as the latest copy
    assert (tmp_path / "strong_workouts.csv").read_bytes() == SAMPLE.read_bytes()


def test_uploading_twice_makes_no_duplicates(client):
    client.post("/api/strong/import", content=SAMPLE.read_bytes())
    r = client.post("/api/strong/import", content=SAMPLE.read_bytes())
    assert r.json()["sets"] == 8


def test_wrong_file_is_rejected_and_keeps_old_data(client, tmp_path):
    client.post("/api/strong/import", content=SAMPLE.read_bytes())
    r = client.post("/api/strong/import", content=b"name,age\nOded,18\n")
    assert r.status_code == 400
    assert "Strong export" in r.json()["error"]
    assert client.get("/api/strong").json()["sets"] == 8                      # old sets untouched
    assert (tmp_path / "strong_workouts.csv").read_bytes() == SAMPLE.read_bytes()  # old file untouched


def test_empty_upload_is_rejected(client):
    assert client.post("/api/strong/import", content=b"").status_code == 400


def test_strong_status_before_any_import(client):
    assert client.get("/api/strong").json() == {
        "sets": 0, "workouts": 0, "last_workout": None, "notes": 0, "imported_at": None,
        "auto_imported": None, "download": None, "updated": None, "progress_from": None,
    }


def test_pages_stamp_their_scripts_so_updates_cant_mix(tmp_path, monkeypatch):
    """An old common.js with a new page would break the app."""
    import re

    from fastapi.testclient import TestClient

    from app.main import app
    monkeypatch.setenv("COACH_DB", str(tmp_path / "test.db"))
    client = TestClient(app)
    for path in ("/", "/plan", "/progress", "/coach", "/settings", "/food"):
        r = client.get(path)
        links = re.findall(r'"(/static/[^"]+\.(?:js|css)[^"]*)"', r.text)
        assert links and all("?v=" in link for link in links), path
        assert r.headers["cache-control"] == "no-cache"
    assert "immutable" in client.get(links[0]).headers["cache-control"]
    assert client.get("/static/common.js").headers["cache-control"] == "no-cache"


def test_the_coach_characters_pictures_and_moods_exist():
    """A missing picture would leave the character invisible, a misspelled mood shows the plain one."""
    import re

    from app.main import STATIC_DIR

    js = (STATIC_DIR / "mascot.js").read_text(encoding="utf-8")
    pictures = re.findall(r'"/static/([\w-]+\.webp)\?v=\d+"', js)
    assert len(pictures) == 2 and all((STATIC_DIR / p).exists() for p in pictures)
    moods = set(re.findall(r"^  (\w+): \{ face:", js, re.M))
    used = {m for f in STATIC_DIR.glob("*.js") for m in re.findall(r'(?:coachPicture|coachMoment|hero)\("(\w+)"', f.read_text(encoding="utf-8"))}
    assert used and used <= moods
