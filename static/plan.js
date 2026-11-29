// Week plan page: Sunday → Saturday for one week, with today highlighted.

const SOURCE_LABEL = {
  seed: "Starting plan",
  coach: "Written by your coach",
  manual: "Saved manually",
  carried: "Carried over from an earlier week",
};

let shownDay = new Date(); // any day inside the week being shown
let firstLoad = true;

const isoDate = (d) => d.toLocaleDateString("en-CA"); // "YYYY-MM-DD" in local time

function drawStrip(days) {
  $("strip").innerHTML = days.map((d, i) => `
    <button type="button" data-kind="${kindOf(d)}" class="${d.is_today ? "today" : ""}" data-i="${i}"
            aria-label="${esc(d.weekday)}: ${esc(d.title)}">
      <span class="wd">${esc(d.weekday.slice(0, 3))}</span>
      <span class="dn">${new Date(d.date + "T12:00:00").getDate()}</span>
      <span class="dot"></span>
    </button>`).join("");
  $("strip").querySelectorAll("button").forEach((b) => {
    b.onclick = () => $(`day-${b.dataset.i}`).scrollIntoView({ behavior: "smooth", block: "start" });
  });
}

async function loadWeek() {
  try {
    const p = await api(`/api/plan?day=${isoDate(shownDay)}`);
    const first = p.days[0].date, last = p.days[6].date;
    $("week-label").textContent = `${niceDate(first, { day: "numeric", month: "short" })} – ${niceDate(last, { day: "numeric", month: "short" })}`;
    $("source-chip").textContent = SOURCE_LABEL[p.source] || p.source;

    drawStrip(p.days);

    $("notes").innerHTML = p.notes.map((n) => `<li>${esc(n)}</li>`).join("");
    $("notes-card").hidden = !p.notes.length;

    $("days").innerHTML = p.days.map((d, i) => {
      const rest = !d.lifts.length && !d.runs.length;
      return `<section class="card day-card reveal${d.is_today ? " today" : ""}${rest ? " rest" : ""}"
                       id="day-${i}" data-kind="${kindOf(d)}" style="--i: ${i + 3}">
        <div class="card-head" style="margin-bottom:4px">
          <span class="chip kind"><span class="dot"></span>${esc(d.weekday)}</span>
          <span class="muted small">${d.is_today ? "Today" : niceDate(d.date, { day: "numeric", month: "short" })}</span>
        </div>
        <div class="day-title">${esc(d.title)}</div>
        ${d.focus ? `<p class="focus">${esc(d.focus)}</p>` : ""}
        ${statChips(d)}
        ${dayHtml(d)}
      </section>`;
    }).join("");

    // First visit, later in the week: jump to today. On Sunday stay at the
    // top, so the week's focus notes are the first thing you read.
    const todayIndex = p.days.findIndex((d) => d.is_today);
    if (firstLoad && todayIndex > 0) {
      setTimeout(() => $(`day-${todayIndex}`).scrollIntoView({ behavior: "smooth", block: "start" }), 450);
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

$("prev").addEventListener("click", () => moveWeeks(-1));
$("next").addEventListener("click", () => moveWeeks(1));
$("this-week").addEventListener("click", () => { shownDay = new Date(); loadWeek(); });
loadWeek();
