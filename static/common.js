// Shared helpers for every page. Loaded before each page's own script.

const $ = (id) => document.getElementById(id);

// --- icons: simple line icons as inline SVG (they take the text color) -------------

const ICON_PATHS = {
  today: '<rect x="3.5" y="5" width="17" height="15" rx="3"/><path d="M3.5 10h17M8 3v4M16 3v4"/>',
  week: '<rect x="3.5" y="4" width="17" height="16" rx="3"/><path d="M8 9h8M8 13h8M8 17h5"/>',
  settings: '<circle cx="12" cy="12" r="3.2"/><path d="M19.4 15a1.6 1.6 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.6 1.6 0 0 0-1.8-.3 1.6 1.6 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.6 1.6 0 0 0-1-1.5 1.6 1.6 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.6 1.6 0 0 0 .3-1.8 1.6 1.6 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.6 1.6 0 0 0 1.5-1 1.6 1.6 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.6 1.6 0 0 0 1.8.3H9a1.6 1.6 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.6 1.6 0 0 0 1 1.5 1.6 1.6 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.6 1.6 0 0 0-.3 1.8V9a1.6 1.6 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.6 1.6 0 0 0-1.5 1z"/>',
  progress: '<path d="M4 19V5M4 19h16"/><path d="M7.5 15l4-4.5 3 3L20 7"/>',
  coach: '<path d="M4 5.5A2.5 2.5 0 0 1 6.5 3h11A2.5 2.5 0 0 1 20 5.5v8a2.5 2.5 0 0 1-2.5 2.5H10l-4.5 4v-4h0A2.5 2.5 0 0 1 4 13.5z"/><path d="M8.5 8.5h7M8.5 11.5h4.5"/>',
  send: '<path d="M12 19V5M6 11l6-6 6 6"/>',
  warn: '<path d="M12 4l9 16H3z"/><path d="M12 10v4M12 17h.01"/>',
  check: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
  lighter: '<path d="M12 5v14M6 13l6 6 6-6"/>',
  moon: '<path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/>',
  question: '<circle cx="12" cy="12" r="9"/><path d="M9.6 9.3a2.5 2.5 0 1 1 3.4 2.4c-.7.3-1 .8-1 1.5v.6M12 17h.01"/>',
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
  const tabs = [["today", "/", "Today"], ["week", "/plan", "Week"], ["progress", "/progress", "Progress"],
                ["coach", "/coach", "Coach"], ["settings", "/settings", "Settings"]];
  const nav = document.createElement("nav");
  nav.className = "tabbar";
  nav.setAttribute("aria-label", "Main");
  nav.innerHTML = tabs.map(([key, href, label]) =>
    `<a href="${href}" ${key === current ? 'aria-current="page"' : ""}>${icon(key, 25)}<span>${label}</span></a>`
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

// "Synced 3 h ago" style relative time.
function timeAgo(iso, prefix = "") {
  if (!iso) return "Never";
  const minutes = Math.round((Date.now() - new Date(iso)) / 60000);
  if (minutes < 1) return `${prefix}just now`;
  if (minutes < 60) return `${prefix}${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${prefix}${hours} h ago`;
  const days = Math.round(hours / 24);
  return `${prefix}${days} day${days > 1 ? "s" : ""} ago`;
}

// "2026-11-29" for a JS Date in local time
const isoDate = (d) => d.toLocaleDateString("en-CA");

// The coach writes light formatting: **bold**, "- " bullets, blank lines between
// paragraphs. Turn that into HTML *after* escaping, so nothing it writes can inject HTML.
function richText(text) {
  const blocks = esc(text || "").trim().split(/\n\s*\n/);
  return blocks.map((block) => {
    const lines = block.split("\n");
    const bold = (s) => s.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
    if (lines.every((l) => /^\s*[-•]\s+/.test(l))) {
      return `<ul>${lines.map((l) => `<li>${bold(l.replace(/^\s*[-•]\s+/, ""))}</li>`).join("")}</ul>`;
    }
    return `<p>${bold(lines.join("<br>"))}</p>`;
  }).join("");
}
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
  if (s.exercises) {
    parts.push(`<span class="pill">${s.exercises} exercises</span>`,
               `<span class="pill">${s.sets} sets</span>`,
               `<span class="pill">~${s.minutes} min</span>`);
  }
  for (const r of s.runs) parts.push(`<span class="pill blue">${r.kind === "easy" ? "Easy run" : "Tempo run"}</span>`);
  return parts.length ? `<div class="meta">${parts.join("")}</div>` : "";
}

// The day's body: exercise table, runs and notes. The Today page and every day on
// the Week page use this, so a workout always looks the same everywhere.
function dayHtml(day) {
  const parts = [];
  if (day.lifts.length) {
    parts.push('<ul class="exercises">' + day.lifts.map((l) => {
      const sub = [];
      if (l.effort === "last_set_failure") sub.push('<span class="effort">Last set to failure</span>');
      if (l.notes) sub.push(esc(l.notes));
      return `<li>
        <div>
          <div class="ex-name">${esc(l.exercise)}</div>
          ${sub.length ? `<div class="ex-sub">${sub.join(" · ")}</div>` : ""}
        </div>
        <div class="ex-dose">
          <div class="sets">${l.sets} × ${esc(range(l.reps))}</div>
          ${l.weight_kg != null ? `<div class="kg">${l.weight_kg} kg</div>` : ""}
        </div>
      </li>`;
    }).join("") + "</ul>");
  }
  for (const r of day.runs) {
    parts.push(`<div class="run">
      <div class="run-icon">${icon("run", 20)}</div>
      <div>
        <div class="run-title">${esc(r.title)}</div>
        <div class="run-specs">${r.duration_min} min · HR ${esc(r.heart_rate)}</div>
        <div class="run-details">${esc(r.details)}</div>
      </div>
    </div>`);
  }
  if (day.notes) parts.push(`<p class="day-note">${esc(day.notes)}</p>`);
  return parts.join("");
}

// The top of a workout card: title, focus line and pills.
function workoutHeadHtml(day, titleTag = "h2") {
  return `<div class="workout-head">
    <${titleTag} class="workout-title">${esc(day.title)}</${titleTag}>
    ${day.focus ? `<p class="workout-focus">${esc(day.focus)}</p>` : ""}
    ${metaHtml(day)}
  </div>`;
}
