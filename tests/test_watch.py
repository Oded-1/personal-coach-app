"""Tests for watch workouts: the intervals.icu text (app/watch.py), sending a week to
intervals.icu (app/intervals.py, against a fake intervals.icu), and run analysis."""

import json
from datetime import date

import httpx
import pytest

from app import db, intervals, plan, watch, week, zones
from app.plan import Run, RunBlock, RunStep

SUNDAY = date(2026, 11, 29)


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "test.db")
    yield c
    c.close()


# --- workout text ------------------------------------------------------------------------------

@pytest.mark.parametrize("minutes, text", [(35, "35m"), (1.5, "1m30s"), (0.5, "30s"), (10, "10m")])
def test_duration(minutes, text):
    assert watch.duration(minutes) == text


def test_hr_range_as_percent_of_lthr():
    assert watch.hr_target(175, 185, 181) == "97-102% LTHR"     # Garmin Z4 (Threshold)


def test_hr_cap_only_becomes_a_range_below_it():
    assert watch.hr_target(None, 145, 181) == "68-80% LTHR"     # 145 * 0.85 ≈ 123 → 68%; 145 = top of Z2


def test_easy_run_is_one_step():
    run = Run(kind="easy", title="Easy", duration_min=35, heart_rate="under 145",
              blocks=[RunBlock(steps=[RunStep(label="Easy", minutes=35, hr_low=120, hr_high=145)])])
    assert watch.run_text(run, 181) == "- Easy 35m 66-80% LTHR"


def test_repeats_get_a_header_and_blank_lines_around_them():
    text = watch.run_text(plan.load_seed(SUNDAY).days[3].runs[0], 181)   # Wednesday tempo
    assert text == (
        "- Warmup 10m 66-80% LTHR\n"
        "\n"
        "Main set 4x\n"
        "- Tempo 5m 97-102% LTHR\n"
        "- Easy jog 2m 66-83% LTHR\n"
        "\n"
        "- Cooldown 5m 66-80% LTHR"
    )


def test_run_without_steps_falls_back_to_one_step_from_its_hr_text():
    run = Run(kind="quality", title="Tempo", duration_min=40, heart_rate="175-185 on the hard parts")
    assert watch.run_text(run, 181) == "- Tempo 40m 97-102% LTHR"


def test_strength_notes_list_every_exercise():
    text = watch.strength_text(plan.load_seed(SUNDAY).days[0])       # Legs A
    assert "- Leg Press: 4 × 8–12 @ 70 kg (last set to failure)" in text
    assert text.count("\n- ") == 5                                    # 5 exercises, one line each


# --- building the week's events --------------------------------------------------------------------

def test_week_events_skip_past_days_and_rest():
    p = plan.load_seed(SUNDAY)
    events = intervals.week_events(p, date(2026, 12, 1), 206)          # Tuesday
    dates = {e["start_date_local"][:10] for e in events}
    assert min(dates) == "2026-12-01"                                 # Sun/Mon not sent
    assert "2026-12-05" not in dates                                  # Saturday rest: nothing
    runs = [e for e in events if e["type"] == "Run"]
    assert len(runs) == 2 and all(e["target"] == "HR" for e in runs)
    assert all(e["external_id"].startswith("coachapp-") for e in events)


# --- sending to a fake intervals.icu --------------------------------------------------------------------

class FakeIntervals:
    def __init__(self, existing=None):
        self.requests: list[httpx.Request] = []
        self.existing = existing or []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        assert request.headers["Authorization"].startswith("Basic ")
        path = request.url.path
        if request.method == "GET" and path == "/api/v1/athlete/0/events.json":
            return httpx.Response(200, json=self.existing)
        if request.method == "PUT" and path.endswith("/events/bulk-delete"):
            return httpx.Response(200, json=len(json.loads(request.content)))
        if request.method == "POST" and path.endswith("/events/bulk"):
            return httpx.Response(200, json=[{**e, "id": n} for n, e in enumerate(json.loads(request.content))])
        if request.method == "GET" and path == "/api/v1/athlete/0":
            return httpx.Response(200, json={"icu_garmin_training": True, "icu_garmin_upload_workouts": True,
                                             "sportSettings": [{"types": ["Run"], "max_hr": 206, "lthr": 181}]})
        return httpx.Response(404)

    def client(self):
        return httpx.Client(base_url=intervals.BASE_URL, auth=("API_KEY", "test"),
                            transport=httpx.MockTransport(self.handler))

    def sent(self):
        post = next(r for r in self.requests if r.method == "POST")
        return post, json.loads(post.content)


def test_send_week_upserts_with_the_required_options(conn):
    fake = FakeIntervals()
    result = intervals.send_week(conn, SUNDAY, SUNDAY, http=fake.client())
    post, events = fake.sent()
    assert post.url.params["upsert"] == "true"
    assert post.url.params["upsertOnUid"] == "false" and post.url.params["updatePlanApplied"] == "false"
    assert (result["lifts"], result["runs"]) == (6, 2)
    assert len(events) == 8


def test_send_week_deletes_only_this_apps_stale_workouts(conn):
    fake = FakeIntervals(existing=[
        {"external_id": "coachapp-2026-12-05-lift", "name": "old Saturday session"},   # ours, not in plan
        {"external_id": "coachapp-2026-11-29-lift", "name": "Legs A"},                 # ours, still planned
        {"external_id": None, "name": "Something you added yourself"},                 # not ours
    ])
    result = intervals.send_week(conn, SUNDAY, SUNDAY, http=fake.client())
    delete = next(r for r in fake.requests if r.method == "PUT")
    assert json.loads(delete.content) == [{"external_id": "coachapp-2026-12-05-lift"}]
    assert result["deleted"] == 1


def test_status_tracks_whether_the_watch_is_up_to_date(conn):
    assert intervals.status(conn, SUNDAY, SUNDAY)["week_sent"] is False
    intervals.send_week(conn, SUNDAY, SUNDAY, http=FakeIntervals().client())
    assert intervals.status(conn, SUNDAY, SUNDAY)["week_up_to_date"] is True
    p = plan.get_week(conn, SUNDAY).model_copy(update={"notes": ["changed"], "source": "coach"})
    plan.save_plan(conn, p)
    s = intervals.status(conn, SUNDAY, SUNDAY)
    assert s["week_sent"] is True and s["week_up_to_date"] is False


def test_changing_lthr_makes_the_watch_out_of_date(conn):
    intervals.send_week(conn, SUNDAY, SUNDAY, http=FakeIntervals().client())
    zones.set_lthr(conn, 185)
    assert intervals.status(conn, SUNDAY, SUNDAY)["week_up_to_date"] is False


def test_bad_key_gives_a_clear_error(conn):
    http = httpx.Client(base_url=intervals.BASE_URL, transport=httpx.MockTransport(lambda r: httpx.Response(401)))
    with pytest.raises(intervals.IntervalsError, match="rejected the API key"):
        intervals.send_week(conn, SUNDAY, SUNDAY, http=http)


def test_max_hr_must_be_sensible(conn):
    with pytest.raises(intervals.IntervalsError):
        intervals.set_max_hr(conn, 120)


def test_connection_test_reads_garmin_settings():
    r = intervals.test_connection(http=FakeIntervals().client())
    assert r == {"ok": True, "garmin_connected": True, "garmin_upload_workouts": True,
                 "run_max_hr": 206, "run_lthr": 181}


# --- run analysis ------------------------------------------------------------------------------------------

def add_run(conn, day, avg_hr, zones, speed=2.5):
    raw = {f"hrTimeInZone_{i + 1}": z for i, z in enumerate(zones)}
    raw["averageRunningCadenceInStepsPerMinute"] = 160.4
    conn.execute(
        "INSERT INTO garmin_activities (activity_id, date, start_local, type_key, distance_m, duration_s, "
        "avg_speed_mps, avg_hr, max_hr, raw, synced_at) VALUES (?, ?, ?, 'running', 5000, 2000, ?, ?, 190, ?, 'x')",
        (hash(day) % 10**9, day, f"{day} 07:00", speed, avg_hr, json.dumps(raw)))
    conn.commit()


def test_easy_run_over_its_cap_is_flagged_too_hard(conn):
    add_run(conn, "2026-12-01", 163, [10, 100, 60, 1700, 130])         # Tuesday = easy run day
    r = week.run_details(conn, SUNDAY, date(2026, 12, 2))[0]
    assert (r["planned"], r["hr_cap"], r["too_hard"]) == ("easy", 145, True)
    assert r["zones_pct"] == [0, 5, 3, 85, 6]   # 130/2000 = 6.5% → 6: Python rounds .5 to the even number
    assert r["cadence"] == 160


def test_easy_run_under_its_cap_is_fine(conn):
    add_run(conn, "2026-12-01", 140, [100, 1800, 100, 0, 0])
    assert week.run_details(conn, SUNDAY, date(2026, 12, 2))[0]["too_hard"] is False


def test_metres_per_heartbeat(conn):
    add_run(conn, "2026-12-01", 150, [0, 1, 0, 0, 0], speed=2.5)     # 150 m/min ÷ 150 bpm
    assert week.run_details(conn, SUNDAY, date(2026, 12, 2))[0]["m_per_beat"] == 1.0
