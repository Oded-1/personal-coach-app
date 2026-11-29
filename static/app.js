// Today page. Plain JavaScript, no framework: each section loads its data from
// our /api routes with fetch() and redraws itself when something changes.
// Shared helpers ($, api, toast, icon, dayHtml…) live in common.js.

// --- header -----------------------------------------------------------------------------

$("date-line").textContent = new Date().toLocaleDateString("en-GB", {
  weekday: "long", day: "numeric", month: "long",
});

// --- today's workout ---------------------------------------------------------------------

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

// --- log: weigh-in + sync ------------------------------------------------------------------

function timeAgo(iso) {
  if (!iso) return "Never synced";
  const minutes = Math.round((Date.now() - new Date(iso)) / 60000);
  if (minutes < 1) return "Synced just now";
  if (minutes < 60) return `Synced ${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `Synced ${hours} h ago`;
  const days = Math.round(hours / 24);
  return `Synced ${days} day${days > 1 ? "s" : ""} ago`;
}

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
    $("sync-status").textContent = s.running ? "Syncing…" : timeAgo(s.last_synced);
    // The app syncs by itself on start; if that's still running, check again shortly.
    if (s.running) setTimeout(loadSyncStatus, 3000);
  } catch { /* leave the status as it was */ }
}

async function syncNow() {
  drawSyncButton(true);
  $("sync-status").textContent = "Syncing…";
  try {
    const r = await api("/api/sync", { method: "POST" });
    $("sync-status").textContent = timeAgo(r.last_synced);
    toast(`Synced ${r.counts.activities} activities and ${r.counts.sleep} nights`);
  } catch (err) {
    toast(err.message, "bad");
    loadSyncStatus();
  } finally {
    drawSyncButton(false);
  }
}

// --- bodyweight -----------------------------------------------------------------------------

// A small line chart drawn as SVG by hand: a soft area, the line, a dashed
// average and today's point.
function chart(entries) {
  const pts = [...entries].reverse();                   // oldest → newest
  if (pts.length < 2) return "";
  const w = 300, h = 88;
  const vals = pts.map((e) => e.weight_kg);
  const min = Math.min(...vals) - 0.2, max = Math.max(...vals) + 0.2;
  const x = (i) => (i / (pts.length - 1)) * w;
  const y = (v) => 6 + (1 - (v - min) / (max - min)) * (h - 12);
  const avg = vals.reduce((a, b) => a + b, 0) / vals.length;
  const line = pts.map((e, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(e.weight_kg).toFixed(1)}`).join(" ");
  const area = `${line} L${w},${h} L0,${h} Z`;
  const last = pts.length - 1;
  return `<svg class="chart" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true">
      <path class="area" d="${area}"/>
      <line class="avg" x1="0" x2="${w}" y1="${y(avg)}" y2="${y(avg)}"/>
      <path class="line" d="${line}"/>
      <circle class="now" cx="${x(last)}" cy="${y(pts[last].weight_kg)}" r="5"/>
    </svg>
    <div class="chart-axis">
      <span>${niceDate(pts[0].date, { day: "numeric", month: "short" })}</span>
      <span>Average ${avg.toFixed(1)} kg</span>
      <span>${niceDate(pts[last].date, { day: "numeric", month: "short" })}</span>
    </div>`;
}

function drawWeights(data) {
  const latest = data.entries[0];
  const shown = data.avg_7d ?? latest?.weight_kg;
  $("bw-avg").innerHTML = shown != null ? `${shown.toFixed(1)}<span class="unit">kg</span>` : `–<span class="unit">kg</span>`;
  $("bw-count").textContent = data.entries.length ? `${data.entries.length} in 30 days` : "";

  // Weight going UP is good here (the goal is to gain), so up = green.
  const c = data.change_7d;
  $("bw-delta").innerHTML = c == null ? "" :
    `<span class="pill ${c > 0.05 ? "positive" : c < -0.05 ? "negative" : ""}">${c > 0 ? "+" : ""}${c.toFixed(2)} kg this week</span>`;

  $("bw-chart").innerHTML = data.entries.length > 1
    ? chart(data.entries)
    : '<p class="footnote secondary" style="margin-top: 16px">Weigh in each morning, before eating. The trend shows up after a few days.</p>';

  const list = $("bw-list");
  list.innerHTML = "";
  for (const e of data.entries.slice(0, 14)) {
    const row = document.createElement("div");
    row.className = "row";
    row.innerHTML = `<span>${niceDate(e.date, { weekday: "long", day: "numeric", month: "short" })}</span>
      <span class="value">${e.weight_kg.toFixed(1)} kg</span><button class="delete" type="button">Delete</button>`;
    row.querySelector("button").onclick = () => deleteWeight(e.date);
    list.appendChild(row);
  }

  if (latest) $("weight").placeholder = `${latest.weight_kg.toFixed(1)}`;
}

async function loadWeights() {
  try {
    drawWeights(await api("/api/bodyweight"));
  } catch (err) {
    toast(err.message, "bad");
  }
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
    drawWeights(data);
  } catch (err) {
    toast(err.message, "bad");
  } finally {
    button.disabled = false;
  }
}

async function deleteWeight(day) {
  if (!confirm(`Delete the weigh-in for ${niceDate(day)}?`)) return;
  try {
    drawWeights(await api(`/api/bodyweight/${day}`, { method: "DELETE" }));
    toast("Deleted");
  } catch (err) {
    toast(err.message, "bad");
  }
}

// --- start-up ---------------------------------------------------------------------------

tabbar("today");
drawSyncButton(false);
$("sync-btn").addEventListener("click", syncNow);
$("weigh-form").addEventListener("submit", saveWeight);
loadToday();
loadWeights();
loadSyncStatus();
api("/api/health")
  .then(() => { $("health").textContent = "Server online"; })
  .catch(() => { $("health").textContent = "Server unreachable"; $("health").className = "negative"; });
