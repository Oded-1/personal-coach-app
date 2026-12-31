// Coach tab: ask anytime, weekly review (Saturday = review day; Friday to Sunday it also writes a plan),
// data freshness, and proposed plans you Apply or Dismiss.

let status = null;          // last /api/coach/status
let polling = null;         // id of the coach run we're waiting for
let drawnRuns = "";         // what's on screen: only redraw answers when something changed

const QUICK = [
  "Quick check: how should today's session go?",
  "Rate my week so far",
  "Am I eating enough?",
  "Why is my bench stuck?",
  "Can I swap today's session?",
  "What should I focus on this week?",
];

if (ACCOUNTS) QUICK.splice(0, QUICK.length, "I only have 20 minutes today", "Something hurts", "How am I doing?",
  "A machine is always taken, what else?", ...(HAS("food") ? ["Am I eating enough?"] : []), "Move my workouts to other days");

const VERDICT = { on_track: "On track", mixed: "Mixed", off_track: "Off track" };

// --- status: review day, freshness, the review button --------------------------------------------

function step(done, html) {
  return `<li class="${done ? "done" : ""}"><span class="box">${done ? icon("check", 14) : ""}</span><span>${html}</span></li>`;
}

function drawStatus(s, runs) {
  const f = s.freshness;
  const today = isoDate(new Date());
  $("eyebrow").textContent = s.is_saturday ? "Saturday · Review day"
    : new Date().toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" });

  // Saturday checklist
  const reviewedToday = runs.some((r) => r.kind === "review" && r.status === "done" && r.created_at.slice(0, 10) === today);
  const last = f.last_logged_workout;
  const synced = f.hours_since_garmin_sync != null && f.hours_since_garmin_sync < 3 && f.last_night_synced;
  const uploaded = f.days_since_strong_import === 0;
  $("review-day-section").hidden = !s.is_saturday;
  if (s.is_saturday) {
    $("review-steps").innerHTML = ACCOUNTS ? step(!!last, last ? `Last workout in the app: ${niceDate(last)}` : 'Log your workouts on <a href="/">Today</a>') +
      step(reviewedToday, reviewedToday ? "Weekly review done" : "Run your weekly review below") :
      step(synced, synced ? "Garmin synced" : `Sync Garmin <a href="#" id="step-sync">Sync now</a>`) +
      step(uploaded, uploaded ? "Strong uploaded today" : `Upload today's Strong export in <a href="/settings">Settings</a>`) +
      step(reviewedToday, reviewedToday ? "Weekly review done" : "Run your weekly review below");
    const link = $("step-sync");
    if (link) link.onclick = (e) => { e.preventDefault(); syncNow(); };
  }

  // the review button
  const btn = $("review-btn");
  const plansWeek = s.review_plans_week;                 // the week a review today would plan, or null
  const plansThisWeek = plansWeek && plansWeek <= today;  // Sunday: the week that starts today
  btn.innerHTML = !plansWeek ? "Check in on my week so far"
    : plansThisWeek ? "Review last week + plan this week" : "Run weekly review + plan next week";
  btn.disabled = !s.ready || !!s.running;
  $("review-footer").textContent = !s.ready ? s.problem
    : plansThisWeek ? "Missed Saturday? This reviews last week and writes the plan for this week, for you to approve."
    : plansWeek ? "Covers Sunday → today and writes next week's plan for you to approve."
    : "Mid-week check-ins review the week so far. From Friday to Sunday, a review also writes your next plan.";
  $("send").disabled = !s.ready || !!s.running || !$("question").value.trim();

  // freshness rows
  const row = (level, label, value) =>
    `<div class="row"><span class="label-col"><span class="dotmark ${level}"></span>${label}</span><span class="value">${value}</span></div>`;
  const gh = f.hours_since_garmin_sync;
  const strongDays = f.strong_last_workout ? Math.round((Date.now() - new Date(f.strong_last_workout + "T12:00:00")) / 86400000) : null;
  const ago = last ? Math.round((Date.now() - new Date(last + "T12:00:00")) / 86400000) : null;
  $("fresh").innerHTML = ACCOUNTS ? row(s.ready ? "" : "bad", "Coach", s.ready ? "Ready" : "Not ready") +
    (f.watch ? row(f.last_night_synced ? "" : "warn", f.watch, f.last_night_synced ? "Last night is in" : f.latest_night ? `Latest night: ${niceDate(f.latest_night)}` : "Nothing yet")
      : row("warn", "Watch", '<a href="/settings#watch">Connect one</a>')) +
    row(ago == null || ago > 7 ? "warn" : "", "Workouts", last ? `Latest ${niceDate(last)}` : "None yet") +
    row(f.weighins_last_7_days >= 2 ? "" : "warn", "Weigh-ins", `${f.weighins_last_7_days} in the last 7 days`) :
    row(s.ready ? "" : "bad", "Coach", s.ready ? "Ready" : "Not set up") +
    row(gh == null || gh > 24 ? "bad" : gh > 6 ? "warn" : "", "Garmin", f.garmin_last_sync ? timeAgo(f.garmin_last_sync, "Synced ") + ` · <a href="#" id="fresh-sync">Sync</a>` : `Never · <a href="#" id="fresh-sync">Sync</a>`) +
    row(f.last_night_synced ? "" : "warn", "Last night's sleep", f.last_night_synced ? "In Garmin" : "Not uploaded yet") +
    row(strongDays == null ? "bad" : strongDays >= 3 ? "warn" : "", "Strong workouts",
        f.strong_last_workout ? `Latest ${niceDate(f.strong_last_workout)} · <a href="/settings">Upload</a>` : `None · <a href="/settings">Upload</a>`) +
    row(f.weighins_last_7_days >= 5 ? "" : f.weighins_last_7_days >= 3 ? "warn" : "bad", "Weigh-ins", `${f.weighins_last_7_days} of the last 7 days`);
  if ($("fresh-sync")) $("fresh-sync").onclick = (e) => { e.preventDefault(); syncNow(); };

  if (!s.ready) {
    $("fresh").insertAdjacentHTML("beforeend", `<div class="row"><span class="footnote secondary">${esc(s.problem)}</span></div>`);
  }
  if (s.warning) {   // e.g. the Claude login ends within a week
    $("fresh").insertAdjacentHTML("afterbegin", `<div class="row"><span class="footnote negative">${esc(s.warning)}</span></div>`);
  }
}

let syncing = false;

async function syncNow() {
  if (syncing) return;
  syncing = true;
  document.querySelectorAll("#fresh-sync, #step-sync").forEach((a) => { a.textContent = "Syncing…"; });
  try {
    const r = await api("/api/sync", { method: "POST" });
    toast(`Synced ${r.counts.activities} activities and ${r.counts.sleep} nights`);
  } catch (err) {
    toast(err.message, "bad");
  }
  syncing = false;
  load();
}

// --- rendering answers --------------------------------------------------------------------------------

function changesHtml(changes) {
  if (!changes || !changes.length) return "";
  return `<ul>${changes.map((c) => `<li>${richText(c.change).replace(/^<p>|<\/p>$/g, "")} <span class="change-why">${esc(c.why)}</span></li>`).join("")}</ul>`;
}

function proposalHtml(run, label) {
  if (!run.plan) return "";
  if (run.plan_status === "applied") return `<div class="applied-note">✓ Plan applied. <a href="/plan">See your week</a></div>`;
  if (run.plan_status === "dismissed") return `<div class="applied-note" style="color: var(--secondary)">Plan dismissed.</div>`;
  const lastDay = run.plan.days[run.plan.days.length - 1]?.date;
  if (lastDay && lastDay < isoDate(new Date())) return `<div class="applied-note" style="color: var(--secondary)">Not applied. This week has passed.</div>`;
  const warnings = (run.response.warnings || []).map((w) => `<div class="warn-line">⚠ ${esc(w)}</div>`).join("");
  const days = run.plan.days.map((d) => `
    <div class="pday"><h4>${esc(d.weekday)} · ${esc(d.title)} <span>${niceDate(d.date, { day: "numeric", month: "short" })}</span></h4>
    ${d.lifts.length || d.runs.length ? dayHtml(d) : ""}</div>`).join("");
  return `<div class="proposal">
    <div class="proposal-head"><h3>${label}</h3></div>
    ${warnings}
    <details><summary>See the full plan</summary>${days}</details>
    <div class="proposal-actions">
      <button class="button" data-dismiss="${run.id}" type="button">Dismiss</button>
      <button class="button filled" data-apply="${run.id}" type="button">Apply plan</button>
    </div>
  </div>`;
}

// What the coach wrote in its notebook with this answer, each with an Undo.
const NOTED = { add: "Noted", update: "Changed a note", end: "Closed a note" };

function notedHtml(run) {
  const notes = run.response.noted || [];
  return notes.map((n) => {
    const label = n.kind === "experiment" && n.action === "add" ? "Experiment started" : n.kind === "experiment" && n.action === "end" ? "Experiment finished" : NOTED[n.action];
    const extra = n.action === "end" && n.result ? ` ${esc(n.result)}` : n.check_on && n.action !== "end" ? ` Check on ${niceDate(n.check_on, { day: "numeric", month: "short" })}.` : "";
    return `<div class="noted${n.undone ? " undone" : ""}">${icon("check", 14)}<span><strong>${n.undone ? "Undone" : label}:</strong> ${esc(n.text)}${n.undone ? "" : extra}</span>
      ${n.can_undo ? `<button class="button" type="button" data-undo-note="${n.id}">Undo</button>` : ""}</div>`;
  }).join("");
}

// A new training block: it starts when you apply the plan it came with.
function blockHtml(r) {
  const b = r.training_block;
  if (!b) return "";
  return `<div class="rsec"><h3>New ${b.weekly.length}-week block</h3>
    ${r.last_block_result ? `<p class="secondary" style="margin-bottom: 8px">Last one: ${esc(r.last_block_result)}</p>` : ""}
    <p><strong>${esc(b.goal)}</strong></p>
    <ol>${b.weekly.map((w) => `<li>${esc(w)}</li>`).join("")}</ol>
    <p class="secondary">It worked if: ${b.targets.map(esc).join(" · ")}</p></div>`;
}

function reviewHtml(run, latest = false) {
  if (run.status === "error") {
    return `<div class="card padded"><p class="negative">${esc(run.error)}</p>
      <p class="footnote secondary" style="margin-top: 6px">${niceDate(run.created_at.slice(0, 10))}</p></div>`;
  }
  const r = run.response;
  const sec = (title, html, cls = "") => (html ? `<div class="rsec ${cls}"><h3>${title}</h3>${html}</div>` : "");
  // A long review reads badly on a phone: the parts you act on are open, the rest unfolds.
  const fold = (title, html, { open = false, count = 0, cls = "" } = {}) => (html
    ? `<details class="rfold ${cls}"${open ? " open" : ""}><summary><span>${title}</span>${count ? `<span class="n">${count}</span>` : ""}${icon("right", 14)}</summary><div class="rbody">${html}</div></details>` : "");
  const pending = run.plan && run.plan_status !== "applied" && run.plan_status !== "dismissed";
  const list = (items) => (items && items.length ? `<ul>${items.map((x) => `<li>${richText(x).replace(/^<p>|<\/p>$/g, "")}</li>`).join("")}</ul>` : "");
  const isPlanWeek = run.plan_week ? `the plan for the week of ${niceDate(run.plan_week, { day: "numeric", month: "short" })}` : "";
  return `<div class="card">
    <div class="review-head">
      <div class="review-headline">${esc(r.headline)}</div>
      <div class="review-meta">
        <span class="pill verdict-${r.verdict}">${VERDICT[r.verdict] || r.verdict}</span>
        <span class="pill">Working: ${esc(r.working.answer)}</span>
        <span class="pill">${niceDate(run.created_at.slice(0, 10))}</span>
      </div>
    </div>
    ${sec("Focus", r.focus.length ? `<ol>${r.focus.map((x) => `<li>${esc(x)}</li>`).join("")}</ol>` : "", "focus")}
    ${fold("Changes to the plan", changesHtml(r.plan_changes), { open: latest && pending, count: r.plan_changes?.length })}
    ${blockHtml(r)}
    ${proposalHtml(run, `Your coach wrote ${isPlanWeek}`)}
    ${sec("In your coach's notebook", notedHtml(run))}
    ${fold(ACCOUNTS ? "What got in the way" : "Where you slacked", list(r.slacking), { open: latest, count: r.slacking?.length, cls: "slack" })}
    ${fold("What you did vs the plan", richText(r.did_vs_plan))}
    ${fold("Is it working?", richText(r.working.why))}
    ${fold("Food", richText(r.food))}
    ${fold("Recovery", richText(r.recovery))}
    ${fold("Data problems", list(r.data_issues), { count: r.data_issues?.length })}
  </div>`;
}

function bubbleHtml(run) {
  const when = new Date(run.created_at).toLocaleString("en-GB", { weekday: "short", hour: "2-digit", minute: "2-digit" });
  let answer;
  if (run.status === "running") answer = `${ACCOUNTS ? `<div class="thinking">${coachPicture("think", 92)}</div>` : ""}<div class="bubble coach"><span class="typing" role="status" aria-label="Your coach is thinking"><i></i><i></i><i></i></span></div>`;
  else if (run.status === "error") answer = `<div class="bubble coach error">${esc(run.error)}</div>`;
  else {
    // plan_week is a Sunday: later than the day you asked = the plan is for next week
    const which = run.plan_week && run.plan_week > isoDate(new Date(run.created_at)) ? "next week" : "this week";
    const changes = run.response.plan_changes.length
      ? `<p style="margin-top: 8px"><strong>Changes to ${which}:</strong></p>${changesHtml(run.response.plan_changes)}` : "";
    answer = `<div class="bubble coach">${richText(run.response.answer)}${changes}${notedHtml(run)}<span class="when">${when}</span></div>`;
    if (run.plan) answer += `<div class="card" style="box-shadow: none; border: 0.5px solid var(--separator)">${proposalHtml(run, `Proposed change to ${which}`)}</div>`;
  }
  return `<div class="bubble me">${esc(run.question || "Write my first plan")}</div>${answer}`;
}

// The chat box scrolls on its own. Show its newest end: the bottom, or with startOfAnswer the
// top of the coach's latest answer, so a long answer is read from its first line.
function showNewest(startOfAnswer = false) {
  const t = $("thread");
  const last = [...t.querySelectorAll(".bubble.coach")].pop();
  t.scrollTop = startOfAnswer && last ? Math.max(0, last.offsetTop - 12) : t.scrollHeight;
}

// --- loading everything --------------------------------------------------------------------------------

async function load() {
  try {
    const [s, runs] = await Promise.all([api("/api/coach/status"), api("/api/coach/runs?limit=40")]);
    status = s;
    drawStatus(s, runs);
    // Only a review gets the big "working" card; a question shows typing dots in the chat.
    const running = runs.find((r) => r.id === s.running);
    $("working-section").hidden = !s.running || !!running && running.kind !== "review";
    if (s.running && !polling) wait(s.running, running?.kind);
    const now = JSON.stringify(runs);
    if (now === drawnRuns) return;                       // nothing new: keep what you folded open
    drawnRuns = now;

    const asks = runs.filter((r) => r.kind !== "review").slice(0, 8).reverse();     // oldest → newest
    $("thread").innerHTML = asks.length ? asks.map(bubbleHtml).join("")
      : `<p class="empty">Ask anything: a swap, food, a lift that's stuck, how you're doing.</p>`;
    showNewest(asks.length > 0 && asks[asks.length - 1].status !== "running");

    const reviews = runs.filter((r) => r.kind === "review" && r.status !== "running");
    $("review-latest").innerHTML = reviews.length ? reviewHtml(reviews[0], true)
      : `<div class="card padded secondary">No review yet. ${ACCOUNTS ? "Come back on Saturday, or check in whenever you like." : "Your first one takes 1–2 minutes."}</div>`;
    $("older-section").hidden = reviews.length < 2;
    $("older").innerHTML = reviews.slice(1, 10).map((r) => `
      <details class="older-review"><summary>${niceDate(r.created_at.slice(0, 10))} · ${esc(r.response ? r.response.headline : r.error)}</summary>
      <div style="padding: 0 0 12px">${reviewHtml(r)}</div></details>`).join("");

    wireButtons();
  } catch (err) {
    if (drawnRuns) { toast(err.message, "bad"); return; }
    $("thread").innerHTML = `<p class="empty">Couldn't load your coach. <a href="/coach">Try again</a></p>`;
    $("fresh").innerHTML = `<div class="row"><span class="secondary">${esc(err.message)}</span></div>`;
  }
}

function wireButtons() {
  document.querySelectorAll("[data-apply]").forEach((b) => {
    b.onclick = () => busy(b, async () => {
      try {
        const r = await api(`/api/coach/runs/${b.dataset.apply}/apply`, { method: "POST" });
        if (r.garmin && r.garmin.error) toast(`Plan applied, but sending to Garmin failed: ${r.garmin.error}`, "bad");
        else if (r.garmin) toast(`Plan applied and sent to your watch (${r.garmin.sent} workouts).`);
        else toast(ACCOUNTS ? "Your plan is updated." : "Plan applied. Send it to your watch from the Week page.");
        haptic("success");
      } catch (err) {
        toast(err.message, "bad");
      }
      await load();
    }, "Applying…");
  });
  document.querySelectorAll("[data-undo-note]").forEach((b) => {
    b.onclick = () => busy(b, async () => {
      try {
        await api(`/api/notes/${b.dataset.undoNote}/undo`, { method: "POST" });
        await load();
      } catch (err) { toast(err.message, "bad"); }
    });
  });
  document.querySelectorAll("[data-dismiss]").forEach((b) => {
    b.onclick = () => {
      if (!confirm("Dismiss this plan? Your current plan stays as it is.")) return;
      busy(b, async () => {
        await api(`/api/coach/runs/${b.dataset.dismiss}/dismiss`, { method: "POST" });
        await load();
      }, "Dismissing…").catch((err) => toast(err.message, "bad"));
    };
  });
}

// --- starting a coach call and waiting for it -------------------------------------------------------------

function wait(runId, kind) {
  polling = runId;
  $("working-section").hidden = kind !== "review";
  if (ACCOUNTS && kind === "review") {
    coachWorking($("working-section").firstElementChild, "Looking at your week…", ["Counting your workouts…", "Comparing with last week…", "Looking at how you slept…", "Checking your weights…", "Writing it down…"],
      "Usually under a minute. You can leave this page; the answer will be waiting here.");
    $("working-section").firstElementChild.classList.remove("working");
  }
  $("review-btn").disabled = true;
  const tick = async () => {
    try {
      const run = await api(`/api/coach/runs/${runId}`);
      if (run.status === "running") { setTimeout(tick, 2500); return; }
      polling = null;
      $("working-section").hidden = true;
      if (run.status === "error") toast(run.error, "bad");
      else {
        haptic("success");
        toast(run.kind === "review" ? "Your review is ready" : "Your coach answered");
      }
      await load();
      if (run.kind === "review") $("review-latest").scrollIntoView({ behavior: "smooth", block: "start" });
      else { showNewest(true); $("ask-form").scrollIntoView({ behavior: "smooth", block: "end" }); }
    } catch {
      setTimeout(tick, 4000);
    }
  };
  setTimeout(tick, 2000);
}

async function runReview() {
  if (!ACCOUNTS) $("working-title").textContent = "Your coach is going through your whole week…";
  try {
    const { id } = await api("/api/coach/review", { method: "POST" });
    wait(id, "review");
    $("working-section").scrollIntoView({ behavior: "smooth", block: "center" });
  } catch (err) {
    toast(err.message, "bad");
  }
}

async function ask(event) {
  event.preventDefault();
  const q = $("question").value.trim();
  if (!q || $("send").disabled) return;
  $("send").disabled = true;
  try {
    const { id } = await api("/api/coach/ask", postJson({ question: q }));
    $("question").value = "";
    autosize();
    // show the question right away with a "thinking" bubble
    $("thread").querySelector(".empty")?.remove();
    $("thread").insertAdjacentHTML("beforeend", bubbleHtml({ question: q, status: "running", created_at: new Date().toISOString() }));
    showNewest();
    wait(id, "ask");
  } catch (err) {
    toast(err.message, "bad");
    $("send").disabled = false;
  }
}

// --- the composer ---------------------------------------------------------------------------------------

function autosize() {
  const t = $("question");
  t.style.height = "auto";
  t.style.height = `${Math.min(t.scrollHeight, 140)}px`;
  $("send").disabled = !t.value.trim() || !status?.ready || !!status?.running || !!polling;
}

function drawChips() {
  $("chips").innerHTML = QUICK.map((q) => `<button class="chip-btn" type="button">${esc(q)}</button>`).join("");
  $("chips").querySelectorAll("button").forEach((b) => {
    b.onclick = () => { $("question").value = b.textContent; autosize(); $("question").focus(); };
  });
}

// "Ask the coach about today" on the Today tab opens /coach?about=today, and the card about
// something going wrong opens /coach?ask=<question>. Both only fill it in: you send it.
async function prefillFromLink() {
  const link = new URLSearchParams(location.search);
  if (link.get("ask")) $("question").value = link.get("ask").slice(0, 500);
  else if (link.get("about") !== "today") return;
  else try {
    const [t, r] = await Promise.all([api("/api/today"), api("/api/readiness"), zonesReady]);
    $("question").value = `About today (${t.day.title}, readiness: ${r.title.toLowerCase()}): `;
  } catch {
    $("question").value = "About today's session: ";
  }
  autosize();
  $("ask-section").scrollIntoView({ block: "start" });
  $("question").focus();
  $("question").setSelectionRange($("question").value.length, $("question").value.length);
}

// --- start-up -------------------------------------------------------------------------------------------

tabbar("coach");
$("send").innerHTML = icon("send", 18);
$("review-btn").addEventListener("click", runReview);
$("ask-form").addEventListener("submit", ask);
$("question").addEventListener("input", autosize);
$("question").addEventListener("keydown", (e) => {
  // With a real keyboard Enter sends and Shift+Enter makes a new line. On a phone Return is a
  // new line, like in Messages: use the Send button.
  if (matchMedia("(pointer: fine)").matches && e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("ask-form").requestSubmit(); }
});
drawChips();
load().then(prefillFromLink);
onReturn(load);
