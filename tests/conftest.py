"""Shared test setup. pytest loads this file automatically before any test.

autouse=True means every test gets this fixture without asking for it.
"""

import pytest


@pytest.fixture(autouse=True)
def isolate_from_your_mac(tmp_path, monkeypatch):
    """Tests must never read or change your real files: point the Strong
    "newest export in Downloads" lookup at an empty temporary folder."""
    monkeypatch.setattr("app.strong.DOWNLOADS", tmp_path / "Downloads")
    # A test that forgets to pick a database gets a throwaway one, not yours.
    monkeypatch.setenv("COACH_DB", str(tmp_path / "unused.db"))
