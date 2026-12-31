// Today page: today's workout, quick log, readiness, this week.
// Each section loads its own data from our /api routes with fetch().
// Shared helpers ($, api, toast, icon, dayHtml, timeAgo…) live in common.js.

$("date-line").textContent = new Date().toLocaleDateString("en-GB", {
  weekday: "long", day: "numeric", month: "long",
});

// --- 1. today's workout ---------------------------------------------------------------------

// One line under the title: where today's workout stands. Strong tells us when it's done, so
// there's nothing to tick off by hand; only a skip (with its reason) comes from you.
function stateHtml(day, log) {
  if (log.workout) return loggedBanner(log.workout);
  if (!day.lifts.length) return "";                   // rest or a run: Garmin marks runs by itself
  if (ACCOUNTS && log.checkin?.status === "done") return `<div class="state-line done">${icon("check", 16)}<span><strong>Done</strong></span><button class="button small" type="button" data-undo>Undo</button></div>`;
  if (log.checkin?.status === "skipped") {
    const why = [REASON_LABEL[log.checkin.reason], log.checkin.note].filter(Boolean).map(esc).join(" · ");
    return `<div class="state-line skip"><span><strong>Skipped</strong>${why ? ` · ${why}` : ""}</span><button class="button small" type="button" data-undo>Undo</button></div>`;
  }
  if (ACCOUNTS) return "";                            // the Track button says it already
  return `<div class="state-line"><span class="ring"></span><span>Not uploaded yet</span><button class="button small" type="button" data-add>Add</button></div>`;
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

// With accounts: the button that starts (or goes on with) a workout, above today's plan.
function trackHtml(day, log) {
  if (!ACCOUNTS) return "";
  if (trackingNow()) return '<div class="tk-start"><button class="button filled large" type="button" data-track>Continue your workout</button></div>';
  if (log.workout) return '<div class="tk-start"><button class="button" type="button" data-edit>Change it</button> <button class="button" type="button" data-track>Track another</button></div>';
  if (log.checkin) return "";
  return day.lifts.length ? '<div class="tk-start"><button class="button filled large" type="button" data-track>Track workout</button></div>'
    : '<div class="tk-start"><button class="button" type="button" data-track>Track a workout anyway</button></div>';
}

// Set up, but no plan yet (closed the app too early).
async function noPlanYet(card) {
  if (!ACCOUNTS) return false;
  const me = await api("/api/me");
  if (me.has_plan) return false;
  card.innerHTML = `<div class="workout-head"><h2 class="workout-title">No plan yet</h2><p class="workout-focus">Your coach can write your first week now. It takes up to a minute.</p></div>
    <div class="tk-start"><a class="button filled large" href="/welcome?plan=1">Write my first plan</a></div>`;
  return true;
}

async function loadToday() {
  const card = $("workout");
  try {
    if (await noPlanYet(card)) return;
    const [t, log] = await Promise.all([api("/api/today"), api("/api/today/log"), zonesReady]);
    const rest = !t.day.lifts.length && !t.day.runs.length;
    const planned = dayHtml(t.day);
    let body;
    if (log.workout) {
      // Done: what you did, next to the plan. A completely different workout: the plan folds away below.
      const names = new Set(t.day.lifts.map((l) => l.exercise.toLowerCase()));
      const same = log.workout.exercises.some((e) => names.has(e.exercise.toLowerCase()));
      body = loggedHtml(log.workout, same ? t.day : null);
      if (same) body += dayHtml({ ...t.day, lifts: [], notes: "" });      // a run planned for the same day
      else if (planned) body += `<details><summary>Show the plan</summary>${planned}</details>`;
    } else {
      body = (rest ? '<p class="rest-message">' + (ACCOUNTS ? "A rest day. Your body gets stronger while you rest." : "Nothing to lift today. Eat well and sleep early.") + "</p>" : "") + planned;
      if (t.day.lifts.length && !log.checkin) body += '<button class="row row-button quiet" type="button" data-skip>Not training today?</button>';
    }
    card.innerHTML = workoutHeadHtml(t.day) + stateHtml(t.day, log) + trackHtml(t.day, log) + body;
    markRunsDone(card, log.runs);
    const again = () => { loadToday(); loadWeek(); };
    card.querySelector("[data-track]")?.addEventListener("click", () => openTrack(again));
    card.querySelector("[data-edit]")?.addEventListener("click", () => editTracked(again));
    card.querySelector("[data-add]")?.addEventListener("click", () => openLogWorkout(again));
    card.querySelector("[data-skip]")?.addEventListener("click", () => openSkipSheet(t.date, shortTitle(t.day.title), again));
    card.querySelector("[data-undo]")?.addEventListener("click", async (e) => {
      e.target.disabled = true;
      await api(`/api/checkin/${t.date}`, { method: "DELETE" }).catch((err) => toast(err.message, "bad"));
      again();
    });
  } catch (err) {
    if (card.querySelector(".state-line, .exercises, .logged-list")) return;     // a refresh failed: keep what's there
    card.innerHTML = `<div class="workout-head"><h2 class="workout-title">Couldn't load today</h2>
      <p class="workout-focus">${esc(err.message)}</p></div><button class="row row-button" type="button">Try again</button>`;
    card.querySelector("button").onclick = loadToday;
  }
}

// --- nudges: weigh in, new Strong export in Downloads -------------------------------------------

async function loadNudges() {
  const items = [];
  try {
    const [bw, st, bk, book] = await Promise.all([api("/api/bodyweight?days=1"), api("/api/strong"), api("/api/backup/status"), api("/api/notes")]);
    if (bk.stale && (!ACCOUNTS || document.body.classList.contains("owner"))) {
      items.push(`<div class="nudge"><span>⚠️ No backup has worked for 2+ days.</span><a class="button" href="/settings">Check</a></div>`);
    }
    if (!ACCOUNTS && !bw.entries.some((e) => e.date === isoDate(new Date()))) {
      items.push(`<div class="nudge"><span>⚖️ You haven't weighed in today.</span><a class="button" href="#weigh-form" id="nudge-weigh">Weigh in</a></div>`);
    }
    if (st.auto_imported) toast(`Imported your new Strong export: ${st.auto_imported.sets} sets`);
    if (st.download && st.download.newer_than_import) {
      const when = new Date(st.download.modified_at).toLocaleString("en-GB", { weekday: "short", hour: "2-digit", minute: "2-digit" });
      items.push(`<div class="nudge"><span>New Strong export in Downloads (${when})</span><button class="button filled" type="button" id="nudge-import">Import</button></div>`);
    }
    if (book.due) {          // once a month: are the coach's notes about you still true?
      items.push(`<div class="nudge"><span>Your coach follows ${book.notes.length} note${book.notes.length === 1 ? "" : "s"} about you. Still right?</span><a class="button" href="/settings#notebook">Go over them</a></div>`);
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
    loadToday();         // a run just synced ticks itself off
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
  else parts.push(ACCOUNTS ? "Best in the morning, before eating. Twice a week is enough." : "Weigh in each morning, before eating.");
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
    const data = await api("/api/bodyweight", postJson({ weight_kg: parseFloat(input.value) }));
    haptic("success");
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

function foodBar(label, done, target, unit = "") {
  const pct = target ? Math.min(100, (done / target) * 100) : 0;
  return `<div>
    <div class="prow-top"><span>${label}</span><span class="count">${int(done)} / ${int(target)}${unit}</span></div>
    <div class="track"><span style="width: ${pct}%"></span></div>
  </div>`;
}

// Kcal + protein so far today. A failure here must never break the Today page.
async function loadFood() {
  const rows = $("food-rows");
  const extra = $("food-extra");
  try {
    const d = await api(`/api/food/day?date=${isoDate(new Date())}`);
    if (!d.entries || !d.entries.length) {
      rows.hidden = true;
      extra.textContent = "Nothing logged yet";
      return;
    }
    const t = d.totals, target = d.targets || { kcal: 2800, protein: 150 };
    rows.hidden = false;
    rows.innerHTML = foodBar("Calories", t.kcal, target.kcal) + foodBar("Protein", t.protein, target.protein, " g");
    extra.textContent = `Carbs ${int(t.carbs || 0)} g · Fat ${int(t.fat || 0)} g`;
  } catch {
    if (rows.querySelector(".track")) return;       // keep the numbers we had
    rows.hidden = true;
    extra.textContent = "Couldn't load your food";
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
    if (ACCOUNTS && !r.metrics.length) $("readiness-footer").innerHTML = WATCH ? "" : 'Got a watch? <a href="/settings#watch">Connect it</a>, and this looks at how you slept.';
    else $("readiness-footer").textContent = r.call === "unknown" && r.latest_night
      ? `Latest night in ${WATCH || "Garmin"}: ${niceDate(r.latest_night, { weekday: "long", day: "numeric", month: "short" })} morning.`
      : "Compared with your own last 30 days. Green = normal, orange = a bit off, red = well off.";
  } catch (err) {
    card.innerHTML = `<div class="ready-head"><p class="secondary">${esc(err.message)}</p></div>`;
  }
}

// --- 4. this week ------------------------------------------------------------------------------

async function loadWeek() {
  try {
    const w = await api("/api/week-summary");
    $("week-rows").innerHTML = progressRow("Lifting sessions", w.lifts.done, w.lifts.planned) +
                               (w.runs.planned || w.runs.done ? progressRow("Runs", w.runs.done, w.runs.planned) : "");
    if (ACCOUNTS) { $("week-footer").textContent = ""; return; }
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
      text = ACCOUNTS ? "See how your week went and get your next plan." : "Sync Garmin, upload Strong, then run your weekly review.";
    }
    $("coach-banner").hidden = !title;
    if (title) {
      $("coach-banner-title").textContent = title;
      $("coach-banner-text").textContent = text;
    }
  } catch { /* the banner is optional */ }
}

// --- something the app noticed (rules, no AI) ----------------------------------------------------

function drawProblem(p) {
  $("problem-section").hidden = !p;
  if (!p) return;
  $("problem-title").textContent = p.title;
  $("problem-text").textContent = p.text;
  const putAway = () => api("/api/problems/snooze", postJson({ key: p.key }));
  $("problem-later").onclick = async (e) => {
    e.target.disabled = true;
    try { drawProblem((await putAway()).problem); }
    catch (err) { toast(err.message, "bad"); }
    e.target.disabled = false;
  };
  $("problem-ask").onclick = async () => {
    await putAway().catch(() => {});                     // asking matters more than hiding the card
    location.href = `/coach?ask=${encodeURIComponent(p.question)}`;
  };
}

async function loadProblem() {
  try { drawProblem((await api("/api/problems")).problem); }
  catch { /* the card is optional */ }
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
      let s;
      try { s = await api("/api/sync"); }
      catch { drawSyncButton(false); loadSyncStatus(); return; }      // lost the connection mid-sync
      if (s.running) { setTimeout(wait, 2500); return; }
      drawSyncButton(false);
      $("sync-status").textContent = timeAgo(s.last_synced, "Synced ");
      loadReadiness();
      loadToday();
      loadWeek();
      loadProblem();
    };
    setTimeout(wait, 2500);
  } catch { /* the manual Sync button still works */ }
}

tabbar("today");
if (WATCH) $("watch-name").textContent = WATCH;
if (document.body.dataset.watch === "apple") $("sync-btn").hidden = true;      // the iPhone sends it by itself
drawSyncButton(false);
$("sync-btn").addEventListener("click", syncNow);
$("weigh-form").addEventListener("submit", saveWeight);
$("log-workout").addEventListener("click", () => openLogWorkout(() => { loadToday(); loadWeek(); }));
// The whole Food card opens the Food tab; the "+ Food" link inside is its own link.
$("food-card").addEventListener("click", (e) => { if (!e.target.closest("a")) location.href = "/food"; });
$("food-card").addEventListener("keydown", (e) => { if (e.key === "Enter") location.href = "/food"; });
function loadAll() {
  loadNudges();
  loadProblem();
  loadToday();
  loadFood();
  loadSyncStatus();
  autoSync();
  api("/api/bodyweight").then(drawWeighFooter).catch(() => {});
  loadReadiness();
  loadWeek();
  loadCoachBanner();
  api("/api/health").then(() => { $("health").hidden = true; }).catch(() => { $("health").hidden = false; });
}
loadAll();
onReturn(loadAll);        // back from Strong or the gym: a workout you just sent shows up by itself
