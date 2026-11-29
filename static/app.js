// Home page logic. Plain JavaScript, no framework: each section loads its data from
// our /api routes with fetch() and redraws itself when something changes.
// Shared helpers ($, api, show, niceDate, esc, dayHtml) live in common.js.

// --- 1. Today's workout ---------------------------------------------------------------

async function loadToday() {
  try {
    const t = await api("/api/today");
    $("today-title").textContent = t.day.title;
    $("today-focus").textContent = t.day.focus;
    $("today-body").innerHTML = dayHtml(t.day);
    $("today-card").classList.toggle("rest", !t.day.lifts.length && !t.day.runs.length);
  } catch (err) {
    $("today-title").textContent = "Couldn't load today's plan";
    $("today-focus").textContent = err.message;
  }
}

// --- 2. Sync ---------------------------------------------------------------------------

function timeAgo(iso) {
  if (!iso) return "never synced";
  const minutes = Math.round((Date.now() - new Date(iso)) / 60000);
  if (minutes < 1) return "synced just now";
  if (minutes < 60) return `synced ${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `synced ${hours} h ago`;
  return `synced ${Math.round(hours / 24)} d ago`;
}

async function loadSyncStatus() {
  try {
    const s = await api("/api/sync");
    $("sync-status").textContent = s.running ? "syncing…" : timeAgo(s.last_synced);
    // The app syncs by itself on start; if that's still running, check again shortly.
    if (s.running) setTimeout(loadSyncStatus, 3000);
  } catch {
    $("sync-status").textContent = "";
  }
}

async function syncNow() {
  const btn = $("sync-btn");
  btn.disabled = true;
  $("sync-status").textContent = "syncing…";
  try {
    const r = await api("/api/sync", { method: "POST" });
    $("sync-status").textContent = timeAgo(r.last_synced);
    show($("action-msg"), `Synced: ${r.counts.activities} activities, ${r.counts.sleep} nights ✓`, "ok");
  } catch (err) {
    show($("action-msg"), err.message, "bad");
    loadSyncStatus();
  } finally {
    btn.disabled = false;
  }
}

// --- 2. Weigh-in + bodyweight card ---------------------------------------------------------

function drawWeights(data) {
  const trend = $("weigh-trend");
  if (data.avg_7d == null) {
    trend.textContent = "No weigh-ins yet. Weigh in each morning, after the bathroom, before eating.";
  } else {
    let text = `7-day average: ${data.avg_7d.toFixed(1)} kg`;
    if (data.change_7d != null) {
      const sign = data.change_7d > 0 ? "+" : "";
      text += ` · ${sign}${data.change_7d.toFixed(2)} kg vs last week`;
    }
    trend.textContent = text;
  }

  const list = $("weigh-list");
  list.innerHTML = "";
  for (const e of data.entries.slice(0, 7)) {
    const li = document.createElement("li");
    li.innerHTML = `<span>${niceDate(e.date)}</span><span>${e.weight_kg.toFixed(1)} kg
      <button class="x" title="Delete" aria-label="Delete ${e.date}">×</button></span>`;
    li.querySelector("button").onclick = () => deleteWeight(e.date);
    list.appendChild(li);
  }

  // Pre-fill the last weight as a hint, so you only change the decimals.
  if (data.entries.length) $("weight").placeholder = data.entries[0].weight_kg.toFixed(1);
}

async function loadWeights() {
  try {
    drawWeights(await api("/api/bodyweight"));
  } catch (err) {
    show($("action-msg"), err.message, "bad");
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
    show($("action-msg"), `Saved ${data.saved.weight_kg.toFixed(1)} kg ✓`, "ok");
    input.value = "";
    drawWeights(data);
  } catch (err) {
    show($("action-msg"), err.message, "bad");
  } finally {
    button.disabled = false;
  }
}

async function deleteWeight(day) {
  if (!confirm(`Delete the weigh-in for ${niceDate(day)}?`)) return;
  try {
    drawWeights(await api(`/api/bodyweight/${day}`, { method: "DELETE" }));
    show($("action-msg"), "Deleted.", "");
  } catch (err) {
    show($("action-msg"), err.message, "bad");
  }
}

// --- Strong import --------------------------------------------------------------------

function drawStrong(s) {
  if (!s.sets) {
    $("strong-status").textContent = "No workouts imported yet.";
    return;
  }
  let text = `${s.sets} sets · ${s.workouts} workouts · last workout ${niceDate(s.last_workout)}`;
  if (s.imported_at) {
    text += ` · imported ${new Date(s.imported_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}`;
  }
  $("strong-status").textContent = text;
}

async function uploadStrong(event) {
  const file = event.target.files[0];
  if (!file) return;
  show($("strong-msg"), `Importing ${file.name}…`, "");
  try {
    // Send the raw file as the request body; the server parses it with parse_strong_csv.
    const s = await api("/api/strong/import", { method: "POST", body: file });
    show($("strong-msg"), `Imported ${s.sets} sets from ${s.workouts} workouts ✓`, "ok");
    drawStrong(s);
  } catch (err) {
    show($("strong-msg"), err.message, "bad");
  } finally {
    event.target.value = ""; // so choosing the same file again still triggers an upload
  }
}

// --- Start-up -------------------------------------------------------------------------

$("today-date").textContent = new Date().toLocaleDateString(undefined, {
  weekday: "long", day: "numeric", month: "long",
});
$("sync-btn").addEventListener("click", syncNow);
$("weigh-form").addEventListener("submit", saveWeight);
$("strong-file").addEventListener("change", uploadStrong);
loadToday();
loadSyncStatus();
loadWeights();
api("/api/strong").then(drawStrong).catch((err) => show($("strong-msg"), err.message, "bad"));
api("/api/health")
  .then((d) => { $("health").textContent = d.status; $("health").className = "ok"; })
  .catch(() => { $("health").textContent = "unreachable"; $("health").className = "bad"; });
