"""Turn planned sessions into intervals.icu workout text (for the watch).

intervals.icu reads plain-text workouts (format from their Workout Builder guide):
    - Warmup 10m 68-80% LTHR        one step: cue text, duration, target
                                    (blank line)
    Main set 4x                     a repeat block: header ending in "Nx",
    - Tempo 5m 97-102% LTHR         then its steps,
    - Easy jog 2m 69-80% LTHR
                                    (blank line before and after every repeat block)
    - Cooldown 5m 68-80% LTHR

Heart rate is written as % of LTHR (your threshold heart rate, app/zones.py), the same
basis as your Garmin zones. intervals.icu turns it back into bpm with the LTHR in ITS
settings, so that must match the app's (Settings → intervals.icu shows both).
The format has no plain bpm; we store bpm in the plan (easier to think in) and convert.
"m" means minutes in this format (metres would be "mtr").

Gym sessions can't be structured steps on Garmin through intervals.icu: they arrive
as a named workout with the exercises in its notes. strength_text() writes those notes.
"""

import re

from app import zones
from app.plan import Day, Lift, Run


def duration(minutes: float) -> str:
    """35 → "35m", 1.5 → "1m30s", 0.5 → "30s"."""
    total = round(minutes * 60)
    m, s = divmod(total, 60)
    if m and s:
        return f"{m}m{s}s"
    return f"{m}m" if m else f"{s}s"


def hr_target(low: int | None, high: int | None, lthr: int) -> str:
    """bpm range → "% of LTHR" target. Only a cap ("under 145") → a range below it."""
    if low is None and high is None:
        return ""
    if low is None:
        low = round(high * 0.85)          # "under 145" → about 123-145
    if high is None:
        high = round(low * 1.08)
    lo, hi = zones.pct(low, lthr), zones.pct(high, lthr)
    return f"{lo}% LTHR" if lo == hi else f"{lo}-{hi}% LTHR"


def _step_line(label: str, minutes: float, low, high, lthr: int) -> str:
    return " ".join(part for part in (f"- {label}", duration(minutes), hr_target(low, high, lthr)) if part)


def _fallback_hr(text: str) -> tuple[int | None, int | None]:
    """For runs without steps: pull bpm out of free text like "under 145" or "175-185"."""
    nums = [int(n) for n in re.findall(r"\b(\d{2,3})\b", text) if 60 <= int(n) <= 230]
    if len(nums) >= 2:
        return min(nums[:2]), max(nums[:2])
    if len(nums) == 1:
        return None, nums[0]
    return None, None


def run_text(run: Run, lthr: int) -> str:
    """A planned run as intervals.icu workout text."""
    if not run.blocks:
        low, high = _fallback_hr(run.heart_rate)
        return _step_line(run.title, run.duration_min, low, high, lthr)
    parts: list[str] = []
    for block in run.blocks:
        lines = [_step_line(s.label, s.minutes, s.hr_low, s.hr_high, lthr) for s in block.steps]
        if block.repeat > 1:
            header = f"{block.name or 'Repeat'} {block.repeat}x"
            parts.append("\n".join([header, *lines]))        # its own paragraph = blank lines around it
        elif parts and "\n" not in parts[-1] and not parts[-1].rstrip().endswith("x"):
            parts[-1] += "\n" + "\n".join(lines)            # single steps can sit together
        else:
            parts.append("\n".join(lines))
    return "\n\n".join(parts)


def _lift_line(lift: Lift) -> str:
    reps = lift.reps.replace("-", "–")
    weight = f" @ {lift.weight_kg:g} kg" if lift.weight_kg is not None else ""
    effort = " (last set to failure)" if lift.effort == "last_set_failure" else ""
    note = f" ({lift.notes})" if lift.notes else ""
    return f"- {lift.exercise}: {lift.sets} × {reps}{weight}{effort}{note}"


def strength_text(day: Day) -> str:
    """A gym day as readable notes (Garmin shows these as text)."""
    lines = [day.focus] if day.focus else []
    lines += [_lift_line(lift) for lift in day.lifts]
    if day.notes:
        lines.append(day.notes)
    return "\n".join(lines)


def strength_minutes(day: Day) -> int:
    """Rough session length for the calendar: ~2.5 min per set incl. rest."""
    return max(20, round(sum(lift.sets for lift in day.lifts) * 2.5 / 5) * 5)
