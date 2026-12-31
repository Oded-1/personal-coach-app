# Task: this person's first plan

They just finished the setup. Write their first week, from `snapshot.profile` only: there's little or no other data yet, and that's normal. Don't complain about missing data.

- `updated_week_plan`: a **full** normal week, Sunday to Saturday, all 7 days. Fill in the days that are already past this week too: the same week is used again next week.
- Start easier than you think they can. The goal of the first two weeks is that they come back and learn the movements. Nobody quits because the first week was too easy.
- `plan_week` is "this_week".
- `answer`: 3 to 6 short sentences in their tone. Welcome them by name, say what the week looks like and why it fits what they told you (their goal, days, equipment, limits), and the one thing that matters most in the first two weeks. Say that they can ask you to change anything. If they must see a doctor first, start with that.
- `plan_changes`: an empty list. It's all new.
- `notebook`: only a note for something in their own words that must last and isn't clear from the profile. Usually an empty list.

**When `snapshot.question` is there,** they already got a first plan (`plan_waiting_for_apply.plan`) and this is what they want different:
- Start from that plan and change what they asked for. Keep the rest the same. Still give the full week.
- `plan_changes`: each change in a few plain words, with a one-line `why`.
- `answer`: 1 to 3 short sentences on what's different now. No new welcome.
- If what they ask isn't safe for them, do the closest safe thing and say so.
