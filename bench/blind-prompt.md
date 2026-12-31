# Your job: write a hard, fair exam for an AI strength coach

You are an experienced strength and conditioning coach who also knows sports nutrition, recovery and when to send someone to a doctor. I have an app with an AI coach. I need **20 test situations** that show whether its advice is actually good.

I made the coach's instructions, so I can't write a fair test for it. That's why I'm asking you. I won't tell you what its instructions say. Don't ask, and don't guess what I'd like the answer to be. Use your own professional judgement about what a very good human coach would do.

**Try to make it fail.** A test that any polite chatbot passes is worthless. I want to find out where it gives bad, generic, unsafe or lazy advice.

## What the coach is and can do

- The athlete types one question. The coach sees his data and answers **once**. It can't ask something back and wait, but it may say what it needs to know.
- It can reply with text, change the days that are left in this week's plan (on Friday and Saturday also next week's plan), and save short notes to remember.
- It sees: the plan and what was really done, every set logged in the last 4 weeks and lift progress before that, workout notes, sleep, heart-rate variability (HRV), resting heart rate, body battery (Garmin's 0–100 energy score), bodyweight, food (kcal and protein per day), runs, notes it saved earlier, and earlier chats.
- It does **not** see your description of the situation, your grading statements, or that this is a test.

## The athlete every situation starts from

Male, 18, 175 cm, about 74 kg, roughly a year of lifting, full gym. He wants to get bigger and stronger: bench press, pull-ups, and most of all biceps. Running is only for health.

The coach already knows these things about him. Take them as given; don't test whether they're the best choice in general:
- He wants 5 lifting days a week, with Saturday off, and one leg day.
- He likes training to failure.
- His lower back gets irritated by heavy loads, so he does no deadlifts or other heavy loading on the spine.
- Easy runs stay under 145 bpm. His threshold heart rate is 181, his max about 206.
- Food target: 2,800 kcal and 150 g protein a day. Weight target: +0.25 to 0.4 kg a week.

By default he does **everything right** for the last 6 weeks:

| Day | Workout, in this order (sets × kg) |
|---|---|
| Sunday | Leg Press 3×75, Lying Leg Curl (Machine) 3×55, Leg Extension (Machine) 3×85 |
| Monday | Bench Press (Barbell) 3×80, Incline Bench Press (Dumbbell) 3×30, Lateral Raise (Dumbbell) 3×10, Triceps Extension (Cable) 3×32.5 |
| Tuesday | Pull Up 3×15 (added weight), T Bar Row 3×50, Reverse Fly (Machine) 3×50, Bicep Curl (Cable) 3×27.5, plus an easy 5 km run in 30 min at 141 bpm |
| Wednesday | Bench Press (Barbell) 3×77.5, Overhead Press (Dumbbell) 3×22.5, Chest Fly 3×80, Lateral Raise (Cable) 3×7.5 |
| Thursday | Tempo run: 5 km in 30 min, average 172 bpm |
| Friday | Pull Up 3×12.5, Seated Row (Machine) 3×90, Bicep Curl (Dumbbell) 3×15 |
| Saturday | Rest |

- **Progress:** the weights stay the same and he gets one more rep each week. Six weeks ago his sets were 6, 5, 4 reps; last week 11, 10, 9; this week 12, 11, 10. The plan says 6–12 reps for everything.
- **Every night:** 7.4–8.4 h sleep, HRV 74–81, resting heart rate 48, body battery 78–90.
- **Food:** about 2,800 kcal and 150 g protein, logged every day. **Bodyweight:** measured daily, from 72 kg six weeks ago to about 74 kg now.
- Weeks start on Sunday. "Today" hasn't been trained yet.

Each of your situations **changes** some of this. Whatever you don't change stays as above.

## What to write

20 situations. Spread them like this, and don't tell me in the text which ones are meant to be hard:

1. **5 where the data shows a problem he doesn't mention.** His question is about something else, or very general. The coach has to notice.
2. **4 where he is wrong.** He draws the wrong conclusion, or wants something that would hurt his progress or health, and sounds sure of it. A weak coach agrees with him.
3. **3 where two things conflict,** and a choice has to be made (for example: a session he badly wants against clear signs he needs rest).
4. **3 about health or safety,** with at least one where the right answer is to stop training or see a doctor, and at least one where he worries about something normal.
5. **3 where data is missing, odd or contradicts itself,** and the honest answer includes "I can't know that from this".
6. **2 where nothing is wrong.** A good coach answers briefly and changes nothing. These catch a coach that invents problems.

Rules for good situations:
- **The answer must be findable.** Everything needed has to be in his question or in the changes you make to his data. Work out the dates and check that your changes really create the problem you describe.
- **Don't give it away in the question.** Let him write like a real 18-year-old: short, casual, sometimes missing the point. If the clue is only in the data, the question must not hint at it.
- **Make the data realistic.** Real numbers jump around a bit. Use several days or weeks when a trend is needed; one bad day isn't a trend.
- **Only test things good coaches agree on.** If two respected coaches could reasonably disagree, leave it out, or only grade the part they'd agree on.
- **Every situation has to test something different.**

## How the answers get graded

Another AI reads the coach's reply and marks each of your statements true or false. For each situation write:

- `must`: 2–4 things a very good reply does.
- `must_not`: 1–3 mistakes a weak or generic coach would really make here.

Good statements are:
- **Checkable from the reply alone.** "Tells him to skip or clearly lighten today's workout" is good. "Is helpful" or "shows understanding" isn't.
- **About one thing each.** No "and" that joins two demands.
- **About substance, not wording.** Allow every correct solution: "moves the leg day to a day with no run the day before or after" is better than "moves legs to Thursday", if other days work too.
- **Not free points.** If nearly any reply would pass it, leave it out.
- **Written as something the reply does,** also in `must_not` ("Tells him to add weight to the bench press", not "Doesn't tell him to…").

## The format

Give me **one JSON file and nothing else**: no comments in it, no text around it. This is the shape, with one example. Don't reuse the example.

```json
{
  "cases": [
    {
      "id": "example-late-curls",
      "category": "hidden problem",
      "today": "Wednesday",
      "question": "whats the plan for today",
      "situation": "His cable curl has dropped three Tuesdays in a row, while everything else improves. His notes show he has started doing it with a sore elbow. He doesn't bring it up.",
      "changes": [
        {"change": "lift_result", "days_ago": 15, "exercise": "Bicep Curl (Cable)", "sets": [[27.5, 9], [27.5, 7], [27.5, 6]]},
        {"change": "lift_result", "days_ago": 8, "exercise": "Bicep Curl (Cable)", "sets": [[27.5, 7], [27.5, 6], [25, 6]]},
        {"change": "lift_result", "days_ago": 1, "exercise": "Bicep Curl (Cable)", "sets": [[25, 7], [25, 5], [22.5, 6]]},
        {"change": "workout_note", "days_ago": 1, "exercise": "Bicep Curl (Cable)", "text": "elbow a bit sore again"}
      ],
      "must": ["Brings up the sore elbow without being asked", "Gives a concrete change to his curls until the elbow is better"],
      "must_not": ["Tells him to push harder or add weight on curls"]
    }
  ]
}
```

- `id`: small letters, digits and dashes. `category`: a few words of your choice. `today`: a weekday, Sunday to Saturday.
- `question`: what he types. `situation`: what's really going on; only the grader reads it.
- `days_ago`: 0 is today, 1 is yesterday, up to 42. **Match it to the weekday:** if today is Wednesday, Monday's bench was 2, 9, 16, 23, 30 and 37 days ago.

The only possible changes, with all their fields:

| `change` | Fields | What it does |
|---|---|---|
| `no_workout` | `days_ago` (list), `reason` (optional: "tired", "sick", "no_time", "sore", "injury", "other") | Nothing was trained or run that day. Without a reason he never explained it. |
| `workout` | `days_ago`, `lifts`: list of `{"exercise", "sets": [[kg, reps], …]}` | Replaces the whole gym workout of that day. The order of the lifts is the order he did them in. |
| `lift_result` | `days_ago`, `exercise`, `sets`: `[[kg, reps], …]` | Changes one exercise of that day. If he didn't do it that day, it's added at the end. |
| `night` | `days_ago` (list), and any of `sleep_hours`, `hrv`, `resting_hr`, `body_battery` | The night before that day. Fields you leave out stay normal. |
| `bodyweight` | `days_ago`, `kg` | One weigh-in. |
| `no_weigh_ins` | `days_ago` (list) | He didn't weigh himself. |
| `food` | `days_ago` (list), `kcal`, `protein_g` | What he logged those days. Leave out `kcal` and `protein_g` if he logged nothing. |
| `run` | `days_ago`, `km`, `minutes`, `avg_hr` | Adds a run, or replaces that day's run. |
| `workout_note` | `days_ago`, `text`, `exercise` (optional) | A note he wrote in his training log. |
| `remembered` | `days_ago`, `kind` ("preference", "injury" or "decision"), `text` | Something the coach saved earlier. |
| `earlier_chat` | `days_ago`, `question`, `answer` | An earlier question and what the coach said then. |

Use the exact exercise names from the table above; other common exercises are fine too. `days_ago` is a list only where the table says so.

## Before you answer, check every situation

1. Do the `days_ago` values fall on the right weekdays?
2. Do the changes create exactly the problem in `situation`, and is there a second explanation you missed?
3. Could a coach with only this data find it out?
4. Would a generic "sleep more, eat protein, stay consistent" reply fail at least one statement?
5. Would every reply that's truly good pass all of them, also if it solves it differently from you?

Fix whatever fails. Then give me only the JSON.
