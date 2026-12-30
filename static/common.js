// Shared helpers for every page. Loaded before each page's own script.

const $ = (id) => document.getElementById(id);

// --- icons: simple line icons as inline SVG (they take the text color) -------------

const ICON_PATHS = {
  today: '<rect x="3.5" y="5" width="17" height="15" rx="3"/><path d="M3.5 10h17M8 3v4M16 3v4"/>',
  week: '<rect x="3.5" y="4" width="17" height="16" rx="3"/><path d="M8 9h8M8 13h8M8 17h5"/>',
  food: '<path d="M5 3v6a3 3 0 0 0 6 0V3M8 3v18"/><path d="M18.5 21V3c-2.2 1-3.7 3.6-3.7 7.6V14h3.7"/>',   // fork + knife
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

// Pinch-to-zoom off (iOS Safari ignores user-scalable=no, but honours a cancelled gesture).
// Charts still get their own pointer events for scrubbing.
document.addEventListener("gesturestart", (e) => e.preventDefault(), { passive: false });

function tabbar(current) {
  // Food took Week's spot (logging food is daily; the week plan is one tap away from Today).
  const tabs = [["today", "/", "Today"], ["food", "/food", "Food"], ["progress", "/progress", "Progress"],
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

const VIA_TAILSCALE = location.hostname.endsWith(".ts.net");
const OFFLINE_HINT = VIA_TAILSCALE ? "Check that Tailscale is on" : "Check your internet";

// fetch() wrapper: parses JSON and turns error responses into exceptions
// carrying the server's own message ({"error": "..."}).
// Extra options: timeoutMs (give up after this long; without it a stalled connection can
// spin forever) and quiet (no red bar on top: the page shows its own message).
// err.kind says what went wrong: "timeout", "offline", "login" (Cloudflare's login ran out),
// "server" (5xx) or "refused" (4xx).

async function api(path, { timeoutMs, quiet, ...options } = {}) {
  const fail = (message, kind) => Object.assign(new Error(message), { kind });
  if (timeoutMs) options.signal = AbortSignal.timeout(timeoutMs);
  // Cloudflare Access (the login in front of coach.oded.app) answers a request carrying this
  // header with a plain 401 when the login has run out, instead of a redirect fetch can't follow.
  options.headers = { ...options.headers, "X-Requested-With": "XMLHttpRequest" };
  let res, data;
  try {
    res = await fetch(path, options);
    // A bad body is fine (some errors have none), but the timeout can also hit while reading it.
    data = await res.json().catch((err) => { if (options.signal?.aborted) throw err; return {}; });
  } catch {
    if (options.signal?.aborted) throw fail(`No answer after ${Math.round(timeoutMs / 1000)} seconds.`, "timeout");
    // fetch() itself failing means the server isn't reachable at all (stopped, or
    // the connection is down). Show it once, at the top, instead of random errors.
    if (!quiet) setOffline(true);
    throw fail(`Can't reach the app. ${OFFLINE_HINT}.`, "offline");
  }
  if (res.status === 401 && !data.error) {   // our own 401s (a bad Garmin key) carry an error text
    setOffline(true, `Your login ran out. <a href="">Log in again</a>.`);
    throw fail("Your login ran out. Reload the page to log in again.", "login");
  }
  setOffline(false);
  if (!res.ok) {
    const err = fail(data.error || `Request failed (${res.status})`, res.status >= 500 ? "server" : "refused");
    throw Object.assign(err, { data });      // the whole answer, for pages that need more than the message
  }
  return data;
}

function setOffline(offline, html = `Can't reach the app. ${OFFLINE_HINT}, then <a href="">reload</a>.`) {
  let el = document.getElementById("offline");
  if (!offline) { el?.remove(); return; }
  if (el) { el.innerHTML = html; return; }
  el = document.createElement("div");
  el.id = "offline";
  el.className = "offline";
  el.setAttribute("role", "alert");
  el.innerHTML = html;
  document.body.prepend(el);
}

const prBadge = (pr) => (pr ? `<span class="pr" title="New best: est. 1RM ${pr.e1rm} kg, was ${pr.previous_e1rm}">🏆 PR</span>` : "");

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
  day.runs.forEach((r, n) => {
    parts.push(`<div class="run" data-run="${n}">
      <div class="run-icon">${icon("run", 20)}</div>
      <div>
        <div class="run-title">${esc(r.title)}</div>
        <div class="run-specs">${r.duration_min} min · HR ${esc(r.heart_rate)}</div>
        ${r.blocks && r.blocks.length ? runStepsHtml(r.blocks) : `<div class="run-details">${esc(r.details)}</div>`}
      </div>
    </div>`);
  });
  if (day.notes) parts.push(`<p class="day-note">${esc(day.notes)}</p>`);
  return parts.join("");
}

// Heart-rate zones (% of LTHR, like Garmin), loaded once per page. Pages that draw runs
// wait for this before drawing, so step labels can say which zone a target is in.
let hrZones = null;
const zonesReady = api("/api/zones").then((z) => { hrZones = z; }).catch(() => {});

function zoneOf(bpm) {
  if (!hrZones || !bpm) return null;
  const pct = Math.round((bpm / hrZones.lthr) * 100);
  return (hrZones.zones.find((z) => z.high === null || pct <= z.high) || hrZones.zones.at(-1)).zone;
}

// "Z4", or "Z3–Z4" when a range crosses zones; "" before zones load.
function zoneLabel(low, high) {
  const a = zoneOf(low || high), b = zoneOf(high || low);
  if (!a) return "";
  return low && a !== b ? `${a}–${b}` : b;
}

// A run's steps as the watch will show them: "4× Tempo 5 min · 175–185 bpm (Z4)".
function runStepsHtml(blocks) {
  const hr = (s) => {
    const bpm = s.hr_low && s.hr_high ? `${s.hr_low}–${s.hr_high} bpm` : s.hr_high ? `under ${s.hr_high} bpm` : "";
    const z = bpm ? zoneLabel(s.hr_low, s.hr_high) : "";
    return bpm && z ? `${bpm} (${z})` : bpm;
  };
  const mins = (m) => (m % 1 ? `${Math.floor(m)}:${String(Math.round((m % 1) * 60)).padStart(2, "0")} min` : `${m} min`);
  return `<ol class="run-steps">${blocks.map((b) => {
    const steps = b.steps.map((s) => `${esc(s.label)} ${mins(s.minutes)}${hr(s) ? ` · ${hr(s)}` : ""}`);
    return b.repeat > 1
      ? `<li><strong>${b.repeat}×</strong> ${steps.join(", then ")}</li>`
      : steps.map((x) => `<li>${x}</li>`).join("");
  }).join("")}</ol>`;
}

// Copy text to the clipboard. The modern API only works on https/localhost; on the
// phone over Wi-Fi (plain http) fall back to the older select-and-copy method.
async function copyText(text) {
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch { /* try the fallback */ }
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.setAttribute("readonly", "");
  ta.style.position = "fixed";
  ta.style.opacity = "0";
  document.body.appendChild(ta);
  ta.select();
  let ok = false;
  try { ok = document.execCommand("copy"); } catch { ok = false; }
  ta.remove();
  return ok;
}

// A bottom sheet showing workout text with a Copy button (text stays selectable).
function showCopySheet(title, text, hint) {
  document.getElementById("sheet")?.remove();
  const el = document.createElement("div");
  el.id = "sheet";
  el.className = "sheet-backdrop";
  el.innerHTML = `<div class="sheet" role="dialog" aria-label="${esc(title)}">
    <div class="sheet-head"><strong>${esc(title)}</strong><button class="button" type="button" data-close>Done</button></div>
    <pre class="sheet-text">${esc(text)}</pre>
    ${hint ? `<p class="footnote secondary">${esc(hint)}</p>` : ""}
    <button class="button filled large" type="button" data-copy>Copy</button>
  </div>`;
  document.body.appendChild(el);
  el.addEventListener("click", (e) => { if (e.target === el || e.target.closest("[data-close]")) el.remove(); });
  el.querySelector("[data-copy]").onclick = async () => {
    toast((await copyText(text)) ? "Copied" : "Couldn't copy. Select the text and copy it by hand.", "");
  };
}

// "Log a workout": paste the text Strong shares for one workout → preview → save.
function openLogWorkout(onSaved) {
  document.getElementById("sheet")?.remove();
  const el = document.createElement("div");
  el.id = "sheet";
  el.className = "sheet-backdrop";
  el.innerHTML = `<div class="sheet" role="dialog" aria-label="Log a workout">
    <div class="sheet-head"><strong>Log a workout</strong><button class="button" type="button" data-close>Cancel</button></div>
    <p class="footnote secondary">In Strong: open the workout → Share → copy as text, then paste it here. Or pick the .txt file.</p>
    <textarea class="paste" id="lw-text" rows="8" placeholder="Push&#10;Monday, November 30, 2026 at 6:14 PM&#10;&#10;Bench Press (Barbell)&#10;Set 1: 77.5 kg × 6"></textarea>
    <label class="button" style="justify-self: start">Choose .txt file<input type="file" id="lw-file" accept=".txt,text/plain" hidden></label>
    <div id="lw-preview"></div>
    <button class="button filled large" type="button" id="lw-save" disabled>Save workout</button>
  </div>`;
  document.body.appendChild(el);
  const text = el.querySelector("#lw-text");
  const save = el.querySelector("#lw-save");
  const previewBox = el.querySelector("#lw-preview");
  let timer;
  const preview = async () => {
    save.disabled = true;
    if (!text.value.trim()) { previewBox.innerHTML = ""; return; }
    try {
      const p = await api("/api/strong/preview", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: text.value }),
      });
      const when = new Date(p.workout_start.replace(" ", "T")).toLocaleString("en-GB", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
      previewBox.innerHTML = `<div class="lw-card">
        <strong>${esc(p.name)}</strong> <span class="secondary">· ${when} · ${p.exercises.length} exercises · ${p.set_count} sets</span>
        <ul>${p.exercises.map((e) => `<li>${esc(e.exercise)}: ${e.sets} set${e.sets === 1 ? "" : "s"}, best ${Math.round(e.top.weight_kg * 10) / 10} kg × ${e.top.reps}</li>`).join("")}</ul>
        ${p.notes.length ? `<p class="footnote">📝 ${p.notes.map((n) => esc(n.note)).join(" · ")}</p>` : ""}
        ${p.problems.length ? `<p class="footnote negative">Skipped: ${p.problems.map(esc).join("; ")}</p>` : ""}
      </div>`;
      save.disabled = false;
    } catch (err) {
      previewBox.innerHTML = `<p class="footnote negative">${esc(err.message)}</p>`;
    }
  };
  text.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(preview, 300); });
  el.querySelector("#lw-file").addEventListener("change", async (e) => {
    const f = e.target.files[0];
    if (f) { text.value = await f.text(); preview(); }
  });
  save.onclick = async () => {
    save.disabled = true;
    try {
      const r = await api("/api/strong/workout", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: text.value }),
      });
      toast(`${r.replaced ? "Updated" : "Saved"} ${r.name}: ${r.sets} sets${r.notes ? `, ${r.notes} note${r.notes > 1 ? "s" : ""}` : ""}`);
      el.remove();
      onSaved?.(r);
    } catch (err) {
      toast(err.message, "bad");
      save.disabled = false;
    }
  };
  el.addEventListener("click", (e) => { if (e.target === el || e.target.closest("[data-close]")) el.remove(); });
  setTimeout(() => text.focus(), 50);
}

// The top of a workout card: title, focus line and pills.
function workoutHeadHtml(day, titleTag = "h2") {
  return `<div class="workout-head">
    <${titleTag} class="workout-title">${esc(day.title)}</${titleTag}>
    ${day.focus ? `<p class="workout-focus">${esc(day.focus)}</p>` : ""}
    ${metaHtml(day)}
  </div>`;
}

// --- service worker (push notifications) --------------------------------------------------
// Registered on every page so the phone always has it. Browsers only allow it on https
// (or localhost), so on a plain http address this quietly does nothing.
if ("serviceWorker" in navigator && window.isSecureContext) {
  navigator.serviceWorker.register("/sw.js").catch(() => {});
}
