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
    card.innerHTML = '<div class="row"><span class="positive">Every lift you train has hit a new best in the last 3 weeks.</span></div>';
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

async function loadRuns() {
  const runs = await api("/api/runs?days=120");
  const withEff = runs.filter((r) => r.m_per_beat);
  scrubChart($("eff-chart"), withEff.map((r) => ({ date: r.date, value: r.m_per_beat, run: r })), {
    type: "line", unit: "m per beat", decimals: 2, label: "Running efficiency",
    summary: withEff.length ? { value: withEff[withEff.length - 1].m_per_beat, label: "Efficiency · latest run" } : null,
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
    const planned = r.planned ? PLANNED_LABEL[r.planned] : "Unplanned";
    const flag = r.too_hard ? ` · <span class="flag">too hard: avg ${r.avg_hr} over the ${r.hr_cap} cap</span>` : "";
    return `<div class="run-row">
      <div class="top"><strong>${niceDate(r.date)}</strong><span>${r.km} km · ${r.pace}/km</span></div>
      <div class="sub">${planned} · ${r.avg_hr ?? "–"} bpm avg${r.avg_hr_zone ? ` (${r.avg_hr_zone})` : ""}${r.cadence ? ` · ${r.cadence} steps/min` : ""}${flag}</div>
      ${zones}
    </div>`;
  }), "runs");
}

// --- bodyweight --------------------------------------------------------------------------------

async function loadBodyweight() {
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
    if (ACCOUNTS) { $("bw-footer").textContent = `Your weekly average changed ${c > 0 ? "+" : ""}${c.toFixed(1)} kg from last week. Days go up and down; the trend over weeks is what counts.`; return drawWeighins(data); }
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

async function loadRecovery() {
  const r = await api("/api/recovery?days=30");
  const last7 = (xs) => xs.slice(-7).map((p) => p.value);

  scrubChart($("sleep-chart"), r.sleep, {
    type: "bar", zero: true, unit: "h", label: "Sleep",
    summary: r.sleep.length ? { value: avg(last7(r.sleep)), label: "Sleep · 7-night average" } : null,
    detail: (p) => (p.score != null ? `score ${p.score}` : ""),
    emptyText: "No sleep data yet",
  });

  const hrvAvg = r.hrv.length ? avg(r.hrv.map((p) => p.value)) : null;
  scrubChart($("hrv-chart"), r.hrv, {
    type: "line", unit: "ms", decimals: 0, label: "HRV",
    summary: r.hrv.length ? { value: avg(last7(r.hrv)), label: "HRV · 7-night average" } : null,
    // shaded band = within ±12% of your 30-night average (the readiness "normal")
    band: hrvAvg ? { low: hrvAvg * 0.88, high: hrvAvg * 1.12 } : null,
    detail: (p) => (p.status ? p.status.toLowerCase() : ""),
    emptyText: "No HRV data yet",
  });

  scrubChart($("rhr-chart"), r.rhr, {
    type: "line", unit: "bpm", decimals: 0, label: "Resting heart rate",
    summary: r.rhr.length ? { value: avg(last7(r.rhr)), label: "Resting HR · 7-day average" } : null,
    emptyText: "No resting HR data yet",
  });
}

// --- start-up ------------------------------------------------------------------------------------

tabbar("progress");
drawRange();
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
loadAll();
onReturn(loadAll, 10);
