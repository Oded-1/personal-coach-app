// Week page: the plan for Sunday → Saturday, plus what you actually did.

const SOURCE_LABEL = {
  seed: "Starting plan",
  coach: "Written by your coach",
  manual: "Saved manually",
  carried: "Carried over from last plan",
};
const STATUS_LABEL = { done: "Done ✓", swapped: "Different workout", skipped: "Skipped", missed: "Missed", today: "Today", upcoming: "", rest: "" };
const REASON_LABEL = { tired: "tired", sick: "sick", no_time: "no time", sore: "sore", injury: "injury", other: "other" };
let prsByDate = {};

let shownDay = new Date(); // any day inside the week being shown
let firstLoad = true;

function drawStrip(days, summary) {
  $("strip").innerHTML = days.map((d, i) => {
    const st = summary.days[i].status;
    return `
    <button type="button" class="${d.is_today ? "today" : ""}" data-i="${i}" aria-label="${esc(d.weekday)}: ${esc(d.title)}, ${st}">
      <span class="wd">${esc(d.weekday.slice(0, 3))}</span>
      <span class="dn">${new Date(d.date + "T12:00:00").getDate()}</span>
      <span class="ty">${esc(d.title)}</span>
      <span class="st ${st}"></span>
    </button>`;
  }).join("");
  $("strip").querySelectorAll("button").forEach((b) => {
    b.onclick = () => $(`day-${b.dataset.i}`).scrollIntoView({ behavior: "smooth", block: "start" });
  });
}

function progressRow(label, done, planned) {
  const pct = planned ? Math.min(100, (done / planned) * 100) : 0;
  return `<div>
    <div class="prow-top"><span>${label}</span><span class="count">${done} of ${planned}</span></div>
    <div class="track"><span style="width: ${pct}%"></span></div>
  </div>`;
}

// What you actually did that day (from Strong and Garmin), shown inside the day's card.
function doneHtml(s) {
  const lines = [];
  if (s.lifted && s.status === "swapped") {
    lines.push(esc(`Did a different workout: ${s.lifted.exercise_names.slice(0, 4).join(", ")}${s.lifted.exercise_names.length > 4 ? "…" : ""}`));
  } else if (s.lifted) {
    const prs = prsByDate[s.date] || [];
    lines.push(esc(`✓ Logged ${s.lifted.sets} sets, ${s.lifted.exercises} exercises in Strong`) +
      (prs.length ? ` <span class="pr">🏆 ${prs.map((p) => esc(p.exercise)).join(", ")}</span>` : ""));
  } else if (s.marked_only) {
    lines.push("✓ Marked done · upload Strong to log the sets");
  }
  if (s.status === "skipped" && s.checkin) {
    lines.push(esc(`Skipped${s.checkin.reason ? ` · ${REASON_LABEL[s.checkin.reason] || s.checkin.reason}` : ""}${s.checkin.note ? ` · ${s.checkin.note}` : ""}`));
  }
  for (const r of s.runs) {
    lines.push(esc(`✓ Ran ${r.km} km in ${r.minutes} min${r.pace ? ` · ${r.pace}/km` : ""}${r.avg_hr ? ` · ${r.avg_hr} bpm avg` : ""}`));
  }
  // Past or today, nothing logged: quick check-in buttons right on the day.
  // Not on run-only days: Garmin marks those done by itself.
  if (["missed", "today"].includes(s.status) && !s.run_only) {
    lines.push(`<span class="btns"><button class="button" type="button" data-checkin="done" data-date="${s.date}">Mark done</button>
      <button class="button" type="button" data-checkin="skipped" data-date="${s.date}">Skipped</button></span>`);
  }
  if (s.checkin && ["done", "skipped", "swapped"].includes(s.status) && !s.lifted && !s.run_only) {
    lines.push(`<button class="copy-link" type="button" data-uncheck="${s.date}">Undo</button>`);
  }
  return lines.map((l) => `<div class="done-line ${s.status === "skipped" ? "skip" : ""}">${l}</div>`).join("");
}

function wireCheckins() {
  document.querySelectorAll("[data-checkin]").forEach((b) => {
    b.onclick = async () => {
      try {
        await api("/api/checkin", { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ status: b.dataset.checkin, date: b.dataset.date, reason: b.dataset.checkin === "skipped" ? "other" : null }) });
        toast(b.dataset.checkin === "done" ? "Marked done" : "Marked skipped. Add the reason from Today next time.");
        loadWeek();
      } catch (err) { toast(err.message, "bad"); }
    };
  });
  document.querySelectorAll("[data-uncheck]").forEach((b) => {
    b.onclick = async () => {
      await api(`/api/checkin/${b.dataset.uncheck}`, { method: "DELETE" }).catch((e) => toast(e.message, "bad"));
      loadWeek();
    };
  });
}

async function loadWeek() {
  try {
    const day = isoDate(shownDay);
    const [p, s, prs] = await Promise.all([api(`/api/plan?day=${day}`), api(`/api/week-summary?day=${day}`),
                                           api("/api/progress/prs?days=60").catch(() => []), zonesReady]);
    prsByDate = {};
    for (const pr of prs) (prsByDate[pr.date] ||= []).push(pr);
    const fmt = { day: "numeric", month: "short" };
    $("range").textContent = `${niceDate(p.days[0].date, fmt)} – ${niceDate(p.days[6].date, fmt)}`;
    $("source").textContent = SOURCE_LABEL[p.source] || p.source;

    drawStrip(p.days, s);
    $("week-rows").innerHTML = progressRow("Lifting sessions", s.lifts.done, s.lifts.planned) +
                               progressRow("Runs", s.runs.done, s.runs.planned);
    $("upload-banner").hidden = !s.maybe_not_uploaded;

    $("rules").innerHTML = p.notes.map((n) => `<li>${esc(n)}</li>`).join("");
    $("rules-section").hidden = !p.notes.length;

    $("days").innerHTML = p.days.map((d, i) => {
      const st = s.days[i];
      const rest = !d.lifts.length && !d.runs.length;
      const label = STATUS_LABEL[st.status];
      return `<section class="section day reveal" id="day-${i}" data-date="${d.date}" style="--i: ${i + 5}">
        <h2 class="section-header">
          <span>${esc(d.weekday)} · ${niceDate(d.date, fmt)}</span>
          ${label ? `<span class="status ${st.status}">${label}</span>` : ""}
        </h2>
        <div class="card">
          ${workoutHeadHtml(d, "h3")}
          ${rest ? "" : dayHtml(d)}
          ${rest && d.notes ? `<p class="day-note">${esc(d.notes)}</p>` : ""}
          ${doneHtml(st)}
        </div>
      </section>`;
    }).join("");

    // First visit, later in the week: jump to today. On Sunday stay at the top,
    // so the week's summary and rules are the first thing you read.
    const todayIndex = p.days.findIndex((d) => d.is_today);
    if (firstLoad && todayIndex > 0) {
      setTimeout(() => $(`day-${todayIndex}`).scrollIntoView({ behavior: "smooth", block: "start" }), 400);
    }
    firstLoad = false;
    loadWatch();
    addCopyLinks();
    wireCheckins();
  } catch (err) {
    toast(err.message, "bad");
  }
}

// --- on your watch -----------------------------------------------------------------------------

async function loadWatch() {
  try {
    const s = await api(`/api/watch/status?day=${isoDate(shownDay)}`);
    const state = $("watch-state");
    const btn = $("send-btn");
    if (!s.configured) {
      state.className = "watch-state";
      state.textContent = "Not connected. Add your intervals.icu key in .env (see Settings).";
      btn.disabled = true;
    } else if (s.week_is_past) {
      state.className = "watch-state";
      state.textContent = "This week is over.";
      btn.disabled = true;
    } else if (s.week_up_to_date) {
      state.className = "watch-state ok";
      state.textContent = `✓ On your watch (sent ${timeAgo(s.last_sent_at)})`;
      btn.disabled = false;
      btn.textContent = "Send again";
    } else if (s.week_sent) {
      state.className = "watch-state stale";
      state.textContent = "The plan changed since you last sent it. Send it again.";
      btn.disabled = false;
      btn.textContent = "Send week to Garmin";
    } else {
      state.className = "watch-state";
      state.textContent = "This week isn't on your watch yet.";
      btn.disabled = false;
      btn.textContent = "Send week to Garmin";
    }
  } catch (err) {
    $("watch-state").textContent = err.message;
  }
}

async function sendWeek() {
  const btn = $("send-btn");
  btn.disabled = true;
  btn.textContent = "Sending…";
  try {
    const r = await api(`/api/watch/send?day=${isoDate(shownDay)}`, { method: "POST" });
    const parts = [`${r.lifts} gym`, `${r.runs} run${r.runs === 1 ? "" : "s"}`];
    toast(`Sent ${parts.join(" + ")} to Garmin. Your watch gets them on its next sync.`);
    if (r.garmin_problems.length) toast(`Garmin reported: ${r.garmin_problems.join("; ")}`, "bad");
  } catch (err) {
    toast(err.message, "bad");
  }
  loadWatch();
}

// "Copy workout" under each run: the exact text sent to intervals.icu.
async function addCopyLinks() {
  try {
    const previews = await api(`/api/watch/previews?day=${isoDate(shownDay)}`);
    for (const p of previews) {
      const card = document.querySelector(`.day[data-date="${p.date}"] .run[data-run="${p.index}"] > div:last-child`);
      if (!card || card.querySelector(".copy-link")) continue;
      const link = document.createElement("button");
      link.className = "copy-link";
      link.type = "button";
      link.textContent = "Copy workout";
      link.onclick = () => showCopySheet(p.name, p.text,
        "To add it by hand: intervals.icu → Calendar → add a Run workout → paste this into the workout text.");
      card.appendChild(link);
    }
  } catch { /* the copy links are optional */ }
}

function moveWeeks(n) {
  shownDay = new Date(shownDay.getTime() + n * 7 * 86400000);
  loadWeek();
}

tabbar("today");   // Week lives under Today now (no Week tab), so Today stays lit
$("prev").innerHTML = icon("left", 16);
$("next").innerHTML = icon("right", 16);
$("prev").addEventListener("click", () => moveWeeks(-1));
$("next").addEventListener("click", () => moveWeeks(1));
$("this-week").addEventListener("click", () => { shownDay = new Date(); loadWeek(); });
$("send-btn").addEventListener("click", sendWeek);
loadWeek();
api("/api/coach/status").then((s) => { $("proposal-banner").hidden = !s.pending_plan; }).catch(() => {});
