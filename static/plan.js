// Week page: the plan for Sunday → Saturday, plus what you actually did.

const SOURCE_LABEL = {
  seed: "Starting plan",
  coach: "Written by your coach",
  manual: "Saved manually",
  carried: "Carried over from last plan",
};
const STATUS_LABEL = { done: "Done ✓", swapped: "Different workout", missed: "Missed", today: "Today", upcoming: "", rest: "" };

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
    lines.push(`Did a different workout: ${s.lifted.exercise_names.slice(0, 4).join(", ")}${s.lifted.exercise_names.length > 4 ? "…" : ""}`);
  } else if (s.lifted) {
    lines.push(`✓ Logged ${s.lifted.sets} sets, ${s.lifted.exercises} exercises in Strong`);
  }
  for (const r of s.runs) {
    lines.push(`✓ Ran ${r.km} km in ${r.minutes} min${r.pace ? ` · ${r.pace}/km` : ""}${r.avg_hr ? ` · ${r.avg_hr} bpm avg` : ""}`);
  }
  return lines.map((l) => `<div class="done-line">${esc(l)}</div>`).join("");
}

async function loadWeek() {
  try {
    const day = isoDate(shownDay);
    const [p, s] = await Promise.all([api(`/api/plan?day=${day}`), api(`/api/week-summary?day=${day}`)]);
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
      return `<section class="section day reveal" id="day-${i}" style="--i: ${i + 4}">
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
  } catch (err) {
    toast(err.message, "bad");
  }
}

function moveWeeks(n) {
  shownDay = new Date(shownDay.getTime() + n * 7 * 86400000);
  loadWeek();
}

tabbar("week");
$("prev").innerHTML = icon("left", 16);
$("next").innerHTML = icon("right", 16);
$("prev").addEventListener("click", () => moveWeeks(-1));
$("next").addEventListener("click", () => moveWeeks(1));
$("this-week").addEventListener("click", () => { shownDay = new Date(); loadWeek(); });
loadWeek();
api("/api/coach/status").then((s) => { $("proposal-banner").hidden = !s.pending_plan; }).catch(() => {});
