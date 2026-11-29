// Today page: today's workout, quick log, readiness, this week.
// Each section loads its own data from our /api routes with fetch().
// Shared helpers ($, api, toast, icon, dayHtml, timeAgo…) live in common.js.

$("date-line").textContent = new Date().toLocaleDateString("en-GB", {
  weekday: "long", day: "numeric", month: "long",
});

// --- 1. today's workout ---------------------------------------------------------------------

async function loadToday() {
  const card = $("workout");
  try {
    const t = await api("/api/today");
    const rest = !t.day.lifts.length && !t.day.runs.length;
    card.innerHTML = workoutHeadHtml(t.day) +
      (rest ? '<p class="rest-message">Nothing to lift today. Eat well and sleep early.</p>' : "") +
      dayHtml(t.day);
  } catch (err) {
    card.innerHTML = `<div class="workout-head"><h2 class="workout-title">No plan</h2>
      <p class="workout-focus">${esc(err.message)}</p></div>`;
  }
}

// --- 2. log: weigh-in + sync ------------------------------------------------------------------

function drawSyncButton(busy) {
  const btn = $("sync-btn");
  btn.innerHTML = `${icon("sync", 15)}<span>${busy ? "Syncing" : "Sync"}</span>`;
  btn.classList.toggle("busy", busy);
  btn.disabled = busy;
}

async function loadSyncStatus() {
  try {
    const s = await api("/api/sync");
    drawSyncButton(s.running);
    $("sync-status").textContent = s.running ? "Syncing…" : timeAgo(s.last_synced, "Synced ");
    if (s.running) setTimeout(loadSyncStatus, 3000);   // the start-up sync may still be running
  } catch { /* leave the status as it was */ }
}

async function syncNow() {
  drawSyncButton(true);
  $("sync-status").textContent = "Syncing…";
  try {
    const r = await api("/api/sync", { method: "POST" });
    $("sync-status").textContent = timeAgo(r.last_synced, "Synced ");
    toast(`Synced ${r.counts.activities} activities and ${r.counts.sleep} nights`);
    loadReadiness();     // new sleep/HRV data may change today's call
    loadWeek();
  } catch (err) {
    toast(err.message, "bad");
    loadSyncStatus();
  } finally {
    drawSyncButton(false);
  }
}

function drawWeighFooter(data) {
  const today = isoDate(new Date());
  const latest = data.entries[0];
  const parts = [];
  if (latest && latest.date === today) parts.push(`Today: ${latest.weight_kg.toFixed(1)} kg ✓`);
  else parts.push("Weigh in each morning, before eating.");
  if (data.avg_7d != null) {
    let s = `7-day average ${data.avg_7d.toFixed(1)} kg`;
    if (data.change_7d != null) s += ` (${data.change_7d > 0 ? "+" : ""}${data.change_7d.toFixed(2)} vs last week)`;
    parts.push(s);
  }
  $("weigh-footer").textContent = parts.join(" · ");
  if (latest) $("weight").placeholder = latest.weight_kg.toFixed(1);
}

async function saveWeight(event) {
  event.preventDefault(); // stop the browser's default "reload the page" form submit
  const input = $("weight");
  const button = event.target.querySelector("button");
  button.disabled = true;
  try {
    const data = await api("/api/bodyweight", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ weight_kg: parseFloat(input.value) }),
    });
    toast(`Saved ${data.saved.weight_kg.toFixed(1)} kg`);
    input.value = "";
    input.blur(); // close the phone keyboard
    drawWeighFooter(data);
  } catch (err) {
    toast(err.message, "bad");
  } finally {
    button.disabled = false;
  }
}

// --- 3. readiness -------------------------------------------------------------------------------

const READY_ICON = { train: "check", lighter: "lighter", rest: "moon", rest_day: "moon", unknown: "question" };

async function loadReadiness() {
  const card = $("readiness");
  try {
    const r = await api("/api/readiness");
    card.dataset.call = r.call;
    const metrics = r.metrics.length ? `<div class="metrics">${r.metrics.map((m) => `
      <div class="metric" data-level="${m.level}">
        <div class="mv">${esc(m.value)}<small>${esc(m.unit)}</small></div>
        <div class="ml">${esc(m.label)}</div>
        <div class="md">${esc(m.detail)}</div>
      </div>`).join("")}</div>` : "";
    card.innerHTML = `
      <div class="ready-head">
        <div class="ready-icon">${icon(READY_ICON[r.call] || "question", 24)}</div>
        <div>
          <div class="ready-title">${esc(r.title)}</div>
          ${r.reason ? `<p class="ready-reason">${esc(r.reason)}</p>` : ""}
          <p class="ready-advice">${esc(r.advice)}</p>
        </div>
      </div>${metrics}`;
    $("readiness-footer").textContent = r.call === "unknown" && r.latest_night
      ? `Latest night in Garmin: ${niceDate(r.latest_night, { weekday: "long", day: "numeric", month: "short" })} morning.`
      : "Compared with your own last 30 days. Green = normal, orange = a bit off, red = well off.";
  } catch (err) {
    card.innerHTML = `<div class="ready-head"><p class="secondary">${esc(err.message)}</p></div>`;
  }
}

// --- 4. this week ------------------------------------------------------------------------------

function progressRow(label, done, planned) {
  const pct = planned ? Math.min(100, (done / planned) * 100) : 0;
  return `<div>
    <div class="prow-top"><span>${label}</span><span class="count">${done} of ${planned}</span></div>
    <div class="track"><span style="width: ${pct}%"></span></div>
  </div>`;
}

async function loadWeek() {
  try {
    const w = await api("/api/week-summary");
    $("week-rows").innerHTML = progressRow("Lifting sessions", w.lifts.done, w.lifts.planned) +
                               progressRow("Runs", w.runs.done, w.runs.planned);
    $("week-footer").textContent = w.maybe_not_uploaded
      ? "Some days look missed. If you trained, upload your Strong export in Settings."
      : w.last_strong_workout
        ? `Lifting from Strong, last workout ${niceDate(w.last_strong_workout)}. Runs from Garmin.`
        : "Upload your Strong export in Settings to track lifting sessions.";
  } catch (err) {
    $("week-rows").innerHTML = `<p class="secondary">${esc(err.message)}</p>`;
  }
}

// --- coach banner: Saturday review day, or a plan waiting for approval ---------------------------

async function loadCoachBanner() {
  try {
    const s = await api("/api/coach/status");
    let title = null, text = null;
    if (s.pending_plan) {
      title = "Your coach proposed a plan";
      text = "Review the changes and apply them.";
    } else if (s.is_saturday) {
      title = "It's review day";
      text = "Sync Garmin, upload Strong, then run your weekly review.";
    }
    $("coach-banner").hidden = !title;
    if (title) {
      $("coach-banner-title").textContent = title;
      $("coach-banner-text").textContent = text;
    }
  } catch { /* the banner is optional */ }
}

// --- start-up -----------------------------------------------------------------------------------

tabbar("today");
drawSyncButton(false);
$("sync-btn").addEventListener("click", syncNow);
$("weigh-form").addEventListener("submit", saveWeight);
loadToday();
loadSyncStatus();
api("/api/bodyweight").then(drawWeighFooter).catch(() => {});
loadReadiness();
loadWeek();
loadCoachBanner();
api("/api/health")
  .then(() => { $("health").textContent = "Server online"; })
  .catch(() => { $("health").textContent = "Server unreachable"; $("health").className = "negative"; });
