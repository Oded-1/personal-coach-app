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
    $("strong-caption").textContent = `Last import ${when}. Re-uploading is always safe: the newest export replaces the old one.`;
  }
}

async function uploadStrong(event) {
  const file = event.target.files[0];
  if (!file) return;
  toast(`Importing ${file.name}…`);
  try {
    // Send the raw file as the request body; the server parses it with parse_strong_csv.
    const s = await api("/api/strong/import", { method: "POST", body: file });
    toast(`Imported · ${s.sets} sets · ${s.workouts} workouts`);
    drawStrong(s);
  } catch (err) {
    toast(err.message, "bad");
  } finally {
    event.target.value = ""; // so choosing the same file again still triggers an upload
  }
}

// --- Garmin -------------------------------------------------------------------------------

function drawSync(lastSynced, busy) {
  $("garmin-last").textContent = lastSynced
    ? new Date(lastSynced).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" })
    : "Never";
  const btn = $("sync-btn");
  btn.innerHTML = `${icon("sync", 16)}<span>${busy ? "Syncing" : "Sync now"}</span>`;
  btn.classList.toggle("busy", busy);
  btn.disabled = busy;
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
    toast(`Synced · ${r.counts.activities} activities · ${r.counts.sleep} nights`);
  } catch (err) {
    toast(err.message, "bad");
    loadSync();
  }
}

// --- start-up -----------------------------------------------------------------------------

tabbar("settings");
drawTheme();
$("upload-icon").outerHTML = icon("upload", 16);
$("strong-file").addEventListener("change", uploadStrong);
$("sync-btn").addEventListener("click", syncNow);
api("/api/strong").then(drawStrong).catch((err) => toast(err.message, "bad"));
loadSync();
