// Settings page: setup checklist, theme, profile, coach, watch, Strong, Garmin,
// phone access, backup.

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

// --- profile -------------------------------------------------------------------------------

let appMaxHr = null;
let appLthr = null;

function drawZones(z) {
  $("zone-list").textContent = z.zones.map((x) => `${x.zone} ${x.bpm}`).join(" · ");
}
let profileData = null;

async function loadProfile() {
  try {
    const [p, w, z] = await Promise.all([api("/api/profile"), api("/api/watch/status"), api("/api/zones")]);
    profileData = p;
    appMaxHr = w.max_hr;
    appLthr = z.lthr;
    $("lthr").value = z.lthr;
    drawZones(z);
    $("p-height").value = p.height_cm ?? "";
    $("p-birth").value = p.birth_date ?? "";
    $("p-gmin").value = p.gain_min_kg_week;
    $("p-gmax").value = p.gain_max_kg_week;
    $("p-rest").value = p.rest_day;
    $("p-goal").value = p.goal;
    $("maxhr").value = w.max_hr;
    $("auto-send").checked = p.auto_send_garmin;
    $("iv-key").textContent = w.configured ? "Connected" : "Not set up";
    $("iv-key").className = `value ${w.configured ? "" : "negative"}`;
    $("iv-test").disabled = !w.configured;
    $("auto-send").disabled = !w.configured;
  } catch (err) {
    toast(err.message, "bad");
  }
}

// Three saves behind one button. If one fails, say which, so "saved" always means saved.
async function saveProfile(event) {
  event.preventDefault();
  const num = (id) => ($(id).value === "" ? null : Number($(id).value));
  await busy(event.target.querySelector('[type="submit"]'), async () => {
    let step = "your profile";
    try {
      await api("/api/profile", postJson({
        height_cm: num("p-height"), birth_date: $("p-birth").value || null,
        gain_min_kg_week: num("p-gmin"), gain_max_kg_week: num("p-gmax"),
        rest_day: $("p-rest").value, goal: $("p-goal").value,
      }));
      const newMax = parseInt($("maxhr").value, 10);
      if (newMax && newMax !== appMaxHr) {
        step = "your max heart rate";
        await api("/api/settings/max-hr", postJson({ max_hr: newMax }));
        appMaxHr = newMax;
      }
      // LTHR is what the zones (and the watch targets) are built on.
      const newLthr = parseInt($("lthr").value, 10);
      if (newLthr && newLthr !== appLthr) {
        step = "your threshold heart rate";
        await api("/api/settings/lthr", postJson({ lthr: newLthr }));
        appLthr = newLthr;
        drawZones(await api("/api/zones"));
        toast("Saved. Set the same threshold in intervals.icu, then send your week again.");
      } else {
        toast("Saved");
      }
      haptic("success");
    } catch (err) {
      toast(`Couldn't save ${step}: ${err.message}`, "bad");
    }
  });
}

async function saveAutoSend() {
  try {
    await api("/api/profile", postJson({ auto_send_garmin: $("auto-send").checked }));
    toast($("auto-send").checked ? "Applied coach plans will go to your watch automatically" : "Auto-send off");
  } catch (err) {
    toast(err.message, "bad");
    $("auto-send").checked = !$("auto-send").checked;
  }
}

// --- coach ---------------------------------------------------------------------------------

async function loadCoach() {
  try {
    const s = await api("/api/coach/status");
    const ended = s.login_days_left < 0;             // undefined < 0 is false
    $("coach-state").textContent = !s.ready ? "Not set up" : ended ? "Login ended" : "Ready ✓";
    $("coach-state").className = `value ${s.ready && !ended ? "positive" : "negative"}`;
    if (ACCOUNTS) $("coach-row").hidden = s.ready;              // only worth a line when something's wrong
    if (s.login_expires_at) {
      const when = new Date(s.login_expires_at).toLocaleDateString("en-GB", { day: "numeric", month: "short" });
      $("coach-expiry").textContent = ended ? `Ended ${when}` : `${when} (${s.login_days_left} day${s.login_days_left === 1 ? "" : "s"})`;
      $("coach-expiry").className = `value ${s.login_days_left <= 7 ? "negative" : ""}`;
    } else {
      $("coach-expiry").textContent = s.ready ? "Unknown" : "–";
    }
    if (s.warning) $("coach-footer").textContent = s.warning;
    else if (!s.ready && s.problem) $("coach-footer").textContent = s.problem;
    return s;
  } catch (err) {
    toast(err.message, "bad");
    return null;
  }
}

// Tokens = how much text the AI read and wrote. The price is what the coach would cost if it
// were paid per answer; on your own Claude plan it isn't.
async function loadUsage() {
  try {
    const u = await api("/api/usage");
    if (ACCOUNTS && !document.body.classList.contains("owner")) {
      const share = u.limit_usd ? Math.min(100, Math.ceil((u.cost_usd / u.limit_usd) * 100)) : null;
      $("ai-usage").textContent = !u.calls ? "None yet" : share == null ? String(u.calls) : `${u.calls} · ${share}% used`;
      return;
    }
    const big = u.tokens >= 1e6 ? `${(u.tokens / 1e6).toFixed(1)}M` : `${Math.round(u.tokens / 1000)}k`;
    $("ai-usage").textContent = u.calls ? `${u.calls} answers · ${big} tokens · ≈ $${u.cost_usd.toFixed(2)}` : "Nothing yet";
  } catch { $("ai-usage").textContent = "Couldn't load"; }
}

// --- watch ---------------------------------------------------------------------------------

async function testConnection() {
  const btn = $("iv-test");
  btn.disabled = true;
  btn.textContent = "Testing…";
  try {
    const r = await api("/api/watch/test", { method: "POST" });
    document.querySelectorAll("[data-tested]").forEach((r) => { r.hidden = false; });
    const yes = (ok) => (ok ? "Yes ✓" : "No");
    $("iv-garmin").textContent = yes(r.garmin_connected);
    $("iv-upload").textContent = yes(r.garmin_upload_workouts);
    $("iv-garmin").className = `value ${r.garmin_connected ? "positive" : "negative"}`;
    $("iv-upload").className = `value ${r.garmin_upload_workouts ? "positive" : "negative"}`;
    const same = r.run_max_hr === appMaxHr;
    $("iv-maxhr").textContent = r.run_max_hr ? `${r.run_max_hr} bpm${same ? " ✓" : ` (app: ${appMaxHr})`}` : "Not set";
    $("iv-maxhr").className = `value ${same ? "positive" : "negative"}`;
    // The watch targets are % of LTHR, and intervals.icu turns them into bpm with ITS LTHR.
    const sameLthr = r.run_lthr === appLthr;
    $("iv-lthr").textContent = r.run_lthr ? `${r.run_lthr} bpm${sameLthr ? " ✓" : ` (app: ${appLthr}, change it in intervals.icu)`}` : "Not set";
    $("iv-lthr").className = `value ${sameLthr ? "positive" : "negative"}`;
    toast(r.garmin_connected && r.garmin_upload_workouts ? "Connected. Ready to send workouts." : "Connected, but check the Garmin settings in intervals.icu.");
  } catch (err) {
    toast(err.message, "bad");
  } finally {
    btn.disabled = false;
    btn.textContent = "Test the connection";
  }
}

// --- Strong -------------------------------------------------------------------------------

function drawStrong(s) {
  $("st-sets").textContent = s.sets || "0";
  $("st-workouts").textContent = s.workouts || "0";
  $("st-last").textContent = s.last_workout ? niceDate(s.last_workout, { day: "numeric", month: "short" }) : "–";
  $("progress-from").value = s.progress_from || "";
  const parts = [];
  // The newest Strong data of any kind: a full export, or one workout shared after training.
  if (s.updated) {
    const when = new Date(s.updated.at).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" });
    const how = s.updated.how === "export" ? "full export" : `shared workout: ${s.updated.how.replace(/^workout:/, "")}`;
    parts.push(`Last updated ${when} (${how}).`);
  }
  parts.push("In Strong: Settings → Export Data (turn on notes so your coach can read them). Re-uploading is always safe.");
  parts.push(s.progress_from
    ? `Progress (charts, PRs, stalled lifts, the coach) counts from ${niceDate(s.progress_from, { day: "numeric", month: "short", year: "numeric" })}; older sets stay saved.`
    : "Progress counts all your history.");
  $("strong-caption").textContent = parts.join(" ");
  const btn = $("import-download");
  if (s.download) {
    const when = new Date(s.download.modified_at).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
    btn.hidden = false;
    btn.textContent = `Import ${s.download.name} from Downloads (${when})${s.download.newer_than_import ? " · new" : ""}`;
  } else {
    btn.hidden = true;
  }
}

async function loadStrong() {
  try {
    const s = await api("/api/strong");
    if (s.auto_imported) toast(`Imported your new Strong export: ${s.auto_imported.sets} sets`);
    drawStrong(s);
    return s;
  } catch (err) {
    toast(err.message, "bad");
    return null;
  }
}

function describeImport(r) {
  return r.kind === "workout"
    ? `${r.replaced ? "Updated" : "Added"} ${r.name} (${niceDate(r.date)}): ${r.sets} sets${r.problems.length ? `, skipped ${r.problems.length} line(s)` : ""}`
    : `Imported ${r.sets} sets from ${r.workouts} workouts${r.notes ? ` and ${r.notes} notes` : ""}`;
}

async function uploadStrong(event) {
  const file = event.target.files[0];
  if (!file) return;
  toast(`Importing ${file.name}…`);
  try {
    // The raw file is the request body; the server tells a full export from one workout.
    const s = await api("/api/strong/import", { method: "POST", body: file });
    toast(describeImport(s.result));
    await loadStrong();
    loadSetup();
  } catch (err) {
    toast(err.message, "bad");
  } finally {
    event.target.value = ""; // so choosing the same file again still triggers an upload
  }
}

async function importDownload() {
  const btn = $("import-download");
  btn.disabled = true;
  try {
    const s = await api("/api/strong/import-download", { method: "POST" });
    toast(describeImport(s.result));
    await loadStrong();
    loadSetup();
  } catch (err) {
    toast(err.message, "bad");
  } finally {
    btn.disabled = false;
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
    return s;
  } catch (err) {
    toast(err.message, "bad");
    return null;
  }
}

async function syncNow() {
  drawSync(null, true);
  try {
    const r = await api("/api/sync", { method: "POST" });
    drawSync(r.last_synced, false);
    toast(`Synced ${r.counts.activities} activities and ${r.counts.sleep} nights`);
    loadSetup();
  } catch (err) {
    toast(err.message, "bad");
    loadSync();
  }
}

// --- phone ---------------------------------------------------------------------------------

async function loadNetwork() {
  // Already opened from the home screen: nothing to explain.
  if (navigator.standalone || matchMedia("(display-mode: standalone)").matches) { $("phone-section").hidden = true; return; }
  try {
    const n = await api("/api/network");
    if (n.public_url) {
      $("lan-url").textContent = n.public_url;
      $("lan-footer").textContent = "Works anywhere. You log in with a code sent to your email, about once a month. Open it in Safari, then Share → Add to Home Screen to use it like an app.";
    } else if (n.tailscale_url) {
      $("lan-url").textContent = n.tailscale_url;
      $("lan-footer").textContent = "Works anywhere while Tailscale is on on your phone. Open it in Safari, then Share → Add to Home Screen to use it like an app.";
    } else if (n.lan_enabled && n.url) {
      $("lan-url").textContent = n.url;
      $("lan-footer").textContent = "On the same Wi-Fi, open this address in Safari, then Share → Add to Home Screen to use it like an app.";
    } else {
      $("lan-url").textContent = "Off";
      $("lan-footer").textContent = "Phone access is off. See “On your phone” in the README to turn it on.";
    }
  } catch { /* optional */ }
}

// --- notifications ---------------------------------------------------------------------------
// The phone subscribes with Apple's push service and gives us that subscription; the server
// sends through it (app/notify.py). iOS only allows this in the home-screen app, and only
// after a tap (that's why it's a button, not automatic).

function urlKey(b64) {          // the server's public key, in the byte form the browser wants
  const pad = "=".repeat((4 - (b64.length % 4)) % 4);
  const raw = atob((b64 + pad).replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
}

async function currentSub() {
  if (!("serviceWorker" in navigator) || !("PushManager" in window)) return null;
  const reg = await navigator.serviceWorker.getRegistration("/");
  return reg ? reg.pushManager.getSubscription() : null;
}

async function loadPush() {
  const supported = window.isSecureContext && "serviceWorker" in navigator && "PushManager" in window;
  let s;
  try { s = await api("/api/push"); } catch {
    if (!ACCOUNTS) return;
    $("push-state").textContent = "Couldn't load";
    $("push-btn").hidden = false;
    $("push-btn").textContent = "Try again";
    $("push-btn").onclick = loadPush;
    return;
  }
  const sub = supported ? await currentSub() : null;
  const on = Boolean(sub) && Notification.permission === "granted";
  $("push-state").textContent = on ? "On" : supported && Notification.permission === "denied" ? "Blocked" : "Off";
  $("push-kinds").innerHTML = Object.entries(s.kinds).map(([k, label]) =>
    `<label class="row"><span>${esc(label)}</span><input type="checkbox" class="toggle" data-kind="${k}"${s.prefs[k] ? " checked" : ""}></label>`).join("");
  $("push-kinds").querySelectorAll("[data-kind]").forEach((box) => {
    box.onchange = () => api("/api/push/prefs", postJson({ [box.dataset.kind]: box.checked })).then(() => { if (ACCOUNTS) toast("Saved"); })
      .catch((e) => { box.checked = !box.checked; toast(e.message, "bad"); });
  });
  $("push-btn").hidden = !supported;
  $("push-btn").textContent = on ? "Turn off on this device" : "Turn on notifications";
  $("push-btn").onclick = () => (on ? pushOff(sub) : pushOn(s.public_key));
  $("push-test").hidden = !s.devices.length;
  const others = s.devices.length ? ` On: ${s.devices.join(", ")}.` : "";
  $("push-footer").textContent = !supported
    ? "On iPhone: open the app from its home-screen icon (https address), then turn notifications on here."
    : Notification.permission === "denied"
      ? "Notifications are blocked: iPhone Settings → Notifications → Coach → Allow."
      : "Sent by the server, even when the app is closed." + others;
  if (ACCOUNTS) explainPush(supported, on, others);
}

// Says what to do next in each situation, and shows only the switches that do something.
function explainPush(supported, on, others) {
  const blocked = supported && Notification.permission === "denied";
  const apple = /iPhone|iPad/.test(navigator.userAgent) || (/Mac/.test(navigator.userAgent) && navigator.maxTouchPoints > 1);     // an iPad says it's a Mac
  const installed = navigator.standalone || matchMedia("(display-mode: standalone)").matches;
  $("push-kinds").hidden = !on;
  $("push-btn").hidden = !supported || blocked;
  $("push-test").hidden = !on;
  $("push-footer").textContent = blocked
    ? (apple ? "You said no to notifications before. To change that: iPhone Settings → Notifications → Coach → Allow."
      : "You said no to notifications before. To change that, allow them for this app in your phone's or browser's settings.")
    : !supported ? (apple && !installed ? "First put the app on your home screen: in Safari, tap Share, then Add to Home Screen. Open it from there and come back here."
      : "This browser can't show notifications.")
    : on ? "They also come when the app is closed." + others
    : "Only two: in the evening if today's workout isn't logged, and your weekly review on Saturday. You can switch off each one.";
}

async function pushOn(publicKey) {
  try {
    if (await Notification.requestPermission() !== "granted") { loadPush(); return; }
    const reg = await navigator.serviceWorker.register("/sw.js");
    await navigator.serviceWorker.ready;
    const sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: urlKey(publicKey) });
    const device = /iPhone/.test(navigator.userAgent) ? "iPhone" : /iPad/.test(navigator.userAgent) ? "iPad"
      : /Mac/.test(navigator.userAgent) ? "Mac" : "Browser";
    await api("/api/push/subscribe", postJson({ subscription: sub.toJSON(), device }));
    toast(ACCOUNTS ? "Notifications are on" : "Notifications on. Try “Send a test notification”.");
  } catch (err) {
    toast(err.message || "Couldn't turn notifications on.", "bad");
  }
  loadPush();
}

async function pushOff(sub) {
  try {
    if (sub) {
      await api("/api/push/unsubscribe", postJson({ endpoint: sub.endpoint }));
      await sub.unsubscribe();
    }
    toast("Notifications off on this device.");
  } catch (err) {
    toast(err.message, "bad");
  }
  loadPush();
}

$("push-test").addEventListener("click", async (e) => {
  e.target.disabled = true;
  try {
    const r = await api("/api/push/test", { method: "POST" });
    toast(`Sent to ${r.sent} device${r.sent === 1 ? "" : "s"}.`);
  } catch (err) {
    toast(err.message, "bad");
  } finally {
    e.target.disabled = false;
  }
});

// --- backups ---------------------------------------------------------------------------------

function whenText(iso) {
  return iso ? new Date(iso).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "Never";
}

async function loadBackup() {
  try {
    const b = await api("/api/backup/status");
    if (ACCOUNTS && b.last_ok) $("backed-up").textContent = `Last backed up ${whenText(b.last_ok)}, kept for 30 days. `;
    const last = b.last;
    $("backup-last").textContent = last
      ? `${whenText(last.at)} ${last.ok ? "✓" : "✗"}`
      : "Never";
    $("backup-last").classList.toggle("bad", !!(last && !last.ok) || b.stale);
    $("backup-error-row").hidden = !(last && last.error);
    $("backup-error").textContent = last?.error || "";
    $("backup-downloaded").textContent = whenText(b.downloaded_at);
    $("backup-footer").textContent = b.automatic
      ? "Everything is backed up every night at 04:00 and before every update, and kept for 30 days. Download your own copy now and then too."
      : ACCOUNTS ? "Everything is backed up every night and kept for 30 days. You can download your own copy too."
      : "Each backup has everything. On your Mac, backups only happen when you press the button; on the server they run every night.";
  } catch { /* optional */ }
}

async function backupNow(e) {
  e.target.disabled = true;
  e.target.textContent = "Backing up…";
  try {
    const r = await api("/api/backup/run", { method: "POST" });
    toast(r.ok ? "Backed up" : r.error, r.ok ? undefined : "bad");
  } catch (err) {
    toast(err.message, "bad");
  }
  e.target.disabled = false;
  e.target.textContent = "Back up now";
  loadBackup();
}

$("backup-btn").addEventListener("click", backupNow);

// --- the coach's notebook --------------------------------------------------------------------

const NOTE_KIND = { preference: "What you asked for", injury: "Injuries and limits", decision: "Agreed", experiment: "Experiments" };
const shortDay = (d) => niceDate(d, { day: "numeric", month: "short" });

function drawNotes(book) {
  const groups = Object.entries(NOTE_KIND).map(([kind, label]) => {
    const notes = book.notes.filter((n) => n.kind === kind);
    if (!notes.length) return "";
    return `<div class="note-group">${label}</div>` + notes.map((n) => `
      <button class="row stalled-row note-row" type="button" data-note="${n.id}">
        <div><div class="what">${esc(n.text)}</div>
        <div class="sub">${n.check_on ? `Check on ${shortDay(n.check_on)}` : `Since ${shortDay(n.started_on)}`}${n.source === "coach" ? " · written by your coach" : ""}</div></div>
        ${icon("right", 14)}
      </button>`).join("");
  }).join("");
  const past = book.past_experiments.length ? `<details class="more"><summary>Finished experiments (${book.past_experiments.length})</summary>
    ${book.past_experiments.map((n) => `<div class="row"><div><div class="what">${esc(n.text)}</div><div class="sub">${esc(n.result || "Removed")}</div></div></div>`).join("")}</details>` : "";
  $("notes").innerHTML = `
    ${book.due ? `<div class="row note-check"><span>Still want all of these?</span><button class="button filled" id="notes-ok" type="button">All still right</button></div>` : ""}
    ${groups || `<div class="row"><span class="secondary">Nothing yet. Tell your coach how you like to train, or add it here.</span></div>`}
    ${past}
    <button class="row row-button" id="note-add" type="button">Add a note…</button>`;
  $("notes").querySelectorAll("[data-note]").forEach((b) => {
    b.onclick = () => openNoteSheet(book.notes.find((n) => n.id === Number(b.dataset.note)));
  });
  $("note-add").onclick = () => openNoteSheet(null);
  if (book.due) {
    $("notes-ok").onclick = (e) => busy(e.target, async () => {
      try {
        drawNotes(await api("/api/notes/checked", { method: "POST" }));
        toast("Good. I'll ask again in a month.");
      } catch (err) { toast(err.message, "bad"); }
    });
  }
}

// note = null adds a new one.
function openNoteSheet(note) {
  const kinds = [["preference", "I want"], ["injury", "Injury"], ...(ACCOUNTS ? [] : [["decision", "Agreed"]])];   // experiments: the coach starts those
  const sheet = openSheet({
    title: note ? NOTE_KIND[note.kind] : "Add a note", guard: true,
    body: `${note ? "" : `<div class="segmented" role="group" aria-label="Kind of note">${kinds.map(([k, v], i) =>
        `<button type="button" data-kind="${k}" aria-pressed="${i === 0}">${v}</button>`).join("")}</div>`}
      <textarea class="note-input" id="note-text" rows="4" maxlength="300" aria-label="Note" placeholder="${ACCOUNTS ? "e.g. No lunges, I don't like them" : "e.g. Bench press first on every push day"}">${esc(note?.text || "")}</textarea>
      ${note?.check_on ? `<label class="row"><span>Check on</span><input class="date-input" id="note-check" type="date" value="${attr(note.check_on)}"></label>` : ""}`,
    foot: `<div class="note-actions">${note ? `<button class="button large negative" id="note-remove" type="button">Remove</button>` : ""}
      <button class="button filled large" id="note-save" type="button">Save</button></div>`,
  });
  let kind = "preference";
  const box = sheet.querySelector("#note-text"), save = sheet.querySelector("#note-save");
  if (ACCOUNTS) {
    const ready = () => { save.disabled = !box.value.trim(); };
    box.addEventListener("input", ready);
    ready();
    if (!note) focusSoon(box);
  }
  sheet.querySelectorAll("[data-kind]").forEach((b) => {
    b.onclick = () => {
      kind = b.dataset.kind;
      sheet.querySelectorAll("[data-kind]").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
      if (ACCOUNTS) box.placeholder = kind === "injury" ? "e.g. My left knee hurts when I squat deep" : "e.g. No lunges, I don't like them";
    };
  });
  const send = (button, path, body, done) => busy(button, async () => {
    try {
      drawNotes(await api(path, body ? postJson(body) : { method: "POST" }));
      closeSheet(sheet);
      done();
    } catch (err) { toast(err.message, "bad"); }
  });
  const text = () => sheet.querySelector("#note-text").value;
  sheet.querySelector("#note-save").onclick = (e) => send(e.target, note ? `/api/notes/${note.id}` : "/api/notes",
    note ? { text: text(), check_on: sheet.querySelector("#note-check")?.value || null } : { text: text(), kind },
    () => { haptic("success"); toast("Saved. Your coach follows it from now on."); });
  if (note) {
    sheet.querySelector("#note-remove").onclick = (e) => {
      if (!confirm("Remove this note? Your coach stops following it.")) return;
      send(e.target, `/api/notes/${note.id}/end`, null, () => toast("Removed"));
    };
  }
}

async function loadNotes() {
  try {
    drawNotes(await api("/api/notes"));
    // Opened from "Go over them" on Today: the section only has its real height now.
    if (location.hash === "#notebook") $("notebook").scrollIntoView({ block: "start" });
  } catch (err) {
    $("notes").innerHTML = `<div class="row"><span class="secondary">${esc(err.message)}</span><button class="button" id="notes-retry" type="button">Try again</button></div>`;
    $("notes-retry").onclick = loadNotes;
  }
}

// --- first-run checklist ------------------------------------------------------------------------

async function loadSetup() {
  try {
    const [sync, st, bw, coach, watch] = await Promise.all([
      api("/api/sync"), api("/api/strong"), api("/api/bodyweight?days=30"), api("/api/coach/status"), api("/api/watch/status"),
    ]);
    const items = [
      [!!sync.last_synced, "Garmin synced", "Connect Garmin (see the README), then sync"],
      [st.sets > 0, "Strong workouts imported", "Upload your Strong export below"],
      [bw.entries.length > 0, "First weigh-in", "Weigh in on the Today tab"],
      [coach.ready, "Coach ready", "Set up the coach (see the README)"],
      [watch.configured, "Watch connected", "Connect your watch (see the README)"],
    ];
    const missing = items.filter(([ok]) => !ok).length;
    $("setup-section").hidden = missing === 0;
    $("setup").innerHTML = items.map(([ok, done, todo]) =>
      `<div class="row"><span>${ok ? "✓" : "○"} ${esc(ok ? done : todo)}</span></div>`).join("");
  } catch { /* the checklist is optional */ }
}

// --- with accounts: watch, answers, people ----------------------------------------------------------

// What matters first: you, your watch, reminders. Rare things last. The single-person page keeps its own order.
function orderSections() {
  const footer = document.querySelector("main > footer");
  ["about", "food-settings", "watch", "push-section", "look-section", "notebook", "other-apps", "strong-section", "coach-section",
    "people-section", "backup-section", "data-section"].forEach((id, n) => {
    $(id).style.setProperty("--i", Math.min(n + 1, 6));
    footer.before($(id));
  });
}

async function loadAccounts() {
  try {
    const [watch, p, me] = await Promise.all([api("/api/devices"), api("/api/profile"), api("/api/me")]);
    drawWatches($("watches"), watch, () => {});
    $("me-name").textContent = me.email ? `${me.name} · ${me.email}` : me.name;
    $("me-goal").textContent = me.goal || "–";
    $("me-days").textContent = [p.days_per_week && `${p.days_per_week} day${p.days_per_week === 1 ? "" : "s"} a week`, p.session_minutes && `${p.session_minutes} min`].filter(Boolean).join(" · ") || "–";
    $("doctor-row").hidden = !p.health.length;
    document.querySelectorAll("[data-pref]").forEach((box) => {
      const key = box.dataset.pref, toggle = box.type === "checkbox";
      let saved = p[key];
      if (toggle) box.checked = saved; else box.value = saved || "direct";
      box.onchange = async () => {
        const value = toggle ? box.checked : box.value;
        box.disabled = true;
        try {
          await api("/api/profile", postJson({ [key]: value }));
          saved = value;
          prefSaved(key, value);
        } catch (err) {
          if (toggle) box.checked = saved; else box.value = saved;
          toast(err.message, "bad");
        }
        box.disabled = false;
      };
    });
    if (HAS("food")) loadTargets();
    if (location.hash === "#watch") $("watch").scrollIntoView({ block: "start" });
  } catch (err) {
    $("watches").innerHTML = `<button class="row row-button" type="button">Couldn't load. Tap to try again</button>`;
    $("watches").firstChild.onclick = loadAccounts;
  }
}

// Tabs and sections come and go with some answers. Done in place, so the page doesn't jump back to the top.
function prefSaved(key, value) {
  const off = { track_food: "no-food", uses_strong: "no-strong" }[key];
  if (off) document.body.classList.toggle(off, !value);
  if (key === "track_food") {
    document.querySelector(".tabbar").remove();
    tabbar("settings");
    if (value) loadTargets();
    toast(value ? "The Food tab is there now" : "The Food tab is gone. What you logged stays.");
  } else if (key === "doctor_ok" && value) {
    toast("Good. Your plan can be more than walks now.", "", { label: "Ask for one",
      run: () => { location.href = `/coach?ask=${encodeURIComponent("My doctor said training is fine. Can you write me a new plan?")}`; } });
  } else toast(key === "tone" ? "Saved. You'll hear it in the next answer." : "Saved");
}

// --- the daily food goal ---

let targets = null;

async function loadTargets() {
  try {
    targets = (await api("/api/food/day")).targets;
    $("targets-now").textContent = `${int(targets.kcal)} kcal · ${int(targets.protein)} g protein`;
  } catch { $("targets-now").textContent = "Couldn't load"; }
}

function openTargets() {
  if (!targets) { loadTargets(); return; }
  const sheet = openSheet({ title: "Daily goal", guard: true,
    body: `<div class="target-grid">
        <label>Calories (kcal)<input class="note-input" id="tg-kcal" type="number" inputmode="numeric" min="1000" max="6000" value="${Math.round(targets.kcal)}"></label>
        <label>Protein (g)<input class="note-input" id="tg-protein" type="number" inputmode="numeric" min="30" max="350" value="${Math.round(targets.protein)}"></label></div>
      <p class="footnote secondary">The app worked these out from your answers in the setup. Not sure? Leave them, or ask your coach.</p>`,
    foot: `<button class="button filled large" type="button" id="tg-save">Save</button>` });
  sheet.querySelector("#tg-save").onclick = (e) => busy(e.currentTarget, async () => {
    const kcal = Number(sheet.querySelector("#tg-kcal").value), protein = Number(sheet.querySelector("#tg-protein").value);
    if (!kcal || !protein) { toast("Fill in both numbers.", "bad"); return; }
    await api("/api/food/targets", postJson({ kcal, protein }));
    await loadTargets();
    closeSheet(sheet);
    haptic("success");
    toast("Saved");
  }).catch((err) => toast(err.message, "bad"));
}

function drawPeople(r) {
  $("people").innerHTML = r.people.map((p) => `<div class="row${p.active ? "" : " person-off"}"><div><div>${esc(p.name)}</div>
      <div class="footnote secondary">${esc(p.email)}<br>${p.last_seen ? `Last here ${niceDate(p.last_seen.slice(0, 10))}` : "Hasn't logged in yet"} · AI $${p.ai_cost_usd.toFixed(2)} this month</div></div>
      ${p.owner ? "" : `<button class="button" type="button" data-person="${p.id}" data-on="${p.active}">${p.active ? "Switch off" : "Switch on"}</button>`}</div>`).join("")
    + '<button class="row row-button" type="button" id="person-add">Add somebody…</button>';
  $("people-footer").textContent = `Everyone has their own data; you only see this list. Budget: $${r.limit_usd.toFixed(2)} of AI per person a month. A new person also has to be let in at Cloudflare.`
    + (r.ai_paid ? "" : " Before you add anyone: the AI key is still on Google's free version, where people at Google may read what's sent.");
  $("demo-back").hidden = !r.has_demo;
  $("demo-new").onclick = () => {
    if (!r.has_demo || confirm("Start a fresh try? Your last one is deleted. Your own data isn't touched.")) demoStep("new");
  };
  $("demo-back").onclick = () => demoStep("back");
  $("people").querySelectorAll("[data-person]").forEach((b) => {
    b.onclick = () => {
      const on = b.dataset.on === "true";
      if (on && !confirm("Switch this person off? They can't get in any more. Their data stays.")) return;
      busy(b, async () => drawPeople(await api(`/api/people/${b.dataset.person}`, postJson({ active: !on })))).catch((err) => toast(err.message, "bad"));
    };
  });
  $("person-add").onclick = () => {
    const sheet = openSheet({ title: "Add somebody", guard: true,
      body: `<input class="note-input" id="np-name" placeholder="First name" aria-label="First name" maxlength="40">
        <input class="note-input" id="np-email" type="email" placeholder="Their email" aria-label="Their email" autocapitalize="off" autocomplete="off">
        <p class="footnote secondary">They log in with a code sent to this email, so there's no password. Also add the email in Cloudflare.</p>`,
      foot: `<button class="button filled large" type="button" id="np-save">Add</button>` });
    sheet.querySelector("#np-save").onclick = (e) => busy(e.currentTarget, async () => {
      drawPeople(await api("/api/people", postJson({ name: sheet.querySelector("#np-name").value, email: sheet.querySelector("#np-email").value })));
      closeSheet(sheet);
      toast("Added");
    }).catch((err) => toast(err.message, "bad"));
  };
}

const loadPeople = () => api("/api/people").then(drawPeople).catch((err) => { $("people").innerHTML = `<div class="row"><span class="secondary">${esc(err.message)}</span></div>`; });

// --- start-up -----------------------------------------------------------------------------

tabbar("settings");
drawTheme();
$("profile-form").addEventListener("submit", saveProfile);
$("auto-send").addEventListener("change", saveAutoSend);
$("strong-file").addEventListener("change", uploadStrong);

// Progress start date: saved as soon as you pick a day (empty = all history).
$("progress-from").max = new Date().toLocaleDateString("en-CA");      // YYYY-MM-DD, local time
$("progress-from").addEventListener("change", async (e) => {
  try {
    const r = await api("/api/progress/start", postJson({ start: e.target.value || null }));
    toast(r.progress_from ? `Progress counts from ${niceDate(r.progress_from, { day: "numeric", month: "short", year: "numeric" })}` : "Progress counts all history");
    loadStrong();
  } catch (err) {
    toast(err.message, "bad");
  }
});
$("import-download").addEventListener("click", importDownload);
$("log-workout").addEventListener("click", () => openLogWorkout(() => { loadStrong(); loadSetup(); }));
$("sync-btn").addEventListener("click", syncNow);
$("iv-test").addEventListener("click", testConnection);
if (ACCOUNTS) {
  orderSections();
  $("targets-btn").addEventListener("click", openTargets);
  loadAccounts();
  watchResult();
  if (document.body.classList.contains("owner")) loadPeople();
}
if (!ACCOUNTS) loadProfile();
loadNotes();
loadCoach();
loadUsage();
loadStrong();
loadSync();
if (!ACCOUNTS) loadNetwork();
loadBackup();
loadPush();
if (!ACCOUNTS) loadSetup();
onReturn(() => { loadCoach(); loadStrong(); loadSync(); loadBackup(); loadPush(); });
