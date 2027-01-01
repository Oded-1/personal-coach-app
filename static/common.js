// Shared helpers for every page. Loaded before each page's own script.

const $ = (id) => document.getElementById(id);

// The version with accounts (friends and family). The server marks <body>; without it every page
// is the single-person app, word for word.
const ACCOUNTS = document.body.classList.contains("accounts");
const HAS = (what) => !document.body.classList.contains(`no-${what}`);      // "food", "strong", "watch"
const WATCH = { garmin: "Garmin", fitbit: "Fitbit", apple: "Apple Watch" }[document.body.dataset.watch] || null;

// --- icons: simple line icons as inline SVG (they take the text color) -------------

const ICON_PATHS = {
  today: '<rect x="3.5" y="5" width="17" height="15" rx="3"/><path d="M3.5 10h17M8 3v4M16 3v4"/>',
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
  run: '<circle cx="15" cy="4.5" r="1.8"/><path d="M8 21l3-6 3 2v5M6 12l3-4 4 1 2 4 3 1"/>',
  close: '<path d="M6.5 6.5l11 11M17.5 6.5l-11 11"/>',
  note: '<rect x="5.5" y="3" width="14" height="18" rx="2.5"/><path d="M9.5 3v18M3.5 8h3M3.5 12h3M3.5 16h3M12.5 8h4M12.5 11.5h4"/>',
  more: '<g fill="currentColor" stroke="none"><circle cx="5" cy="12" r="1.9"/><circle cx="12" cy="12" r="1.9"/><circle cx="19" cy="12" r="1.9"/></g>',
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
                ["coach", "/coach", "Coach"], ["settings", "/settings", "Settings"]].filter(([key]) => key !== "food" || HAS("food"));
  const nav = document.createElement("nav");
  nav.className = "tabbar";
  nav.setAttribute("aria-label", "Main");
  nav.innerHTML = tabs.map(([key, href, label]) =>
    `<a href="${href}" ${key === current ? 'aria-current="page"' : ""}>${icon(key, 25)}<span>${label}</span></a>`
  ).join("");
  document.body.appendChild(nav);
  // A tick when you pick a page. The link still opens right after it, as normal.
  nav.addEventListener("click", (e) => { if (e.target.closest("a")) haptic(); });
}

// --- touch: vibration and swipes ---------------------------------------------------------------

// A tiny tap you can feel. Android: the normal vibration API. iPhone has no such API for web
// apps; flipping a hidden iOS switch made the phone tick on iOS 17.4 to 26.4 (reported blocked
// since 26.5), so this is a bonus: everything it marks also has to be visible.
let hapticLabel = null;
function haptic(kind = "tap") {
  try {
    if (navigator.vibrate) {
      if (navigator.userActivation?.hasBeenActive !== false) navigator.vibrate(kind === "success" ? [10, 60, 14] : 12);
      return;
    }
    if (!hapticLabel) {
      hapticLabel = document.createElement("label");
      hapticLabel.setAttribute("aria-hidden", "true");
      hapticLabel.style.cssText = "position:fixed;left:-99px;width:1px;height:1px;opacity:0;pointer-events:none";
      hapticLabel.innerHTML = '<input type="checkbox" switch tabindex="-1">';
      document.body.appendChild(hapticLabel);
    }
    hapticLabel.click();
    if (kind === "success") setTimeout(() => hapticLabel.click(), 90);
  } catch { /* never let a vibration break a tap */ }
}

// Sideways swipe on `el`: onSwipe(1) = to the next one (finger moves left), onSwipe(-1) = back.
// The content follows the finger a little. Vertical scrolling and iOS's own swipe-back from the
// screen edge are left alone. canGo(dir) false = it resists instead.
function onSwipe(el, go, canGo = () => true) {
  let x0 = null, y0 = 0, dx = 0, mode = null;
  const settle = () => { el.style.transition = "transform 0.2s var(--ease)"; el.style.transform = ""; };
  el.addEventListener("touchstart", (e) => {
    const t = e.touches[0];
    x0 = e.touches.length === 1 && t.clientX > 28 && t.clientX < innerWidth - 12 ? t.clientX : null;
    y0 = t.clientY; dx = 0; mode = null;
  }, { passive: true });
  el.addEventListener("touchmove", (e) => {
    if (x0 == null) return;
    const mx = e.touches[0].clientX - x0, my = e.touches[0].clientY - y0;
    if (!mode && Math.hypot(mx, my) > 10) mode = Math.abs(mx) > Math.abs(my) * 1.4 ? "swipe" : "scroll";
    if (mode !== "swipe") return;
    if (e.cancelable) e.preventDefault();         // it's ours now: don't also scroll the page
    dx = mx;
    el.style.transition = "none";
    el.style.transform = `translateX(${dx * (canGo(dx < 0 ? 1 : -1) ? 0.45 : 0.15)}px)`;
  }, { passive: false });
  const end = (cancelled) => {
    if (x0 == null || mode !== "swipe") { x0 = null; return; }
    x0 = null;
    const dir = dx < 0 ? 1 : -1;
    if (!cancelled && Math.abs(dx) > 60 && canGo(dir)) { el.style.transition = ""; el.style.transform = ""; haptic(); go(dir); }
    else settle();
  };
  el.addEventListener("touchend", () => end(false));
  el.addEventListener("touchcancel", () => end(true));
}

// New content slides in from the side you're heading to.
function slideIn(el, dir) {
  el.classList.remove("slide-next", "slide-prev");
  void el.offsetWidth;                            // restarts the animation
  if (dir) el.classList.add(dir > 0 ? "slide-next" : "slide-prev");
}

const calm = matchMedia("(prefers-reduced-motion: reduce)");

// A number that rolls to its new value instead of jumping: countTo(el, 1940, int).
function countTo(el, to, format = (n) => String(Math.round(n))) {
  const from = el._shown ?? to;
  el._shown = to;
  cancelAnimationFrame(el._roll);
  clearTimeout(el._rollEnd);
  if (from === to || calm.matches || document.hidden) { el.textContent = format(to); return; }
  const t0 = performance.now();
  const step = (t) => {
    const k = Math.min(1, (t - t0) / 450);
    el.textContent = format(from + (to - from) * (1 - (1 - k) ** 3));    // fast, then easing out
    if (k < 1) el._roll = requestAnimationFrame(step);
  };
  el._roll = requestAnimationFrame(step);
  // Phones pause animation frames (low power, app switched away): never leave a half-way number.
  el._rollEnd = setTimeout(() => { cancelAnimationFrame(el._roll); el.textContent = format(to); }, 600);
}

// Run a save from a button: "Saving…", can't be tapped twice, back to normal afterwards.
async function busy(btn, fn, label = "Saving…") {
  if (btn.dataset.busy) return;
  const was = btn.innerHTML;
  btn.dataset.busy = "1";
  btn.disabled = true;
  btn.textContent = label;
  try { return await fn(); }
  finally { delete btn.dataset.busy; btn.innerHTML = was; btn.disabled = false; }
}

// Coming back to the app after a while (iOS keeps it frozen in the background): refresh.
// A new day reloads the page, so "Today" really is today.
function onReturn(refresh, minMinutes = 1) {
  const day = isoDate(new Date());
  let last = Date.now();
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState !== "visible" || Date.now() - last < minMinutes * 60000) return;
    last = Date.now();
    if (isoDate(new Date()) !== day && !current) { location.reload(); return; }
    refresh();
  });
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

const prBadge = (pr) => (pr ? `<span class="pr" title="New best: est. 1RM ${pr.e1rm} kg, was ${pr.previous_e1rm}">🏆 ${ACCOUNTS ? "Best" : "PR"}</span>` : "");

// Toast: a small message that slides up above the tab bar and disappears by itself.
let toastTimer;
// action = { label: "Go to today", run: () => … }: tapping anywhere on the message does it.
function toast(text, kind = "", action = null) {
  let el = $("toast");
  if (!el) {
    el = document.createElement("div");
    el.id = "toast";
    el.setAttribute("role", "status");
    document.body.appendChild(el);
  }
  el.textContent = text;
  el.className = `toast ${kind}`;
  el.onclick = null;
  if (action) {
    el.classList.add("tappable");
    const b = document.createElement("button");           // a real button, so a screen reader and the keyboard find it
    b.type = "button";
    b.textContent = action.label;
    el.append(b);
    el.onclick = () => { el.classList.remove("show"); haptic("tap"); action.run(); };
  }
  requestAnimationFrame(() => el.classList.add("show"));
  clearTimeout(toastTimer);
  // long messages stay longer: about 60 ms per letter
  toastTimer = setTimeout(() => el.classList.remove("show"), Math.min(8000, Math.max(action ? 5500 : kind === "bad" ? 5000 : 2600, text.length * 60)));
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

// Same, for text inside a quoted HTML attribute.
const attr = (t) => esc(t).replace(/"/g, "&quot;");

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

const int = (n) => Math.round(Number(n) || 0).toLocaleString("en-US");   // 1940 → "1,940"

// The options that make fetch() send `body` as JSON: api("/api/x", postJson({ a: 1 }))
const postJson = (body) => ({ method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

// "2026-11-29" for a JS Date in local time
const isoDate = (d) => d.toLocaleDateString("en-CA");

// The coach writes light formatting: **bold**, "- " bullets, blank lines between
// paragraphs. Turn that into HTML *after* escaping, so nothing it writes can inject HTML.
function richText(text) {
  const blocks = esc(text || "").trim().split(/\n\s*\n/);
  return blocks.map((block) => {
    const lines = block.split("\n").map((l) => l.replace(/^\s*#{1,4}\s+(.*)$/, "**$1**"));        // "## Heading" = bold here
    const bold = (s) => s.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
    // A block can mix text and bullets ("Order:" then "- bench"): group neighbours of the same kind.
    const groups = [];
    for (const l of lines) {
      const bullet = /^\s*[-•*]\s+/.test(l);
      if (groups.at(-1)?.bullet !== bullet) groups.push({ bullet, lines: [] });
      groups.at(-1).lines.push(bullet ? l.replace(/^\s*[-•*]\s+/, "") : l);
    }
    return groups.map((g) => (g.bullet
      ? `<ul>${g.lines.map((l) => `<li>${bold(l)}</li>`).join("")}</ul>`
      : `<p>${bold(g.lines.join("<br>"))}</p>`)).join("");
  }).join("");
}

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
  for (const r of s.runs) parts.push(`<span class="pill blue">${ACCOUNTS ? esc(r.title) : r.kind === "easy" ? "Easy run" : "Tempo run"}</span>`);
  return parts.length ? `<div class="meta">${parts.join("")}</div>` : "";
}

// "3 × 10–12". A hold (plank) is written as 1 rep with the seconds in the note: "2 sets".
const doseText = (l) => (ACCOUNTS && String(l.reps) === "1" ? `${l.sets} set${l.sets === 1 ? "" : "s"}` : `${l.sets} × ${esc(range(l.reps))}`);

// "under 145" is a heart rate; "easy, you can talk" (for people without a watch) isn't.
const heartText = (t) => (/\d/.test(t) ? `HR ${esc(t)}` : esc(t));

// The day's body: exercise table, runs and notes. The Today page and every day on
// the Week page use this, so a workout always looks the same everywhere.
function dayHtml(day) {
  const parts = [];
  if (day.lifts.length) {
    parts.push('<ul class="exercises">' + day.lifts.map((l) => {
      const sub = [];
      if (l.effort === "last_set_failure" && !ACCOUNTS) sub.push('<span class="effort">Last set to failure</span>');
      if (l.notes) sub.push(esc(l.notes));
      return `<li>
        <div>
          <div class="ex-name">${esc(l.exercise)}</div>
          ${sub.length ? `<div class="ex-sub">${sub.join(" · ")}</div>` : ""}
        </div>
        <div class="ex-dose">
          <div class="sets">${doseText(l)}</div>
          ${l.weight_kg != null ? `<div class="kg">${l.weight_kg} kg</div>` : ""}
        </div>
      </li>`;
    }).join("") + "</ul>");
    if (ACCOUNTS) parts.push(`<p class="day-note">${document.body.classList.contains("experienced") ? "Make the last set of each exercise a hard one." : "Stop each set while you could still do 2 or 3 more."}</p>`);
  }
  day.runs.forEach((r, n) => {
    parts.push(`<div class="run" data-run="${n}">
      <div class="run-icon">${icon("run", 20)}</div>
      <div>
        <div class="run-title">${esc(r.title)}</div>
        <div class="run-specs">${r.duration_min} min · ${heartText(r.heart_rate)}</div>
        ${r.blocks && r.blocks.length ? runStepsHtml(r.blocks) : `<div class="run-details">${esc(r.details)}</div>`}
      </div>
    </div>`);
  });
  if (day.notes) parts.push(`<p class="day-note">${esc(day.notes)}</p>`);
  return parts.join("");
}

// "Legs A (moved from Sunday)" → "Legs A": for places with room for one or two words.
const shortTitle = (title) => title.replace(/\s*[(+:,].*$/, "").replace(/ run$/i, "").trim() || title;

// ["80×8", "80×7", "75×8"] → "80 kg × 8, 7 · 75 kg × 8". Warm-ups and drop sets keep their tag.
const SET_TAG = { W: "warm-up", D: "drop", F: "to failure" };
function setsText(sets) {
  const groups = [];
  const say = (tag) => tag.replace(/\((\w)\)/, (_, t) => SET_TAG[t] || t);     // " (D)" → " drop"
  for (const s of sets) {
    const [, kg, reps, tag] = s.match(/^([\d.]+)×(\d+)(.*)$/) || [null, null, s, ""];
    const last = groups.at(-1);
    if (last && last.kg === kg) last.reps.push(reps + say(tag));
    else groups.push({ kg, reps: [reps + say(tag)] });
  }
  // With accounts 0 kg can also be a machine without a number on it, so it's just "10, 10 reps".
  return groups.map((g) => (ACCOUNTS && g.kg === "0" ? `${g.reps.join(", ")} reps`
    : (g.kg == null ? "" : g.kg === "0" ? "Bodyweight × " : `${g.kg} kg × `) + g.reps.join(", "))).join(" · ");
}

// What you actually did in Strong, next to what was planned. `day` = the planned day, or null
// when it was a different workout (then there's nothing to compare with).
function loggedHtml(w, day) {
  const planned = new Map((day?.lifts || []).map((l) => [l.exercise.toLowerCase(), l]));
  const dose = (l) => `${ACCOUNTS && String(l.reps) === "1" ? `${l.sets} set${l.sets === 1 ? "" : "s"}` : `${l.sets} × ${range(l.reps)}`}${l.weight_kg != null ? ` · ${l.weight_kg} kg` : ""}`;
  const rows = w.exercises.map((e) => {
    const plan = planned.get(e.exercise.toLowerCase());
    planned.delete(e.exercise.toLowerCase());
    const work = e.sets.filter((s) => !s.includes("(W)")).length;
    const short = plan && work < plan.sets ? ` <span class="short">${work} of ${plan.sets} sets</span>` : "";
    let held = "";                    // a plank: its seconds are in the note (app/tracker.py)
    const note = w.notes.filter((n) => n.exercise === e.exercise).map((n) => {
      const m = ACCOUNTS && n.note.match(/^Held ([\d, ]+) seconds\.? ?/);
      if (m) held = [held, m[1]].filter(Boolean).join(", ");
      const text = m ? n.note.slice(m[0].length) : n.note;
      return text ? `<div class="lg-note">“${esc(text)}”</div>` : "";
    }).join("");
    return `<li><span class="lg-mark">${icon("check", 14)}</span><div>
      <div class="ex-name">${esc(e.exercise)}${prBadge(e.pr)}</div>
      <div class="lg-sets">${held ? `${held} sec` : esc(setsText(e.sets))}</div>
      ${plan ? `<div class="lg-plan">Plan ${esc(dose(plan))}${short}</div>` : day ? '<div class="lg-plan">Not in the plan</div>' : ""}${note}
    </div></li>`;
  });
  for (const l of planned.values()) {
    rows.push(`<li class="not-done"><span class="lg-mark">–</span><div>
      <div class="ex-name">${esc(l.exercise)}</div><div class="lg-plan">Not done · plan ${esc(dose(l))}</div></div></li>`);
  }
  const general = w.notes.filter((n) => !n.exercise).map((n) => `<p class="day-note">“${esc(n.note)}”</p>`).join("");
  return `<ul class="logged-list">${rows.join("")}</ul>${general}`;
}

// One green line above it: "✓ Done · 21 sets · 2 PRs".
function loggedBanner(w) {
  const prs = w.prs.length ? ` · 🏆 ${w.prs.length} ${ACCOUNTS ? "new best" : "PR"}${w.prs.length > 1 ? "s" : ""}` : "";
  return `<div class="state-line done">${icon("check", 16)}<span><strong>Done</strong> · ${w.set_count} sets${prs}</span></div>`;
}

// A run from Garmin.
function ranHtml(r, planned) {
  return `<div class="run"><div class="run-icon done">${icon("run", 20)}</div><div>
    <div class="run-title">${r.walk ? "Walked" : "Ran"} ${r.km.toFixed(1)} km</div>
    <div class="run-done">${[`${r.minutes} min`, r.pace && `${r.pace} /km`, r.avg_hr && `${r.avg_hr} bpm avg`].filter(Boolean).join(" · ")}</div>
    ${planned ? `<div class="lg-plan">Plan ${esc(planned.title)} · ${planned.duration_min} min · ${ACCOUNTS ? heartText(planned.heart_rate) : `HR ${esc(planned.heart_rate)}`}</div>` : ""}
  </div></div>`;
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

// --- the bottom sheet (one at a time) ---------------------------------------------------------
// openSheet() replaces whatever sheet is open, so flows can hop sheet → sheet (search →
// grams) without stacking. onDismiss runs only when *you* close it (✕, backdrop, swipe
// down, Esc), not when another sheet replaces it.

let current = null;   // {backdrop, sheet, onDismiss}

// The page behind a sheet must not scroll. iPhones ignore overflow: hidden here, so the page is
// pinned where it is and put back after. That also switches off pull-down-to-reload meanwhile.
let pinnedAt = null;
function pinPage() {
  if (pinnedAt != null) return;
  pinnedAt = window.scrollY;
  document.body.style.top = `${-pinnedAt}px`;
  document.documentElement.classList.add("pinned");
}
function unpinPage() {
  if (pinnedAt == null) return;
  const y = pinnedAt;
  pinnedAt = null;
  document.documentElement.classList.remove("pinned");
  document.body.style.top = "";
  window.scrollTo({ top: y, behavior: "instant" });
}

// guard = there's typed work inside: a stray tap outside or a swipe on the content won't close it.
// swipe = a swipe down on the content closes it anyway (nothing gets lost).
function openSheet({ title, body, foot = "", onDismiss = null, wide = false, guard = false, swipe = !guard }) {
  const swap = !!current;                      // replacing a sheet: don't slide in again
  const opener = current ? current.opener : document.activeElement;
  if (current) removeSheet(true);
  const backdrop = document.createElement("div");
  backdrop.className = `fs-backdrop${swap ? " swap" : ""}`;
  backdrop.innerHTML = `<div class="fs ${wide ? "tall" : ""}" tabindex="-1" role="dialog" aria-modal="true" aria-label="${attr(title)}">
    <div class="fs-grab" aria-hidden="true"></div>
    <div class="fs-head"><h2>${esc(title)}</h2>
      <button class="fs-x" type="button" aria-label="Close">${icon("close", 16)}</button></div>
    <div class="fs-body">${body}</div>
    ${foot ? `<div class="fs-foot">${foot}</div>` : ""}
  </div>`;
  document.body.appendChild(backdrop);
  document.body.classList.add("sheet-open");
  pinPage();
  const sheet = backdrop.querySelector(".fs");
  current = { backdrop, sheet, onDismiss, opener };
  backdrop.addEventListener("click", (e) => { if (e.target === backdrop && !guard) dismissSheet(); });
  sheet.querySelector(".fs-x").onclick = dismissSheet;
  swipeToClose(sheet, swipe);
  fitToViewport();
  sheet.focus({ preventScroll: true });        // screen readers start inside the sheet
  return sheet;
}

function dismissSheet() {
  const cb = current?.onDismiss;
  closeSheet();
  cb?.();
}

// Slide down, then remove. instant = no animation (another sheet is taking its place).
// Pass the sheet you mean when you waited for something: another one may be open by now.
function closeSheet(sheet = null) { if (!sheet || current?.sheet === sheet) removeSheet(false); }
function removeSheet(instant) {
  if (!current) return;
  const { backdrop, sheet, opener } = current;
  current = null;
  document.body.classList.remove("sheet-open");
  if (instant) { backdrop.remove(); return; }             // another sheet takes over: the page stays pinned
  unpinPage();
  backdrop.classList.add("closing");
  sheet.style.transition = sheet.style.transform = "";    // after a swipe: go on from where the finger left it
  if (opener?.isConnected) opener.focus?.({ preventScroll: true });
  setTimeout(() => backdrop.remove(), 220);
}

// Drag the sheet down to close it: from the top, or anywhere once the list is scrolled up
// (swipe = false: only from the top). Sideways drags and drags on a field don't count.
function swipeToClose(sheet, swipe) {
  const body = sheet.querySelector(".fs-body");
  let y0 = null, x0 = 0, dy = 0, mode = null, t0 = 0;
  sheet.addEventListener("touchstart", (e) => {
    const fromHead = e.target.closest(".fs-head, .fs-grab");
    const inBody = swipe && body.scrollTop <= 0 && !e.target.closest("input, textarea, .stepper, .day-chips, .fs-foot");
    y0 = fromHead || inBody ? e.touches[0].clientY : null;
    x0 = e.touches[0].clientX;
    dy = 0; mode = null; t0 = e.timeStamp;
  }, { passive: true });
  sheet.addEventListener("touchmove", (e) => {
    if (y0 == null || sheet.classList.contains("sorting")) { y0 = null; return; }
    dy = e.touches[0].clientY - y0;
    const dx = e.touches[0].clientX - x0;
    // Ours from the first pixel down, or the browser starts bouncing (or reloading) the page.
    if (e.cancelable && mode !== "other" && dy > Math.abs(dx)) e.preventDefault();
    if (!mode && Math.hypot(dx, dy) > 8) mode = dy > Math.abs(dx) ? "drag" : "other";
    if (mode === "drag" && dy > 0) { sheet.style.transition = "none"; sheet.style.transform = `translateY(${dy}px)`; }
    else if (mode === "drag") sheet.style.transform = "";
  }, { passive: false });
  const end = (cancelled, now = 0) => {
    if (y0 == null) return;
    y0 = null;
    sheet.style.transition = "";
    if (!cancelled && mode === "drag" && (dy > 90 || (dy > 40 && dy / (now - t0) > 0.5))) dismissSheet();     // far enough, or a quick flick
    else sheet.style.transform = "";
  };
  sheet.addEventListener("touchend", (e) => end(false, e.timeStamp));
  sheet.addEventListener("touchcancel", () => end(true));
}

// iOS keyboard: keep the sheet inside the *visible* part of the screen (above the
// keyboard) by sizing the backdrop to the visual viewport.
function fitToViewport() {
  const vv = window.visualViewport;
  if (!vv || !current) return;
  current.backdrop.style.top = `${vv.offsetTop}px`;
  current.backdrop.style.height = `${vv.height}px`;
}
window.visualViewport?.addEventListener("resize", fitToViewport);
window.visualViewport?.addEventListener("scroll", fitToViewport);
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && current) dismissSheet(); });

// A sheet that's just a spinner and a line ("Reading your plate…").
function openLoading(title, text) {
  const sheet = openSheet({ title, body: `<div class="working"><div class="spinner"></div>
    <div><div>${esc(text)}</div><div class="footnote secondary" data-slow hidden>Slower than usual. I'll stop by myself if there's no answer.</div></div></div>` });
  setTimeout(() => { const el = sheet.querySelector("[data-slow]"); if (el) el.hidden = false; }, 8000);
  return sheet;
}
// You closed the loading sheet (or opened something else) before the answer came: drop the answer.
const gone = (sheet) => current?.sheet !== sheet;

// Focus right away, while we're still inside the tap: iOS only opens the keyboard for a focus()
// that happens during a user gesture (a setTimeout loses that). preventScroll stops the page
// jumping while the sheet slides in. Select now too (later would grab what you just typed).
const focusSoon = (el, select = false) => {
  el?.focus({ preventScroll: true });
  if (select) el?.select?.();
};

// Workout text with a Copy button (the text stays selectable).
function showCopySheet(title, text, hint) {
  const sheet = openSheet({
    title,
    body: `<pre class="sheet-text">${esc(text)}</pre>${hint ? `<p class="footnote secondary">${esc(hint)}</p>` : ""}`,
    foot: `<button class="button filled large" type="button" data-copy>Copy</button>`,
  });
  sheet.querySelector("[data-copy]").onclick = async () => {
    const ok = await copyText(text);
    if (ok) haptic();
    toast(ok ? "Copied" : "Couldn't copy. Select the text and copy it by hand.", ok ? "" : "bad");
  };
}

// "Log a workout": paste the text Strong shares for one workout → preview → save.
function openLogWorkout(onSaved) {
  const sheet = openSheet({
    title: "Add a workout",
    wide: true,
    guard: true,
    body: `<p class="footnote secondary">In Strong: open the workout → Share → Copy, then paste it here.</p>
      <textarea class="paste" id="lw-text" rows="7" aria-label="Workout text" placeholder="Push&#10;Monday, November 30, 2026 at 6:14 PM&#10;&#10;Bench Press (Barbell)&#10;Set 1: 77.5 kg × 6"></textarea>
      <label class="button" style="justify-self: start">Choose a .txt file<input type="file" id="lw-file" accept=".txt,text/plain" hidden></label>
      <div id="lw-preview"></div>`,
    foot: `<button class="button filled large" type="button" id="lw-save" disabled>Save workout</button>`,
  });
  const text = sheet.querySelector("#lw-text");
  const save = sheet.querySelector("#lw-save");
  const previewBox = sheet.querySelector("#lw-preview");
  let timer, asked = 0;
  const preview = async () => {
    save.disabled = true;
    const mine = ++asked;                     // a slow answer for older text is dropped
    if (!text.value.trim()) { previewBox.innerHTML = ""; return; }
    try {
      const p = await api("/api/strong/preview", postJson({ text: text.value }));
      if (mine !== asked) return;
      const when = new Date(p.workout_start.replace(" ", "T")).toLocaleString("en-GB", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
      previewBox.innerHTML = `<div class="lw-card">
        <strong>${esc(p.name)}</strong> <span class="secondary">· ${when} · ${p.exercises.length} exercises · ${p.set_count} sets</span>
        <ul>${p.exercises.map((e) => `<li>${esc(e.exercise)}: ${e.sets} set${e.sets === 1 ? "" : "s"}, best ${Math.round(e.top.weight_kg * 10) / 10} kg × ${e.top.reps}</li>`).join("")}</ul>
        ${p.notes.length ? `<p class="footnote">📝 ${p.notes.map((n) => esc(n.note)).join(" · ")}</p>` : ""}
        ${p.problems.length ? `<p class="footnote negative">Skipped: ${p.problems.map(esc).join("; ")}</p>` : ""}
      </div>`;
      save.disabled = false;
    } catch (err) {
      if (mine === asked) previewBox.innerHTML = `<p class="footnote negative">${esc(err.message)}</p>`;
    }
  };
  text.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(preview, 300); });
  sheet.querySelector("#lw-file").addEventListener("change", async (e) => {
    const f = e.target.files[0];
    if (f) { text.value = await f.text(); preview(); }
  });
  save.onclick = () => busy(save, async () => {
    const r = await api("/api/strong/workout", postJson({ text: text.value }));
    haptic("success");
    toast(`${r.replaced ? "Updated" : "Saved"} ${r.name}: ${r.sets} sets${r.notes ? `, ${r.notes} note${r.notes > 1 ? "s" : ""}` : ""}`);
    closeSheet(sheet);
    onSaved?.(r);
  }).catch((err) => toast(err.message, "bad"));
  focusSoon(text);
}

// "I skipped it": the reason goes to the coach (being sick isn't the same as slacking).
const REASON_LABEL = { tired: "Tired", sick: "Sick", no_time: "No time", sore: "Sore", injury: "Injury", other: "Other" };
function openSkipSheet(date, title, onSaved) {
  const sheet = openSheet({
    title: `Skipped ${title}`,
    body: `<p class="footnote secondary">Why? Your coach sees it and plans around it.</p>
      <div class="reason-grid">${Object.entries(REASON_LABEL).map(([k, v]) => `<button class="button large" type="button" data-reason="${k}">${v}</button>`).join("")}</div>
      <input class="note-input" id="skip-note" placeholder="Anything to add? (optional)" aria-label="Note for your coach" maxlength="200">`,
  });
  const buttons = sheet.querySelectorAll("[data-reason]");
  buttons.forEach((b) => {
    b.onclick = async () => {
      buttons.forEach((x) => { x.disabled = true; });
      try {
        await api("/api/checkin", postJson({ status: "skipped", date, reason: b.dataset.reason, note: sheet.querySelector("#skip-note").value || null }));
        haptic();
        toast("Noted. Your coach will see why.");
        closeSheet(sheet);
        onSaved?.();
      } catch (err) {
        toast(err.message, "bad");
        buttons.forEach((x) => { x.disabled = false; });
      }
    };
  });
}

// The top of a workout card: title, focus line and pills.
function workoutHeadHtml(day, titleTag = "h2") {
  return `<div class="workout-head">
    <${titleTag} class="workout-title">${esc(day.title)}</${titleTag}>
    ${day.focus ? `<p class="workout-focus">${esc(day.focus)}</p>` : ""}
    ${metaHtml(day)}
  </div>`;
}

function progressRow(label, done, planned) {
  const pct = planned ? Math.min(100, (done / planned) * 100) : 0;
  return `<div>
    <div class="prow-top"><span>${label}</span><span class="count">${done} of ${planned}</span></div>
    <div class="track"><span class="${planned && done >= planned ? "full" : ""}" style="width: ${pct}%"></span></div>
  </div>`;
}

// --- service worker (push notifications) --------------------------------------------------
// The owner's demo of a new sign-up (Settings → People). The bar is on every page, so it's
// always clear whose data this is, and there's always a way out.
const demoStep = (step) => api("/api/demo", postJson({ do: step })).then((r) => location.assign(r.go)).catch((err) => toast(err.message, "bad"));
if (document.body.classList.contains("demo")) {
  document.body.insertAdjacentHTML("afterbegin", `<div class="demo-bar"><span>Demo</span><button type="button" data-step="new">Start over</button><button type="button" data-step="exit">Exit</button></div>`);
  document.querySelectorAll(".demo-bar button").forEach((b) => {
    b.onclick = () => { if (b.dataset.step === "exit" || confirm("Start over? This try is deleted.")) demoStep(b.dataset.step); };
  });
}

// Registered on every page so the phone always has it. Browsers only allow it on https
// (or localhost), so on a plain http address this quietly does nothing.
if ("serviceWorker" in navigator && window.isSecureContext) {
  navigator.serviceWorker.register("/sw.js").catch(() => {});
}
