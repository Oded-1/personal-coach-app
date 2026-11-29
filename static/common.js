// Shared helpers for every page. Loaded before each page's own script.

const $ = (id) => document.getElementById(id);

// --- icons: simple line icons as inline SVG (they take the text color) -------------

const ICON_PATHS = {
  today: '<rect x="3.5" y="5" width="17" height="15" rx="2"/><path d="M3.5 10h17M8 3v4M16 3v4"/><path d="M8.5 14.5l2 2 4.5-4.5"/>',
  week: '<path d="M4 6h16M4 12h16M4 18h10"/>',
  settings: '<circle cx="12" cy="12" r="3"/><path d="M12 2.5v3M12 18.5v3M2.5 12h3M18.5 12h3M5.3 5.3l2.1 2.1M16.6 16.6l2.1 2.1M5.3 18.7l2.1-2.1M16.6 7.4l2.1-2.1"/>',
  sync: '<path d="M20 11a8 8 0 0 0-14.7-4.3M4 13a8 8 0 0 0 14.7 4.3"/><path d="M20 4v7h-7M4 20v-7h7"/>',
  upload: '<path d="M12 16V4M7 9l5-5 5 5"/><path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3"/>',
  run: '<circle cx="15" cy="4.5" r="1.8"/><path d="M8 21l3-6 3 2v5M6 12l3-4 4 1 2 4 3 1"/>',
  left: '<path d="M15 5l-7 7 7 7"/>',
  right: '<path d="M9 5l7 7-7 7"/>',
};

function icon(name, size = 18) {
  return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor"
    stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICON_PATHS[name]}</svg>`;
}

// --- theme: "system" (follow the phone), "light" or "dark" -------------------------
// The choice is saved in this browser's localStorage. A tiny script in each page's
// <head> applies it before the page draws, so there's no flash of the wrong theme.

function getTheme() {
  try { return localStorage.getItem("theme") || "system"; } catch { return "system"; }
}

function setTheme(theme) {
  try {
    if (theme === "system") localStorage.removeItem("theme");
    else localStorage.setItem("theme", theme);
  } catch { /* private mode: the choice just won't be remembered */ }
  if (theme === "system") delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = theme;
}

// --- bottom tab bar: same on every page, current page highlighted ----------------------

function tabbar(current) {
  const tabs = [["today", "/", "Today"], ["week", "/plan", "Week"], ["settings", "/settings", "Settings"]];
  const nav = document.createElement("nav");
  nav.className = "tabbar";
  nav.setAttribute("aria-label", "Main");
  nav.innerHTML = tabs.map(([key, href, label]) =>
    `<a href="${href}" ${key === current ? 'aria-current="page"' : ""}>${icon(key, 22)}<span>${label}</span></a>`
  ).join("");
  document.body.appendChild(nav);
}

// --- data + messages ------------------------------------------------------------------

// fetch() wrapper: parses JSON and turns error responses into exceptions
// carrying the server's own message ({"error": "..."}).
async function api(path, options = {}) {
  const res = await fetch(path, options);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
  return data;
}

// Toast: a small message that slides up above the tab bar and disappears by itself.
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
  toastTimer = setTimeout(() => el.classList.remove("show"), kind === "bad" ? 5000 : 2600);
}

// --- formatting -------------------------------------------------------------------------

function niceDate(iso, opts = { weekday: "short", day: "numeric", month: "short" }) {
  // T12:00 avoids timezone edge cases shifting the day.
  return new Date(iso + "T12:00:00").toLocaleDateString("en-GB", opts);
}

// Escape text before putting it inside HTML, so a name like "Farmer's <Walk>"
// can never break the page (same idea as ? placeholders in SQL).
function esc(text) {
  const div = document.createElement("div");
  div.textContent = text ?? "";
  return div.innerHTML;
}

const range = (r) => String(r).replace("-", "–");   // "8-12" → "8–12"
const pad2 = (n) => String(n).padStart(2, "0");      // 3 → "03"

// --- a planned day -----------------------------------------------------------------------

// Quick numbers: exercises, sets, a rough time (~2.5 min per set incl. rest), runs.
function dayStats(day) {
  const sets = day.lifts.reduce((n, l) => n + l.sets, 0);
  return {
    exercises: day.lifts.length,
    sets,
    minutes: Math.round((sets * 2.5) / 5) * 5,
    runs: day.runs,
  };
}

function metaHtml(day) {
  const s = dayStats(day);
  const parts = [];
  if (s.exercises) parts.push(`<span>${s.exercises} ex</span>`, `<span>${s.sets} sets</span>`, `<span>~${s.minutes} min</span>`);
  for (const r of s.runs) parts.push(`<span class="hot">+ ${r.kind === "easy" ? "easy" : "tempo"} run</span>`);
  return parts.length ? `<div class="meta">${parts.join("")}</div>` : "";
}

// The day's body: exercise table, runs and notes. The Today page and every day on
// the Week page use this, so a workout always looks the same everywhere.
function dayHtml(day) {
  const parts = [];
  if (day.lifts.length) {
    parts.push('<ol class="ex">' + day.lifts.map((l, i) => `
      <li>
        <span class="i">${pad2(i + 1)}</span>
        <div>
          <div class="name">${esc(l.exercise)}</div>
          ${l.notes ? `<div class="note">${esc(l.notes)}</div>` : ""}
          ${l.effort === "last_set_failure" ? '<span class="tag">Last set to failure</span>' : ""}
        </div>
        <div class="dose">
          <div class="sr">${l.sets}×${esc(range(l.reps))}</div>
          ${l.weight_kg != null ? `<div class="kg">${l.weight_kg} kg</div>` : '<div class="kg">—</div>'}
        </div>
      </li>`).join("") + "</ol>");
  }
  for (const r of day.runs) {
    parts.push(`<div class="run">
      ${icon("run", 20)}
      <div>
        <div class="title">${esc(r.title)}</div>
        <div class="specs">${r.duration_min} min / HR ${esc(r.heart_rate)}</div>
        <div class="details">${esc(r.details)}</div>
      </div>
    </div>`);
  }
  if (day.notes) parts.push(`<p class="day-note">${esc(day.notes)}</p>`);
  return parts.join("");
}
