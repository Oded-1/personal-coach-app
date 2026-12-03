"""Heart-rate zones as % of LTHR (lactate threshold heart rate), the same way Garmin does it.

Why LTHR and not % of max HR: your threshold is where effort really changes (it moves
as you get fitter, max HR barely does), and it's what your Garmin is set to, so the
app, the coach and the watch all mean the same thing by "Z2".

The plan still stores bpm (easier to think in). This file turns bpm into % LTHR and
zone names. The zone edges below are Garmin's defaults (Garmin Connect → Heart Rate
Zones → Based on %LTHR). If you change them there, change them here too.
"""

import sqlite3

from app import db

DEFAULT_LTHR = 181          # Garmin Connect, Dec 2026

# (zone, Garmin's name, low %, high %). Neighbouring zones share an edge, like in Garmin.
ZONES = [
    ("Z1", "Warm up", 57, 69),
    ("Z2", "Easy", 69, 80),
    ("Z3", "Aerobic", 80, 91),
    ("Z4", "Threshold", 91, 103),
    ("Z5", "Maximum", 103, None),
]


def lthr(conn: sqlite3.Connection) -> int:
    value = db.kv_get(conn, "lthr")
    return int(value) if value else DEFAULT_LTHR


def set_lthr(conn: sqlite3.Connection, value: int) -> int:
    if not 130 <= value <= 215:
        raise ValueError("LTHR should be between 130 and 215 bpm.")
    db.kv_set(conn, "lthr", str(value))
    conn.commit()
    return value


def pct(bpm: float, threshold: int) -> int:
    """145 bpm with LTHR 181 → 80."""
    return round(bpm / threshold * 100)


def zone_of(bpm: float, threshold: int) -> str:
    """The zone a heart rate falls in. On a shared edge it counts as the lower zone
    (145 with LTHR 181 = 80% = still Z2), so a cap at a zone's top stays in that zone."""
    p = pct(bpm, threshold)
    for zone, _, _, high in ZONES:
        if high is None or p <= high:
            return zone
    return ZONES[-1][0]


def table(threshold: int) -> list[dict]:
    """Every zone with its % and bpm range, for the coach and the app."""
    out = []
    for zone, name, low, high in ZONES:
        lo_bpm = round(threshold * low / 100)
        out.append({
            "zone": zone, "name": name, "low": low, "high": high,
            "pct_lthr": f"{low}-{high}%" if high else f">{low}%",
            "bpm": f"{lo_bpm}-{round(threshold * high / 100)}" if high else f">{lo_bpm}",
        })
    return out
