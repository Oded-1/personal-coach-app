// Week page: pick a day on the strip (or swipe) and see that one day: what you did, from Strong
// and Garmin, next to what was planned. One day at a time, so there's no long scroll.

const SOURCE_LABEL = {
  seed: "Your starting plan.",
  coach: "Plan written by your coach.",
  manual: "Plan saved by hand.",
  carried: "No new plan was written for this week, so the last one carried over.",
};
const STATUS_LABEL = { done: "Done", swapped: "Different workout", skipped: "Skipped", missed: ACCOUNTS ? "Not logged" : "Missed", today: "Today" };

const addDays = (iso, n) => { const d = new Date(iso + "T12:00:00"); d.setDate(d.getDate() + n); return isoDate(d); };
const weekStart = (iso) => addDays(iso, -new Date(iso + "T12:00:00").getDay());     // weeks start on Sunday
const todayIso = () => isoDate(new Date());

let picked = todayIso();     // the day on screen
const weeks = {};            // week start → {plan, summary}: going back and forth is instant

// --- loading ------------------------------------------------------------------------------------

async function getWeek(start) {
  const [plan, summary, block] = await Promise.all([api(`/api/plan?day=${start}`), api(`/api/week-summary?day=${start}`),
    api(`/api/block?day=${start}`).then((r) => r.block).catch(() => null), zonesReady]);
  return (weeks[start] = { plan, summary, block });
}

// Show `iso`. dir = which way we're heading (1 later, -1 earlier), for the slide.
async function show(iso, dir = 0, fresh = false) {
  picked = iso;
  const start = weekStart(iso);
  const known = !!weeks[start];
  if (!known) $("day").classList.add("dim");
  try {
    if (!known || fresh) await getWeek(start);
  } catch (err) {
    toast(err.message, "bad");
    if (!known) {
      $("day").innerHTML = `<div class="card padded"><p class="secondary">${esc(err.message)}</p>
        <button class="button" type="button" id="retry" style="margin-top: 12px">Try again</button></div>`;
      $("retry").onclick = () => show(iso);
    }
  }
  if (picked !== iso) return;            // you moved on while it loaded
  $("day").classList.remove("dim");
  if (!weeks[start]) return;
  drawWeek(weeks[start]);
  drawDay(weeks[start], dir);
}

const reload = () => show(picked, 0, true);

// --- the week: title, strip, totals ----------------------------------------------------------------

function weekTitle(start) {
  const away = Math.round((new Date(start + "T12:00:00") - new Date(weekStart(todayIso()) + "T12:00:00")) / (7 * 86400000));
  if (away === 0) return "This week";
  if (away === -1) return "Last week";
  if (away === 1) return "Next week";
  return away < 0 ? `${-away} weeks ago` : `In ${away} weeks`;
}

function drawWeek({ plan: p, summary: s, block }) {
  const fmt = { day: "numeric", month: "short" };
  $("week-title").textContent = weekTitle(p.week_start);
  $("range").textContent = `${niceDate(p.days[0].date, fmt)} – ${niceDate(p.days[6].date, fmt)}`;
  $("source").textContent = !ACCOUNTS ? SOURCE_LABEL[p.source] || ""
    : p.source === "seed" ? "" : p.source === "carried" && p.week_start > todayIso() ? "The same week again, until your coach writes a new one." : SOURCE_LABEL[p.source] || "";
  $("prev").disabled = !canGo(-7);

  $("strip").innerHTML = p.days.map((d, i) => {
    const st = s.days[i].status;
    return `<button type="button" class="${d.is_today ? "today" : ""}" data-date="${d.date}" aria-pressed="${d.date === picked}"
        aria-label="${attr(st === "before" ? `${d.weekday}: before your plan started` : `${d.weekday}: ${d.title}, ${STATUS_LABEL[st] || st}`)}">
      <span class="wd">${esc(d.weekday.slice(0, 3))}</span>
      <span class="dn">${new Date(d.date + "T12:00:00").getDate()}</span>
      <span class="ty">${st === "before" ? "–" : esc(shortTitle(d.title))}</span>
      <span class="st ${st}"></span>
    </button>`;
  }).join("");
  $("strip").querySelectorAll("button").forEach((b) => {
    b.onclick = () => { if (b.dataset.date !== picked) { haptic(); show(b.dataset.date, b.dataset.date > picked ? 1 : -1); } };
  });

  $("week-rows").innerHTML = ACCOUNTS ? weekRowsHtml(s) : progressRow("Lifting sessions", s.lifts.done, s.lifts.planned) +
    (s.runs.planned || s.runs.done ? progressRow("Runs", s.runs.done, s.runs.planned) : "");
  drawBlock(block);
  $("rules").innerHTML = p.notes.map((n) => `<li>${esc(n)}</li>`).join("");
  $("rules-section").hidden = !p.notes.length;
  if (!ACCOUNTS) loadWatch(p.week_start);
}

// With accounts: not further back than the first day there's anything to see.
function canGo(days) {
  const first = weeks[weekStart(picked)]?.summary.first_day;
  return !ACCOUNTS || days > 0 || !first || addDays(picked, days) >= (days === -7 ? weekStart(first) : first);
}

// The training block this week belongs to: 4-6 weeks with one goal.
function drawBlock(b) {
  $("block-section").hidden = !b;
  if (!b) return;
  $("block-title").textContent = `Training block: week ${b.week} of ${b.weeks}`;
  $("block").innerHTML = `<p><strong>${esc(b.goal)}</strong></p>
    <ol>${b.weekly.map((w, i) => `<li${i + 1 === b.week ? ' class="now" aria-current="step"' : ""}>${esc(w)}</li>`).join("")}</ol>
    <p class="footnote secondary">It worked if: ${b.targets.map(esc).join(" · ")}</p>`;
}

// --- one day ----------------------------------------------------------------------------------------

const button = (what, label, look = "") => `<button class="button ${look}" type="button" data-${what}>${label}</button>`;

// The same day for people who track in the app: you can always add, change or tick off what you did.
function trackedDayCard(d, s) {
  const today = d.date === todayIso(), past = d.date < todayIso();
  const rest = !d.lifts.length && !d.runs.length;
  const plan = rest ? "" : dayHtml(d);
  const folded = plan ? `<details><summary>What was planned</summary>${plan}</details>` : "";
  const ran = s.runs.map((r, i) => ranHtml(r, d.runs[i])).join("");
  const strong = HAS("strong") ? '<button class="row row-button quiet" type="button" data-add>Add a workout from Strong…</button>' : "";
  const canAdd = d.date > addDays(todayIso(), -60);                  // the server takes nothing older (tracker.save)
  const w = trackingNow(), going = w && w.started.slice(0, 10) === d.date;

  if (going) return workoutHeadHtml(d) + `<div class="tk-start">${continueButton(w)}</div>` + ran + (past ? folded : plan);
  if (s.workout) {
    const same = s.status !== "swapped" && d.lifts.length;
    const runsLeft = d.runs.length > s.runs.length ? dayHtml({ lifts: [], runs: d.runs.slice(s.runs.length), notes: "" }) : "";
    const head = same ? d : { title: s.workout.name || "Workout", focus: s.status === "before" ? "" : rest ? "On a rest day" : `Planned: ${d.title}` };
    return workoutHeadHtml({ ...head, lifts: [], runs: [] }) + loggedBanner(s.workout) + `<div class="tk-start pair">${button("edit", "Change it")}${button("track", "Add another")}</div>` +
      loggedHtml(s.workout, same ? d : null) + ran + runsLeft + (d.date > todayIso() ? "" : alsoRunHtml(d, s.runs, s.checkin)) + (same || !d.lifts.length ? "" : folded);
  }
  if (s.status === "before") {
    return `<div class="workout-head"><h2 class="workout-title">Before you started</h2><p class="workout-focus">Your plan wasn't there yet, so this day doesn't count.</p></div>` + ran +
      (canAdd ? `<button class="row row-button quiet" type="button" data-track>Trained that day? Add it</button>` : "") + strong;
  }
  if (s.checkin?.status === "skipped") {
    const why = [REASON_LABEL[s.checkin.reason], s.checkin.note].filter(Boolean).map(esc).join(" · ");
    return workoutHeadHtml(d) + `<div class="state-line skip"><span><strong>Skipped</strong>${why ? ` · ${why}` : ""}</span>${button("undo", "Undo", "small")}</div>` + ran + (past ? folded : plan);
  }
  if (s.checkin && !rest) {
    return workoutHeadHtml(d) + `<div class="state-line done">${icon("check", 16)}<span><strong>Done</strong></span>${button("undo", "Undo", "small")}</div>` +
      (d.lifts.length ? `<div class="tk-start">${button("track", "Add what you did")}</div>` : "") + ran + (past ? folded : plan);
  }
  if (rest) {
    return workoutHeadHtml(d) + ran + `<p class="rest-message">${esc(d.notes) || (past ? "A rest day. That's when your body gets stronger." : "Nothing planned. Your body gets stronger while you rest.")}</p>` +
      ((past && canAdd) || today ? `<button class="row row-button quiet" type="button" data-track>${past ? "Trained anyway? Add it" : "Track a workout anyway"}</button>` + strong : "");
  }
  if (d.date > todayIso()) return workoutHeadHtml(d) + plan;
  if (!d.lifts.length) {
    if (ran) return workoutHeadHtml({ ...d, runs: [] }) + ran;
    return workoutHeadHtml(d) + `<div class="tk-start">${button("did", "I did it", "filled large")}</div>` + plan;
  }
  if (today) return workoutHeadHtml(d) + `<div class="tk-start">${button("track", "Track workout", "filled large")}</div>` + ran + plan + strong;
  return workoutHeadHtml(d) + `<div class="state-line"><span class="ring"></span><span>Nothing logged for this day</span></div>
    <div class="tk-start pair">${button("skip", "I skipped it")}${canAdd ? button("track", "I did it", "filled") : ""}</div>` + ran + folded + strong;
}

function dayCard(d, s) {
  if (ACCOUNTS) return trackedDayCard(d, s);
  const rest = !d.lifts.length && !d.runs.length;
  const past = d.date < todayIso();
  const plan = rest ? "" : dayHtml(d);
  const folded = (label) => (plan ? `<details><summary>${label}</summary>${plan}</details>` : "");
  // Planned runs you did are shown as done; the ones you didn't keep their full plan.
  const ran = s.runs.map((r, i) => ranHtml(r, d.runs[i])).join("");
  const runsLeft = d.runs.length > s.runs.length && !past
    ? dayHtml({ lifts: [], runs: d.runs.slice(s.runs.length), notes: "" }) : "";

  if (s.workout) {
    const same = s.status !== "swapped";
    return workoutHeadHtml(same ? { ...d, lifts: [], runs: [] } : { title: s.workout.name || "Workout", focus: `Planned: ${d.title}`, lifts: [], runs: [] }) +
      loggedBanner(s.workout) + loggedHtml(s.workout, same && d.lifts.length ? d : null) + ran + runsLeft +
      (same ? "" : folded("What was planned"));
  }
  if (s.status === "skipped") {
    const why = [REASON_LABEL[s.checkin?.reason], s.checkin?.note].filter(Boolean).map(esc).join(" · ");
    return workoutHeadHtml(d) + `<div class="state-line skip"><span><strong>Skipped</strong>${why ? ` · ${why}` : ""}</span>
      <button class="button small" type="button" data-undo>Undo</button></div>` + ran + folded("What was planned");
  }
  if (s.marked_only) {
    return workoutHeadHtml(d) + `<div class="state-line"><span class="ring"></span><span>Marked done, not uploaded yet</span>
      <button class="button small" type="button" data-add>Add</button></div>` + ran + folded("What was planned");
  }
  if (s.status === "missed" && d.lifts.length) {
    return workoutHeadHtml(d) + `<div class="state-line"><span class="ring"></span><span>Nothing uploaded for this day</span></div>
      <div class="choice"><button class="button" type="button" data-add>Add workout</button><button class="button" type="button" data-skip>I skipped it</button></div>` +
      ran + folded("What was planned");
  }
  if (ran) return workoutHeadHtml({ ...d, runs: [] }) + ran + (d.lifts.length ? dayHtml({ ...d, runs: [] }) : "") + runsLeft;
  if (rest) return workoutHeadHtml(d) + `<p class="rest-message">${esc(d.notes) || "Nothing planned. Eat well and sleep early."}</p>`;
  const waiting = s.status === "today" && d.lifts.length
    ? `<div class="state-line"><span class="ring"></span><span>Not uploaded yet</span><button class="button small" type="button" data-add>Add</button></div>` : "";
  return workoutHeadHtml(d) + waiting + plan;
}

function drawDay({ plan: p, summary }, dir) {
  const i = p.days.findIndex((d) => d.date === picked);
  const d = p.days[i], s = summary.days[i];
  const label = STATUS_LABEL[s.status];
  const isToday = picked === todayIso();
  $("day-head").innerHTML = `<span>${esc(d.weekday)} · ${niceDate(d.date, { day: "numeric", month: "long" })}</span>
    ${isToday && label ? `<span class="status ${s.status}">${label}</span>`
      : `<span>${label ? `<span class="status ${s.status}">${label}</span>` : ""}<button class="copy-link to-today" type="button" id="to-today">Go to today</button></span>`}`;
  $("to-today")?.addEventListener("click", () => { haptic(); show(todayIso(), todayIso() > picked ? 1 : -1); });
  $("day").innerHTML = `<div class="card">${dayCard(d, s)}</div>`;
  slideIn($("day"), dir);

  $("day").querySelectorAll("[data-add]").forEach((b) => { b.onclick = () => openLogWorkout(reload); });
  $("day").querySelectorAll("[data-skip]").forEach((b) => { b.onclick = () => openSkipSheet(d.date, shortTitle(d.title), reload); });
  if (ACCOUNTS) {
    const card = $("day"), did = card.querySelector("[data-did]");
    card.querySelector("[data-track]")?.addEventListener("click", () => openTrack(reload, { day: d.date, lifts: s.status === "before" ? [] : d.lifts, title: d.title,
      extra: !!s.workout && s.status !== "swapped", marked: s.checkin?.status === "done" }));
    card.querySelector("[data-edit]")?.addEventListener("click", () => editTracked(reload, d.date));
    if (did) did.onclick = () => busy(did, () => markDone(d.date)).then(reload).catch((e) => toast(e.message, "bad"));
  }
  $("day").querySelectorAll("[data-undo]").forEach((b) => {
    b.onclick = async () => {
      b.disabled = true;
      await api(`/api/checkin/${d.date}`, { method: "DELETE" }).catch((e) => toast(e.message, "bad"));
      reload();
    };
  });
  if (d.runs.length && !ACCOUNTS) addCopyLinks(d.date);
}

// --- on your watch ---------------------------------------------------------------------------------

let watchFor = null;
async function loadWatch(start, force = false) {
  if (watchFor === start && !force) return;             // same week, already drawn
  watchFor = start;
  const state = $("watch-state"), btn = $("send-btn");
  try {
    const s = await api(`/api/watch/status?day=${start}`);
    if (watchFor !== start) return;
    $("watch-row").hidden = s.week_is_past;             // nothing to send for a week that's over
    btn.hidden = !s.configured;
    btn.disabled = false;
    btn.textContent = s.week_up_to_date ? "Send again" : "Send";
    state.className = `watch-state footnote ${s.configured && s.week_up_to_date ? "ok" : s.week_sent ? "stale" : ""}`;
    state.textContent = !s.configured ? "Watch not connected. Set it up in Settings."
      : s.week_up_to_date ? `✓ On your watch, sent ${timeAgo(s.last_sent_at)}`
      : s.week_sent ? "The plan changed since you sent it to your watch." : "Not on your watch yet.";
  } catch (err) {
    state.textContent = err.message;
    watchFor = null;
  }
}

async function sendWeek() {
  const btn = $("send-btn"), start = weekStart(picked);
  btn.disabled = true;
  btn.textContent = "Sending…";
  try {
    const r = await api(`/api/watch/send?day=${start}`, { method: "POST" });
    haptic("success");
    if (r.garmin_problems.length) toast(`Garmin reported: ${r.garmin_problems.join("; ")}`, "bad");
    else toast(`Sent ${r.lifts} gym + ${r.runs} run${r.runs === 1 ? "" : "s"}. They reach your watch on its next sync.`);
  } catch (err) {
    toast(err.message, "bad");
  }
  loadWatch(start, true);
}

// "Copy workout" under a planned run: the exact text sent to intervals.icu.
async function addCopyLinks(date) {
  try {
    const previews = await api(`/api/watch/previews?day=${date}`);
    if (picked !== date) return;
    for (const p of previews.filter((x) => x.date === date)) {
      const card = $("day").querySelector(`.run[data-run="${p.index}"] > div:last-child`);
      if (!card || card.querySelector(".copy-link")) continue;
      const link = document.createElement("button");
      link.className = "copy-link";
      link.type = "button";
      link.textContent = "Copy workout";
      link.onclick = () => showCopySheet(p.name, p.text,
        "To add it by hand: intervals.icu → Calendar → add a Run workout → paste this into the workout text.");
      card.appendChild(link);
    }
  } catch { /* the copy links are optional */ }
}

// --- start-up --------------------------------------------------------------------------------------

if (ACCOUNTS) onTracked = reload;      // continued from the card above the tab bar
tabbar("today");             // Week lives under Today, so Today stays lit
$("prev").innerHTML = icon("left", 18);
$("next").innerHTML = icon("right", 18);
if (ACCOUNTS) $("rules-title").textContent = "Tips for this week";
$("prev").onclick = () => show(addDays(picked, -7), -1);
$("next").onclick = () => show(addDays(picked, 7), 1);
$("send-btn").onclick = sendWeek;
onSwipe($("day"), (dir) => show(addDays(picked, dir), dir), canGo);
show(picked);
api("/api/coach/status").then((s) => { $("proposal-banner").hidden = !s.pending_plan; }).catch(() => {});

// Back in the app later: a workout may have arrived, or it's a new day.
let lastToday = todayIso();
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState !== "visible" || (ACCOUNTS && current)) return;       // not under an open sheet
  if (picked === lastToday) picked = todayIso();
  lastToday = todayIso();
  for (const k of Object.keys(weeks)) if (k !== weekStart(picked)) delete weeks[k];
  reload();
});
