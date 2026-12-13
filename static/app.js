// Today page: today's workout, quick log, readiness, this week.
// Each section loads its own data from our /api routes with fetch().
// Shared helpers ($, api, toast, icon, dayHtml, timeAgo…) live in common.js.

$("date-line").textContent = new Date().toLocaleDateString("en-GB", {
  weekday: "long", day: "numeric", month: "long",
});

// --- 1. today's workout ---------------------------------------------------------------------

const REASON_LABEL = { tired: "Tired", sick: "Sick", no_time: "No time", sore: "Sore", injury: "Injury", other: "Other" };
let skipOpen = false;

// What you actually did today, from Strong: each exercise, its sets, PRs and your notes.
function loggedHtml(w) {
  const prs = w.prs.length ? ` · 🏆 ${w.prs.length} PR${w.prs.length > 1 ? "s" : ""}` : "";
  // One green line on top: noticeable, not shouting. The details follow.
  return `<div class="logged-banner"><span class="done">✓ Done</span> · Logged in Strong · ${w.set_count} sets${prs}</div>
    <div class="logged">
    <ul>${w.exercises.map((e) => `<li>${esc(e.exercise)}${prBadge(e.pr)}<div class="sets">${esc(e.sets.join(", "))}</div></li>`).join("")}</ul>
    ${w.notes.map((n) => `<p class="note-line">📝 ${n.exercise ? `${esc(n.exercise)}: ` : ""}${esc(n.note)}</p>`).join("")}
  </div>`;
}

// "Did you do today's workout?" Done / Skipped (why?) / Did something else.
function checkinHtml(day, log) {
  if (log.workout) return "";                       // Strong already shows it was done
  // Run-only day: Garmin marks the run done when the watch syncs, so no "Did you do it?".
  if (!day.lifts.length && day.runs.length) return "";
  const c = log.checkin;
  if (c) {
    const text = c.status === "done" ? '<span class="ok">✓ Marked done</span> <span class="secondary footnote">Upload Strong to log the sets</span>'
      : c.status === "skipped" ? `<span class="skip">Skipped${c.reason ? ` · ${REASON_LABEL[c.reason] || c.reason}` : ""}</span>${c.note ? ` <span class="secondary footnote">${esc(c.note)}</span>` : ""}`
      : '<span class="skip">Did something else</span>';
    return `<div class="checkin"><div class="state"><div>${text}</div><button class="button" type="button" data-undo>Undo</button></div></div>`;
  }
  const isRest = !day.lifts.length && !day.runs.length;
  if (isRest) return "";
  return `<div class="checkin">
    <p class="q">Did you do it?</p>
    <div class="btns">
      <button class="button filled" type="button" data-check="done">Done ✓</button>
      <button class="button" type="button" data-check="skipped">Skipped</button>
      <button class="button" type="button" data-check="swapped">Did something else</button>
    </div>
    ${skipOpen ? `<div class="reasons">${Object.entries(REASON_LABEL).map(([k, v]) => `<button class="chip-btn" type="button" data-reason="${k}">${v}</button>`).join("")}</div>
      <input class="note" id="skip-note" placeholder="Anything to add? (optional)" maxlength="200">` : ""}
  </div>`;
}

async function checkIn(status, reason = null) {
  try {
    const note = $("skip-note")?.value || null;
    await api("/api/checkin", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status, reason, note }) });
    skipOpen = false;
    toast(status === "done" ? "Marked done. Upload Strong when you can." : status === "skipped" ? "Noted. Your coach will see why." : "Noted.");
    loadToday();
    loadWeek();
  } catch (err) {
    toast(err.message, "bad");
  }
}

// Planned runs show as blue "Easy run" pills under the title. Once Garmin has a run for
// today, the pill turns softly green with a ✓ and the distance: "✓ Easy run · 5.2 km".
function markRunsDone(card, runs = []) {
  card.querySelectorAll(".workout-head .pill.blue").forEach((pill, i) => {
    const r = runs[i];
    if (!r) return;
    pill.classList.replace("blue", "done");
    pill.textContent = `✓ ${pill.textContent} · ${r.km.toFixed(1)} km`;
    pill.title = `${r.minutes} min${r.pace ? `, ${r.pace} /km` : ""}${r.avg_hr ? `, avg HR ${r.avg_hr}` : ""}`;
  });
}

async function loadToday() {
  const card = $("workout");
  try {
    const [t, log] = await Promise.all([api("/api/today"), api("/api/today/log"), zonesReady]);
    const rest = !t.day.lifts.length && !t.day.runs.length;
    const planned = dayHtml(t.day);
    let body;
    if (log.workout) {
      // Done: show what you did first; the plan folds away underneath.
      body = loggedHtml(log.workout) + (planned ? `<details><summary>Show the plan</summary>${planned}</details>` : "");
    } else {
      body = (rest ? '<p class="rest-message">Nothing to lift today. Eat well and sleep early.</p>' : "") + planned;
    }
    // Check-in right under the title (not below a long plan), so you see it without scrolling.
    card.innerHTML = workoutHeadHtml(t.day) + checkinHtml(t.day, log) + body;
    markRunsDone(card, log.runs);
    card.querySelectorAll("[data-check]").forEach((b) => {
      b.onclick = () => {
        if (b.dataset.check === "skipped") { skipOpen = !skipOpen; loadToday(); return; }
        checkIn(b.dataset.check);
      };
    });
    card.querySelectorAll("[data-reason]").forEach((b) => { b.onclick = () => checkIn("skipped", b.dataset.reason); });
    card.querySelector("[data-undo]")?.addEventListener("click", async () => {
      await api(`/api/checkin/${isoDate(new Date())}`, { method: "DELETE" }).catch((e) => toast(e.message, "bad"));
      loadToday();
      loadWeek();
    });
  } catch (err) {
    card.innerHTML = `<div class="workout-head"><h2 class="workout-title">No plan</h2>
      <p class="workout-focus">${esc(err.message)}</p></div>`;
  }
}

// --- nudges: weigh in, new Strong export in Downloads -------------------------------------------

async function loadNudges() {
  const items = [];
  try {
    const [bw, st, bk] = await Promise.all([api("/api/bodyweight?days=1"), api("/api/strong"), api("/api/backup/status")]);
    if (bk.stale) {
      items.push(`<div class="nudge"><span>⚠️ No backup has worked for 2+ days.</span><a class="button" href="/settings">Check</a></div>`);
    }
    if (!bw.entries.some((e) => e.date === isoDate(new Date()))) {
      items.push(`<div class="nudge"><span>⚖️ You haven't weighed in today.</span><a class="button" href="#weigh-form" id="nudge-weigh">Weigh in</a></div>`);
    }
    if (st.auto_imported) toast(`Imported your new Strong export: ${st.auto_imported.sets} sets`);
    if (st.download && st.download.newer_than_import) {
      const when = new Date(st.download.modified_at).toLocaleString("en-GB", { weekday: "short", hour: "2-digit", minute: "2-digit" });
      items.push(`<div class="nudge"><span>New Strong export in Downloads (${when})</span><button class="button filled" type="button" id="nudge-import">Import</button></div>`);
    }
  } catch { /* nudges are optional */ }
  $("nudges").innerHTML = items.join("");
  $("nudge-weigh")?.addEventListener("click", (e) => { e.preventDefault(); $("weight").focus(); $("weight").scrollIntoView({ block: "center" }); });
  $("nudge-import")?.addEventListener("click", async (e) => {
    e.target.disabled = true;
    try {
      const r = await api("/api/strong/import-download", { method: "POST" });
      toast(`Imported ${r.result.sets} sets from ${r.result.workouts} workouts${r.result.notes ? ` and ${r.result.notes} notes` : ""}`);
      loadNudges(); loadToday(); loadWeek();
    } catch (err) {
      toast(err.message, "bad");
      e.target.disabled = false;
    }
  });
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
    loadNudges();                    // the "weigh in" nudge goes away
  } catch (err) {
    toast(err.message, "bad");
  } finally {
    button.disabled = false;
  }
}

// --- 2b. food today ------------------------------------------------------------------------------

const fmt = (n) => Math.round(n).toLocaleString("en-US");   // 1940 → "1,940"

function foodBar(label, done, target, unit = "") {
  const pct = target ? Math.min(100, (done / target) * 100) : 0;
  return `<div>
    <div class="prow-top"><span>${label}</span><span class="count">${fmt(done)} / ${fmt(target)}${unit}</span></div>
    <div class="track"><span style="width: ${pct}%"></span></div>
  </div>`;
}

// Kcal + protein so far today. Anything going wrong (no data, endpoint missing, offline)
// just shows "Nothing logged yet": this card must never break the Today page.
async function loadFood() {
  const rows = $("food-rows");
  const extra = $("food-extra");
  try {
    const d = await api(`/api/food/day?date=${isoDate(new Date())}`);
    if (!d.entries || !d.entries.length) throw new Error("empty");
    const t = d.totals, target = d.targets || { kcal: 2800, protein: 150 };
    rows.hidden = false;
    rows.innerHTML = foodBar("Calories", t.kcal, target.kcal) + foodBar("Protein", t.protein, target.protein, " g");
    extra.textContent = `Carbs ${fmt(t.carbs || 0)} g · Fat ${fmt(t.fat || 0)} g`;
  } catch {
    rows.hidden = true;
    extra.textContent = "Nothing logged yet";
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

// Opening the app syncs Garmin by itself if the last sync is over 2 hours old, then
// refreshes everything that depends on it (last night's readiness, runs this week).
async function autoSync() {
  try {
    const r = await api("/api/sync/auto", { method: "POST" });
    if (!r.started) return;
    drawSyncButton(true);
    $("sync-status").textContent = "Syncing…";
    const wait = async () => {
      const s = await api("/api/sync");
      if (s.running) { setTimeout(wait, 2500); return; }
      drawSyncButton(false);
      $("sync-status").textContent = timeAgo(s.last_synced, "Synced ");
      loadReadiness();
      loadWeek();
    };
    setTimeout(wait, 2500);
  } catch { /* the manual Sync button still works */ }
}

tabbar("today");
drawSyncButton(false);
$("sync-btn").addEventListener("click", syncNow);
$("weigh-form").addEventListener("submit", saveWeight);
$("log-workout").addEventListener("click", () => openLogWorkout(() => { loadToday(); loadWeek(); }));
// The whole Food card opens the Food tab; the "+ Food" link inside is its own link.
$("food-card").addEventListener("click", (e) => { if (!e.target.closest("a")) location.href = "/food"; });
$("food-card").addEventListener("keydown", (e) => { if (e.key === "Enter") location.href = "/food"; });
loadNudges();
loadToday();
loadFood();
loadSyncStatus();
autoSync();
api("/api/bodyweight").then(drawWeighFooter).catch(() => {});
loadReadiness();
loadWeek();
loadCoachBanner();
api("/api/health")
  .then(() => { $("health").textContent = "Server online"; })
  .catch(() => { $("health").textContent = "Server unreachable"; $("health").className = "negative"; });
