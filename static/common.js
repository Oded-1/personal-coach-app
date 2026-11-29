// Shared helpers for every page (home + plan). Loaded before each page's own script.

const $ = (id) => document.getElementById(id);

// fetch() wrapper: parses JSON and turns error responses into exceptions
// carrying the server's own message ({"error": "..."}).
async function api(path, options = {}) {
  const res = await fetch(path, options);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
  return data;
}

// Toast: a small message that slides up from the bottom and disappears by itself.
let toastTimer;
function toast(text, kind = "") {
  let el = $("toast");
  if (!el) {
    el = document.createElement("div");
    el.id = "toast";
    el.setAttribute("role", "status");
    document.body.appendChild(el);
  }
  el.textContent = text;
  el.className = `toast ${kind}`;
  requestAnimationFrame(() => el.classList.add("show"));
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove("show"), kind === "bad" ? 5000 : 2800);
}

function niceDate(iso, opts = { weekday: "short", day: "numeric", month: "short" }) {
  // T12:00 avoids timezone edge cases shifting the day.
  return new Date(iso + "T12:00:00").toLocaleDateString(undefined, opts);
}

// Escape text before putting it inside HTML, so a name like "Farmer's <Walk>"
// can never break the page (same idea as ? placeholders in SQL).
function esc(text) {
  const div = document.createElement("div");
  div.textContent = text ?? "";
  return div.innerHTML;
}

// "8-12" → "8–12" (a proper en dash reads better)
const range = (r) => String(r).replace("-", "–");

// Which color family a day belongs to, from its title: "Legs B" → "legs".
function kindOf(day) {
  const t = day.title.toLowerCase();
  if (t.startsWith("legs")) return "legs";
  if (t.startsWith("push")) return "push";
  if (t.startsWith("pull")) return "pull";
  if (t.startsWith("upper")) return "push";
  return "rest";
}

// Quick numbers for a day: exercises, sets, and a rough time estimate
// (~2.5 min per set including rest, plus any run).
function dayStats(day) {
  const sets = day.lifts.reduce((n, l) => n + l.sets, 0);
  const runMin = day.runs.reduce((n, r) => n + r.duration_min, 0);
  const liftMin = Math.round((sets * 2.5) / 5) * 5;
  return { exercises: day.lifts.length, sets, liftMin, runMin };
}

function statChips(day) {
  const s = dayStats(day);
  const chips = [];
  if (s.exercises) {
    chips.push(`<span class="chip">${s.exercises} exercises</span>`);
    chips.push(`<span class="chip">${s.sets} sets</span>`);
    chips.push(`<span class="chip">~${s.liftMin} min</span>`);
  }
  for (const r of day.runs) {
    chips.push(`<span class="chip" style="--kind: var(--run)"><span class="dot"></span>${r.kind === "easy" ? "Easy run" : "Tempo run"}</span>`);
  }
  return chips.length ? `<div class="chips">${chips.join("")}</div>` : "";
}

// One planned day's body: numbered exercises, runs and notes. Used by the Today
// card and by every day on the Plan page, so both always look the same.
function dayHtml(day) {
  const parts = [];
  if (day.lifts.length) {
    parts.push('<ul class="ex-list">' + day.lifts.map((l) => {
      const kg = l.weight_kg != null ? `<div class="kg">${l.weight_kg} kg</div>` : "";
      const effort = l.effort === "last_set_failure" ? '<span class="badge">last set → failure</span>' : "";
      const note = l.notes ? `<div class="ex-note">${esc(l.notes)}</div>` : "";
      return `<li>
        <div><div class="ex-name">${esc(l.exercise)}</div>${note}${effort}</div>
        <div class="ex-dose"><div class="sets">${l.sets} × ${esc(range(l.reps))}</div>${kg}</div>
      </li>`;
    }).join("") + "</ul>");
  }
  for (const r of day.runs) {
    parts.push(`<div class="run-block">
      <div class="run-icon">🏃</div>
      <div>
        <div class="run-title">${esc(r.title)} · ${r.duration_min} min</div>
        <div class="chips" style="margin-top:6px"><span class="chip kind">HR ${esc(r.heart_rate)}</span></div>
        <div class="run-details">${esc(r.details)}</div>
      </div>
    </div>`);
  }
  if (day.notes) parts.push(`<p class="day-note">${esc(day.notes)}</p>`);
  return parts.join("");
}
