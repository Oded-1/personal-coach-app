// Settings page: theme, Strong import, Garmin sync.

// --- theme --------------------------------------------------------------------------------

function drawTheme() {
  const current = getTheme();
  document.querySelectorAll("#theme button").forEach((b) => {
    b.setAttribute("aria-pressed", String(b.dataset.theme === current));
  });
}

document.querySelectorAll("#theme button").forEach((b) => {
  b.addEventListener("click", () => {
    setTheme(b.dataset.theme);
    drawTheme();
  });
});

// --- Strong -------------------------------------------------------------------------------

function drawStrong(s) {
  $("st-sets").textContent = s.sets || "0";
  $("st-workouts").textContent = s.workouts || "0";
  $("st-last").textContent = s.last_workout ? niceDate(s.last_workout, { day: "numeric", month: "short" }) : "–";
  if (s.imported_at) {
    const when = new Date(s.imported_at).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" });
    $("strong-caption").textContent = `Last imported ${when}. In Strong: Settings → Export Data. Re-uploading is always safe.`;
  }
}

async function uploadStrong(event) {
  const file = event.target.files[0];
  if (!file) return;
  toast(`Importing ${file.name}…`);
  try {
    // Send the raw file as the request body; the server parses it with parse_strong_csv.
    const s = await api("/api/strong/import", { method: "POST", body: file });
    toast(`Imported ${s.sets} sets from ${s.workouts} workouts`);
    drawStrong(s);
  } catch (err) {
    toast(err.message, "bad");
  } finally {
    event.target.value = ""; // so choosing the same file again still triggers an upload
  }
}

// --- Garmin -------------------------------------------------------------------------------

function drawSync(lastSynced, busy) {
  $("garmin-last").textContent = busy ? "Syncing…" : lastSynced
    ? new Date(lastSynced).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" })
    : "Never";
  $("sync-btn").disabled = busy;
}

async function loadSync() {
  try {
    const s = await api("/api/sync");
    drawSync(s.last_synced, s.running);
    if (s.running) setTimeout(loadSync, 3000);
  } catch (err) {
    toast(err.message, "bad");
  }
}

async function syncNow() {
  drawSync(null, true);
  try {
    const r = await api("/api/sync", { method: "POST" });
    drawSync(r.last_synced, false);
    toast(`Synced ${r.counts.activities} activities and ${r.counts.sleep} nights`);
  } catch (err) {
    toast(err.message, "bad");
    loadSync();
  }
}

// --- heart rate + watch -------------------------------------------------------------------

let appMaxHr = null;

async function loadWatchSettings() {
  try {
    const s = await api("/api/watch/status");
    appMaxHr = s.max_hr;
    $("maxhr").value = s.max_hr;
    $("iv-key").textContent = s.configured ? "Set" : "Missing";
    $("iv-key").className = `value ${s.configured ? "" : "negative"}`;
    $("iv-test").disabled = !s.configured;
  } catch (err) {
    toast(err.message, "bad");
  }
}

async function saveMaxHr(event) {
  event.preventDefault();
  try {
    const r = await api("/api/settings/max-hr", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ max_hr: parseInt($("maxhr").value, 10) }),
    });
    appMaxHr = r.max_hr;
    toast(`Max HR saved: ${r.max_hr} bpm. Re-send your week so the watch gets the new zones.`);
  } catch (err) {
    toast(err.message, "bad");
  }
}

async function testConnection() {
  const btn = $("iv-test");
  btn.disabled = true;
  btn.textContent = "Testing…";
  try {
    const r = await api("/api/watch/test", { method: "POST" });
    const yes = (ok) => (ok ? "Yes ✓" : "No");
    $("iv-garmin").textContent = yes(r.garmin_connected);
    $("iv-upload").textContent = yes(r.garmin_upload_workouts);
    $("iv-garmin").className = `value ${r.garmin_connected ? "positive" : "negative"}`;
    $("iv-upload").className = `value ${r.garmin_upload_workouts ? "positive" : "negative"}`;
    const same = r.run_max_hr === appMaxHr;
    $("iv-maxhr").textContent = r.run_max_hr ? `${r.run_max_hr} bpm${same ? " ✓" : ` (app: ${appMaxHr})`}` : "Not set";
    $("iv-maxhr").className = `value ${same ? "positive" : "negative"}`;
    toast(r.garmin_connected && r.garmin_upload_workouts ? "Connected. Ready to send workouts." : "Connected, but check the Garmin settings in intervals.icu.");
  } catch (err) {
    toast(err.message, "bad");
  } finally {
    btn.disabled = false;
    btn.textContent = "Test connection";
  }
}

// --- start-up -----------------------------------------------------------------------------

tabbar("settings");
drawTheme();
$("strong-file").addEventListener("change", uploadStrong);
$("sync-btn").addEventListener("click", syncNow);
api("/api/strong").then(drawStrong).catch((err) => toast(err.message, "bad"));
loadSync();
$("maxhr-form").addEventListener("submit", saveMaxHr);
$("iv-test").addEventListener("click", testConnection);
loadWatchSettings();
