// Home page logic. Plain JavaScript, no framework: each card loads its data from
// our /api routes with fetch() and redraws itself when something changes.

const $ = (id) => document.getElementById(id);

// fetch() wrapper: parses JSON and turns error responses into exceptions
// carrying the server's own message ({"error": "..."}).
async function api(path, options = {}) {
  const res = await fetch(path, options);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
  return data;
}

function show(el, text, kind) {
  el.textContent = text;
  el.className = "msg " + (kind || "");
}

function niceDate(iso) {
  // "2026-11-28" → "Sat 28 Nov". T12:00 avoids timezone edge cases shifting the day.
  return new Date(iso + "T12:00:00").toLocaleDateString(undefined, {
    weekday: "short", day: "numeric", month: "short",
  });
}

// --- Weigh-in -------------------------------------------------------------------

function drawWeights(data) {
  const trend = $("weigh-trend");
  if (data.avg_7d == null) {
    trend.textContent = "No weigh-ins yet. Log one each morning, after the bathroom, before eating.";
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
    show($("weigh-msg"), err.message, "bad");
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
    show($("weigh-msg"), `Saved ${data.saved.weight_kg.toFixed(1)} kg ✓`, "ok");
    input.value = "";
    drawWeights(data);
  } catch (err) {
    show($("weigh-msg"), err.message, "bad");
  } finally {
    button.disabled = false;
  }
}

async function deleteWeight(day) {
  if (!confirm(`Delete the weigh-in for ${niceDate(day)}?`)) return;
  try {
    drawWeights(await api(`/api/bodyweight/${day}`, { method: "DELETE" }));
    show($("weigh-msg"), "Deleted.", "");
  } catch (err) {
    show($("weigh-msg"), err.message, "bad");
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

$("today").textContent = new Date().toLocaleDateString(undefined, {
  weekday: "long", day: "numeric", month: "long",
});
$("weigh-form").addEventListener("submit", saveWeight);
$("strong-file").addEventListener("change", uploadStrong);
loadWeights();
api("/api/strong").then(drawStrong).catch((err) => show($("strong-msg"), err.message, "bad"));
api("/api/health")
  .then((d) => { $("health").textContent = d.status; $("health").className = "ok"; })
  .catch(() => { $("health").textContent = "unreachable"; $("health").className = "bad"; });
