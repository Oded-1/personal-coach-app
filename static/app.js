// Today page. Plain JavaScript, no framework: each section loads its data from
// our /api routes with fetch() and redraws itself when something changes.
// Shared helpers ($, api, toast, icon, dayHtml…) live in common.js.

let lastSynced = null;   // remembered so the status line can show it next to the weigh-in

// --- header -----------------------------------------------------------------------------

function drawStamp() {
  const now = new Date();
  $("stamp").textContent = now.toLocaleDateString("en-GB", { weekday: "short", day: "2-digit", month: "short" });
  $("dt-wd").textContent = now.toLocaleDateString("en-GB", { weekday: "short" });
  $("dt-d").textContent = now.getDate();
}

// --- 01 today ---------------------------------------------------------------------------

async function loadToday() {
  try {
    const t = await api("/api/today");
    $("today-title").textContent = t.day.title;
    $("today-focus").textContent = t.day.focus;
    $("today-meta").innerHTML = metaHtml(t.day);
    const rest = !t.day.lifts.length && !t.day.runs.length;
    $("today-body").innerHTML = rest
      ? `<p class="day-note">Nothing to lift. Eat well, walk, sleep early.</p>${dayHtml(t.day)}`
      : dayHtml(t.day);
  } catch (err) {
    $("today-title").textContent = "No plan";
    $("today-focus").textContent = err.message;
    $("today-body").innerHTML = "";
  }
}

// --- 02 log: sync + weigh-in ---------------------------------------------------------------

function timeAgo(iso) {
  if (!iso) return "never";
  const minutes = Math.round((Date.now() - new Date(iso)) / 60000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  return `${Math.round(hours / 24)}d ago`;
}

function drawSyncButton(busy) {
  const btn = $("sync-btn");
  btn.innerHTML = `${icon("sync", 16)}<span>${busy ? "Syncing" : "Sync"}</span>`;
  btn.classList.toggle("busy", busy);
  btn.disabled = busy;
}

function drawQuickStatus(latestWeight) {
  const parts = [`Garmin ${timeAgo(lastSynced)}`];
  if (latestWeight) parts.push(`last weigh-in ${latestWeight.weight_kg.toFixed(1)} kg, ${niceDate(latestWeight.date, { weekday: "short" })}`);
  $("quick-status").textContent = parts.join(" · ");
}

async function loadSyncStatus() {
  try {
    const s = await api("/api/sync");
    lastSynced = s.last_synced;
    drawSyncButton(s.running);
    drawQuickStatus(window.latestWeight);
    // The app syncs by itself on start; if that's still running, check again shortly.
    if (s.running) setTimeout(loadSyncStatus, 3000);
  } catch { /* the status line just stays as it was */ }
}

async function syncNow() {
  drawSyncButton(true);
  try {
    const r = await api("/api/sync", { method: "POST" });
    lastSynced = r.last_synced;
    toast(`Synced · ${r.counts.activities} activities · ${r.counts.sleep} nights`);
  } catch (err) {
    toast(err.message, "bad");
  } finally {
    drawSyncButton(false);
    drawQuickStatus(window.latestWeight);
  }
}

// --- 03 bodyweight ------------------------------------------------------------------------

// A small line chart drawn as SVG by hand: points, a dashed average line, today in accent.
function chart(entries) {
  const pts = [...entries].reverse();                   // oldest → newest
  if (pts.length < 2) return "";
  const w = 300, h = 72;
  const vals = pts.map((e) => e.weight_kg);
  const min = Math.min(...vals) - 0.2, max = Math.max(...vals) + 0.2;
  const x = (i) => (i / (pts.length - 1)) * w;
  const y = (v) => h - ((v - min) / (max - min)) * h;
  const avg = vals.reduce((a, b) => a + b, 0) / vals.length;
  const line = pts.map((e, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(e.weight_kg).toFixed(1)}`).join(" ");
  const dots = pts.map((e, i) => i === pts.length - 1
    ? `<circle class="now" cx="${x(i)}" cy="${y(e.weight_kg)}" r="4"/>`
    : `<circle class="pt" cx="${x(i)}" cy="${y(e.weight_kg)}" r="2.5"/>`).join("");
  return `<svg class="chart" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true">
      <line class="grid" x1="0" x2="${w}" y1="${y(avg)}" y2="${y(avg)}"/>
      <path class="line" d="${line}"/>${dots}
    </svg>
    <div class="chart-axis"><span>${niceDate(pts[0].date, { day: "numeric", month: "short" })}</span>
      <span>avg ${avg.toFixed(1)}</span><span>${niceDate(pts[pts.length - 1].date, { day: "numeric", month: "short" })}</span></div>`;
}

function drawWeights(data) {
  const latest = data.entries[0];
  window.latestWeight = latest;
  const shown = data.avg_7d ?? latest?.weight_kg;
  $("bw-avg").innerHTML = shown != null ? `${shown.toFixed(1)}<span class="u">kg</span>` : `–<span class="u">kg</span>`;
  $("bw-caption").textContent = data.entries.length
    ? `7-day average · ${data.entries.length} weigh-in${data.entries.length > 1 ? "s" : ""} / 30 days`
    : "Weigh in each morning, before eating.";

  // Weight going UP is good here (the goal is to gain), so up = green.
  const c = data.change_7d;
  $("bw-delta").className = `delta ${c == null ? "" : c > 0.05 ? "up" : c < -0.05 ? "down" : "flat"}`;
  $("bw-delta").innerHTML = c == null ? "" : `${c > 0 ? "+" : ""}${c.toFixed(2)} kg<small>vs last week</small>`;

  $("bw-chart").innerHTML = chart(data.entries);

  const list = $("bw-list");
  list.innerHTML = "";
  for (const e of data.entries.slice(0, 14)) {
    const li = document.createElement("li");
    li.innerHTML = `<span>${niceDate(e.date)}</span><span>${e.weight_kg.toFixed(1)} kg<button class="x" title="Delete" aria-label="Delete ${e.date}">×</button></span>`;
    li.querySelector("button").onclick = () => deleteWeight(e.date);
    list.appendChild(li);
  }

  if (latest) $("weight").placeholder = latest.weight_kg.toFixed(1);
  drawQuickStatus(latest);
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
    toast(`Saved · ${data.saved.weight_kg.toFixed(1)} kg`);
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
drawStamp();
drawSyncButton(false);
$("sync-btn").addEventListener("click", syncNow);
$("weigh-form").addEventListener("submit", saveWeight);
loadToday();
loadWeights();
loadSyncStatus();
api("/api/health")
  .then(() => { $("health").textContent = "● Server online"; })
  .catch(() => { $("health").textContent = "Server unreachable"; $("health").className = "bad"; });
