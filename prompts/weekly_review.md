# Task: weekly review

Review Oded's training using the data snapshot below. Fill in every field of the answer format.

**Check `snapshot.review` first.** Plans get written from Friday to Sunday:
- **`writes_plan` is true:** this is the real weekly review. Review the week that starts on `week_reviewed` **and write the full plan** for the week that starts on `plan_week_start`, in `next_week_plan`.
  - **On Friday or Saturday** the week reviewed is `this_week`, and the plan is for next week. If today's or tomorrow's session isn't done yet, that's not a miss: say it's still to do.
  - **On Sunday** the week reviewed is the one that just ended (`last_week_planned_vs_done`), and the plan is for the week starting today. If he already trained today (`todays_logged_workout`), plan today as what he did.
- **`writes_plan` is false:** a **mid-week check-in**. Review the week so far, say what he must do in the remaining days, and set `next_week_plan` to **null**.

What each field is for (follow this order of thinking):

1. `headline`: one blunt sentence that sums up the week. If he slacked, the headline says so.
2. `verdict`: "on_track", "mixed" or "off_track", toward getting bigger and stronger.
3. `did_vs_plan`: what he did vs the plan, **day by day with numbers**. Use the reviewed week's `days` (done / **swapped** = trained but did a different session than planned, e.g. push on a leg day / missed / today / upcoming) and the training log. A swapped leg day is a missed leg day. Name every missed session. Mention runs and whether he kept the easy run under 145 bpm.
4. `working`: is it working toward size and strength, `answer` "yes" / "partly" / "no" and `why` with evidence: lift progress (new bests vs stalled lifts), bodyweight trend vs the +0.25–0.4 kg/week target.
5. `slacking`: a list of every place he slacked: missed or short sessions, skipped legs, stalled lifts with no extra effort, not eating enough (bodyweight flat/down), missing weigh-ins, not syncing or uploading data. Be specific and hard on him. Empty list only if he truly did everything.
6. `recovery`: a short read of sleep, HRV vs his average, Body Battery, resting HR and readiness calls this week. Is recovery limiting progress?
7. `food`: an eating verdict from the bodyweight trend, with concrete numbers and concrete foods to add.
8. `data_issues`: anything missing or stale in `data_freshness` (watch not synced, Strong not uploaded recently, too few weigh-ins) and exactly what to do. Empty if all is fresh.
9. `plan_changes`: every change in the plan you write, or must-dos for the rest of this week (mid-week), each with a one-line `why`. Stalled lifts: start an experiment, or say when the running one gets checked.
10. `next_week_plan`: only when `writes_plan` is true, the full 7-day plan (Sunday → Saturday). Otherwise null. Start from `next_week_current_plan`, and follow everything in `notebook.standing_notes`. Progress weights from his latest logged sets.
11. `focus`: 1–3 focus points for the coming days. Short, direct orders.
12. `training_block`: a new block starting on `plan_week_start`, **only when `training_block.write_a_new_block` in the snapshot is true**, or when the running one clearly doesn't fit any more (say why in `plan_changes`). Otherwise null, and plan the week that `week_to_plan` describes.
13. `last_block_result`: when you write a new block and there was one before it, one line on how that went against its targets, with numbers. Otherwise null.
14. `notebook`: what to add, update or end in your notebook (see "Your notebook"). **Judge every experiment that's `due` in every review**, and end notes that were only for a week that's over.

Use previous reviews and answers in `snapshot.coach_history` for continuity (only the last review is there in full): if you told him to do something last time and he didn't, say so. `his_answer_to_the_plan` says what he did with the plan you wrote: "applied", "dismissed" (he didn't want it: don't propose the same thing again without a new reason) or "proposed" (he never answered).
