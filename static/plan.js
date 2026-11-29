// Week page: Sunday → Saturday for one week, today highlighted.

const SOURCE_LABEL = {
  seed: "Starting plan",
  coach: "Written by your coach",
  manual: "Saved manually",
  carried: "Carried over from an earlier week",
};

let shownDay = new Date(); // any day inside the week being shown
let firstLoad = true;

const isoDate = (d) => d.toLocaleDateString("en-CA"); // "YYYY-MM-DD" in local time
const short = (day) => (day.title === "Rest" ? "Off" : day.title);  // label under each date

function drawStrip(days) {
  $("strip").innerHTML = days.map((d, i) => `
    <button type="button" class="${d.is_today ? "today" : ""}" data-i="${i}" aria-label="${esc(d.weekday)}: ${esc(d.title)}">
      <span class="wd">${esc(d.weekday.slice(0, 3))}</span>
      <span class="dn">${new Date(d.date + "T12:00:00").getDate()}</span>
      <span class="ty">${esc(short(d))}</span>
    </button>`).join("");
  $("strip").querySelectorAll("button").forEach((b) => {
    b.onclick = () => $(`day-${b.dataset.i}`).scrollIntoView({ behavior: "smooth", block: "start" });
  });
}

async function loadWeek() {
  try {
    const p = await api(`/api/plan?day=${isoDate(shownDay)}`);
    const fmt = { day: "numeric", month: "short" };
    $("range").textContent = `${niceDate(p.days[0].date, fmt)} – ${niceDate(p.days[6].date, fmt)}`;
    $("source").textContent = SOURCE_LABEL[p.source] || p.source;

    drawStrip(p.days);

    $("notes").innerHTML = p.notes.map((n) => `<li><span>${esc(n)}</span></li>`).join("");
    $("notes-section").hidden = !p.notes.length;

    $("days").innerHTML = p.days.map((d, i) => {
      const rest = !d.lifts.length && !d.runs.length;
      return `<section class="section day reveal${d.is_today ? " today" : ""}${rest ? " rest" : ""}" id="day-${i}" style="--i: ${i + 3}">
        <h2 class="label"><span class="n">${pad2(i + 1)}</span> ${esc(d.weekday)}</h2>
        <div class="day-head">
          <div class="display t">${esc(d.title)}</div>
          <div class="when">${d.is_today ? "● Today" : niceDate(d.date, fmt)}</div>
        </div>
        ${d.focus ? `<p class="focus">${esc(d.focus)}</p>` : ""}
        ${metaHtml(d)}
        ${dayHtml(d)}
      </section>`;
    }).join("");

    // First visit, later in the week: jump to today. On Sunday stay at the top,
    // so the week's rules are the first thing you read.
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
