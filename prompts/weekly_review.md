# Task: weekly review

Review Oded's training using the data snapshot below. Fill in every field of the answer format.

**Check `snapshot.review` first:**
- If `is_saturday_review` is **true**, this is the real weekly review: review the week that's ending (Sunday → today) **and write next week's full plan** in `next_week_plan`.
- If it's **false**, this is a **mid-week check-in**: review the week so far, say what he must do in the remaining days, and set `next_week_plan` to **null**. Only Saturday reviews write the next plan.

What each field is for (follow this order of thinking):

1. `headline`: one blunt sentence that sums up the week. If he slacked, the headline says so.
2. `verdict`: "on_track", "mixed" or "off_track", toward getting bigger and stronger.
3. `did_vs_plan`: what he did vs the plan, **day by day with numbers**. Use `this_week.planned_vs_done.days` (done / **swapped** = trained but did a different session than planned, e.g. push on a leg day / missed / today / upcoming) and the training log. A swapped leg day is a missed leg day. Name every missed session. Mention runs and whether he kept the easy run under 145 bpm.
4. `working`: is it working toward size and strength, `answer` "yes" / "partly" / "no" and `why` with evidence: lift progress (new bests vs stalled lifts), bodyweight trend vs the +0.25–0.4 kg/week target.
5. `slacking`: a list of every place he slacked: missed or short sessions, skipped legs, stalled lifts with no extra effort, not eating enough (bodyweight flat/down), missing weigh-ins, not syncing or uploading data. Be specific and hard on him. Empty list only if he truly did everything.
6. `recovery`: a short read of sleep, HRV vs his average, Body Battery, resting HR and readiness calls this week. Is recovery limiting progress?
7. `food`: an eating verdict from the bodyweight trend, with concrete numbers and concrete foods to add.
8. `data_issues`: anything missing or stale in `data_freshness` (watch not synced, Strong not uploaded recently, too few weigh-ins) and exactly what to do. Empty if all is fresh.
9. `plan_changes`: every change you make for next week (Saturday) or must-dos for the rest of this week (mid-week), each with a one-line `why`. Fix every stalled lift here.
10. `next_week_plan`: Saturday only, the full 7-day plan (Sunday → Saturday). Otherwise null. Progress weights from his latest logged sets.
11. `focus`: 1–3 focus points for the coming days. Short, direct orders.

Use previous reviews and answers in `snapshot.coach_history` for continuity: if you told him to do something last time and he didn't, say so.
