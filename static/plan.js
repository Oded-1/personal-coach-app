// Week plan page: shows Sunday → Saturday for one week, with today highlighted.

const SOURCE_LABEL = {
  seed: "starting plan",
  coach: "written by the coach",
  manual: "saved manually",
  carried: "carried over from an earlier week",
};

let shownDay = new Date(); // any day inside the week being shown

const isoDate = (d) => d.toLocaleDateString("en-CA"); // "YYYY-MM-DD" in local time

async function loadWeek() {
  try {
    const p = await api(`/api/plan?day=${isoDate(shownDay)}`);
    $("week-label").textContent =
      `${niceDate(p.days[0].date)} – ${niceDate(p.days[6].date)} · ${SOURCE_LABEL[p.source] || p.source}`;

    $("notes").innerHTML = p.notes.map((n) => `<li>${esc(n)}</li>`).join("");
    $("notes-card").hidden = !p.notes.length;

    $("days").innerHTML = p.days.map((d) => {
      const rest = !d.lifts.length && !d.runs.length;
      return `<section class="card day${d.is_today ? " today" : ""}${rest ? " rest" : ""}">
        <div class="day-head">
          <h2>${esc(d.weekday)} · ${esc(d.title)}</h2>
          <span class="muted small">${d.is_today ? "Today" : niceDate(d.date)}</span>
        </div>
        ${d.focus ? `<p class="muted">${esc(d.focus)}</p>` : ""}
        ${dayHtml(d)}
      </section>`;
    }).join("");

    // Later in the week, jump to today. On Sunday stay at the top, so the
    // week's focus notes are the first thing you read.
    const todayIndex = p.days.findIndex((d) => d.is_today);
    if (todayIndex > 0) document.querySelector(".day.today").scrollIntoView({ block: "start" });
  } catch (err) {
    show($("plan-msg"), err.message, "bad");
  }
}

function moveWeeks(n) {
  shownDay = new Date(shownDay.getTime() + n * 7 * 86400000);
  loadWeek();
}

$("prev").addEventListener("click", () => moveWeeks(-1));
$("next").addEventListener("click", () => moveWeeks(1));
$("this-week").addEventListener("click", () => { shownDay = new Date(); loadWeek(); });
loadWeek();
