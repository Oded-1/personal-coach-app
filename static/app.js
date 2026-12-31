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
  if (ACCOUNTS && log.checkin?.status === "done" && (day.lifts.length || day.runs.length)) return `<div class="state-line done">${icon("check", 16)}<span><strong>Done</strong></span><button class="button small" type="button" data-undo>Undo</button></div>`;
  if (!day.lifts.length) return "";                   // rest or a run: Garmin marks runs by itself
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
  if (trackingNow()) return `<div class="tk-start"><button class="button filled large" type="button" data-track>${continueLabel()}</button></div>`;
  if (log.workout) return '<div class="tk-start pair"><button class="button" type="button" data-edit>Change it</button><button class="button" type="button" data-track>Track another</button></div>';
  if (log.checkin) return log.checkin.status === "done" && day.lifts.length ? '<div class="tk-start"><button class="button" type="button" data-track>Add what you did</button></div>' : "";
  // A walk or a run: a watch ticks it off by itself, without one you say so.
  if (!day.lifts.length && day.runs.length) return log.runs.length ? "" : '<div class="tk-start"><button class="button filled large" type="button" data-did>I did it</button></div>';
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
    const [t, log, week] = await Promise.all([api("/api/today"), api("/api/today/log"), ACCOUNTS ? readWeek().catch(() => null) : null, zonesReady]);
    if (week) log.runs = week.days.find((d) => d.date === t.date)?.runs || log.runs;       // these know walks too
    const rest = !t.day.lifts.length && !t.day.runs.length;
    const planned = dayHtml(t.day);
    let body, matches = true;
    if (log.workout) {
      // Done: what you did, next to the plan. A completely different workout: the plan folds away below.
      const names = new Set(t.day.lifts.map((l) => l.exercise.toLowerCase()));
      const same = log.workout.exercises.some((e) => names.has(e.exercise.toLowerCase()));
      matches = same;
      body = loggedHtml(log.workout, same ? t.day : null);
      if (same) body += dayHtml({ ...t.day, lifts: [], notes: "" });      // a run planned for the same day
      if (ACCOUNTS) body += alsoRunHtml(t.day, log.runs, log.checkin);
      else if (planned) body += `<details><summary>Show the plan</summary>${planned}</details>`;
    } else {
      body = (rest ? '<p class="rest-message">' + (ACCOUNTS ? "A rest day. Your body gets stronger while you rest." : "Nothing to lift today. Eat well and sleep early.") + "</p>" : "") + planned;
      if (t.day.lifts.length && !log.checkin) body += '<button class="row row-button quiet" type="button" data-skip>Not training today?</button>';
    }
    // Trained on a rest day: the card is about that workout, not about resting.
    const head = ACCOUNTS && log.workout && !t.day.lifts.length ? { title: log.workout.name || "Workout", focus: rest ? "On your rest day" : "", lifts: [], runs: [] } : t.day;
    card.innerHTML = workoutHeadHtml(head) + stateHtml(t.day, log) + trackHtml(t.day, log) + body;
    markRunsDone(card, log.runs);
    const again = () => { loadToday(); loadWeek(); };
    if (ACCOUNTS) {
      drawFeel(t, log, rest);
      askYesterday(t.date, week, again);
      if (rest || log.workout || log.checkin) nextUp().then((next) => { if (next && !card.querySelector(".next-up")) card.insertAdjacentHTML("beforeend", `<p class="next-up">${esc(next)}</p>`); }).catch(() => {});
    }
    const did = card.querySelector("[data-did]");
    if (did) did.onclick = () => busy(did, () => markDone(t.date)).then(again).catch((err) => toast(err.message, "bad"));
    card.querySelector("[data-track]")?.addEventListener("click", () => openTrack(again, { extra: !!log.workout && matches, marked: log.checkin?.status === "done" }));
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
    const going = ACCOUNTS && trackingNow();             // no signal in the gym: your workout is on the phone
    card.innerHTML = `<div class="workout-head"><h2 class="workout-title">Couldn't load today</h2>
      <p class="workout-focus">${esc(err.message)}</p></div>${going ? `<div class="tk-start"><button class="button filled large" type="button" data-track>${continueLabel()}</button></div>` : ""}
      <button class="row row-button" type="button" data-again>Try again</button>`;
    card.querySelector("[data-again]").onclick = loadToday;
    if (going) card.querySelector("[data-track]").onclick = () => openTrack(() => { loadToday(); loadWeek(); });
  }
}

// --- with accounts: yesterday, and how you feel -------------------------------------------------

// "Did you do Full body A yesterday?" Forgetting to log it is the usual reason, so just ask.
async function askYesterday(today, week, again) {
  const box = $("yesterday");
  const d = new Date(today + "T12:00:00");
  d.setDate(d.getDate() - 1);
  const day = isoDate(d);
  box.innerHTML = "";
  if (trackingNow()) return;
  try {
    if (!week?.days.some((x) => x.date === day)) week = await api(`/api/week-summary?day=${day}`, { quiet: true });     // yesterday was last week
    const s = week.days.find((x) => x.date === day);
    if (s?.status !== "missed") return;
    box.innerHTML = `<div class="nudge ask"><span>Did you do ${esc(shortTitle(s.title))} yesterday?</span>
      <button class="button" type="button" data-no>No</button><button class="button filled" type="button" data-yes>Yes</button></div>`;
    const no = box.querySelector("[data-no]"), yes = box.querySelector("[data-yes]");
    no.onclick = () => busy(no, () => api("/api/checkin", postJson({ status: "skipped", date: day })), "…")
      .then(() => { box.innerHTML = ""; toast("That's fine. On to the next one."); again(); }).catch((err) => toast(err.message, "bad"));
    yes.onclick = () => busy(yes, async () => {
      if (s.run_only) { await markDone(day); again(); return; }
      const p = (await api(`/api/plan?day=${day}`)).days.find((x) => x.date === day);
      openTrack(again, { day, lifts: p.lifts, title: p.title });
    }, "…").catch((err) => toast(err.message, "bad"));
  } catch { /* only a question */ }
}

const FEEL_KEY = `feel-${document.body.dataset.me || "me"}`;
const FEEL = {
  good: { icon: "check", call: "train", title: "Good. Go for it.", lift: "Do today as planned.", run: "Do today as planned." },
  tired: { icon: "lighter", call: "lighter", title: "Make it lighter today", lift: "Skip the last set of each exercise and stop well before it gets hard. It still counts.", run: "Go slower, or half as long. It still counts." },
  unwell: { icon: "moon", call: "rest", title: "Rest today", lift: "Your plan can wait until you feel better. Pain that's strong or doesn't go away is for a doctor.", run: "Your plan can wait until you feel better. Pain that's strong or doesn't go away is for a doctor." },
};

// Without a watch there are no numbers from last night, so you say it and the answer is a rule,
// like readiness. On a rest day, or once today is done, there's nothing to decide.
function drawFeel({ date, day }, log, rest) {
  if (WATCH) return;
  $("readiness-section").hidden = rest || !!log.workout || !!log.checkin;
  let saved = null;
  try { saved = JSON.parse(localStorage.getItem(FEEL_KEY)); } catch { /* ask again */ }
  const picked = saved?.day === date ? FEEL[saved.feel] : null;
  const pick = (feel) => {
    try { localStorage.setItem(FEEL_KEY, JSON.stringify({ day: date, feel })); } catch { /* it's only for today */ }
    haptic();
    drawFeel({ date, day }, log, rest);
  };
  const card = $("readiness");
  card.dataset.call = picked?.call || "";
  card.innerHTML = picked
    ? `<div class="ready-head"><div class="ready-icon">${icon(picked.icon, 24)}</div><div><div class="ready-title">${picked.title}</div>
        <p class="ready-advice">${day.lifts.length ? picked.lift : picked.run}</p></div></div>
      <div class="feel-more"><button type="button" data-feel="">Change</button>${picked.call === "rest" && day.lifts.length ? '<button type="button" data-rest>Skip today\'s workout</button>' : ""}</div>`
    : `<div class="feel"><p>How do you feel today?</p><div>
        <button class="button" type="button" data-feel="good">Good</button><button class="button" type="button" data-feel="tired">Tired</button><button class="button" type="button" data-feel="unwell">Not well</button></div></div>`;
  card.querySelectorAll("[data-feel]").forEach((b) => { b.onclick = () => pick(b.dataset.feel); });
  card.querySelector("[data-rest]")?.addEventListener("click", () => openSkipSheet(date, shortTitle(day.title), () => { loadToday(); loadWeek(); }));
  const words = { train: "I feel good", lighter: "I feel tired", rest: "I don't feel well" }[picked?.call];
  $("ask-today").href = words ? `/coach?ask=${encodeURIComponent(`${words} today. What should I change about ${day.title}?`)}` : "/coach?about=today";
  $("readiness-footer").innerHTML = 'Got a watch? <a href="/settings#watch">Connect it</a>, and this looks at how you slept.';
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
    $("sync-status").textContent = s.running ? "Syncing…" : ACCOUNTS && !s.last_synced ? "Not synced yet" : timeAgo(s.last_synced, "Synced ");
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

let lastWeighIn = null;          // {date, weight_kg}

// Take back what you just saved: today's earlier number comes back, or the day is empty again.
async function undoWeight(date, before) {
  try {
    drawWeighFooter(before != null ? await api("/api/bodyweight", postJson({ weight_kg: before, date })) : await api(`/api/bodyweight/${date}`, { method: "DELETE" }));
    toast("Undone");
  } catch (err) { toast(err.message, "bad"); }
}

function drawWeighFooter(data) {
  const today = isoDate(new Date());
  const latest = data.entries[0];
  const parts = [];
  if (latest && latest.date === today) parts.push(`Today: ${latest.weight_kg.toFixed(1)} kg ✓`);
  else parts.push(ACCOUNTS ? "Best in the morning, before eating. Twice a week is enough." : "Weigh in each morning, before eating.");
  lastWeighIn = latest || null;
  const from = new Date();
  from.setDate(from.getDate() - 6);
  const recent = data.entries.filter((e) => e.date >= isoDate(from)).length;
  if (data.avg_7d != null && (!ACCOUNTS || recent > 1)) {         // the average of one number says nothing
    let s = `7-day average ${data.avg_7d.toFixed(1)} kg`;
    if (data.change_7d != null) s += ` (${data.change_7d > 0 ? "+" : ""}${data.change_7d.toFixed(ACCOUNTS ? 1 : 2)} vs last week)`;
    parts.push(s);
  }
  $("weigh-footer").textContent = parts.join(" · ");
  if (latest) $("weight").placeholder = latest.weight_kg.toFixed(1);
}

async function saveWeight(event) {
  event.preventDefault(); // stop the browser's default "reload the page" form submit
  const input = $("weight");
  const kg = parseFloat(input.value), last = lastWeighIn;
  if (ACCOUNTS && last && Math.abs(kg - last.weight_kg) > last.weight_kg * 0.07
      && !confirm(`${kg} kg? Last time it was ${last.weight_kg.toFixed(1)} kg.`)) { input.select(); return; }
  const button = event.target.querySelector("button");
  button.disabled = true;
  try {
    const data = await api("/api/bodyweight", postJson({ weight_kg: kg }));
    haptic("success");
    toast(`Saved ${data.saved.weight_kg.toFixed(1)} kg`, "", !ACCOUNTS ? null
      : { label: "Undo", run: () => undoWeight(data.saved.date, last?.date === data.saved.date ? last.weight_kg : null) });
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
  if (ACCOUNTS && !WATCH) return;                 // drawFeel() asks instead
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
    if (ACCOUNTS && !r.metrics.length) $("readiness-footer").textContent = "";
    else $("readiness-footer").textContent = r.call === "unknown" && r.latest_night
      ? `Latest night in ${WATCH || "Garmin"}: ${niceDate(r.latest_night, { weekday: "long", day: "numeric", month: "short" })} morning.`
      : "Compared with your own last 30 days. Green = normal, orange = a bit off, red = well off.";
  } catch (err) {
    card.innerHTML = `<div class="ready-head"><p class="secondary">${esc(err.message)}</p></div>`;
  }
}

// --- 4. this week ------------------------------------------------------------------------------

// Today's card and the bars both need the week: ask once when they load together.
let weekAnswer = null;
function readWeek() {
  if (!weekAnswer) {
    weekAnswer = api("/api/week-summary");
    const clear = () => { weekAnswer = null; };
    weekAnswer.then(clear, clear);
  }
  return weekAnswer;
}

async function loadWeek() {
  try {
    const w = await readWeek();
    if (ACCOUNTS) { $("week-rows").innerHTML = weekRowsHtml(w); $("week-footer").textContent = ""; return; }
    $("week-rows").innerHTML = progressRow("Lifting sessions", w.lifts.done, w.lifts.planned) +
                               (w.runs.planned || w.runs.done ? progressRow("Runs", w.runs.done, w.runs.planned) : "");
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

// The first plan is already for next week too: nothing to review after a day or two.
const joinedThisWeek = () => readWeek().then((w) => w.first_day > w.week_start && !w.lifts.done).catch(() => false);

async function loadCoachBanner() {
  try {
    const s = await api("/api/coach/status");
    let title = null, text = null;
    if (s.pending_plan) {
      title = "Your coach proposed a plan";
      text = "Review the changes and apply them.";
    } else if (s.is_saturday && !(ACCOUNTS && (await joinedThisWeek()))) {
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
if (ACCOUNTS) $("weight").step = "any";                    // 65.45 is fine: the server rounds
if (ACCOUNTS && !WATCH) {
  $("log-title").textContent = "Your weight";
  $("readiness-title").textContent = "How you feel";
  $("today-section").after($("readiness-section"));       // you'd want to know it before you start
}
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
