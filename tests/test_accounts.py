"""Separate accounts: nobody gets in without a login, and nobody sees somebody else's data."""

import json
import sqlite3
import threading
import time
from datetime import date, datetime, timedelta

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app import accounts, backup, coach, db, devices, food_health, intervals, main, notify, plan, profile, usage

TEAM, AUD = "test-team", "a" * 64
KEY, OTHER_KEY = (rsa.generate_private_key(public_exponent=65537, key_size=2048) for _ in range(2))
OWNER, DANA, MAYA = "owner@example.com", "dana@example.com", "maya@example.com"


@pytest.fixture(autouse=True)
def beta(tmp_path, monkeypatch):
    for k in ("ACCOUNTS_DEV_EMAIL", "BACKUP_BUCKET", "BACKUP_DIR", "GARMIN_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    for k, v in {"ACCOUNTS": "true", "ACCOUNTS_DIR": str(tmp_path / "beta"), "OWNER_EMAIL": OWNER, "CF_ACCESS_TEAM": TEAM,
                 "CF_ACCESS_AUD": AUD, "PUBLIC_URL": "https://beta.example.com"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(accounts, "_signing_key", lambda token, team: KEY.public_key())


def token(email=None, key=KEY, **changes):
    now = int(time.time())
    claims = {"aud": [AUD], "iss": f"https://{TEAM}.cloudflareaccess.com", "iat": now, "exp": now + 600, "sub": "x"}
    if email:
        claims["email"] = email
    claims |= changes
    return jwt.encode({k: v for k, v in claims.items() if v is not None}, key, algorithm="RS256")


def login(email, **changes):
    return {"cf-access-jwt-assertion": token(email, **changes)}


@pytest.fixture
def client():
    return TestClient(main.app, follow_redirects=False)


@pytest.fixture
def two_people(client):
    a, b = accounts.add(DANA, "Dana"), accounts.add(MAYA, "Maya")
    for p in (a, b):
        with accounts.as_person(p["id"]):
            conn = db.connect()
            profile.save(conn, {"setup_done": True})
            conn.close()
    return a, b


# --- the front door ------------------------------------------------------------------------------

def every_route():
    for r in main.app.routes:
        for method in getattr(r, "methods", None) or ():
            if method in ("GET", "POST", "PATCH", "DELETE"):
                yield method, r.path


@pytest.mark.parametrize("method,path", sorted(every_route()))
def test_no_route_opens_without_a_login(client, method, path):
    url = path
    for name in ("run_id", "note_id", "entry_id", "food_id", "code"):
        url = url.replace(f"{{{name}}}", "1")
    url = url.replace("{day}", "2026-12-01").replace("{person_id}", "0" * 16)
    r = client.request(method, url, json={} if method != "GET" else None)
    if path in accounts.OPEN_PATHS:
        assert r.status_code == 200
    else:
        assert r.status_code == 401


@pytest.mark.parametrize("headers", [
    {},
    {"cf-access-jwt-assertion": "nonsense"},
    {"cf-access-authenticated-user-email": OWNER},                           # just a claim, not signed
    login(OWNER, key=OTHER_KEY),                                             # signed by somebody else
    login(OWNER, aud=["b" * 64]),                                            # a login for another app
    login(OWNER, iss="https://evil.cloudflareaccess.com"),
    login(OWNER, exp=int(time.time()) - 5),
    login(OWNER, exp=None),
    {"cf-access-jwt-assertion": jwt.encode({"email": OWNER, "aud": AUD}, None, algorithm="none")},
])
def test_a_bad_login_is_nobody(client, headers):
    assert client.get("/api/today", headers=headers).status_code == 401
    assert accounts.people(True) == []                                       # and makes no account


def test_a_login_without_an_account_gets_a_clear_no(client):
    r = client.get("/api/today", headers=login("stranger@example.com"))
    assert r.status_code == 403 and "don't have an account" in r.json()["error"]
    assert "account" in client.get("/", headers=login("stranger@example.com")).text
    assert accounts.people(True) == []


def test_without_the_login_settings_nobody_gets_in(client, monkeypatch):
    monkeypatch.delenv("CF_ACCESS_AUD")
    assert client.get("/api/today", headers=login(OWNER)).status_code == 401


def test_the_mac_shortcut_is_dead_on_a_real_server(client, monkeypatch):
    monkeypatch.setenv("ACCOUNTS_DEV_EMAIL", OWNER)
    assert client.get("/api/today").status_code == 401
    for k in ("CF_ACCESS_AUD", "CF_ACCESS_TEAM"):
        monkeypatch.delenv(k)
    assert client.get("/api/today").status_code == 401                       # PUBLIC_URL alone is enough
    monkeypatch.delenv("PUBLIC_URL")
    assert client.get("/api/today").status_code == 200


def test_the_owner_gets_an_account_by_logging_in(client):
    assert client.get("/api/me", headers=login("Owner@Example.com")).json()["owner"] is True
    assert [p["email"] for p in accounts.people()] == [OWNER]


def test_switching_somebody_off_works_right_away(client, two_people):
    a, _ = two_people
    assert client.get("/api/today", headers=login(DANA)).status_code == 200
    accounts.set_active(a["id"], False)
    assert client.get("/api/today", headers=login(DANA)).status_code == 403
    accounts.add(DANA, "Dana")                                               # back, with the same data
    assert accounts.by_email(DANA)["id"] == a["id"]


@pytest.mark.parametrize("method,path", [("GET", "/api/people"), ("POST", "/api/people"), ("POST", "/api/people/" + "0" * 16),
                                         ("POST", "/api/demo"), ("POST", "/api/restart"), ("GET", "/api/network"), ("POST", "/api/strong/import-download")])
def test_owner_things_are_only_for_the_owner(client, two_people, method, path):
    r = client.request(method, path, headers={**login(DANA), "x-coach-app": "1"}, json={"email": "x@example.com", "name": "X", "active": True})
    assert r.status_code == 403
    assert len(accounts.people(True)) == 2


# --- one database each ----------------------------------------------------------------------------------

def test_nobody_means_no_database():
    with pytest.raises(accounts.NoPerson):
        db.db_path()
    with pytest.raises(accounts.NoPerson):
        db.connect()


@pytest.mark.parametrize("bad", ["", "..", "../../etc", "0" * 15, "Z" * 16, "0" * 16 + "/.."])
def test_a_person_id_is_never_a_path(bad):
    with pytest.raises(accounts.NoPerson), accounts.as_person(bad):
        db.db_path()


def test_what_one_writes_the_other_never_sees(client, two_people):
    d, m = login(DANA), login(MAYA)
    assert client.post("/api/bodyweight", headers=d, json={"weight_kg": 61.5}).status_code == 200
    client.post("/api/notes", headers=d, json={"text": "secret knee", "kind": "injury"})
    client.post("/api/food/entries", headers=d, json={"entries": [{"name": "Dana's cake", "kcal": 300, "protein": 4, "source": "quick"}]})
    client.post("/api/track", headers=d, json={"started_at": datetime.now().isoformat(), "name": "Full body",
                                               "exercises": [{"name": "Leg Press", "sets": [{"weight_kg": 40, "reps": 10}]}]})
    assert client.get("/api/bodyweight", headers=m).json()["entries"] == []
    assert client.get("/api/notes", headers=m).json()["notes"] == []
    assert client.get("/api/food/day", headers=m).json()["entries"] == []
    assert client.get("/api/today/log", headers=m).json()["workout"] is None
    assert client.get("/api/track/day", headers=m).json()["workouts"] == []
    assert client.get("/api/bodyweight", headers=d).json()["entries"][0]["weight_kg"] == 61.5
    files = sorted((accounts.data_dir() / "users").glob("*/coach.db"))
    assert len(files) == 2


def test_the_download_is_only_your_own(client, two_people, tmp_path):
    import gzip
    client.post("/api/bodyweight", headers=login(DANA), json={"weight_kg": 61.5})
    client.post("/api/bodyweight", headers=login(MAYA), json={"weight_kg": 80})
    f = tmp_path / "mine.db"
    f.write_bytes(gzip.decompress(client.get("/api/backup", headers=login(MAYA)).content))
    assert [r[0] for r in sqlite3.connect(f).execute("SELECT weight_kg FROM bodyweight")] == [80]


def test_many_people_at_once_stay_apart(two_people):
    """Requests run in threads; the current person must never leak from one to another."""
    emails, wrong = (DANA, MAYA), []

    def hammer(email, kg):
        c = TestClient(main.app)
        for _ in range(15):
            c.post("/api/bodyweight", headers=login(email), json={"weight_kg": kg})
            seen = c.get("/api/bodyweight", headers=login(email)).json()["entries"]
            if [e["weight_kg"] for e in seen] != [kg]:
                wrong.append((email, seen))
    threads = [threading.Thread(target=hammer, args=(e, 60 + i * 20)) for i, e in enumerate(emails * 2) for i in [emails.index(e)]]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert wrong == []


def test_the_coach_thread_works_on_the_right_person(two_people):
    a, b = two_people
    done, seen = threading.Event(), {}

    def runner(task, snapshot, schema, timeout):
        seen["name"], seen["path"] = snapshot["profile"]["name"], str(db.db_path())
        done.set()
        return {"answer": "Hi", "plan_changes": [], "updated_week_plan": None, "plan_week": "this_week", "notebook": []}
    with accounts.as_person(a["id"]):
        run = coach.start("ask", "Hello?", runner=runner)
        assert done.wait(5)
        for _ in range(100):
            if not coach._lock.locked():
                break
            time.sleep(0.02)
        conn = db.connect()
        assert coach.get_run(conn, run, date.today())["status"] == "done"
        conn.close()
    assert seen["name"] == "Dana" and a["id"] in seen["path"]
    with accounts.as_person(b["id"]):
        conn = db.connect()
        assert coach.list_runs(conn, date.today()) == []
        conn.close()


def test_one_persons_coach_doesnt_block_the_others(two_people):
    a, b = two_people
    with accounts.as_person(a["id"]):
        assert coach._lock.acquire(blocking=False)
        assert not coach._lock.acquire(blocking=False)
    with accounts.as_person(b["id"]):
        assert not coach._lock.locked()
        assert coach._lock.any_locked()                       # a restart would still cut Dana off
    with pytest.raises(food_health.RestartError):
        food_health.restart()
    with accounts.as_person(a["id"]):
        coach._lock.release()


def test_my_watch_key_is_nobodys(two_people, monkeypatch):
    monkeypatch.setenv("INTERVALS_API_KEY", "mine")
    monkeypatch.setenv("GARMIN_API_KEY", "mine")
    with accounts.as_person(two_people[0]["id"]):
        assert intervals.api_key() == ""
        assert not devices.can_sync()


# --- a new person starts empty ------------------------------------------------------------------------------

def test_a_new_person_gets_nothing_of_mine(client):
    accounts.add(DANA, "Dana")
    h = login(DANA)
    assert client.get("/", headers=h).headers["location"] == "/welcome"
    p = client.get("/api/profile", headers=h).json()
    assert p["height_cm"] is None and p["goal"] == "" and p["birth_year"] is None
    week = client.get("/api/plan", headers=h).json()
    assert week["source"] == "seed" and not any(d["lifts"] or d["runs"] for d in week["days"])
    client.get("/api/today", headers=h)
    assert client.get("/api/me", headers=h).json()["has_plan"] is False      # an empty week isn't saved as a plan


def test_food_table_is_shared_but_nothing_personal(tmp_path, monkeypatch):
    src = db.connect(tmp_path / "mine.db")
    src.execute("INSERT INTO foods (name, source, source_ref, kcal, protein, carbs, fat, serving_g, created_at) VALUES ('אורז','tzameret','1',130,3,28,0,175,'x')")
    src.execute("INSERT INTO foods (name, source, kcal, protein, carbs, fat, created_at) VALUES ('My secret shake','custom',100,20,1,1,'x')")
    src.commit()
    src.close()
    assert accounts.foods_from(tmp_path / "mine.db") == 1
    p = accounts.add(DANA, "Dana")
    with accounts.as_person(p["id"]):
        conn = db.connect()
        assert [tuple(r) for r in conn.execute("SELECT name, serving_g FROM foods WHERE source != 'usda'")] == [("אורז", None)]
        conn.close()


# --- a phone sending Apple Health ---------------------------------------------------------------------------------

def test_an_upload_key_opens_one_door_only(client, two_people):
    a, _ = two_people
    key = accounts.new_upload_key(a["id"])
    machine = {"cf-access-jwt-assertion": token(None, common_name="abc.access"), "x-upload-key": key}
    body = {"data": {"metrics": [{"name": "step_count", "units": "count", "data": [{"qty": 5000, "date": "2026-12-30 10:00:00 +0200"}]}]}}
    assert client.post("/api/apple/health", headers=machine, json=body).json()["counts"]["daily"] == 1
    for path in ("/api/today", "/api/bodyweight", "/api/backup", "/"):
        assert client.get(path, headers=machine).status_code == 403
    assert client.post("/api/apple/health", headers={"x-upload-key": key}, json=body).status_code == 401       # no Cloudflare login
    assert client.post("/api/apple/health", headers={**machine, "x-upload-key": "wrong"}, json=body).status_code == 403
    accounts.new_upload_key(a["id"])
    assert client.post("/api/apple/health", headers=machine, json=body).status_code == 403                      # the old key is dead
    with accounts._db() as conn:
        assert key not in str([tuple(r) for r in conn.execute("SELECT * FROM people")])


# --- jobs that run for everybody -------------------------------------------------------------------------------------

def test_every_person_gets_a_backup_in_their_own_folder(two_people):
    assert backup.run_everyone("test") == 0
    for p in two_people:
        files = list((accounts.person_dir(p["id"]) / "backups").glob("coach-*.db.gz"))
        assert len(files) == 1 and backup.check(files[0])["ok"]
    assert len(list((accounts.data_dir() / "backups").glob("coach-accounts-*.db.gz"))) == 1


def test_backups_of_two_people_never_share_a_name(two_people):
    names = set()
    for p in two_people:
        with accounts.as_person(p["id"]):
            names.add(backup.prefix())
    assert len(names) == 2 and not any(n.startswith("coach-backups/") for n in names)


def test_secrets_stay_out_of_the_readable_backup(two_people):
    with accounts.as_person(two_people[0]["id"]):
        conn = db.connect()
        for k in backup.SECRET_KEYS:
            db.kv_set(conn, k, "SECRET")
        assert "SECRET" not in json.dumps(backup.personal_data(conn, "now"))
        conn.close()


def test_server_trouble_only_goes_to_the_owner(client):
    client.get("/api/me", headers=login(OWNER))
    dana = accounts.add(DANA, "Dana")
    with accounts.as_person(dana["id"]):
        assert "broke" not in notify._kinds()
    with accounts.as_person(accounts.by_email(OWNER)["id"]):
        assert "broke" in notify._kinds()


# --- the bill ----------------------------------------------------------------------------------------------------------

def test_the_monthly_limit_is_per_person(two_people, monkeypatch):
    monkeypatch.setenv("AI_LIMIT_USD", "0.05")
    a, b = two_people
    with accounts.as_person(a["id"]):
        usage.record_gemini("ask", "gemini-3.8-flash", {"usageMetadata": {"promptTokenCount": 30_000, "candidatesTokenCount": 2_000}})
        with pytest.raises(usage.LimitReached):
            usage.check_limit()
        with pytest.raises(coach.CoachError, match="budget"):
            coach.start("ask", "One more?")
        usage.check_limit(date.today().replace(day=1) + timedelta(days=40))              # next month it's fine again
    with accounts.as_person(b["id"]):
        usage.check_limit()


def test_the_owner_sees_costs_not_contents(client, two_people):
    client.post("/api/bodyweight", headers=login(DANA), json={"weight_kg": 61.5})
    client.get("/api/me", headers=login(OWNER))
    people = client.get("/api/people", headers=login(OWNER)).json()["people"]
    assert {frozenset(p) for p in people} == {frozenset(("id", "email", "name", "owner", "active", "created_at", "last_seen", "ai_cost_usd"))}


def test_plan_helpers_know_an_empty_week(two_people):
    with accounts.as_person(two_people[0]["id"]):
        conn = db.connect()
        plan.remember_week(conn, date.today())
        assert conn.execute("SELECT COUNT(*) FROM plans").fetchone()[0] == 0
        conn.close()


def test_the_commands_work_for_real(tmp_path):
    """As its own process: `python -m` loads accounts.py twice, which tests inside pytest can't see."""
    import gzip
    import os
    import subprocess
    import sys
    old = tmp_path / "mine.db"
    conn = db.connect(old)
    conn.execute("INSERT INTO bodyweight (date, weight_kg, logged_at) VALUES ('2026-12-01', 73, 'x')")
    db.kv_set(conn, "garmin_token", "SECRET")
    conn.execute("INSERT INTO push_subs (endpoint, keys, device, created_at) VALUES ('https://x', '{}', 'iPhone', 'x')")
    conn.commit()
    conn.close()
    (tmp_path / "mine.db.gz").write_bytes(gzip.compress(old.read_bytes()))

    def run(*args):
        return subprocess.run([sys.executable, "-m", "app.accounts", *args], env=dict(os.environ), capture_output=True, text=True)
    r = run("add", DANA, "Dana")
    assert r.returncode == 0, r.stderr
    r = run("import-db", DANA, str(tmp_path / "mine.db.gz"))
    assert r.returncode == 0, r.stderr
    assert DANA in run("list").stdout
    with accounts.as_person(accounts.by_email(DANA)["id"]):
        conn = db.connect()
        assert conn.execute("SELECT weight_kg FROM bodyweight").fetchone()[0] == 73
        assert db.kv_get(conn, "garmin_token") is None
        assert conn.execute("SELECT COUNT(*) FROM push_subs").fetchone()[0] == 0
        conn.close()


# --- the owner's demo of a new sign-up ------------------------------------------------------------------

DEMO = {"cookie": "coach_demo=1"}


def test_the_demo_is_a_new_person_and_leaves_my_data_alone(client):
    me = login(OWNER)
    client.post("/api/bodyweight", headers=me, json={"weight_kg": 73})
    r = client.post("/api/demo", headers=me, json={"do": "new"})
    assert r.json()["go"] == "/welcome"
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "secure" in cookie and "samesite=lax" in cookie
    client.cookies.clear()

    seen = client.get("/api/me", headers=me | DEMO).json()
    assert (seen["name"], seen["owner"], seen["setup_done"]) == ("Demo", False, False)
    assert client.get("/", headers=me | DEMO).headers["location"] == "/welcome"
    assert 'class="accounts' in (html := client.get("/welcome", headers=me | DEMO).text) and " demo" in html
    client.post("/api/bodyweight", headers=me | DEMO, json={"weight_kg": 50})
    assert client.get("/api/people", headers=me | DEMO).status_code == 403          # like a real new person

    assert client.get("/api/me", headers=me).json()["owner"]                         # without the cookie: me again
    with accounts.as_person(accounts.by_email(OWNER)["id"]):
        conn = db.connect()
        assert [r[0] for r in conn.execute("SELECT weight_kg FROM bodyweight")] == [73]
        conn.close()
    r = client.post("/api/demo", headers=me | DEMO, json={"do": "exit"})             # works from inside the demo
    assert r.json()["go"] == "/settings" and "max-age=0" in r.headers["set-cookie"].lower()


def test_the_demo_cookie_means_nothing_for_anybody_else(client, two_people):
    accounts.new_demo()
    assert client.get("/api/me", headers=login(DANA) | DEMO).json()["name"] == "Dana"
    assert client.get("/api/me", headers=DEMO).status_code == 401
    assert client.get("/api/me", headers=login("demo@demo.invalid")).status_code == 403


def test_starting_over_deletes_only_the_demo(client, two_people):
    first = accounts.new_demo()
    second = accounts.new_demo()
    assert first["id"] != second["id"] and not accounts.person_dir(first["id"]).exists()
    assert all(accounts.person_dir(p["id"]).exists() for p in (*two_people, second))
    assert accounts.get(first["id"]) is None


def test_the_demo_gets_no_backups_reminders_or_place_in_the_list(client, two_people):
    demo = accounts.new_demo()
    assert demo["id"] not in list(accounts.everyone())
    r = client.get("/api/people", headers=login(OWNER)).json()
    assert r["has_demo"] and demo["id"] not in {p["id"] for p in r["people"]}
    sub = {"subscription": {"endpoint": "https://push.example.com/x", "keys": {"p256dh": "a", "auth": "b"}}, "device": "iPhone"}
    assert client.post("/api/push/subscribe", headers=login(OWNER) | DEMO, json=sub).status_code == 400


def test_a_people_list_from_before_the_demo_still_opens(tmp_path):
    accounts.data_dir().mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(accounts.data_dir() / "accounts.db")
    conn.execute("CREATE TABLE people (id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE, name TEXT NOT NULL, owner INTEGER NOT NULL DEFAULT 0, "
                 "active INTEGER NOT NULL DEFAULT 1, upload_hash TEXT UNIQUE, created_at TEXT NOT NULL, last_seen TEXT)")
    conn.execute("INSERT INTO people (id, email, name, created_at) VALUES (?, ?, 'Dana', 'x')", ("0" * 16, DANA))
    conn.commit()
    conn.close()
    assert [p["name"] for p in accounts.people()] == ["Dana"]
    assert accounts.new_demo()["name"] == "Demo"


def test_disconnecting_fitbit_in_the_demo_keeps_googles_permission(client):
    from app import fitbit

    class Google:
        calls = 0

        def post(self, *a, **k):
            Google.calls += 1
    for person, calls in ((accounts.new_demo(), 0), (accounts.add(DANA, "Dana"), 1)):
        with accounts.as_person(person["id"]):
            conn = db.connect()
            db.kv_set(conn, "fitbit_refresh", "x")
            fitbit.disconnect(conn, Google())
            assert db.kv_get(conn, "fitbit_refresh") is None and Google.calls == calls
            conn.close()
