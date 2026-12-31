"""What the pages know before they draw (classes on <body>)."""

from app import devices, main


def test_an_apple_watch_counts_once_something_arrived(tmp_path, monkeypatch):
    monkeypatch.setenv("COACH_DB", str(tmp_path / "t.db"))
    monkeypatch.setattr(main.accounts, "current_person", lambda: {"id": "x", "owner": False, "name": "Maya", "email": "m@example.com"})
    monkeypatch.setattr(main.accounts, "is_demo", lambda: False)
    monkeypatch.setattr(devices, "connected", lambda conn: "apple")
    monkeypatch.setattr(devices, "status", lambda conn: {"last_synced": None})
    assert "no-watch" in main._body_tag()
    monkeypatch.setattr(devices, "status", lambda conn: {"last_synced": "2026-12-31T10:00:00+00:00"})
    assert "no-watch" not in main._body_tag()
