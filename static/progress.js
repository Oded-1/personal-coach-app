// Progress page: lift charts, stalled lifts, bodyweight and recovery trends.
// The charts come from scrubChart() in charts.js.

const DEFAULT_EXERCISE = "Bench Press (Barbell)";   // CLAUDE.md: the lift chart defaults to bench
let rangeDays = 180;

const avg = (xs) => xs.reduce((a, b) => a + b, 0) / xs.length;

// --- lifts -----------------------------------------------------------------------------------

async function loadExercises() {
  const list = await api("/api/progress/exercises");
  const usable = list.filter((e) => e.sessions >= 2);
  const select = $("exercise");
  select.innerHTML = usable.map((e) =>
    `<option value="${esc(e.exercise)}">${esc(e.exercise)}</option>`).join("");
  let saved = null;
  try { saved = localStorage.getItem("exercise"); } catch {}
  const pick = [saved, DEFAULT_EXERCISE].find((x) => x && usable.some((e) => e.exercise === x));
  if (pick) select.value = pick;
}

function drawRange() {
  document.querySelectorAll("#range button").forEach((b) =>
    b.setAttribute("aria-pressed", String(Number(b.dataset.days) === rangeDays)));
}

// Where in the workout you did it: a lift done first goes better than the same lift later on.
const orderText = (s) => (s.lifts_before ? `after ${s.lifts_before} other${s.lifts_before > 1 ? "s" : ""}` : "done first");

let liftAsked = 0;                 // only the newest pick gets drawn

async function loadLift() {
  const exercise = $("exercise").value;
  if (!exercise) return;
  const mine = ++liftAsked;
  try { localStorage.setItem("exercise", exercise); } catch {}
  const r = await api(`/api/progress/lift?exercise=${encodeURIComponent(exercise)}&days=${rangeDays}`);
  if (mine !== liftAsked) return;
  const pts = r.sessions.map((s) => ({ date: s.date, value: s.e1rm, set: s }));

  const best = pts.length ? pts.reduce((a, b) => (b.value > a.value ? b : a)) : null;
  scrubChart($("lift-chart"), pts, {
    type: "line",
    unit: "kg",
    label: `${exercise} estimated 1RM`,
    summary: best ? { value: best.value, label: `Best est. 1RM · ${best.set.weight_kg} kg × ${best.set.reps} on ${niceDate(best.date)}` } : null,
    detail: (p) => `${p.set.weight_kg} kg × ${p.set.reps} · ${orderText(p.set)}`,
    emptyText: "No weighted sets in this range",
  });

  const last = pts[pts.length - 1];
  const first = pts[0];
  const change = last && first ? last.value - first.value : null;
  $("lift-stats").innerHTML = pts.length ? `
    <div><div class="v">${last.set.weight_kg} × ${last.set.reps}</div><div class="k">Last best set</div></div>
    <div><div class="v ${change > 0 ? "positive" : change < 0 ? "negative" : ""}">${change > 0 ? "+" : ""}${change.toFixed(1)} kg</div><div class="k">Change in range</div></div>
    <div><div class="v">${pts.length}</div><div class="k">Sessions</div></div>` : "";
}

// Long lists show their first 3 rows; the rest folds open.
function foldList(rows, what) {
  if (rows.length <= 4) return rows.join("");
  return rows.slice(0, 3).join("") + `<details class="more"><summary>Show all ${rows.length}${what ? ` ${what}` : ""}</summary>${rows.slice(3).join("")}</details>`;
}

// Tapping a lift anywhere on the page shows its chart.
function wireLiftRows(card) {
  card.querySelectorAll("[data-ex]").forEach((row) => {
    row.onclick = () => {
      const has = [...$("exercise").options].some((o) => o.value === row.dataset.ex);
      if (!has) { toast("Not enough sessions for a chart yet"); return; }
      $("exercise").value = row.dataset.ex;
      loadLift().catch((err) => toast(err.message, "bad"));
      $("lifts").scrollIntoView({ behavior: calm.matches ? "auto" : "smooth", block: "start" });
    };
  });
}

// --- recent PRs -------------------------------------------------------------------------------

async function loadPRs() {
  const all = await api("/api/progress/prs?days=30");
  // Newest first, and only the newest per exercise: beating it twice is still one lift.
  const seen = new Set();
  const prs = all.filter((p) => !seen.has(p.exercise) && seen.add(p.exercise));
  const card = $("prs");
  if (!prs.length) {
    card.innerHTML = '<div class="row"><span class="secondary">No new bests in the last 30 days. Time to beat one.</span></div>';
    return;
  }
  card.innerHTML = foldList(prs.map((p) => `
    <button class="row stalled-row" type="button" data-ex="${attr(p.exercise)}">
      <div>
        <div class="what">${esc(p.exercise)}</div>
        <div class="sub">${esc(p.set)} · 1RM ${p.e1rm}, was ${p.previous_e1rm}${p.kind === "spot" ? " · best when not done first" : p.order_changed ? " · new place in the workout" : ""}</div>
      </div>
      <span class="value positive">${niceDate(p.date, { day: "numeric", month: "short" })}</span>
    </button>`), "PRs");
  wireLiftRows(card);
}

// --- stalled lifts ----------------------------------------------------------------------------

async function loadStalled() {
  const list = await api("/api/progress/stalled");
  const card = $("stalled");
  if (!list.length) {
    card.innerHTML = '<div class="row"><span class="positive">No lift is stuck right now.</span></div>';
    return;
  }
  card.innerHTML = foldList(list.map((s) => `
    <button class="row stalled-row" type="button" data-ex="${attr(s.exercise)}">
      <div>
        <div class="what">${esc(s.exercise)}</div>
        <div class="sub">Best ${s.best_e1rm} kg on ${niceDate(s.best_date, { day: "numeric", month: "short" })}, now ${s.last_e1rm}${s.spot === "later" ? " · after other lifts" : ""}</div>
      </div>
      <span class="value negative">${s.days_since_best} days</span>
    </button>`), "stalled lifts");
  wireLiftRows(card);
}

// --- runs ----------------------------------------------------------------------------------------

const PLANNED_LABEL = { easy: "Easy run", quality: "Tempo run", long: "Long run" };

async function loadRuns() { drawRuns(await api("/api/runs?days=120")); }

function drawRuns(runs) {
  const withEff = runs.filter((r) => r.m_per_beat);
  scrubChart($("eff-chart"), withEff.map((r) => ({ date: r.date, value: r.m_per_beat, run: r })), {
    type: "line", unit: ACCOUNTS ? "m per heartbeat" : "m per beat", decimals: 2, label: ACCOUNTS ? "Distance per heartbeat" : "Running efficiency",
    summary: withEff.length ? { value: withEff[withEff.length - 1].m_per_beat, label: ACCOUNTS ? `Your last run, ${niceDate(withEff[withEff.length - 1].date)}` : "Efficiency · latest run" } : null,
    detail: (p) => `${p.run.km} km at ${p.run.pace}/km, ${p.run.avg_hr} bpm`,
    emptyText: "No runs with heart rate yet",
  });

  const list = $("run-list");
  if (!runs.length) {
    list.innerHTML = '<div class="run-row"><span class="secondary">No runs in the last 120 days.</span></div>';
    return;
  }
  list.innerHTML = foldList([...runs].reverse().slice(0, 12).map((r) => {
    const zones = r.zones_pct
      ? `<div class="zonebar">${r.zones_pct.map((z, i) => `<span class="z${i + 1}" style="width:${z}%"></span>`).join("")}</div>` : "";
    const planned = r.planned ? PLANNED_LABEL[r.planned] : ACCOUNTS ? "Extra run" : "Unplanned";
    const flag = !r.too_hard ? "" : ACCOUNTS ? ` · harder than planned (up to ${r.hr_cap})` : ` · <span class="flag">too hard: avg ${r.avg_hr} over the ${r.hr_cap} cap</span>`;
    if (ACCOUNTS) return `<div class="run-row">
      <div class="top"><strong>${niceDate(r.date)}</strong><span>${r.km} km in ${r.minutes} min</span></div>
      <div class="sub">${[planned, r.avg_hr && `heart rate ${r.avg_hr} on average`].filter(Boolean).join(" · ")}${flag}</div>
      ${zones}
    </div>`;
    return `<div class="run-row">
      <div class="top"><strong>${niceDate(r.date)}</strong><span>${r.km} km · ${r.pace}/km</span></div>
      <div class="sub">${planned} · ${r.avg_hr ?? "–"} bpm avg${r.avg_hr_zone ? ` (${r.avg_hr_zone})` : ""}${r.cadence ? ` · ${r.cadence} steps/min` : ""}${flag}</div>
      ${zones}
    </div>`;
  }), "runs");
}

// --- bodyweight --------------------------------------------------------------------------------

async function loadBodyweight() {
  if (ACCOUNTS) return loadStory();
  const data = await api("/api/bodyweight?days=90");
  const pts = [...data.entries].reverse().map((e) => ({ date: e.date, value: e.weight_kg }));
  scrubChart($("bw-chart"), pts, {
    type: "line",
    unit: "kg",
    label: "Bodyweight",
    summary: data.avg_7d != null ? { value: data.avg_7d, label: "7-day average" } : null,
    emptyText: "Weigh in on the Today tab to start your trend",
  });
  if (data.change_7d != null) {
    const c = data.change_7d;
    const verdict = c > 0.4 ? "Faster than planned: more of it will be fat." : c >= 0.25 ? "On track." : c > 0 ? "Gaining, but slowly. Eat a bit more." : "Not gaining. Eat more.";
    $("bw-footer").textContent = `${c > 0 ? "+" : ""}${c.toFixed(2)} kg vs last week. ${verdict} Goal: +0.25–0.4 kg a week.`;
  }

  drawWeighins(data);
}

function drawWeighins(data) {
  const list = $("bw-list");
  list.innerHTML = "";
  for (const e of data.entries.slice(0, 30)) {
    const row = document.createElement("div");
    row.className = "row";
    row.innerHTML = `<span>${niceDate(e.date, { weekday: "short", day: "numeric", month: "short" })}</span>
      <span class="value">${e.weight_kg.toFixed(1)} kg</span><button class="delete" type="button">Delete</button>`;
    row.querySelector("button").onclick = async () => {
      if (!confirm(`Delete the weigh-in for ${niceDate(e.date)}?`)) return;
      try {
        await api(`/api/bodyweight/${e.date}`, { method: "DELETE" });
        toast("Deleted");
        loadBodyweight();
      } catch (err) {
        toast(err.message, "bad");
      }
    };
    list.appendChild(row);
  }
}

// --- recovery --------------------------------------------------------------------------------------

async function loadRecovery() { drawRecovery(await api("/api/recovery?days=30")); }

const hoursText = (h) => `${Math.floor(Math.round(h * 60) / 60)} h ${Math.round(h * 60) % 60} min`;     // 6.9 → "6 h 54 min"

function drawRecovery(r) {
  const last7 = (xs) => xs.slice(-7).map((p) => p.value);

  scrubChart($("sleep-chart"), r.sleep, {
    type: "bar", zero: true, unit: "h", label: "Sleep",
    summary: r.sleep.length ? { value: avg(last7(r.sleep)), label: "Sleep · 7-night average", text: ACCOUNTS && hoursText(avg(last7(r.sleep))) } : null,
    ...(ACCOUNTS ? { decimals: 0, format: (p) => hoursText(p.value) } : {}),
    detail: (p) => (p.score != null ? `score ${p.score}` : ""),
    emptyText: "No sleep data yet",
  });

  const hrvAvg = r.hrv.length ? avg(r.hrv.map((p) => p.value)) : null;
  scrubChart($("hrv-chart"), r.hrv, {
    type: "line", unit: "ms", decimals: 0, label: "HRV",
    summary: r.hrv.length ? { value: avg(last7(r.hrv)), label: ACCOUNTS ? "Heart rhythm (HRV) · 7-night average" : "HRV · 7-night average" } : null,
    // shaded band = within ±12% of your 30-night average (the readiness "normal")
    band: hrvAvg ? { low: hrvAvg * 0.88, high: hrvAvg * 1.12 } : null,
    detail: (p) => (p.status && !ACCOUNTS ? p.status.toLowerCase() : ""),
    emptyText: "No HRV data yet",
  });

  scrubChart($("rhr-chart"), r.rhr, {
    type: "line", unit: "bpm", decimals: 0, label: "Resting heart rate",
    summary: r.rhr.length ? { value: avg(last7(r.rhr)), label: ACCOUNTS ? "Resting heart rate · 7-day average" : "Resting HR · 7-day average" } : null,
    emptyText: "No resting HR data yet",
  });
}

// --- with accounts: the whole page from one answer ---------------------------------------------------
// The server says what's true (app/progress.py overview()); this only draws it. A part without
// anything to say stays hidden, so somebody new sees one clear next step and no empty boxes.

// "28 Dec"; with the year once it's long enough ago to mix up
const shortDate = (iso) => niceDate(iso, { day: "numeric", month: "short", ...(Date.now() - new Date(iso) > 300 * 864e5 ? { year: "numeric" } : {}) });
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
const show = (id, on, html = null) => { $(id).hidden = !on; if (html !== null) $(id).innerHTML = html; };

// "today", "tomorrow" or "on Monday"
function dayWord(iso) {
  const days = Math.round((new Date(`${iso}T12:00:00`) - new Date(`${isoDate(new Date())}T12:00:00`)) / 864e5);
  return days === 0 ? "today" : days === 1 ? "tomorrow" : `on ${niceDate(iso, { weekday: "long" })}`;
}

// The top card, only at the very beginning: nothing yet, or the first workout.
function drawStartCard(d) {
  const next = d.training.next, first = d.first_workout;
  const trained = d.training.weeks.some((w) => w.done);
  if (first) {
    show("start", true, `<div class="card padded pg-hello">${coachPicture("happy", 96)}
      <h2>First workout done</h2>
      <p>${plural(first.exercises.length, "exercise")}, ${plural(first.set_count, "set")}. This is your starting point. Next time you'll see here what changed.</p></div>`);
    return;
  }
  if (trained) { show("start", false); return; }
  const today = next && next.date === isoDate(new Date());
  const label = today ? "Track today's workout" : "Track a workout";
  show("start", true, `<div class="card padded pg-hello">${coachPicture("hello", 96)}
      <h2>Your progress starts here</h2>
      <p>${next ? `Your first workout is ${dayWord(next.date)}: ${esc(shortTitle(next.title))}. ` : ""}Track it, and this page starts to fill up.</p>
      ${trackingNow() ? continueButton() : `<button class="button filled large" type="button" data-track>${label}</button>`}
    </div>
    <ul class="pg-soon">
      <li>${icon("check", 18)}<span>How many workouts you did each week</span></li>
      <li>${icon("progress", 18)}<span>Every exercise: where you started, where you are now</span></li>
      <li>${icon("today", 18)}<span>Your bodyweight over time</span></li>
    </ul>`);
  $("start").querySelector("[data-track]").onclick = () => openTrack(() => loadStory().catch((err) => toast(err.message, "bad")));
}

function drawTraining({ weeks, total, since, next }) {
  if (!weeks.some((w) => w.done)) { show("training", false); return; }
  const now = weeks.at(-1);
  const pips = now.planned ? Array.from({ length: Math.min(14, Math.max(now.planned, now.done)) }, (_, i) => `<i class="${i < now.done ? "on" : ""}"></i>`).join("") : "";
  // More than planned: just the number ("4 of 3" reads like a mistake).
  const count = (w) => (w.planned >= w.done ? `${w.done} of ${w.planned}` : String(w.done));
  const facts = [total > 1 ? `${plural(total, "workout")} since ${shortDate(since)}` : "", next ? `Next: ${esc(shortTitle(next.title))}, ${dayWord(next.date)}` : ""].filter(Boolean);
  // Only ticked off, never tracked: say what tracking would add.
  const tip = total ? "" : '<p class="section-footer">Track your sets next time, and every exercise gets its own line here.</p>';
  show("training", true, `<h2 class="section-header">Your workouts</h2>
    <div class="card">
      <div class="pg-now"><div class="pg-big">${count(now)}</div><div class="footnote secondary">${now.done === 1 && !(now.planned > 1) ? "workout" : "workouts"} this week</div>
        ${pips ? `<div class="pg-pips" aria-hidden="true">${pips}</div>` : ""}</div>
      <div id="weeks-chart"></div>
      ${facts.length ? `<div class="pg-facts">${facts.map((f) => `<div>${f}</div>`).join("")}</div>` : ""}
    </div>${tip}`);
  if (weeks.length < 2) return;
  // The big number above is this week; while you drag, the small one names the week under your finger.
  scrubChart($("weeks-chart"), weeks.map((w) => ({ date: w.date, value: w.done, planned: w.planned })), {
    type: "bar", zero: true, decimals: 0, height: 118, label: "Workouts per week",
    format: (p) => (p.planned >= p.value ? `${p.value} of ${p.planned}` : plural(p.value, "workout")),
    summary: { value: null, label: "Week by week" },
    when: (p) => `in the week of ${shortDate(p.date)}`,
  });
}

function exerciseRow(e) {
  let sub;
  if (e.times === 1) sub = `First time, ${shortDate(e.last)}: ${esc(e.now)}`;
  else if (e.change === null) sub = `${e.times} times, last on ${shortDate(e.last)}`;
  else sub = e.way === "same" && e.first === e.now ? `${esc(e.now)}, same as the first time` : `${esc(e.first)} <span aria-label="to">→</span> <b>${esc(e.now)}</b>`;
  const tag = e.new_best ? '<div class="pg-tag">🏆&nbsp; New best</div>' : e.stuck_weeks ? `<div class="pg-tag quiet">Same best for ${e.stuck_weeks} weeks</div>` : "";
  return `<button class="row pg-ex" type="button" data-ex="${attr(e.exercise)}">
    <span class="grow"><span class="what">${esc(e.exercise)}</span><span class="sub">${sub}</span>${tag}</span>
    ${e.change && e.way !== "same" ? `<span class="pg-change ${e.way}">${esc(e.change)}</span>` : ""}
    <span class="go">${icon("right", 14)}</span></button>`;
}

function drawExercises(list) {
  if (!list.length) { show("exercises", false); return; }
  const more = list.length > 6 ? list.slice(5) : [];
  const open = $("exercises").querySelector("details.more")?.open;
  show("exercises", true, `<h2 class="section-header">Your exercises</h2>
    <div class="card">${list.slice(0, more.length ? 5 : 6).map(exerciseRow).join("")}
      ${more.length ? `<details class="more"${open ? " open" : ""}><summary>Show ${more.length} more</summary>${more.map(exerciseRow).join("")}</details>` : ""}</div>
    <p class="section-footer">${list.every((e) => e.times === 1) ? "Do an exercise a second time and you'll see what changed." : "From your first time to your last time. Tap one to see every workout."}</p>`);
  $("exercises").querySelectorAll("[data-ex]").forEach((b) => { b.onclick = () => openExercise(list.find((e) => e.exercise === b.dataset.ex)); });
}

// One exercise: the chart and every session.
async function openExercise(e) {
  const wait = openLoading(e.exercise, "Getting your workouts…");
  let h;
  try { h = await api(`/api/progress/history?exercise=${encodeURIComponent(e.exercise)}`, { timeoutMs: 15000, quiet: true }); }
  catch (err) {
    if (gone(wait)) return;
    const sheet = openSheet({ title: e.exercise, body: `<p>${esc(err.message)}</p>`, foot: '<button class="button filled large" type="button" data-retry>Try again</button>' });
    sheet.querySelector("[data-retry]").onclick = () => openExercise(e);
    return;
  }
  if (gone(wait)) return;
  const DAY = 864e5, age = (iso) => (Date.now() - new Date(`${iso}T12:00:00`)) / DAY;
  const long = h.sessions.length > 8 && age(h.sessions[0].date) > 120 && h.sessions.filter((s) => age(s.date) <= 92).length > 1;
  const chart = h.sessions.length > 1;
  const row = (s) => `<div class="row"><span>${shortDate(s.date)}</span><span class="value">${esc(s.sets)}</span></div>`;
  const past = [...h.sessions].reverse();
  const buttons = (items, on, key) => `<div class="segmented" style="grid-template-columns: repeat(${items.length}, 1fr)" role="group">${items.map(([k, name]) => `<button type="button" data-${key}="${k}" aria-pressed="${k === on}">${name}</button>`).join("")}</div>`;
  let view = h.start_with, days = long ? 92 : 0;
  const sheet = openSheet({
    title: h.exercise, wide: chart,
    body: `<div class="pg-sheet">
      ${chart ? `<div class="card"><div id="ex-chart"></div><div class="pg-picks" id="ex-picks"></div></div><p class="footnote secondary" id="ex-note"></p>` : ""}
      ${e.stuck_weeks ? `<div class="card padded pg-stuck"><p>Your best set hasn't changed for ${e.stuck_weeks} weeks. That happens to everyone, and a small change often helps.</p>
        <a class="button" href="/coach?ask=${encodeURIComponent(`My ${h.exercise} hasn't improved for ${e.stuck_weeks} weeks. What should I change?`)}">Ask your coach</a></div>` : ""}
      <h3 class="section-header">Every workout</h3>
      <div class="card">${past.slice(0, 6).map(row).join("")}${past.length > 6 ? `<details class="more"><summary>Show ${past.length - 6} more</summary>${past.slice(6).map(row).join("")}</details>` : ""}</div>
    </div>`,
  });
  if (!chart) return;
  const draw = () => {
    const v = h.views.find((x) => x.key === view);
    const pts = h.sessions.map((s, i) => ({ date: s.date, value: v.values[i], text: s.text })).filter((p) => p.value != null && (!days || age(p.date) <= days));
    const unit = (n) => ({ reps: n === 1 ? "rep" : "reps", sets: n === 1 ? "set" : "sets" }[v.unit] || v.unit);
    scrubChart(sheet.querySelector("#ex-chart"), pts, {
      type: "line", unit: v.unit, label: `${h.exercise}, ${v.name.toLowerCase()}`, decimals: v.key === "max" ? 1 : 0, height: 160,
      format: (p) => `${Math.round(p.value * 100) / 100} ${unit(p.value)}`,
      detail: (p) => (v.key === "weight" || v.key === "reps" && h.views.length > 1 || v.key === "max" ? p.text : ""),
      emptyText: "Nothing in this time",
    });
    sheet.querySelector("#ex-picks").innerHTML = (h.views.length > 1 ? buttons(h.views.map((x) => [x.key, x.name]), view, "view") : "")
      + (long ? buttons([["92", "3 months"], ["183", "6 months"], ["0", "All"]], String(days), "days") : "");
    sheet.querySelectorAll("[data-view]").forEach((b) => { b.onclick = () => { view = b.dataset.view; draw(); }; });
    sheet.querySelectorAll("[data-days]").forEach((b) => { b.onclick = () => { days = Number(b.dataset.days); draw(); }; });
    sheet.querySelector("#ex-note").textContent = v.key === "max"
      ? "A guess at the most you could lift once, worked out from your sets. It makes a heavy set of 5 and a lighter set of 10 comparable. You never have to test it."
      : v.note || "";
  };
  draw();
}

function drawFoodWeek(f) {
  if (!f) { show("food-week", false); return; }
  const line = (name, n, goal, unit) => `<div><div class="prow-top"><span>${name}</span><span class="count">${int(n)}${unit} <span class="secondary">of ${int(goal)}${unit}</span></span></div>
    <div class="track"><span style="width: ${Math.min(100, (n / goal) * 100)}%"></span></div></div>`;
  show("food-week", true, `<h2 class="section-header">Food · your average day</h2>
    <a class="card padded pg-food" href="/food">${line("Protein", f.protein, f.targets.protein, " g")}${line("Calories", f.kcal, f.targets.kcal, "")}</a>
    <p class="section-footer">${f.days_logged === 1 ? "From the one day you logged in the last week." : `The average of the ${f.days_logged} days you logged in the last week.`} Today isn't counted yet.</p>`);
}

function drawWeight(w) {
  const pts = [...w.entries].reverse().map((e) => ({ date: e.date, value: e.weight_kg }));
  const latest = w.entries[0], today = isoDate(new Date());
  scrubChart($("bw-chart"), pts, {
    type: "line", unit: "kg", label: "Bodyweight", height: 140,
    summary: !latest ? null : w.in_avg > 1 ? { value: w.avg_7d, label: "Average of the last 7 days" }
      : { value: latest.weight_kg, label: latest.date === today ? "Today" : niceDate(latest.date) },
    emptyText: "No weigh-ins in the last 3 months",
  });
  const weighed = latest?.date === today;
  $("weigh-kg").placeholder = weighed ? "Change today's" : "Weigh in";
  $("bw-history").hidden = !latest;
  const l = w.long_term;
  $("bw-footer").textContent = w.words + (l ? ` Since ${shortDate(l.since)}: ${l.from_kg.toFixed(1)} → ${l.to_kg.toFixed(1)} kg.` : "");
  drawWeighins(w);
}

async function saveWeighIn(event) {
  event.preventDefault();
  const input = $("weigh-kg"), button = event.target.querySelector("button");
  const kg = parseFloat(input.value.replace(",", "."));
  if (!(kg >= 30 && kg <= 250)) { toast(input.value ? "Check the number. It should be your weight in kg." : "Type your weight first.", "bad"); input.focus(); return; }
  try {
    const r = await busy(button, () => api("/api/bodyweight", { ...postJson({ weight_kg: kg }), timeoutMs: 15000 }));
    haptic("success");
    toast(`Saved ${r.saved.weight_kg.toFixed(1)} kg`);
    input.value = "";
    input.blur();
  } catch (err) { toast(err.message, "bad"); return; }
  loadStory().catch(() => {});                   // it's saved; the chart catches up next time
}

// What somebody came for goes first.
const ORDER = {
  running: ["start", "training", "runs", "exercises", "weight", "food-week", "recovery"],
  fat_loss: ["start", "training", "weight", "exercises", "food-week", "runs", "recovery"],
};
const USUAL = ["start", "training", "exercises", "weight", "food-week", "runs", "recovery"];

async function loadStory() {
  const d = await api("/api/progress/overview", { timeoutMs: 20000 });
  const main = document.querySelector("main");
  if (!main.classList.contains("ready")) (ORDER[d.goal] || USUAL).forEach((id) => main.append($(id)));
  drawStartCard(d);
  drawTraining(d.training);
  drawExercises(d.exercises);
  drawFoodWeek(d.food);
  main.classList.add("ready");                   // before the charts: a hidden chart has no width to draw in
  drawWeight(d.weight);
  show("runs", d.runs.length > 0);
  if (d.runs.length) {
    drawRuns(d.runs);
    $("eff-chart").parentElement.hidden = d.runs.filter((r) => r.m_per_beat).length < 3;
    document.querySelector(".zone-legend").hidden = !d.runs.some((r) => r.zones_pct);
  }
  const r = d.recovery;
  show("recovery", !!r && r.sleep.length + r.hrv.length + r.rhr.length > 0);
  if (r) {
    drawRecovery(r);
    $("sleep-chart").parentElement.hidden = !r.sleep.length;
    $("hrv-chart").hidden = !r.hrv.length;
    $("rhr-chart").parentElement.hidden = !r.rhr.length;
    if (!r.hrv.length) $("rhr-chart").parentElement.open = true;
    $("heart").hidden = !r.hrv.length && !r.rhr.length;
  }
}

async function startStory() {
  try { await loadStory(); }
  catch (err) {
    if (document.querySelector("main").classList.contains("ready")) { toast(err.message, "bad"); return; }
    $("start").innerHTML = `<div class="card padded pg-hello"><h2>Couldn't load your progress</h2><p>${esc(err.message)}</p><button class="button filled large" type="button">Try again</button></div>`;
    const b = $("start").querySelector("button");
    b.onclick = () => busy(b, startStory, "Loading…");
  }
}

// --- start-up ------------------------------------------------------------------------------------

tabbar("progress");
drawRange();                       // everything down to loadAll() is the single-person page
$("exercise-chev").innerHTML = icon("right", 14);
const showLift = () => loadLift().catch((err) => toast(err.message, "bad"));
document.querySelectorAll("#range button").forEach((b) => {
  b.addEventListener("click", () => { rangeDays = Number(b.dataset.days); drawRange(); showLift(); });
});
$("exercise").addEventListener("change", showLift);

// Load one part of the page. If it fails, that card says so and offers another try; what was
// already on screen stays there.
async function part(id, load) {
  try {
    await load();
    $(id).dataset.ok = "1";
  } catch (err) {
    if ($(id).dataset.ok) { toast(err.message, "bad"); return; }
    $(id).innerHTML = `<button class="row row-button retry" type="button">Couldn't load. Tap to try again</button>`;
    $(id).querySelector("button").onclick = () => part(id, load);
  }
}

function loadAll() {
  part("lift-chart", async () => { if (!$("lift-chart").dataset.ok) await loadExercises(); await loadLift(); });
  part("prs", loadPRs);
  part("stalled", loadStalled);
  part("run-list", loadRuns);
  part("bw-chart", loadBodyweight);
  part("sleep-chart", loadRecovery);
}
if (ACCOUNTS) {
  $("weigh-form").addEventListener("submit", saveWeighIn);
  startStory();
  onReturn(startStory, 10);
} else {
  loadAll();
  onReturn(loadAll, 10);
}
