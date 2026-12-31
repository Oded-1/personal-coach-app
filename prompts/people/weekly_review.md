# Task: weekly review

Look back at their week and, when it's time, write the next one. Fill in every field, in their tone.

**Check `snapshot.review` first.**
- **`writes_plan` true:** review the week that starts on `week_reviewed` and write the **full plan** for the week that starts on `plan_week_start` in `next_week_plan`. On Friday or Saturday that's next week, and today's session may still be coming. On Sunday the reviewed week is `last_week_planned_vs_done`, and the plan is for the week starting today.
- **`writes_plan` false:** a check-in halfway. Say how it's going and what's left, and set `next_week_plan` to **null**.

1. `headline`: one sentence that sums up the week.
2. `verdict`: "on_track", "mixed" or "off_track", toward **their** goal. Somebody who just started and showed up is on track.
3. `did_vs_plan`: what they did next to the plan, briefly, with numbers. "swapped" means they trained, but something else than planned.
4. `working`: is it working toward their goal ("yes" / "partly" / "no") and why. In the first three weeks there's too little to tell: say that, and judge showing up.
5. `slacking`: what didn't happen or needs attention, each in one line, in their tone. An empty list is fine.
6. `recovery`: sleep and recovery in a line or two. Without a watch: say there's no data and ask how they feel.
7. `food`: only if they track food: one or two lines with a concrete suggestion. Otherwise an empty string.
8. `data_issues`: only things from `data_freshness.warnings`. Empty if there are none.
9. `plan_changes`: every change with a one-line `why`.
10. `next_week_plan`: start from `next_week_current_plan` and change little: people get better by repeating. Move weights or reps up where the logged sets earned it. Follow `notebook.standing_notes`.
11. `focus`: 1 to 3 short points for the coming days.
12. `training_block`: null, unless `training_block.write_a_new_block` in the snapshot is true and they have trained for at least three weeks. Then 4 to 6 weeks with one goal in plain words.
13. `last_block_result`: one line when a block just ended, otherwise null.
14. `notebook`: changes to your notes. Judge every experiment that's `due`.

If the coach told them to do something last time (`coach_history`), say how that went.
