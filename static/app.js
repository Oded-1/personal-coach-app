// Home page logic. Plain JavaScript, no framework: each section loads its data from
// our /api routes with fetch() and redraws itself when something changes.
// Shared helpers ($, api, toast, niceDate, esc, kindOf, dayHtml…) live in common.js.

// --- header ------------------------------------------------------------------------------

function greeting() {
  const h = new Date().getHours();
  if (h < 5) return "Late night";
  if (h < 12) return "Good morning";
  if (h < 18) return "Good afternoon";
  return "Good evening";
}

// --- 1. Today's workout ---------------------------------------------------------------

async function loadToday() {
  try {
    const t = await api("/api/today");
    const card = $("today-card");
    card.dataset.kind = kindOf(t.day);
    $("today-title").textContent = t.day.title;
    $("today-focus").textContent = t.day.focus;
    $("today-chips").innerHTML = statChips(t.day);
    const rest = !t.day.lifts.length && !t.day.runs.length;
    $("today-body").innerHTML = rest
      ? `<p class="rest-hero">Nothing to lift today. Eat well and get to bed early.</p>${dayHtml(t.day)}`
      : dayHtml(t.day);
  } catch (err) {
    $("today-title").textContent = "No plan loaded";
    $("today-focus").textContent = err.message;
    $("today-body").innerHTML = "";
  }
}

// --- 2. Sync ---------------------------------------------------------------------------

// Short on purpose ("2h ago"): it sits next to the Sync button on a phone.
function timeAgo(iso) {
  if (!iso) return "never";
  const minutes = Math.round((Date.now() - new Date(iso)) / 60000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  return `${Math.round(hours / 24)}d ago`;
}

function setSyncing(on) {
  $("sync-btn").classList.toggle("syncing", on);
  $("sync-btn").disabled = on;
  if (on) $("sync-status").textContent = "syncing";
}

async function loadSyncStatus() {
  try {
    const s = await api("/api/sync");
    setSyncing(s.running);
    if (!s.running) $("sync-status").textContent = timeAgo(s.last_synced);
    // The app syncs by itself on start; if that's still running, check again shortly.
    else setTimeout(loadSyncStatus, 3000);
  } catch {
    $("sync-status").textContent = "";
  }
}

async function syncNow() {
  setSyncing(true);
  try {
    const r = await api("/api/sync", { method: "POST" });
    $("sync-status").textContent = timeAgo(r.last_synced);
    toast(`Synced ✓  ${r.counts.activities} activities · ${r.counts.sleep} nights`, "ok");
  } catch (err) {
    toast(err.message, "bad");
    loadSyncStatus();
  } finally {
    setSyncing(false);
  }
}

// --- Bodyweight -------------------------------------------------------------------------

// A tiny line chart drawn as SVG by hand: no chart library needed for one line.
function sparkline(entries) {
  const pts = [...entries].reverse();           // oldest → newest
  if (pts.length < 2) return "";
  const w = 300, h = 64, pad = 4;
  const vals = pts.map((e) => e.weight_kg);
  const min = Math.min(...vals) - 0.3, max = Math.max(...vals) + 0.3;
  const x = (i) => pad + (i / (pts.length - 1)) * (w - pad * 2);
  const y = (v) => h - pad - ((v - min) / (max - min)) * (h - pad * 2);
  const line = pts.map((e, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(e.weight_kg).toFixed(1)}`).join(" ");
  const area = `${line} L${x(pts.length - 1).toFixed(1)},${h} L${x(0).toFixed(1)},${h} Z`;
  const last = pts.length - 1;
  return `<svg class="spark" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true">
    <!-- colors go in style="…": SVG attributes like stop-color="…" can't read CSS variables -->
    <defs>
      <linearGradient id="spark-stroke" x1="0" x2="1"><stop offset="0" style="stop-color: var(--accent-a)"/><stop offset="1" style="stop-color: var(--accent-b)"/></linearGradient>
      <linearGradient id="spark-fill" x1="0" x2="0" y1="0" y2="1"><stop offset="0" style="stop-color: var(--accent-a); stop-opacity: .28"/><stop offset="1" style="stop-color: var(--accent-a); stop-opacity: 0"/></linearGradient>
    </defs>
    <path d="${area}" fill="url(#spark-fill)"/>
    <path class="line" d="${line}" pathLength="1"/>
    <circle cx="${x(last)}" cy="${y(pts[last].weight_kg)}" r="4" style="fill: var(--accent-b)"/>
  </svg>`;
}

function drawWeights(data) {
  const latest = data.entries[0];
  const shown = data.avg_7d ?? latest?.weight_kg;
  $("weigh-avg").innerHTML = shown != null
    ? `${shown.toFixed(1)}<span class="unit">kg</span>` : `–<span class="unit">kg</span>`;
  $("weigh-caption").textContent = data.entries.length
    ? `7-day average · ${data.entries.length} weigh-in${data.entries.length > 1 ? "s" : ""} in the last 30 days`
    : "Weigh in each morning, after the bathroom, before eating.";

  const c = data.change_7d;
  $("weigh-delta").innerHTML = c == null ? "" :
    `<span class="delta ${c > 0.05 ? "up" : c < -0.05 ? "down" : "flat"}">${c > 0 ? "▲ +" : c < 0 ? "▼ " : ""}${c.toFixed(2)} kg / wk</span>`;

  $("weigh-spark").innerHTML = sparkline(data.entries);

  const list = $("weigh-list");
  list.innerHTML = "";
  for (const e of data.entries.slice(0, 14)) {
    const li = document.createElement("li");
    li.innerHTML = `<span>${niceDate(e.date)}</span><span>${e.weight_kg.toFixed(1)} kg
      <button class="x" title="Delete" aria-label="Delete ${e.date}">×</button></span>`;
    li.querySelector("button").onclick = () => deleteWeight(e.date);
    list.appendChild(li);
  }

  // Pre-fill the last weight as a hint, so you only change the decimals.
  if (latest) $("weight").placeholder = latest.weight_kg.toFixed(1);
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
    toast(`Saved ${data.saved.weight_kg.toFixed(1)} kg ✓`, "ok");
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

// --- Strong import --------------------------------------------------------------------

function drawStrong(s) {
  $("st-sets").textContent = s.sets || "0";
  $("st-workouts").textContent = s.workouts || "0";
  $("st-last").textContent = s.last_workout ? niceDate(s.last_workout, { day: "numeric", month: "short" }) : "–";
  if (s.imported_at) {
    const when = new Date(s.imported_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
    $("strong-caption").textContent = `Last import ${when}. Re-uploading is safe: the newest export replaces the old one.`;
  }
}

async function uploadStrong(event) {
  const file = event.target.files[0];
  if (!file) return;
  toast(`Importing ${file.name}…`);
  try {
    // Send the raw file as the request body; the server parses it with parse_strong_csv.
    const s = await api("/api/strong/import", { method: "POST", body: file });
    toast(`Imported ${s.sets} sets from ${s.workouts} workouts ✓`, "ok");
    drawStrong(s);
  } catch (err) {
    toast(err.message, "bad");
  } finally {
    event.target.value = ""; // so choosing the same file again still triggers an upload
  }
}

// --- Start-up -------------------------------------------------------------------------

$("greeting").textContent = greeting();
$("today-date").textContent = new Date().toLocaleDateString(undefined, {
  weekday: "long", day: "numeric", month: "long",
});
$("sync-btn").addEventListener("click", syncNow);
$("weigh-form").addEventListener("submit", saveWeight);
$("strong-file").addEventListener("change", uploadStrong);
loadToday();
loadSyncStatus();
loadWeights();
api("/api/strong").then(drawStrong).catch((err) => toast(err.message, "bad"));
api("/api/health")
  .then((d) => { $("health").textContent = d.status === "ok" ? "online ●" : d.status; $("health").className = "ok"; })
  .catch(() => { $("health").textContent = "unreachable"; $("health").className = "bad"; });
