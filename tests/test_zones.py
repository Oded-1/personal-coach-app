"""Heart-rate zones as % of LTHR (app/zones.py), checked against Garmin's own numbers."""

import pytest

from app import db, zones


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "test.db")
    yield c
    c.close()


def test_default_lthr_is_garmins(conn):
    assert zones.lthr(conn) == 181


def test_zone_bpm_match_garmin_with_lthr_181():
    t = {z["zone"]: z["bpm"] for z in zones.table(181)}
    assert t == {"Z1": "103-125", "Z2": "125-145", "Z3": "145-165", "Z4": "165-186", "Z5": ">186"}


@pytest.mark.parametrize("bpm, zone", [(120, "Z1"), (140, "Z2"), (145, "Z2"), (150, "Z3"), (180, "Z4"), (190, "Z5")])
def test_zone_of(bpm, zone):
    assert zones.zone_of(bpm, 181) == zone      # 145 = 80% = top edge of Z2 → still Z2


def test_lthr_can_change_but_must_be_sensible(conn):
    zones.set_lthr(conn, 185)
    assert zones.lthr(conn) == 185
    with pytest.raises(ValueError):
        zones.set_lthr(conn, 100)
