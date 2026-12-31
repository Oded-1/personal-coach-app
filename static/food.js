// Food tab: log what you eat, fast. Most meals repeat, so hold a food to copy it to today;
// new food comes in by voice, photo, barcode, search or a quick kcal/protein number.
// Every change returns the whole day from the server, and we redraw from that: one
// source of truth, no second fetch. Spec: docs/food.md.

const MEALS = ["breakfast", "lunch", "dinner", "snack"];
const MEAL_LABEL = { breakfast: "Breakfast", lunch: "Lunch", dinner: "Dinner", snack: "Snack" };
// Olive oil per 100 g. Hard-coded so the "Oil?" control on a photo works without a search.
const OLIVE_OIL = { name: "Olive oil", kcal: 884, protein: 0, carbs: 0, fat: 100 };
const DEFAULT_TARGETS = { kcal: 2800, protein: 150 };

// A few icons the shared set doesn't have. Added to common.js's ICON_PATHS at runtime
// (only if missing) so the normal icon() helper draws them.
const FOOD_ICONS = {
  "f-camera": '<path d="M4 8.5A2.5 2.5 0 0 1 6.5 6h1.6l1.4-2h5l1.4 2h1.6A2.5 2.5 0 0 1 20 8.5v8a2.5 2.5 0 0 1-2.5 2.5h-11A2.5 2.5 0 0 1 4 16.5z"/><circle cx="12" cy="12.5" r="3.5"/>',
  "f-barcode": '<path d="M4 8V5.5A1.5 1.5 0 0 1 5.5 4H8M16 4h2.5A1.5 1.5 0 0 1 20 5.5V8M20 16v2.5a1.5 1.5 0 0 1-1.5 1.5H16M8 20H5.5A1.5 1.5 0 0 1 4 18.5V16"/><path d="M8 8.5v7M11 8.5v7M13.5 8.5v7M16 8.5v7"/>',
  "f-search": '<circle cx="11" cy="11" r="6.5"/><path d="M16 16l4 4"/>',
  "f-copy": '<rect x="8.5" y="8.5" width="11" height="11" rx="2.5"/><path d="M15.5 8.5V6.5a2 2 0 0 0-2-2h-7a2 2 0 0 0-2 2v7a2 2 0 0 0 2 2h2"/>',
  "f-mic": '<rect x="9" y="3.5" width="6" height="11" rx="3"/><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v2.5"/>',
  "f-plus": '<path d="M12 5v14M5 12h14"/>',
};
if (typeof ICON_PATHS === "object") {
  for (const [k, v] of Object.entries(FOOD_ICONS)) if (!ICON_PATHS[k]) ICON_PATHS[k] = v;
}

const state = {
  date: isoDate(new Date()),
  day: null,
  picked: null,      // while selecting: a Set of entry ids to copy. null = not selecting
  seen: null,        // {date, ids}: what was on screen, so a new food can slide in
  dir: 0,            // which way we moved between days (1 later, -1 earlier), for the slide
  history: null,     // {days:[{date,kcal,protein,entries}], …} for the 7-day chart
};

// --- friends and family (ACCOUNTS) ------------------------------------------------------------

const SIMPLE = ACCOUNTS && !document.body.classList.contains("owner");   // nobody here can restart a server
const HEBREW = /[\u0590-\u05ff]/;
const PROTEIN = ACCOUNTS ? "g protein" : "g P";
// Small things to remember on this phone. Private mode: just not remembered.
const remember = (k) => { try { localStorage.setItem(k, "1"); } catch { /* fine */ } };
const remembered = (k) => { try { return localStorage.getItem(k) === "1"; } catch { return false; } };

// The food list has Hebrew names, most with an English one. Hebrew comes first only for someone
// who reads it: their phone is in Hebrew, or they've typed or said Hebrew here before.
const readsHebrew = () => remembered("reads-hebrew") || (navigator.languages || []).some((l) => /^(he|iw)\b/i.test(l));
const noticeHebrew = (text) => { if (ACCOUNTS && HEBREW.test(text || "")) remember("reads-hebrew"); };
const foodName = (f) => (ACCOUNTS && f.name_en && HEBREW.test(f.name) && !readsHebrew() ? f.name_en : f.name);
const otherName = (f, typed = "") => (ACCOUNTS && f.name_en && f.name_en !== f.name ? (nameFor(f, typed) === f.name ? f.name_en : f.name) : "");

// Portions come in Hebrew only ("פרוסה", "ביצה בינונית"): say the common words in English.
const UNIT_WORDS = { "כוס": "cup", "כף": "tablespoon", "כפית": "teaspoon", "פרוסה": "slice", "גביע": "tub", "קופסה": "can", "קופסא": "can",
  "פחית": "can", "בקבוק": "bottle", "חתיכה": "piece", "יחידה": "piece", "מנה": "portion", "חופן": "handful", "צלחת": "plate", "קערה": "bowl" };
const UNIT_SIZES = { "קטנה": "small", "קטן": "small", "בינונית": "medium", "בינוני": "medium", "גדולה": "large", "גדול": "large", "דקה": "thin", "עבה": "thick" };
function unitLabel(name, n = 1) {
  if (!ACCOUNTS) return name;
  if (!HEBREW.test(name) || readsHebrew()) return n > 1 ? `${n} × ${name}` : name;
  const words = name.split(/[\s,()]+/);
  const size = words.map((w) => UNIT_SIZES[w]).find(Boolean);
  let what = words.map((w) => UNIT_WORDS[w]).find(Boolean) || (size ? "" : "portion");
  if (size && what === "piece") what = "";                    // "1 medium", not "1 medium piece"
  return [n, size, what && n > 1 ? `${what}s` : what].filter(Boolean).join(" ");
}

// "today", "yesterday" or "Tue 29 Dec", inside a sentence
const inDay = (iso) => (iso >= addDays(todayIso(), -1) ? dayName(iso).toLowerCase() : niceDate(iso));
// On another day than today the button says so: easy to forget you went back.
const addLabel = () => (ACCOUNTS && state.date !== todayIso() ? `Add to ${inDay(state.date)}` : "Add");
const shorten = (s) => (s.length > 32 ? `${s.slice(0, 30).trim()}…` : s);

// What Google's side says when it fails, without the technical part.
function plainAi(message) {
  if (/API key|GEMINI_|\.env|model|HTTP/.test(message)) return "Photo and voice aren't available right now. The other ways still work.";
  return message.replace(/Gemini's free quota is used up for now\. Try again in a minute\./, "Too many people are asking right now. Try again in a minute.").replace(/Gemini/g, "Google's AI");
}

// --- small helpers -------------------------------------------------------------------------

const todayIso = () => isoDate(new Date());
const addDays = (iso, n) => { const d = new Date(iso + "T12:00:00"); d.setDate(d.getDate() + n); return isoDate(d); };
const r0 = (n) => Math.round(Number(n) || 0);
// Numbers typed on a phone: accept "12,5" as well as "12.5". Empty → null.
// "1,200" with exactly three digits behind the comma means a thousand, not 1.2.
const num = (v) => { const t = String(v ?? "").trim(); const n = parseFloat(/^[1-9]\d{0,2}(,\d{3})+$/.test(t) ? t.replace(/,/g, "") : t.replace(",", ".")); return Number.isFinite(n) ? n : null; };

// Our messages share one spot at the top: a new one replaces the one with Undo.
function say(...args) { $("undo-toast")?.classList.remove("show"); toast(...args); }

// Meal by the clock, same rule as the server: 4–11 breakfast, 11–16 lunch, 16–21 dinner, else snack.
function mealAt(d) {
  const h = d.getHours();
  return h < 4 ? "snack" : h < 11 ? "breakfast" : h < 16 ? "lunch" : h < 21 ? "dinner" : "snack";
}
const mealNow = () => mealAt(new Date());

// "Today", "Yesterday" or "Thursday"
function dayName(iso) {
  if (iso === todayIso()) return "Today";
  if (iso === addDays(todayIso(), -1)) return "Yesterday";
  return niceDate(iso, { weekday: "long" });
}

// Macros for `grams` of a food given per 100 g.
const forGrams = (per100, grams) => ({
  kcal: (per100.kcal || 0) * grams / 100,
  protein: (per100.protein || 0) * grams / 100,
  carbs: (per100.carbs || 0) * grams / 100,
  fat: (per100.fat || 0) * grams / 100,
});

// --- talking to the server: never spin forever ------------------------------------------------------
// Every request here has a time limit, and any failure that isn't your input shows the banner
// at the top of the page ("Food logging isn't working"), which opens the check-and-fix sheet.

const READ_TIMEOUT_MS = 8000;
const WRITE_TIMEOUT_MS = 20000;    // the server itself waits up to 15 s for a busy database
const AI_TIMEOUT_MS = 45000;       // the server gives Gemini 35 s (TOTAL_S in app/food_ai.py)
const ADD_PATHS = ["/api/food/entries", "/api/food/copy"];   // a lost answer here may still have saved
const AI_PATHS = /^\/api\/food\/(photo|voice|label|barcode-photo)/;

async function call(path, options = {}) {
  const read = !options.method || options.method === "GET";
  const timeoutMs = options.timeoutMs || (read ? READ_TIMEOUT_MS : AI_PATHS.test(path) ? AI_TIMEOUT_MS : WRITE_TIMEOUT_MS);
  const go = () => api(path, { quiet: true, ...options, timeoutMs });
  try {
    // Coming back to the app, the phone may reuse a connection that died in the background: the
    // first request hangs, a second one works. So reads get one retry. Saves don't: the first
    // try may have arrived, and you'd log the food twice.
    const data = await go().catch((err) => { if (read && err.kind === "timeout") return go(); throw err; });
    // Any answer proves the connection is back; a Gemini problem needs a Gemini success.
    if (trouble && (AI_PATHS.test(path) || trouble.path === path || !AI_PATHS.test(trouble.path))) clearTrouble();
    return data;
  } catch (err) {
    if (ACCOUNTS && AI_PATHS.test(path) && err.kind === "server") err.message = plainAi(err.message);
    if (err.kind !== "refused" && err.kind !== "login") {   // login has its own bar on top
      if (err.kind === "timeout" && ADD_PATHS.includes(path)) {
        err.message = "No answer, so it may not have saved. Check the list before adding it again.";
      }
      showTrouble(err, path);
    }
    throw err;
  }
}

let trouble = null;     // {kind, message, path, at} while something is broken

function showTrouble(err, path) {
  if (ADD_PATHS.includes(trouble?.path)) return;   // "may not have saved" matters most: keep it
  trouble = { kind: err.kind || "server", message: err.message, path, at: new Date() };
  $("food-trouble").hidden = false;
  $("food-trouble-title").textContent = err.kind === "server" && AI_PATHS.test(path)
    ? "Photo and voice aren't working" : "Food logging isn't working";
  $("food-trouble-text").textContent = err.message;
}

function clearTrouble() {
  trouble = null;
  $("food-trouble").hidden = true;
}

// --- check and fix -----------------------------------------------------------------------------------

const RESTART_WAIT_MS = 60000;
const SERVER_CONSOLE = "https://console.cloud.google.com/compute/instances";
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const health = (quick, timeoutMs) => api(`/api/food/health${quick ? "?quick=true" : ""}`, { quiet: true, timeoutMs });

// Runs every check at once and draws each as it finishes, then says what to do about it.
async function openHealth() {
  const names = { server: "Connection to the app", database: "Saving food", ai: "Photo, voice and labels (Gemini)",
                  barcode: "Barcode database (Open Food Facts)" };
  if (SIMPLE) Object.assign(names, { ai: "Photo and voice", barcode: "Barcode lookup" });
  const last = trouble;
  const sheet = openSheet({
    title: "Check food logging",
    body: `
      ${last ? `<p class="secondary">Last problem, ${hhmm(last.at)}: ${esc(last.message)}</p>` : ""}
      <div class="card">${Object.entries(names).map(([k, name]) => `
        <div class="row hc" data-check="${k}"><div class="hc-main"><div>${name}</div><div class="hc-sub">Checking…</div></div>
          <span class="hc-mark"><span class="spinner small"></span></span></div>`).join("")}</div>
      <div id="hc-advice" role="status"></div>`,
    foot: `<div class="foot-row"><button class="button large" type="button" id="hc-again">Check again</button>
      ${SIMPLE ? "" : `<button class="button filled large" type="button" id="hc-restart">Restart the app</button>`}</div>`,
  });
  sheet.querySelector("#hc-again").onclick = openHealth;
  const restart = sheet.querySelector("#hc-restart");
  if (restart) restart.onclick = () => restartApp();
  const set = (k, r) => {
    const row = sheet.querySelector(`[data-check="${k}"]`);
    row.querySelector(".hc-sub").textContent = SIMPLE && r.ok === false && k !== "server" ? "Not working right now" : r.message;
    row.querySelector(".hc-mark").innerHTML = r.ok == null ? "–" : icon(r.ok ? "check" : "warn", 20);
    row.classList.add(r.ok == null ? "skip" : r.ok ? "ok" : "bad");
    return r.ok;
  };
  const started = Date.now();
  // Two steps on purpose: the quick one says whether the app answers at all.
  const server = (async () => {
    try {
      await health(true, READ_TIMEOUT_MS).catch(() => health(true, READ_TIMEOUT_MS));
      set("server", { ok: true, message: `Working (${((Date.now() - started) / 1000).toFixed(1)} s)` });
    } catch (err) {
      set("server", { ok: false, message: err.message });
      for (const k of ["database", "ai"]) set(k, { ok: null, message: "Can't check without a connection" });
      return { server: false };
    }
    try {
      const h = await health(false, WRITE_TIMEOUT_MS);
      return { server: true, database: set("database", h.database), ai: set("ai", h.ai), aiMessage: h.ai.message };
    } catch (err) {
      for (const k of ["database", "ai"]) set(k, { ok: false, message: err.message });
      return { server: true, database: false, ai: false };
    }
  })();
  // The phone asks Open Food Facts itself (see lookupBarcode). Any real product will do.
  const barcode = offProduct("3017620422003").then((p) =>
    set("barcode", p === undefined ? { ok: false, message: "Not answering" } : { ok: true, message: "Working" }));
  const r = { ...(await server), barcode: await barcode };
  if (current?.sheet !== sheet) return;             // closed, or checking again
  if (r.server && r.database && r.ai) clearTrouble();
  if (restart) restart.hidden = !r.server;          // no connection = nobody to tell
  sheet.querySelector("#hc-advice").innerHTML = healthAdvice(r);
}

function healthAdvice(r) {
  if (SIMPLE) return simpleAdvice(r);
  if (!r.server) {
    return `<h3 class="form-label">How to fix it</h3><ol class="hc-steps">
      <li>${VIA_TAILSCALE ? "Open the <strong>Tailscale</strong> app and check it says Connected. If it does, switch it off and on."
        : "Check that another website opens. If not, it's your internet: switch between Wi-Fi and mobile data."}</li>
      <li>Come back and tap <strong>Check again</strong>.</li>
      <li>Still nothing? Restart the server: open <a href="${SERVER_CONSOLE}" target="_blank" rel="noopener">Google Cloud</a>,
        tap <strong>coach-vm</strong>, then <strong>Reset</strong>. Give it 2 minutes. Your data stays.</li></ol>`;
  }
  const lines = [];
  if (!r.database) lines.push("Food can't be saved right now. Tap <strong>Restart the app</strong>; it takes about 15 seconds.");
  if (r.database && !r.ai) {
    lines.push(`${/quota|busy/i.test(r.aiMessage) ? "That's on Google's side and passes by itself." : "Try <strong>Restart the app</strong>. If it stays like this, Google may be down."}
      Until then, <strong>Search</strong>, <strong>Scan</strong> and <strong>Quick</strong> still work.`);
  }
  if (!r.barcode) lines.push("New barcodes can't be looked up right now. Products you've scanned before still work, or photograph the label.");
  if (!lines.length) lines.push("Everything works. If something still hangs, tap <strong>Restart the app</strong>.");
  return lines.map((l) => `<p>${l}</p>`).join("");
}

function simpleAdvice(r) {
  if (!r.server) {
    return `<h3 class="form-label">What to do</h3><ol class="hc-steps">
      <li>Check that another website opens. If not, it's your internet: switch between Wi-Fi and mobile data.</li>
      <li>Come back and tap <strong>Check again</strong>.</li>
      <li>Still nothing? Then it's on our side. Try again in a few minutes. What you logged is safe.</li></ol>`;
  }
  const lines = [];
  if (!r.database) lines.push("Food can't be saved right now. What you already logged is safe. Try again in a few minutes. If it stays like this, tell the person who invited you.");
  if (r.database && !r.ai) lines.push("Photo and voice usually come back by themselves after a while. Until then, <strong>Search</strong>, <strong>Barcode</strong> and <strong>Calories</strong> still work.");
  if (!r.barcode) lines.push("New barcodes can't be looked up right now. Products you've scanned before still work, or photograph the label.");
  if (!lines.length) lines.push("Everything works. Go back and try again.");
  return lines.map((l) => `<p>${l}</p>`).join("");
}

async function restartApp() {
  openLoading("Restarting", "Restarting the app, about 15 seconds…");
  const sheet = current.sheet;
  try {
    const { boot } = await api("/api/restart", { method: "POST", headers: { "X-Coach-App": "1" }, quiet: true, timeoutMs: READ_TIMEOUT_MS });
    const end = Date.now() + RESTART_WAIT_MS;
    while (Date.now() < end) {
      await wait(2000);
      const h = await health(true, 4000).catch(() => null);
      if (h && h.boot !== boot) {                   // a new id: the fresh copy is answering
        clearTrouble();
        if (current?.sheet === sheet) closeSheet();
        say("Restarted. Try again now.");
        loadDay(); loadHistory();
        return;
      }
    }
    throw new Error("The app didn't come back after a minute.");
  } catch (err) {
    say(err.message, "bad");
    if (current?.sheet === sheet) openHealth();
  }
}

// --- drawing the day -------------------------------------------------------------------------

function render(day) {
  if (day) {
    delete copyCache[day.date];                  // the Copy sheet must not show the old list
    patchHistory(day);                           // also when it's not the day on screen
  }
  if (!day || day.date !== state.date) return;   // an answer for a day we already left
  state.day = day;
  // Something picked may be gone after a reload (deleted, undone): forget it.
  if (state.picked) state.picked = new Set(day.entries.map((e) => e.id).filter((id) => state.picked.has(id)));
  renderHeader();
  renderTotals(day);
  renderMeals(day);
  renderChart();
}

function renderHeader() {
  const t = todayIso();
  $("day-eyebrow").textContent = dayName(state.date);
  $("day-label").textContent = niceDate(state.date, { weekday: "short", day: "numeric", month: "short" });
  $("next-day").disabled = state.date >= t;     // no logging into the future
  $("to-today").hidden = state.date === t;
}

function renderTotals(day) {
  const targets = { ...DEFAULT_TARGETS, ...(day.targets || {}) };
  const t = day.totals || {};
  const pct = (v, of) => `${Math.min(100, (v / of) * 100 || 0)}%`;
  countTo($("t-kcal"), t.kcal || 0, int);
  $("t-kcal-of").textContent = ` / ${int(targets.kcal)} kcal`;
  const left = targets.kcal - (t.kcal || 0);
  $("t-left").textContent = left > 0 ? `${int(left)} to go` : `${int(-left)} over ✓`;
  $("t-left").classList.toggle("positive", left <= 0);
  if (ACCOUNTS) {                                // eating more than the target is neither a win nor a failure
    $("t-left").textContent = left > targets.kcal * 0.03 ? `${int(left)} to go` : "Target met";
    $("t-left").classList.remove("positive");
  }
  $("t-kcal-bar").style.width = pct(t.kcal, targets.kcal);
  countTo($("t-protein"), t.protein || 0, r0);
  $("t-protein-of").textContent = ` / ${r0(targets.protein)} g`;
  $("t-protein-bar").style.width = pct(t.protein, targets.protein);
  $("t-foot").textContent = `Carbs ${r0(t.carbs)} g · Fat ${r0(t.fat)} g`;
  $("totals").classList.toggle("hit-kcal", left <= 0 && !ACCOUNTS);
  $("totals").classList.toggle("hit-protein", (t.protein || 0) >= targets.protein);
}

function renderMeals(day) {
  const byMeal = Object.fromEntries(MEALS.map((m) => [m, []]));
  for (const e of day.entries || []) (byMeal[e.meal] || byMeal.snack).push(e);
  // Foods that weren't here a moment ago (just logged, copied, undone) slide in softly.
  const before = state.seen?.date === day.date ? state.seen.ids : null;
  const show = state.fresh?.date === day.date ? state.fresh.ids : null;     // you tapped "Go to today"
  const isNew = (e) => (show ? show.has(e.id) : before && !before.has(e.id));
  state.seen = { date: day.date, ids: new Set((day.entries || []).map((e) => e.id)) };
  const html = MEALS.filter((m) => byMeal[m].length).map((m) => {
    const list = byMeal[m];
    const kcal = list.reduce((s, e) => s + e.kcal, 0);
    const protein = list.reduce((s, e) => s + e.protein, 0);
    return `<section class="section">
      <h2 class="section-header"><span>${MEAL_LABEL[m]}</span><span>${int(kcal)} kcal · ${r0(protein)} g${ACCOUNTS ? " protein" : ""}</span></h2>
      <div class="card">${list.map((e) => entryRow(e, isNew(e))).join("")}</div>
    </section>`;
  }).join("");
  $("meals").innerHTML = (html && `${html}<p class="section-footer hold-hint">Tap a food to edit it. Hold it to copy it.</p>`) || (ACCOUNTS ? emptyDayHtml() : `<section class="section"><div class="card empty-day">
      <div class="empty-title">Nothing logged ${state.date === todayIso() ? "yet today" : "this day"}</div>
      <p class="footnote secondary">Say what you ate, snap a photo, or hold a food on another day to copy it here.</p>
    </div></section>`);
  $("meals").querySelectorAll("[data-do]").forEach((b) => { b.onclick = ACTIONS[b.dataset.do]; });
  $("meals").querySelectorAll("[data-entry]").forEach((b) => {
    const e = day.entries.find((x) => String(x.id) === b.dataset.entry);
    onTapOrHold(b,
      () => (state.picked ? togglePicked(e.id, b) : openEditEntry(e)),
      () => (state.picked ? togglePicked(e.id, b) : openHoldMenu(e)));
  });
  renderSelectBar();
  if (show) {
    state.fresh = null;
    $("meals").querySelector(".fe.new")?.scrollIntoView({ block: "nearest", behavior: calm.matches ? "auto" : "smooth" });
  }
}

// Go to a day and point at these entries: what tapping a "Copied" or "Logged" message does.
function showEntries(date, ids) {
  closeSheet();
  state.fresh = { date, ids: new Set(ids) };
  if (date === state.date) { if (state.day) renderMeals(state.day); } else goTo(date);
}

// Nothing logged: the first time it explains the ways in, later it offers the shortest one.
function emptyDayHtml() {
  const card = (html, cls = "") => `<section class="section"><div class="card empty-day ${cls}">${html}</div></section>`;
  const today = state.date === todayIso();
  if (!state.history && !state.historyFailed) return card('<span class="skeleton" style="width: 60%"></span>');
  if (today && state.history && !state.history.days.some((d) => d.entries > 0)) {
    const way = (key, ic, name, what) => `<button class="row way" type="button" data-do="${key}"><span class="way-icon">${icon(ic, 20)}</span>
      <span><strong>${name}</strong> ${what}</span></button>`;
    return card(`<div class="first-top">${coachPicture("hello", 84)}<div>
        <div class="empty-title">What did you eat today?</div>
        <p class="footnote secondary">Just say it, like “two eggs and a slice of bread”. The counting is done for you.</p></div></div>
      <button class="button filled large" type="button" data-do="voice">Say it or type it</button>
      <div class="ways">${way("photo", "f-camera", "Photo", "of your plate, now or later")}
        ${way("scan", "f-barcode", "Barcode", "on anything packaged")}
        ${way("search", "f-search", "Search", "for a food by name")}
        ${way("quick", "f-plus", "Calories", "if you know the number")}</div>`, "first");
  }
  const before = addDays(state.date, -1);
  const has = state.history?.days.find((d) => d.date === before)?.entries > 0;
  return card(`<div class="empty-title">Nothing logged ${today ? "yet today" : "this day"}</div>
    <p class="footnote secondary">${today ? "Eating something you had before? Copy it, that's quickest." : "Remember what you ate? You can still add it."}</p>
    ${has ? `<button class="button" type="button" data-do="copy">Copy from ${today ? "yesterday" : "the day before"}</button>` : ""}`);
}

function entryRow(e, fresh = false) {
  const sub = e.grams != null ? `${r0(e.grams)} g` : "Quick add";
  const picking = state.picked ? ` aria-pressed="${state.picked.has(e.id)}"` : "";
  return `<button class="row fe${fresh ? " new" : ""}" type="button" data-entry="${e.id}"${picking}>
    ${state.picked ? `<span class="pick" aria-hidden="true"></span>` : ""}${foodIcon(e.name)}
    <div class="fe-main">
      <div class="fe-name" dir="auto">${esc(e.name)}</div>
      <div class="fe-sub">${sub}</div>
    </div>
    <div class="fe-nums">
      <div class="fe-kcal">${int(e.kcal)}<small> kcal</small></div>
      <div class="fe-p">${r0(e.protein)} g protein</div>
    </div>
  </button>`;
}

// --- loading --------------------------------------------------------------------------------

async function loadDay() {
  const asked = state.date;
  renderHeader();
  const dim = (on) => ["meals", "totals"].forEach((id) => $(id).classList.toggle("dim", on));
  dim(true);                                     // keep the old day on screen until the new one arrives
  try {
    const day = await call(`/api/food/day?date=${asked}`);
    if (asked === state.date) {
      render(day);
      slideIn($("meals"), state.dir);
      state.dir = 0;
    }
  } catch (err) {
    if (asked !== state.date) return;
    if (state.day?.date === asked) { say(err.message, "bad"); return; }
    // Never leave another day's food standing under this date.
    state.day = null;
    for (const id of ["t-kcal", "t-protein"]) { $(id)._shown = undefined; $(id).textContent = "–"; }
    $("t-left").textContent = $("t-foot").textContent = "\u00a0";
    $("t-kcal-bar").style.width = $("t-protein-bar").style.width = "0%";
    $("meals").innerHTML = `<section class="section"><div class="card empty-day"><div class="empty-title">Couldn't load this day</div>
      <p class="footnote secondary">${esc(err.message)}</p><button class="button" type="button" id="day-retry">Try again</button></div></section>`;
    $("day-retry").onclick = loadDay;
  } finally {
    if (asked === state.date) dim(false);
  }
}

async function loadHistory() {
  try {
    state.history = await call("/api/food/history?days=7");
    state.historyFailed = false;
  } catch {
    state.historyFailed = true;                  // keep the chart we had, if any
  }
  if (state.day) patchHistory(state.day);
  renderChart();
  if (ACCOUNTS && state.day && !state.day.entries.length) renderMeals(state.day);    // now we know which empty day it is
}

function goTo(iso) {
  if (iso > todayIso() || iso === state.date) return;
  stopSelecting();
  state.dir = iso > state.date ? 1 : -1;
  state.date = iso;
  loadDay();
}

// --- long-press a food: copy it to today, alone or with others ------------------------------------

const copyWord = () => (state.date === todayIso() ? "Log again today" : "Copy to today");

function openHoldMenu(e) {
  const sheet = openSheet({
    title: "Copy",
    body: `<div class="hold-food">${foodIcon(e.name)}<div class="g-food">
        <div class="g-name" dir="auto">${esc(e.name)}</div>
        <div class="g-sub">${e.grams != null ? `${r0(e.grams)} g · ` : ""}${int(e.kcal)} kcal · ${r0(e.protein)} g protein</div></div></div>`,
    foot: `<div class="foot-row"><button class="button large" type="button" id="h-more">Select more</button>
      <button class="button filled large" type="button" id="h-copy">${copyWord()}</button></div>`,
  });
  sheet.querySelector(".food-pic").classList.add("lifted");       // the picture pops up as you hold
  sheet.querySelector("#h-copy").onclick = (ev) => busy(ev.currentTarget, async () => {
    await copyToToday([e.id], iso(ACCOUNTS ? shorten(e.name) : e.name));
    closeSheet(sheet);
  }, "Copying…").catch(() => {});                                 // copyToToday already said what went wrong
  sheet.querySelector("#h-more").onclick = () => { closeSheet(); startSelecting(e.id); };
}

// Copies land in today's log under the same meal. The page stays on the day you're looking at.
async function copyToToday(ids, what) {
  try {
    const r = await call("/api/food/copy", postJson({ entry_ids: ids, to_date: todayIso() }));
    const made = (r.created || []).map((c) => c.id);
    render(r.day);                             // only redraws if today is the day on screen
    loadHistory();
    haptic("success");
    undoToast(`Copied ${what} to today`, async () => { await deleteEntries(made); loadHistory(); },
      { label: state.date === todayIso() ? "" : "Go to today", run: () => showEntries(todayIso(), made) });
  } catch (err) {
    say(err.message, "bad");
    if (err.kind === "timeout") { loadDay(); loadHistory(); }
    throw err;
  }
}

function startSelecting(id) {
  state.picked = new Set([id]);
  renderMeals(state.day);
}

function stopSelecting() {
  if (!state.picked) return;
  state.picked = null;
  if (state.day) renderMeals(state.day);
}

function togglePicked(id, row) {
  haptic();
  if (!state.picked.delete(id)) state.picked.add(id);
  row.setAttribute("aria-pressed", String(state.picked.has(id)));
  renderSelectBar();
}

// The bar above the tab bar while you're picking foods.
function renderSelectBar() {
  let bar = $("select-bar");
  document.body.classList.toggle("selecting", !!state.picked);
  if (!state.picked) { bar?.remove(); return; }
  if (!bar) {
    bar = document.createElement("div");
    bar.id = "select-bar";
    bar.className = "select-bar";
    bar.innerHTML = `<button class="button large" type="button" id="sb-cancel">Cancel</button>
      <button class="button filled large" type="button" id="sb-copy"></button>`;
    document.body.appendChild(bar);
    bar.querySelector("#sb-cancel").onclick = stopSelecting;
    bar.querySelector("#sb-copy").onclick = async (ev) => {
      const ids = [...state.picked];
      ev.target.disabled = true;
      try {
        await copyToToday(ids, `${ids.length} item${ids.length === 1 ? "" : "s"}`);
        stopSelecting();
      } catch { renderSelectBar(); }
    };
  }
  const n = state.picked.size;
  const go = bar.querySelector("#sb-copy");
  go.disabled = !n;
  go.textContent = !n ? "Tap foods to pick them" : state.date === todayIso() ? `Log ${n} again today` : `Copy ${n} to today`;
}

// Tap vs long-press on one element. Moving the finger (scrolling) cancels both.
function onTapOrHold(el, onTap, onHold) {
  let timer = null, soon = null, held = false, x0 = 0, y0 = 0;
  // While you hold, the row sinks in slowly (.holding), so you feel something is coming. It
  // starts after a moment, so a scroll or a quick tap doesn't flicker.
  const cancel = () => { clearTimeout(timer); clearTimeout(soon); timer = null; el.classList.remove("holding"); };
  el.addEventListener("pointerdown", (e) => {
    held = false; x0 = e.clientX; y0 = e.clientY;
    cancel();
    if (e.button) return;                          // right mouse button
    soon = setTimeout(() => el.classList.add("holding"), 90);
    timer = setTimeout(() => {
      held = true;
      cancel();
      el.classList.add("popped");                  // springs back
      setTimeout(() => el.classList.remove("popped"), 350);
      haptic();
      onHold();
    }, 450);
  });
  el.addEventListener("pointermove", (e) => { if (timer && Math.hypot(e.clientX - x0, e.clientY - y0) > 10) { cancel(); held = true; } });
  el.addEventListener("pointerup", cancel);
  el.addEventListener("pointercancel", () => { cancel(); held = true; });   // the browser took over (scroll)
  el.addEventListener("contextmenu", (e) => e.preventDefault());           // no iOS callout on long-press
  el.addEventListener("click", (e) => { if (held) { e.preventDefault(); held = false; return; } onTap(); });
}

// --- logging + undo ----------------------------------------------------------------------------

// Every log goes through here: adds the day's date + a meal, posts, redraws, offers Undo.
// date: another day than the one on screen (a photo from yesterday) → we jump to that day.
async function logEntries(entries, message, meal, date = state.date) {
  const m = meal || mealNow();
  try {
    const r = await call("/api/food/entries", postJson({
      entries: entries.map((e) => ({ date, meal: m, ...e })),
    }));
    if (date !== state.date) { state.date = date; loadHistory(); }
    render(r.day);
    const ids = (r.created || []).map((c) => c.id);
    haptic("success");
    const past = ACCOUNTS && date !== todayIso();
    undoToast((message || `Logged ${ids.length} item${ids.length === 1 ? "" : "s"}`) + (past ? ` · ${inDay(date)}` : ""), () => deleteEntries(ids),
      past ? { label: "Back to today", run: () => goTo(todayIso()) } : { run: () => showEntries(date, ids) });
    return r;
  } catch (err) {
    say(err.message, "bad");
    if (err.kind === "timeout") loadDay();       // show whether it was saved after all
    throw err;
  }
}

async function deleteEntries(ids) {
  let day = null, done = 0;
  try {
    for (const id of ids) { day = (await call(`/api/food/entries/${id}`, { method: "DELETE" })).day; done++; }
    if (day) render(day);
    say("Undone");
  } catch (err) {
    say(err.message, "bad", { label: "Try again", run: () => deleteEntries(ids.slice(done)) });
  }
}

// Like the app's toast, plus an Undo button. Stays 5 s. go = {label, run}: tapping the message
// itself takes you to the food it's about (the shared toast has room for one action, this needs two).
let undoTimer;
function undoToast(text, onUndo, go = null) {
  if (!ACCOUNTS) go = null;
  $("toast")?.classList.remove("show");
  let el = $("undo-toast");
  if (!el) {
    el = document.createElement("div");
    el.id = "undo-toast";
    el.className = "undo-toast";
    el.setAttribute("role", "status");
    document.body.appendChild(el);
  }
  el.innerHTML = go ? `<button class="ut-go" type="button"><span class="ut-text" dir="auto"></span>${go.label ? `<span class="ut-sub">${esc(go.label)} ›</span>` : ""}</button><button class="ut-undo" type="button">Undo</button>`
    : `<span class="ut-text" dir="auto"></span><button class="ut-undo" type="button">Undo</button>`;
  el.querySelector(".ut-text").textContent = text;
  el.querySelector(".ut-undo").onclick = () => { hide(); onUndo(); };
  if (go) el.querySelector(".ut-go").onclick = () => { hide(); haptic(); go.run(); };
  const hide = () => el.classList.remove("show");
  requestAnimationFrame(() => el.classList.add("show"));
  clearTimeout(undoTimer);
  undoTimer = setTimeout(hide, go?.label ? 6000 : 5000);
}

// Wrap a food name so a Hebrew (right-to-left) name doesn't scramble the English text around it:
// U+2068/U+2069 = "first strong isolate" … "pop directional isolate".
const iso = (s) => `\u2068${s}\u2069`;

// --- shared bits inside sheets ------------------------------------------------------------------

function mealPickerHtml(selected) {
  return `<div class="segmented four" role="group" aria-label="Meal">${MEALS.map((m) =>
    `<button type="button" data-meal="${m}" aria-pressed="${m === selected}">${MEAL_LABEL[m]}</button>`).join("")}</div>`;
}

function wireMealPicker(root, onPick) {
  root.querySelectorAll("[data-meal]").forEach((b) => {
    b.onclick = () => {
      root.querySelectorAll("[data-meal]").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
      onPick(b.dataset.meal);
    };
  });
}

// Grams: −50 −10 [ 250 g ] +10 +50 (or just −10/+10 when compact)
function stepperHtml(value, compact = false) {
  const steps = compact ? [-10] : [-50, -10];
  const btn = (s) => `<button class="st-btn" type="button" data-step="${s}" aria-label="${s > 0 ? "Add" : "Remove"} ${Math.abs(s)} g">${s > 0 ? "+" : "−"}${Math.abs(s)}</button>`;
  return `<div class="stepper ${compact ? "compact" : ""}">
    ${steps.map(btn).join("")}
    <label class="st-field"><input type="text" inputmode="decimal" autocomplete="off" value="${r0(value)}" aria-label="Grams"><span>g</span></label>
    ${steps.map((s) => -s).reverse().map(btn).join("")}
  </div>`;
}

// Calls onChange(grams) on every step or keystroke. Returns a setter for chips.
function wireStepper(root, onChange) {
  const input = root.querySelector("input");
  const set = (g) => { input.value = r0(Math.max(0, g)); onChange(Math.max(0, g)); };
  root.querySelectorAll("[data-step]").forEach((b) => {
    b.onclick = () => set((num(input.value) || 0) + Number(b.dataset.step));
  });
  input.addEventListener("input", () => onChange(Math.max(0, num(input.value) || 0)));
  input.addEventListener("focus", () => input.select());
  return set;
}

// Most foods have a Hebrew and an English name: show the one in the language I'm typing.
const nameFor = (f, typed) => (HEBREW.test(typed) ? f.name : f.name_en && /[a-z]/i.test(typed) ? f.name_en : foodName(f));

const badge = (source) => {
  if (ACCOUNTS) {                                // only what changes how far you'd trust the number
    const text = { label: "Yours", custom: "Yours", mine: "Yours", ai: "Estimate" }[source];
    return text ? `<span class="badge ${source === "ai" ? "ai" : ""}">${text}</span>` : "";
  }
  const map = { tzameret: "IL DB", usda: "US DB", off: "OFF", label: "Label", custom: "Mine", mine: "Mine", db: "DB", ai: "AI" };
  return `<span class="badge ${source === "ai" ? "ai" : ""}">${map[source] || esc(source || "")}</span>`;
};

// --- grams sheet: how much of one food ---------------------------------------------------------
// Used by search, barcode and label. `food` is per 100 g.

function openGrams({ food, source, from, onBack }) {
  let g = food.serving_g || (ACCOUNTS && food.units?.[0]?.grams) || 100;
  let meal = mealNow();
  const per = (n) => `${r0(n)}`;
  const sub = [food.brand, from === "off" ? "Open Food Facts" : null,
    `${per(food.kcal)} kcal · ${Math.round((food.protein || 0) * 10) / 10} g protein per 100 g`].filter(Boolean);
  const sheet = openSheet({
    title: "How much?",
    onDismiss: onBack,
    body: `
      <div class="g-food">
        <div class="g-name" dir="auto">${esc(food.shown || foodName(food))}</div>
        <div class="g-sub">${sub.map(esc).join(" · ")}</div>
      </div>
      ${stepperHtml(g)}
      <div class="unit-chips" id="g-chips"></div>
      <p class="footnote secondary g-tip" id="g-tip" hidden>Tap it again for one more.</p>
      <div class="g-preview" id="g-preview"></div>
      ${mealPickerHtml(meal)}`,
    foot: `<button class="button filled large" type="button" id="g-add">${addLabel()}</button>`,
  });
  const preview = () => {
    const m = forGrams(food, g);
    sheet.querySelector("#g-preview").innerHTML =
      `<span class="gp-big">${int(m.kcal)}</span> kcal · <strong>${r0(m.protein)} g</strong> protein`;
    sheet.querySelector("#g-add").disabled = !(g > 0);
    sheet.querySelectorAll("[data-g]").forEach((c) => c.setAttribute("aria-pressed", String(Number(c.dataset.g) === r0(g))));
    let shown = false;
    sheet.querySelectorAll("[data-unit]").forEach((c) => {
      const n = shown ? 0 : times(Number(c.dataset.unit));
      shown ||= n > 0;
      c.setAttribute("aria-pressed", String(n > 0));
      c.innerHTML = `<span dir="auto">${esc(unitLabel(c.dataset.name, n || 1))}</span> · ${r0(c.dataset.unit * (n || 1))} g`;
    });
    sheet.querySelector("#g-tip").hidden = !shown;
  };
  // How many whole units the grams are right now (2 eggs), 0 when it isn't a round number of them.
  const times = (u) => { const n = Math.round(g / u); return n >= 1 && n <= 10 && Math.abs(g - n * u) < 0.5 ? n : 0; };
  const setGrams = wireStepper(sheet.querySelector(".stepper"), (v) => { g = v; preview(); });
  const drawChips = (f) => {
    if (ACCOUNTS) return drawUnits(f);
    const chips = [];
    for (const u of f.units || []) chips.push([u.grams, `<span dir="auto">${esc(u.name)}</span> · ${r0(u.grams)} g`]);
    if (f.serving_g) chips.push([f.serving_g, `Serving · ${r0(f.serving_g)} g`]);
    const box = sheet.querySelector("#g-chips");
    box.innerHTML = chips.map(([v, label]) => `<button class="uchip" type="button" data-g="${r0(v)}">${label}</button>`).join("");
    box.querySelectorAll("[data-g]").forEach((c) => { c.onclick = () => { setGrams(Number(c.dataset.g)); }; });
    preview();
  };
  // Units you can count: tap "1 slice", tap it again for 2 slices.
  const drawUnits = (f) => {
    const units = (f.units || []).filter((u) => u.grams > 0);
    const last = f.serving_g && !units.some((u) => { const n = f.serving_g / u.grams; return n <= 10 && n % 1 === 0; }) ? f.serving_g : null;
    const box = sheet.querySelector("#g-chips");
    box.innerHTML = units.map((u) => `<button class="uchip" type="button" data-unit="${u.grams}" data-name="${attr(u.name)}"></button>`).join("")
      + (last ? `<button class="uchip" type="button" data-g="${r0(last)}">${f.source === "tzameret" ? "Last time" : "Serving"} · ${r0(last)} g</button>` : "");
    box.querySelectorAll("[data-unit]").forEach((c) => { c.onclick = () => { const u = Number(c.dataset.unit); setGrams((times(u) + 1) * u); }; });
    box.querySelectorAll("[data-g]").forEach((c) => { c.onclick = () => setGrams(Number(c.dataset.g)); });
    preview();
  };
  drawChips(food);
  wireMealPicker(sheet, (m) => { meal = m; });
  // Unit weights live on the food; fetch them if we only had a summary.
  if (food.id && !food.units) {
    call(`/api/food/foods/${food.id}`).then((f) => {
      if (current?.sheet !== sheet) return;
      food = { ...food, units: f.units, serving_g: f.serving_g, brand: food.brand ?? f.brand };
      drawChips(food);
    }).catch(() => {});
  }
  sheet.querySelector("#g-add").onclick = (e) => busy(e.currentTarget, async () => {
    const entry = food.id
      ? { food_id: food.id, grams: g, source, ...(ACCOUNTS ? { name: food.shown || foodName(food) } : {}) }
      : { name: food.name, grams: g, ...forGrams(food, g), source };
    await logEntries([entry], `Logged ${iso(ACCOUNTS ? shorten(food.shown || foodName(food)) : food.name)} · ${r0(g)} g`, meal);
    closeSheet(sheet);
  }).catch(() => {});                             // logEntries already said what went wrong
}

// --- edit an entry -------------------------------------------------------------------------

function openEditEntry(entry) {
  let meal = entry.meal;
  const hasGrams = entry.grams != null && entry.grams > 0;
  // Per 100 g worked out from the entry itself (macros are linear in grams).
  const per100 = hasGrams ? {
    kcal: entry.kcal / entry.grams * 100, protein: entry.protein / entry.grams * 100,
    carbs: (entry.carbs || 0) / entry.grams * 100, fat: (entry.fat || 0) / entry.grams * 100,
  } : null;
  let g = entry.grams;
  const quick = !hasGrams;
  const sheet = openSheet({
    title: "Edit",
    body: `
      <div class="g-food"><div class="g-name" dir="auto">${esc(entry.name)}</div>
        ${ACCOUNTS ? "" : `<div class="g-sub">${esc(niceDate(entry.date))}</div>`}</div>
      ${hasGrams ? `${stepperHtml(g)}<div class="g-preview" id="g-preview"></div>` : `
        <div class="form-card">
          ${ACCOUNTS ? `<label class="form-row"><span>Name</span><input id="q-name" type="text" dir="auto" autocomplete="off" maxlength="80"></label>` : ""}
          <label class="form-row"><span>${ACCOUNTS ? "Calories" : "kcal"}</span><input id="q-kcal" type="text" inputmode="decimal" autocomplete="off"></label>
          <label class="form-row"><span>Protein (g)</span><input id="q-protein" type="text" inputmode="decimal" autocomplete="off"></label>
        </div>`}
      ${mealPickerHtml(meal)}
      ${ACCOUNTS ? `<div class="form-card"><label class="form-row"><span>Day</span><input id="e-date" type="date" max="${todayIso()}" value="${entry.date}"></label></div>
        <button class="copy-link e-again" type="button" id="e-again">${copyWord()}</button>` : ""}`,
    foot: `<div class="foot-row">
      <button class="button large danger" type="button" id="e-del">Delete</button>
      <button class="button filled large" type="button" id="e-save">Save</button></div>`,
  });
  if (hasGrams) {
    const preview = () => {
      const m = forGrams(per100, g);
      sheet.querySelector("#g-preview").innerHTML =
        `<span class="gp-big">${int(m.kcal)}</span> kcal · <strong>${r0(m.protein)} g</strong> protein`;
      sheet.querySelector("#e-save").disabled = !(g > 0);
      if (ACCOUNTS) sheet.querySelector("#e-again").hidden = g !== entry.grams;     // it copies what's saved, not what you just typed
    };
    wireStepper(sheet.querySelector(".stepper"), (v) => { g = v; preview(); });
    preview();
  } else {
    sheet.querySelector("#q-kcal").value = r0(entry.kcal);
    sheet.querySelector("#q-protein").value = r0(entry.protein);
    if (ACCOUNTS) sheet.querySelector("#q-name").value = entry.name;
  }
  wireMealPicker(sheet, (m) => { meal = m; });
  const again = sheet.querySelector("#e-again");
  if (again) again.onclick = () => busy(again, async () => {
    await copyToToday([entry.id], iso(shorten(entry.name)));
    closeSheet(sheet);
  }, "Copying…").catch(() => {});

  sheet.querySelector("#e-save").onclick = (e) => busy(e.currentTarget, async () => {
    const patch = { meal };
    if (ACCOUNTS && quick) patch.name = sheet.querySelector("#q-name").value.trim() || entry.name;
    const date = sheet.querySelector("#e-date")?.value || entry.date;
    if (date > todayIso()) throw new Error("That day hasn't happened yet.");
    if (date !== entry.date) patch.date = date;
    if (hasGrams) {
      patch.grams = g;
      // Foods from the DB get recomputed by the server; others (AI photo items) we scale here.
      if (!entry.food_id) Object.assign(patch, forGrams(per100, g));
    } else {
      patch.kcal = num(sheet.querySelector("#q-kcal").value) ?? 0;
      patch.protein = num(sheet.querySelector("#q-protein").value) ?? 0;
    }
    if (ACCOUNTS && g === entry.grams) delete patch.grams;      // only moved: leave its numbers alone
    const r = await call(`/api/food/entries/${entry.id}`, {
      method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(patch),
    });
    render(r.day);
    closeSheet(sheet);
    haptic("success");
    const moved = ACCOUNTS && (patch.date || meal !== entry.meal);
    if (patch.date) loadDay();                   // the answer was the other day's: redraw this one
    if (!moved) { say("Saved"); return; }
    undoToast(`Moved ${iso(shorten(entry.name))} to ${patch.date ? inDay(date) : MEAL_LABEL[meal].toLowerCase()}`, () => moveBack(entry),
      { label: patch.date ? `Go to ${inDay(date)}` : "", run: () => showEntries(date, [entry.id]) });
  }).catch((err) => say(err.message, "bad"));

  sheet.querySelector("#e-del").onclick = (e) => busy(e.currentTarget, async () => {
      const r = await call(`/api/food/entries/${entry.id}`, { method: "DELETE" });
      render(r.day);
      closeSheet(sheet);
      haptic();
      // Undo = log it again as it was.
      undoToast(`Deleted ${iso(ACCOUNTS ? shorten(entry.name) : entry.name)}`, () => {
        const again = entry.food_id && hasGrams
          ? { food_id: entry.food_id, grams: entry.grams, name: entry.name }
          : { name: entry.name, grams: entry.grams, kcal: entry.kcal, protein: entry.protein, carbs: entry.carbs, fat: entry.fat };
        restoreEntry({ ...again, date: entry.date, meal: entry.meal, source: entry.source });
      });
  }, "Deleting…").catch((err) => say(err.message, "bad"));
}

// Undo of a move: back to the meal and day it had.
async function moveBack({ id, date, meal }) {
  try {
    const r = await call(`/api/food/entries/${id}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ date, meal }) });
    render(r.day);
    if (state.date !== date) loadDay();
    loadHistory();
    say("Undone");
  } catch (err) { say(err.message, "bad", { label: "Try again", run: () => moveBack({ id, date, meal }) }); }
}

async function restoreEntry(entry) {
  try {
    const r = await call("/api/food/entries", postJson({ entries: [entry] }));
    render(r.day);
    say("Restored");
  } catch (err) {
    // No "Try again" after a timeout: it may have been saved, and you'd get it twice.
    say(err.message, "bad", err.kind === "timeout" ? null : { label: "Try again", run: () => restoreEntry(entry) });
  }
}

// --- search ------------------------------------------------------------------------------------
// onPick(food) lets the photo review reuse search to swap an item; default = grams sheet.

function openSearch({ onPick = null, onBack = null, initial = "", title = "Swap for…" } = {}) {
  const sheet = openSheet({
    title: onPick ? title : "Search",
    wide: true,
    onDismiss: onBack,
    body: `
      <div class="search-field">${icon("f-search", 17)}
        <input id="s-q" type="search" enterkeyhint="search" autocomplete="off" autocorrect="off" spellcheck="false"
               placeholder="Food, brand or barcode" dir="auto" aria-label="Search foods"></div>
      <div id="s-results" class="results"></div>
      ${onPick ? "" : `<div class="sheet-links">
        <button class="copy-link" type="button" id="s-new">New food</button>
        <button class="copy-link" type="button" id="s-barcode">${ACCOUNTS ? "Type a barcode" : "Barcode won't scan?"}</button></div>`}`,
  });
  const q = sheet.querySelector("#s-q");
  const box = sheet.querySelector("#s-results");
  let timer, seq = 0;
  const hint = `<p class="results-hint footnote secondary">${ACCOUNTS ? "Try “egg”, “bread” or a brand. Hebrew works too. What you eat often comes first." : "Hebrew or English. Your own foods come first."}</p>`;
  box.innerHTML = hint;
  if (ACCOUNTS && !initial) setTimeout(() => { if (!q.value) run(); });          // most meals repeat: your usual foods are one tap away

  const run = async () => {
    const text = q.value.trim();
    const mine = ++seq;                     // only the newest answer gets drawn
    noticeHebrew(text);
    if (!text && !ACCOUNTS) { box.innerHTML = hint; box.classList.remove("dim"); return; }
    const barcodeRow = /^\d{8,14}$/.test(text) && !onPick
      ? `<button class="row res" type="button" data-code="${text}"><div class="res-main"><div class="res-name">Look up barcode ${text}</div></div>${icon("f-barcode", 18)}</button>` : "";
    // A slow answer: say so, instead of looking dead with the previous word's results.
    const slow = setTimeout(() => {
      if (mine !== seq) return;
      if (box.querySelector(".res")) box.classList.add("dim");
      else box.innerHTML = `<p class="results-hint footnote secondary">Searching…</p>`;
    }, 250);
    try {
      const foods = await call(`/api/food/search?q=${encodeURIComponent(text)}&limit=20`);
      if (mine !== seq) return;
      if (!text && !foods.length) { box.innerHTML = hint; return; }
      box.innerHTML = barcodeRow + (foods.length ? `${text ? "" : '<p class="results-hint footnote secondary">You eat these often</p>'}<div class="card">${foods.map((f, i) => `
        <button class="row res" type="button" data-i="${i}">
          ${foodIcon(f.name)}
          <div class="res-main">
            <div class="res-name" dir="auto">${esc(nameFor(f, text))}</div>
            <div class="res-sub">${f.brand ? `<span dir="auto">${esc(f.brand)}</span>${badge(f.source) ? " · " : ""}` : otherName(f, text) ? `<span dir="auto">${esc(otherName(f, text))}</span>` : ""}${badge(f.source)}</div>
          </div>
          <div class="res-nums"><div>${r0(f.kcal)}<small> kcal</small></div><div class="res-p">${Math.round(f.protein * 10) / 10} ${PROTEIN}</div></div>
        </button>`).join("")}</div><p class="results-hint footnote secondary">Per 100 g.</p>`
        : `<p class="results-hint footnote secondary">Nothing found. Try another word, or add it as a new food.</p>
          ${ACCOUNTS && !onPick && !barcodeRow ? `<button class="button large" type="button" id="s-guess">Estimate it for me</button>` : ""}`);
      box.querySelector("#s-guess")?.addEventListener("click", () => { review = null; sendVoice({ text }); });
      box.querySelectorAll("[data-i]").forEach((b) => {
        b.onclick = () => {
          const f = foods[+b.dataset.i];
          if (onPick) onPick(f);
          else openGrams({ food: { ...f, shown: nameFor(f, text) }, source: "search", onBack: () => openSearch({ initial: text }) });
        };
      });
    } catch (err) {
      if (mine === seq && !text) box.innerHTML = hint;
      else if (mine === seq) box.innerHTML = barcodeRow + `<p class="results-hint footnote negative">${esc(err.message)}</p><button class="button" type="button" data-retry>Try again</button>`;
      box.querySelector("[data-retry]")?.addEventListener("click", run);
    } finally {
      clearTimeout(slow);
      if (mine === seq) box.classList.remove("dim");
    }
    box.querySelector("[data-code]")?.addEventListener("click", () => lookupBarcode(text));
  };
  q.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(run, 150); });
  q.addEventListener("keydown", (e) => { if (e.key === "Enter") { clearTimeout(timer); run(); q.blur(); } });
  if (initial) { q.value = initial; run(); }
  sheet.querySelector("#s-new")?.addEventListener("click", () => openNewFood({ prefill: { name: q.value.trim() } }));
  sheet.querySelector("#s-barcode")?.addEventListener("click", () => openBarcodeFallback());
  focusSoon(q, true);
}

// --- quick add -------------------------------------------------------------------------------

function openQuickAdd() {
  let meal = mealNow();
  const sheet = openSheet({
    title: ACCOUNTS ? "Add calories" : "Quick add",
    body: `
      <div class="form-card">
        <label class="form-row"><span>Name</span><input id="q-name" type="text" dir="auto" autocomplete="off" maxlength="80" placeholder="Optional"></label>
        <label class="form-row"><span>${ACCOUNTS ? "Calories" : "kcal"}</span><input id="q-kcal" type="text" inputmode="decimal" autocomplete="off" placeholder="0"></label>
        <label class="form-row"><span>Protein (g)</span><input id="q-protein" type="text" inputmode="decimal" autocomplete="off" placeholder="0"></label>
      </div>
      ${mealPickerHtml(meal)}`,
    foot: `<button class="button filled large" type="button" id="q-add" disabled>${addLabel()}</button>`,
  });
  const name = sheet.querySelector("#q-name"), kcal = sheet.querySelector("#q-kcal"), protein = sheet.querySelector("#q-protein");
  const add = sheet.querySelector("#q-add");
  const check = () => { add.disabled = !(num(kcal.value) > 0 || num(protein.value) > 0); };
  [kcal, protein].forEach((i) => i.addEventListener("input", check));
  check();
  wireMealPicker(sheet, (m) => { meal = m; });
  add.onclick = () => busy(add, async () => {
    const n = name.value.trim() || "Quick add";
    const shown = ACCOUNTS ? shorten(n) : n;
    await logEntries([{ name: n, kcal: num(kcal.value) ?? 0, protein: num(protein.value) ?? 0, source: "quick" }],
      `Logged ${iso(shown)} · ${int(num(kcal.value))} kcal`, meal);
    closeSheet(sheet);
  }).catch(() => {});
  focusSoon(kcal, true);
}

// --- photo of a meal ----------------------------------------------------------------------------

// Shrink a photo in the browser before upload: long side 1280 px, JPEG 0.8. A 4 MB phone
// photo becomes ~200 KB, so the upload (and Gemini) is much faster.
async function resizeImage(file, maxSide = 1280, quality = 0.8) {
  const url = URL.createObjectURL(file);
  try {
    const img = await new Promise((resolve, reject) => {
      const i = new Image();
      i.onload = () => resolve(i);
      i.onerror = () => reject(new Error("Couldn't open that photo."));
      i.src = url;
    });
    const scale = Math.min(1, maxSide / Math.max(img.naturalWidth, img.naturalHeight));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(img.naturalWidth * scale);
    canvas.height = Math.round(img.naturalHeight * scale);
    canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
    return await new Promise((resolve, reject) =>
      canvas.toBlob((b) => (b ? resolve(b) : reject(new Error("Couldn't prepare the photo."))), "image/jpeg", quality));
  } finally {
    URL.revokeObjectURL(url);
  }
}

const postImage = (path, blob) => call(path, { method: "POST", headers: { "Content-Type": "image/jpeg" }, body: blob });

// Open the camera (or photo picker) and hand the chosen file on. Must run inside a tap
// handler: iOS only opens the camera from a real user tap.
function pickImage(onFile, { capture = true } = {}) {
  const input = document.createElement("input");
  input.type = "file";
  input.accept = "image/*";
  if (capture) input.setAttribute("capture", "environment");
  input.hidden = true;
  document.body.appendChild(input);
  input.addEventListener("change", () => { const f = input.files[0]; input.remove(); if (f) onFile(f); });
  input.click();
}

// When was this photo taken? Reads EXIF DateTimeOriginal from a JPEG: iPhone keeps it when
// you pick a photo from the library (it converts HEIC to JPEG on upload). null when there's
// none (screenshots, edited/stripped files). Must read the original file: resizing on a
// canvas throws EXIF away. Only the first 256 KB is read; EXIF sits at the very start.
async function photoTakenAt(file) {
  try {
    const v = new DataView(await file.slice(0, 256 * 1024).arrayBuffer());
    if (v.getUint16(0) !== 0xffd8) return null;                 // not a JPEG
    let off = 2;
    while (off + 10 < v.byteLength) {
      const marker = v.getUint16(off);
      if ((marker & 0xff00) !== 0xff00) return null;
      if (marker === 0xffe1 && v.getUint32(off + 4) === 0x45786966) return exifDate(v, off + 10);   // "Exif"
      off += 2 + v.getUint16(off + 2);
    }
  } catch { /* a broken or odd file: just no date */ }
  return null;
}

// TIFF structure inside the EXIF block: IFD0 → (tag 0x8769) Exif IFD → 0x9003 DateTimeOriginal
// "YYYY:MM:DD HH:MM:SS", in the camera's local time. Falls back to IFD0's DateTime (0x0132).
function exifDate(v, tiff) {
  const le = v.getUint16(tiff) === 0x4949;                       // "II" = little-endian
  const u16 = (o) => v.getUint16(tiff + o, le);
  const u32 = (o) => v.getUint32(tiff + o, le);
  const tags = (ifd) => {
    const out = {};
    for (let i = 0, n = u16(ifd); i < n; i++) out[u16(ifd + 2 + i * 12)] = ifd + 2 + i * 12;
    return out;
  };
  const ascii = (entry) => {
    let str = "";
    for (let i = 0, n = u32(entry + 4) - 1, at = u32(entry + 8); i < n; i++) str += String.fromCharCode(v.getUint8(tiff + at + i));
    return str;
  };
  const ifd0 = tags(u32(4));
  let text = null;
  if (ifd0[0x8769]) { const exif = tags(u32(ifd0[0x8769] + 8)); if (exif[0x9003]) text = ascii(exif[0x9003]); }
  if (!text && ifd0[0x0132]) text = ascii(ifd0[0x0132]);
  const m = text && text.match(/^(\d{4}):(\d\d):(\d\d) (\d\d):(\d\d)/);
  return m ? new Date(+m[1], +m[2] - 1, +m[3], +m[4], +m[5]) : null;
}

const hhmm = (d) => d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });

// The review sheet is shared by photo and voice. While it's open, `review` holds:
// {kind: "photo"|"voice", items, oil, meal, date, hint, blob (photo), taken (photo), transcript (voice)}
let review = null;

async function analyzePhoto(file) {
  const loading = openLoading("Photo", "Reading your plate…");
  try {
    if (review?.kind !== "photo" || review.blob !== file) {     // a new photo, not Retry
      // A photo picked hours later should land in the meal (and day) it was eaten, not now.
      // Only trust a date from the last week; older or future = a wrong camera clock.
      const taken = await photoTakenAt(file);
      const ok = taken && Date.now() - taken < 7 * 864e5 && taken - Date.now() < 36e5;
      review = { kind: "photo", blob: await resizeImage(file), items: [], oil: 0, hint: "",
                 taken: ok ? taken : null, meal: ok ? mealAt(taken) : mealNow(),
                 date: ok ? isoDate(taken) : state.date };
    }
    const p = review;
    const r = await postImage(`/api/food/photo${p.hint ? `?hint=${encodeURIComponent(p.hint)}` : ""}`, p.blob);
    if (gone(loading)) return;
    p.items = (r.items || []).map((it) => ({ ...it, grams: r0(it.grams) || 100 }));
    openReview();
  } catch (err) {
    if (gone(loading)) return;
    // Keep the photo: Try again resends it, no need to take it twice.
    if (review?.blob) openFailed("Photo", err, () => analyzePhoto(review.blob));
    else { closeSheet(); say(err.message, "bad"); }
  }
}

// A Hebrew match shows its English name to someone who doesn't read Hebrew.
const itemName = (it) => (ACCOUNTS && it.matched_name && HEBREW.test(it.matched_name) && !readsHebrew()
  ? it.matched_name_en || it.name || it.matched_name : it.matched_name || it.name);

function itemMacros(it) { return forGrams(it, it.grams); }

function openReview() {
  const p = review;
  const scrolled = document.querySelector(".fs .pitems")?.closest(".fs-body").scrollTop || 0;   // redrawing: stay where you were
  const voice = p.kind === "voice";
  const all = () => [...p.items, ...(p.oil ? [{ ...OLIVE_OIL, grams: p.oil, source: "db", oil: true }] : [])];
  const when = p.taken ? `<div class="pi-when">
      <span>Taken ${dayName(isoDate(p.taken))} ${hhmm(p.taken)}${p.date !== state.date ? ` · logs to <strong>${dayName(p.date)}</strong>` : ""}</span>
      ${p.date !== state.date ? `<button class="copy-link" type="button" id="pi-here">Log to ${dayName(state.date)}</button>` : ""}
    </div>` : "";
  const sheet = openSheet({
    title: voice ? "What you ate" : "Your plate",
    wide: true,
    guard: true,
    onDismiss: () => { review = null; },
    body: `
      ${voice && p.transcript ? `<div class="heard" dir="auto">“${esc(p.transcript)}”</div>` : ""}
      ${when}
      ${p.items.length ? "" : `<p class="footnote secondary">${voice
        ? "Didn't catch any food. Fix the text below and tap Redo."
        : "Couldn't spot any food. Try again closer, or add a hint below."}</p>`}
      <div class="card pitems">${p.items.map((it, i) => `
        <div class="pi" data-pi="${i}">
          <div class="pi-top">
            <button class="pi-name" type="button" data-swap="${i}" aria-label="Swap this food">
              <span dir="auto">${esc(itemName(it))}</span>${badge(it.source)}</button>
            <button class="pi-x" type="button" data-remove="${i}" aria-label="Remove">${icon("close", 14)}</button>
          </div>
          ${ACCOUNTS ? (it.matched_name && it.matched_name !== itemName(it) ? `<div class="pi-saw"><span dir="auto">${esc(it.matched_name)}</span></div>` : "")
            : it.source === "db" && it.matched_name && it.name && it.matched_name !== it.name
            ? `<div class="pi-saw">${voice ? "Heard" : "Saw"}: <span dir="auto">${esc(it.name)}</span></div>` : ""}
          <div class="pi-bottom">${stepperHtml(it.grams, true)}<div class="pi-nums"></div></div>
        </div>`).join("")}</div>
      ${ACCOUNTS ? `<div class="pi-more"><button class="copy-link" type="button" id="pi-add">${p.items.length ? "Add something else" : "Search for it instead"}</button>
        ${!voice && !p.items.length ? `<button class="copy-link" type="button" id="pi-photo">Take another photo</button>` : ""}</div>` : ""}
      ${voice ? "" : `<div class="oil">
        <span>${ACCOUNTS ? "Cooked in oil?" : "Oil?"}</span>
        <div class="segmented" role="group" aria-label="Cooking oil">
          ${[[0, "None"], [5, "A little"], [15, "A lot"]].map(([g, l]) =>
            `<button type="button" data-oil="${g}" aria-pressed="${p.oil === g}">${l}</button>`).join("")}
        </div>
      </div>`}
      ${mealPickerHtml(p.meal)}
      <div class="pi-total" id="pi-total"></div>
      <div class="hint-row">
        <input id="pi-hint" type="text" dir="auto" autocomplete="off" enterkeyhint="go" placeholder="${voice ? "Fix what I heard" : "Wrong? Add a hint"}">
        <button class="button" type="button" id="pi-retry">${voice ? "Redo" : "Retry"}</button>
      </div>
      <p class="footnote secondary">${ACCOUNTS
        ? `The amounts are a guess, so fix what looks off. Tap a name to swap the food.${p.items.some((it) => it.source === "ai") ? " “Estimate” means it isn't in our food list, so its numbers are rougher." : ""}`
        : voice ? "Mine = one of your foods (usual amount unless you said one). DB = food database; AI = estimated, tap the name to swap it."
        : "Grams are a guess: fix them. DB = numbers from a food database; AI = estimated, tap the name to swap it for a real food."}</p>`,
    foot: `<button class="button filled large" type="button" id="pi-log"></button>`,
  });

  const update = () => {
    sheet.querySelectorAll("[data-pi]").forEach((row) => {
      const m = itemMacros(p.items[+row.dataset.pi]);
      row.querySelector(".pi-nums").innerHTML = `<div>${int(m.kcal)}<small> kcal</small></div><div class="res-p">${r0(m.protein)} ${PROTEIN}</div>`;
    });
    const items = all().filter((it) => it.grams > 0);
    const tot = items.reduce((s, it) => { const m = itemMacros(it); s.kcal += m.kcal; s.protein += m.protein; return s; }, { kcal: 0, protein: 0 });
    sheet.querySelector("#pi-total").innerHTML = `Total <strong>${int(tot.kcal)} kcal</strong> · <strong>${r0(tot.protein)} g</strong> protein`;
    const btn = sheet.querySelector("#pi-log");
    btn.textContent = `Log ${items.length} item${items.length === 1 ? "" : "s"}${ACCOUNTS && p.date !== todayIso() ? ` to ${inDay(p.date)}` : ""}`;
    btn.disabled = !items.length;
  };

  const fromFood = (f, grams) => ({ name: f.name, name_he: f.name, matched_name: f.name, matched_name_en: f.name_en, food_id: f.id, grams,
    kcal: f.kcal, protein: f.protein, carbs: f.carbs, fat: f.fat, source: "db" });
  sheet.querySelectorAll("[data-pi]").forEach((row) => {
    const it = p.items[+row.dataset.pi];
    wireStepper(row.querySelector(".stepper"), (g) => { it.grams = g; update(); });
  });
  sheet.querySelectorAll("[data-remove]").forEach((b) => {
    b.onclick = () => { p.items.splice(+b.dataset.remove, 1); openReview(); };
  });
  sheet.querySelectorAll("[data-swap]").forEach((b) => {
    b.onclick = () => {
      const i = +b.dataset.swap;
      const it = p.items[i];
      openSearch({
        initial: ACCOUNTS && !readsHebrew() ? it.name || it.name_he : it.name_he || it.name,
        onBack: openReview,
        onPick: (f) => {
          p.items[i] = fromFood(f, it.grams);
          openReview();
        },
      });
    };
  });
  const more = sheet.querySelector("#pi-add");
  if (more) more.onclick = () => openSearch({
    title: "Add a food",
    onBack: openReview,
    onPick: (f) => { p.items.push(fromFood(f, f.serving_g || f.units?.[0]?.grams || 100)); openReview(); },
  });
  const rephoto = sheet.querySelector("#pi-photo");
  if (rephoto) rephoto.onclick = () => $("photo-input").click();
  sheet.querySelectorAll("[data-oil]").forEach((b) => {
    b.onclick = () => {
      p.oil = Number(b.dataset.oil);
      sheet.querySelectorAll("[data-oil]").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
      update();
    };
  });
  const here = sheet.querySelector("#pi-here");
  if (here) here.onclick = () => { p.date = state.date; openReview(); };
  wireMealPicker(sheet, (m) => { p.meal = m; });
  const hint = sheet.querySelector("#pi-hint");
  hint.value = (voice ? p.transcript : p.hint) || "";
  hint.addEventListener("input", () => { p.hint = hint.value.trim(); });
  const retry = () => {
    if (!voice) return analyzePhoto(p.blob);
    const text = hint.value.trim();
    if (text) sendVoice({ text });
  };
  sheet.querySelector("#pi-retry").onclick = retry;
  hint.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); hint.blur(); retry(); } });
  sheet.querySelector("#pi-log").onclick = (e) => busy(e.currentTarget, async () => {
    const items = all().filter((it) => it.grams > 0);
    const source = voice ? "voice" : "photo";
    const entries = items.map((it) => it.food_id
      ? { food_id: it.food_id, grams: it.grams, source, ...(ACCOUNTS ? { name: itemName(it) } : {}) }
      : { name: it.matched_name || it.name, grams: it.grams, ...itemMacros(it), source });
    await logEntries(entries, `Logged ${entries.length} item${entries.length === 1 ? "" : "s"}${voice ? "" : " from your photo"}`,
      p.meal, p.date);
    if (review === p) review = null;
    closeSheet(sheet);
  }).catch(() => {});
  update();
  sheet.querySelector(".fs-body").scrollTop = scrolled;
}

// --- voice: say what you ate ---------------------------------------------------------------------
// Records with MediaRecorder (iPhone: AAC in .m4a; Chrome: WebM/Opus) and sends the audio to the
// server, which hands it to Gemini together with my foods (app/food_ai.py parse_spoken_meal).
// No browser speech-to-text: it's flaky in home-screen apps on iOS and bad at Hebrew/English mixed.
// Typing works too, and so does the keyboard's own dictation mic in the text box.

const MAX_RECORD_S = 60;
let micStart = 0; // counts attempts to start the mic; stopRecording() cancels one still waiting
let rec = null;   // {stream, recorder, chunks, started, timer, send} while recording

function openVoice({ autoStart = true, text = "", error = "" } = {}) {
  // The first time, show the sheet before the phone asks about the microphone: typing works too.
  const known = remembered("mic-used");
  if (ACCOUNTS && !known) autoStart = false;
  const sheet = openSheet({
    title: ACCOUNTS ? "What did you eat?" : "Say what you ate",
    onDismiss: () => stopRecording(false),
    body: `
      <div class="voice">
        <button class="mic" type="button" id="v-mic" aria-label="Record">${icon("f-mic", 34)}</button>
        <div class="v-status" id="v-status">${error ? esc(error) : ACCOUNTS ? "Tap the mic and talk, or type below" : "Tap the mic and talk"}</div>
        ${ACCOUNTS ? `<p class="footnote secondary">Like “two eggs and half a pita with hummus”. You can check it before it's saved.${known ? "" : " Google's AI works out the food from your words."}</p>`
          : `<p class="footnote secondary">Like “two eggs, my usual oats and a pita with hummus”. Amounts help: “150 g chicken”, “half a pita”.</p>`}
      </div>
      <div class="hint-row">
        <input id="v-text" type="text" dir="auto" autocomplete="off" enterkeyhint="go" placeholder="Or type it">
        <button class="button" type="button" id="v-go">Go</button>
      </div>`,
  });
  const mic = sheet.querySelector("#v-mic");
  const input = sheet.querySelector("#v-text");
  input.value = text;
  mic.onclick = () => (rec ? stopRecording(true) : startRecording(sheet));
  const go = () => { const t = input.value.trim(); if (t) { stopRecording(false); sendVoice({ text: t }); } else input.focus(); };
  sheet.querySelector("#v-go").onclick = go;
  input.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); go(); } });
  input.addEventListener("focus", () => stopRecording(false));   // typing instead: drop the recording
  if (autoStart) startRecording(sheet);                          // still inside the tap: iOS allows the mic
}

function setMicState(sheet, recording, status) {
  sheet.querySelector("#v-mic")?.classList.toggle("on", recording);
  sheet.querySelector("#v-mic")?.setAttribute("aria-label", recording ? "Stop and send" : "Record");
  const el = sheet.querySelector("#v-status");
  if (el && status != null) el.textContent = status;
}

async function startRecording(sheet) {
  if (rec) return;
  const mine = ++micStart;
  if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
    setMicState(sheet, false, "Recording doesn't work here. Type it, or use the keyboard's mic.");
    return;
  }
  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  } catch (err) {
    setMicState(sheet, false, err?.name === "NotAllowedError"
      ? "Mic access is off. Allow it in Settings, or type instead."
      : "Couldn't start the mic. Type it instead.");
    return;
  }
  remember("mic-used");
  if (mine !== micStart || current?.sheet !== sheet) { stream.getTracks().forEach((t) => t.stop()); return; }   // closed meanwhile
  const type = ["audio/mp4", "audio/webm;codecs=opus", "audio/webm"].find((t) => MediaRecorder.isTypeSupported?.(t));
  const recorder = new MediaRecorder(stream, type ? { mimeType: type } : undefined);
  const r = { stream, recorder, chunks: [], started: Date.now(), send: false, timer: null };
  rec = r;
  recorder.ondataavailable = (e) => { if (e.data.size) r.chunks.push(e.data); };
  recorder.onstop = () => {
    clearInterval(r.timer);
    stream.getTracks().forEach((t) => t.stop());       // mic indicator off right away
    if (rec === r) rec = null;
    if (!r.send) return;
    const blob = new Blob(r.chunks, { type: (recorder.mimeType || type || "audio/mp4").split(";")[0] });
    if (Date.now() - r.started < 800 || blob.size < 500) {
      setMicState(sheet, false, "That was too short. Tap the mic and say what you ate.");
      return;
    }
    sendVoice({ audio: blob });
  };
  recorder.start();
  setMicState(sheet, true, "Listening… tap to finish");
  r.timer = setInterval(() => {
    const s = Math.floor((Date.now() - r.started) / 1000);
    setMicState(sheet, true, `Listening… 0:${String(s).padStart(2, "0")} · tap to finish`);
    if (s >= MAX_RECORD_S) stopRecording(true);
  }, 250);
}

function stopRecording(send) {
  micStart++;                                    // the permission question may still be open
  if (!rec) return;
  rec.send = send;
  if (rec.recorder.state !== "inactive") rec.recorder.stop();
  else { rec.stream.getTracks().forEach((t) => t.stop()); rec = null; }
}

async function sendVoice({ audio = null, text = "" }) {
  const before = review?.kind === "voice" ? review : null;     // Redo keeps the meal you picked
  const loading = openLoading("Voice", "Working out what you ate…");
  try {
    const r = await call("/api/food/voice", audio
      ? { method: "POST", headers: { "Content-Type": audio.type || "audio/mp4" }, body: audio }
      : postJson({ text }));
    if (gone(loading)) return;
    noticeHebrew(r.transcript || text);
    review = {
      kind: "voice", transcript: r.transcript || text, oil: 0, hint: "", date: state.date,
      meal: before?.meal || r.meal || mealNow(),
      items: (r.items || []).map((it) => ({ ...it, grams: r0(it.grams) || 100 })),
    };
    openReview();
  } catch (err) {
    if (gone(loading)) return;
    // Nothing is lost: a recording can be sent again, typed text goes back into the box.
    if (audio) openFailed("Voice", err, () => sendVoice({ audio }));
    else openVoice({ autoStart: false, text, error: err.message });
  }
}

// It didn't work: say why, offer the same thing again, or the check-and-fix sheet.
function openFailed(title, err, again) {
  const sheet = openSheet({
    title,
    body: `<p>${esc(err.message)}</p>`,
    foot: `<div class="foot-row"><button class="button large" type="button" id="ff-check">What's wrong?</button>
      <button class="button filled large" type="button" id="ff-again">Try again</button></div>`,
  });
  sheet.querySelector("#ff-check").onclick = openHealth;
  sheet.querySelector("#ff-again").onclick = again;
}

// --- barcode -----------------------------------------------------------------------------------

function startScan() {
  if (window.Scanner && typeof window.Scanner.open === "function") {
    try {
      // onCancel: "closed" = you tapped ✕ (do nothing); "no-camera" = scanning can't work
      // here (denied, unsupported…), so offer typing the digits or a photo instead.
      window.Scanner.open({
        onCode: (code) => lookupBarcode(code),
        onCancel: (why) => { if (why?.reason === "no-camera") openBarcodeFallback(); },
      });
      return;
    } catch { /* camera unavailable: fall through to the manual options */ }
  }
  openBarcodeFallback();
}

// When live scanning doesn't work: type the digits, or photograph the barcode.
function openBarcodeFallback({ typed = "", error = "" } = {}) {
  const sheet = openSheet({
    title: "Barcode",
    body: `
      <div class="search-field">${icon("f-barcode", 17)}
        <input id="b-code" type="text" inputmode="numeric" pattern="[0-9]*" autocomplete="off" placeholder="Type the digits under the barcode" aria-label="Barcode"></div>
      ${error ? `<p class="footnote negative" role="alert">${esc(error)}</p>` : ""}
      <button class="button large" type="button" id="b-photo">${icon("f-camera", 18)} Photo of the barcode</button>`,
    foot: `<button class="button filled large" type="button" id="b-go" disabled>Look up</button>`,
  });
  const code = sheet.querySelector("#b-code"), go = sheet.querySelector("#b-go");
  code.addEventListener("input", () => { code.value = code.value.replace(/\D/g, ""); go.disabled = code.value.length < 8; });
  if (typed) { code.value = typed; go.disabled = typed.length < 8; }
  code.addEventListener("keydown", (e) => { if (e.key === "Enter" && !go.disabled) go.click(); });
  go.onclick = () => lookupBarcode(code.value);
  sheet.querySelector("#b-photo").onclick = () => pickImage(async (file) => {
    const loading = openLoading("Barcode", "Reading the barcode…");
    try {
      const r = await postImage("/api/food/barcode-photo", await resizeImage(file));
      if (gone(loading)) return;
      lookupBarcode(r.code);
    } catch (err) {
      if (gone(loading)) return;
      openBarcodeFallback();
      say(err.message, "bad");
    }
  });
  focusSoon(code);
}

async function lookupBarcode(code) {
  code = String(code || "").replace(/\D/g, "");
  if (!code) return;
  const loading = openLoading("Barcode", `Looking up ${code}…`);
  try {
    // My foods first (server). Then Open Food Facts straight from the phone: the server is
    // IPv6-only and OFF has no IPv6 address, but OFF lets browsers call it (CORS).
    let r = await call(`/api/food/barcode/${code}?off=false`);
    if (!r.found) {
      const product = await offProduct(code);
      if (gone(loading)) return;
      if (product === undefined) {
        say(ACCOUNTS ? "Couldn't look that product up right now. Read the label instead." : "Couldn't reach Open Food Facts. Read the label instead.", "bad");
        openNotFound(code);
        return;
      }
      r = await call(`/api/food/barcode/${code}/off`, postJson(product));
    }
    if (gone(loading)) return;
    if (r.found) openGrams({ food: r.food, source: "barcode", from: r.from });
    else openNotFound(code);
  } catch (err) {
    if (gone(loading)) return;
    if (ACCOUNTS && err.kind === "refused") openBarcodeFallback({ typed: code, error: "That number isn't a full barcode. Check it for a missing or swapped digit." });
    else if (err.kind === "refused") { closeSheet(); say(err.message, "bad"); }   // not a real barcode
    else openFailed("Barcode", err, () => lookupBarcode(code));
  }
}

// OFF's product for a barcode: the product, null when OFF doesn't know it, undefined when unreachable.
async function offProduct(code) {
  const url = `https://world.openfoodfacts.org/api/v2/product/${code}.json`
    + "?fields=product_name,product_name_he,brands,nutriments,serving_quantity";
  try {
    const res = await fetch(url, { signal: AbortSignal.timeout(10000) });
    if (res.status === 404) return null;
    if (!res.ok) return undefined;
    const body = await res.json();
    return body.product || null;
  } catch {
    return undefined;
  }
}

// Not in any database: read the nutrition label, you check it and name it, saved for next time.
function openNotFound(code) {
  const sheet = openSheet({
    title: "New product",
    body: `
      <p class="secondary">${ACCOUNTS ? "We don't know this product yet. Add it once, and next time a scan is enough." : `Barcode <strong>${esc(code)}</strong> isn't in any database yet. Add it once; next scan it's instant.`}</p>
      <button class="button filled large" type="button" id="nf-photo">${icon("f-camera", 18)} Photo of the nutrition label</button>
      <button class="button large" type="button" id="nf-type">Type the values instead</button>
      ${ACCOUNTS ? `<button class="copy-link nf-search" type="button" id="nf-search">Or search for something similar</button>` : ""}`,
  });
  sheet.querySelector("#nf-search")?.addEventListener("click", () => openSearch());
  sheet.querySelector("#nf-photo").onclick = () => pickImage(async (file) => {
    const loading = openLoading("New product", "Reading the label…");
    try {
      const label = await postImage("/api/food/label", await resizeImage(file));
      if (gone(loading)) return;
      openNewFood({ barcode: code, label });
    } catch (err) {
      if (gone(loading)) return;
      say(err.message, "bad");
      openNewFood({ barcode: code });
    }
  });
  sheet.querySelector("#nf-type").onclick = () => openNewFood({ barcode: code });
}

// The new-food form: per-100 g values (prefilled from a label photo), plus a name you must type.
function openNewFood({ barcode = null, label = null, prefill = {} } = {}) {
  const v = { ...prefill, ...(label || {}) };
  const lowConfidence = label && label.confidence != null && (label.confidence === "low" || Number(label.confidence) < 0.6);
  const field = (id, text, value) =>
    `<label class="form-row"><span>${text}</span><input id="${id}" type="text" inputmode="decimal" autocomplete="off" placeholder="0" value="${value != null ? attr(Math.round(value * 10) / 10) : ""}"></label>`;
  const sheet = openSheet({
    title: "New food",
    wide: true,
    guard: true,
    body: `
      ${label ? `<p class="footnote ${lowConfidence ? "warn-text" : "secondary"}">${lowConfidence
        ? "The label was hard to read. Check every number."
        : "Read from the label. Check the numbers, then name it."}</p>` : ""}
      <div class="form-card">
        <label class="form-row name-row"><span>Name</span><input id="n-name" type="text" dir="auto" autocomplete="off" placeholder="Required" required></label>
        <label class="form-row"><span>Brand</span><input id="n-brand" type="text" dir="auto" autocomplete="off" placeholder="Optional"></label>
      </div>
      <h3 class="form-label">Per 100 g</h3>
      <div class="form-card">
        ${field("n-kcal", "kcal", v.kcal)}
        ${field("n-protein", "Protein (g)", v.protein)}
        ${field("n-carbs", "Carbs (g)", v.carbs)}
        ${field("n-fat", "Fat (g)", v.fat)}
      </div>
      <div class="form-card">${ACCOUNTS ? field("n-serving", "Serving (g)", v.serving_g).replace('placeholder="0"', 'placeholder="Optional"') : field("n-serving", "Serving (g)", v.serving_g)}</div>
      ${barcode ? `<p class="footnote secondary">Barcode ${esc(barcode)}</p>` : ""}`,
    foot: `<button class="button filled large" type="button" id="n-save" disabled>Save &amp; continue</button>`,
  });
  const name = sheet.querySelector("#n-name"), save = sheet.querySelector("#n-save");
  name.value = v.name_guess || v.name || "";
  const val = (id) => num(sheet.querySelector(`#${id}`).value);
  const check = () => { save.disabled = !name.value.trim() || val("n-kcal") == null; };
  sheet.querySelectorAll("input").forEach((i) => i.addEventListener("input", check));
  check();
  save.onclick = () => busy(save, async () => {
    const body = {
      name: name.value.trim(), brand: sheet.querySelector("#n-brand").value.trim() || null, barcode,
      kcal: val("n-kcal") ?? 0, protein: val("n-protein") ?? 0, carbs: val("n-carbs") ?? 0, fat: val("n-fat") ?? 0,
      serving_g: val("n-serving"), source: label ? "label" : "custom",
    };
    const food = await createFood(body);
    const amount = () => openGrams({ food, source: label ? "label" : "search",
      onBack: ACCOUNTS ? () => say(`Saved ${iso(shorten(food.name))}, but not logged yet`, "", { label: "Log it", run: amount }) : null });
    if (!gone(sheet)) amount();
  }).catch((err) => say(err.message, "bad"));
  focusSoon(name, true);   // the name is the one thing the label can't tell us: confirm it
}

// POST /api/food/foods, but a 409 (barcode already saved) just hands back that food.
async function createFood(body) {
  try {
    return await call("/api/food/foods", postJson(body));
  } catch (err) {
    if (err.data?.food) return err.data.food;
    throw err;
  }
}

// --- copy from another day -------------------------------------------------------------------

const copyCache = {};   // date → day, so hopping between chips is instant

function openCopy(fromDate = null, picked = new Set()) {
  const to = state.date;
  const chips = Array.from({ length: 7 }, (_, i) => addDays(to, -(i + 1)));
  const label = (iso) => iso === addDays(todayIso(), -1) ? "Yesterday" : niceDate(iso, { weekday: "short", day: "numeric" });
  const toName = ACCOUNTS ? inDay(to) : to === todayIso() ? "today" : niceDate(to, { weekday: "short", day: "numeric", month: "short" });
  const logged = (d) => state.history?.days.find((x) => x.date === d)?.entries;      // undefined = don't know
  // Start on the latest day that has food, not on an empty yesterday.
  fromDate ||= (ACCOUNTS && chips.find((d) => logged(d) > 0)) || chips[0];
  const sheet = openSheet({
    title: "Copy from",
    wide: true,
    body: `
      <div class="day-chips">${chips.map((d) =>
        `<button class="uchip${ACCOUNTS && logged(d) === 0 ? " none" : ""}" type="button" data-from="${d}" aria-pressed="${d === fromDate}">${esc(label(d))}</button>`).join("")}</div>
      <div id="c-list"><div class="working"><div class="spinner"></div><div>Loading…</div></div></div>`,
    foot: `<button class="button filled large" type="button" id="c-go" disabled>Copy</button>`,
  });
  const go = sheet.querySelector("#c-go");
  const updateBtn = () => {
    go.disabled = !picked.size;
    go.textContent = picked.size ? `Copy ${picked.size} to ${toName}` : "Pick what to copy";
  };
  updateBtn();
  sheet.querySelector('.day-chips [aria-pressed="true"]')?.scrollIntoView({ inline: "center", block: "nearest" });
  sheet.querySelectorAll("[data-from]").forEach((b) => { b.onclick = () => openCopy(b.dataset.from, ACCOUNTS ? picked : undefined); });

  const draw = (day) => {
    const list = sheet.querySelector("#c-list");
    if (!day.entries.length) { list.innerHTML = `<p class="results-hint footnote secondary">${ACCOUNTS && !chips.some((d) => logged(d) > 0) ? "Nothing to copy yet. Once you've logged a day, you can repeat its meals from here." : "Nothing logged that day."}</p>`; return; }
    list.innerHTML = MEALS.filter((m) => day.entries.some((e) => e.meal === m)).map((m) => {
      const es = day.entries.filter((e) => e.meal === m);
      return `<div class="copy-meal">
        <div class="section-header"><span>${MEAL_LABEL[m]}</span><button class="copy-link" type="button" data-all="${m}">Select all</button></div>
        <div class="card">${es.map((e) => `
          <label class="row copy-row">
            <input type="checkbox" class="check" data-id="${e.id}"${picked.has(e.id) ? " checked" : ""}>${foodIcon(e.name)}
            <div class="fe-main"><div class="fe-name" dir="auto">${esc(e.name)}</div>
              <div class="fe-sub">${e.grams != null ? `${r0(e.grams)} g` : "Quick add"}</div></div>
            <div class="fe-nums"><div class="fe-kcal">${int(e.kcal)}<small> kcal</small></div><div class="fe-p">${r0(e.protein)} g protein</div></div>
          </label>`).join("")}</div></div>`;
    }).join("");
    list.querySelectorAll("[data-id]").forEach((c) => {
      c.onchange = () => { c.checked ? picked.add(+c.dataset.id) : picked.delete(+c.dataset.id); updateBtn(); };
    });
    list.querySelectorAll("[data-all]").forEach((b) => {
      b.onclick = () => {
        const boxes = [...b.closest(".copy-meal").querySelectorAll("[data-id]")];
        const on = !boxes.every((c) => c.checked);   // all ticked already → untick all
        boxes.forEach((c) => { c.checked = on; on ? picked.add(+c.dataset.id) : picked.delete(+c.dataset.id); });
        updateBtn();
      };
    });
  };

  if (copyCache[fromDate]) draw(copyCache[fromDate]);
  else call(`/api/food/day?date=${fromDate}`).then((day) => {
    copyCache[fromDate] = day;
    if (current?.sheet === sheet) draw(day);
  }).catch((err) => {
    sheet.querySelector("#c-list").innerHTML = `<p class="results-hint footnote negative">${esc(err.message)}</p><button class="button" type="button" data-retry>Try again</button>`;
    sheet.querySelector("[data-retry]").onclick = () => openCopy(fromDate, picked);
  });

  go.onclick = () => busy(go, async () => {
      const r = await call("/api/food/copy", postJson({ entry_ids: [...picked], to_date: to }));
      render(r.day);
      closeSheet(sheet);
      haptic("success");
      const ids = (r.created || []).map((c) => c.id);
      undoToast(`Copied ${ids.length} item${ids.length === 1 ? "" : "s"}${ACCOUNTS ? ` to ${inDay(to)}` : ""}`, () => deleteEntries(ids),
        to === todayIso() ? { run: () => showEntries(to, ids) } : { label: "Back to today", run: () => goTo(todayIso()) });
  }, "Copying…").catch((err) => say(err.message, "bad"));
}

// --- last 7 days chart --------------------------------------------------------------------------
// Plain HTML bars (no chart library needed for 7 bars): kcal on top with the target as a
// dashed line, protein underneath. Tap a day to open it.

// Keep the chart in step with edits on the shown day without refetching the history.
function patchHistory(day) {
  if (!state.history?.days) return;
  const t = day.totals || {};
  const row = state.history.days.find((d) => d.date === day.date);
  const fresh = { date: day.date, kcal: t.kcal || 0, protein: t.protein || 0, entries: (day.entries || []).length };
  if (row) Object.assign(row, fresh);
  else if (day.date >= addDays(todayIso(), -6)) state.history.days.push(fresh);
}

function renderChart() {
  const box = $("week-chart");
  if (!state.history) {                          // still loading: leave the grey placeholder
    if (state.historyFailed) box.innerHTML = `<p class="footnote secondary" style="padding: 16px 20px 0">Couldn't load the last 7 days.</p><button class="button" type="button" style="margin: 8px 20px 16px">Try again</button>`;
    const again = box.querySelector("button");
    if (again) again.onclick = loadHistory;
    return;
  }
  const targets = { ...DEFAULT_TARGETS, ...(state.history.targets || state.day?.targets || {}) };
  const byDate = Object.fromEntries((state.history.days || []).map((d) => [d.date, d]));
  const t = todayIso();
  const days = Array.from({ length: 7 }, (_, i) => {
    const date = addDays(t, i - 6);
    return { date, kcal: 0, protein: 0, entries: 0, ...(byDate[date] || {}) };
  });
  // Averages: logged days only, today left out (a half-eaten day would drag them down).
  const done = days.filter((d) => d.date !== t && d.entries > 0);
  const avg = (k) => (done.length ? done.reduce((s, d) => s + d[k], 0) / done.length : null);
  // One day of food has no average and no week yet: show this once there's a second one.
  if (ACCOUNTS) $("week-section").hidden = !done.length;
  const aK = avg("kcal"), aP = avg("protein");
  const maxK = Math.max(targets.kcal * 1.15, ...days.map((d) => d.kcal));
  const maxP = Math.max(targets.protein * 1.15, ...days.map((d) => d.protein));
  const h = (v, max) => `${Math.min(100, (v / max) * 100)}%`;
  box.innerHTML = `
    <div class="stats">
      <div><div class="v">${aK == null ? "–" : int(aK)}</div><div class="k">avg kcal</div></div>
      <div><div class="v">${aP == null ? "–" : `${r0(aP)} g`}</div><div class="k">avg protein</div></div>
      <div><div class="v">${done.length}/6</div><div class="k">days logged</div></div>
    </div>
    <div class="wk">
      <div class="wk-plot kcal">
        <div class="wk-target" style="bottom: ${h(targets.kcal, maxK)}"><span>${int(targets.kcal)}</span></div>
        ${days.map((d) => `<button type="button" class="wk-col ${d.date === state.date ? "on" : ""}" data-go="${d.date}" aria-label="${attr(niceDate(d.date))}: ${int(d.kcal)} kcal, ${r0(d.protein)} g protein">
          <span class="wk-bar ${d.kcal >= targets.kcal ? "hit" : ""}" style="height: ${h(d.kcal, maxK)}"></span></button>`).join("")}
      </div>
      <div class="wk-plot protein">
        <div class="wk-target" style="bottom: ${h(targets.protein, maxP)}"><span>${r0(targets.protein)} g</span></div>
        ${days.map((d) => `<button type="button" class="wk-col ${d.date === state.date ? "on" : ""}" data-go="${d.date}" tabindex="-1" aria-hidden="true">
          <span class="wk-bar ${d.protein >= targets.protein ? "hit" : ""}" style="height: ${h(d.protein, maxP)}"></span></button>`).join("")}
      </div>
      <div class="wk-days">${days.map((d) => `<span class="${d.date === state.date ? "on" : ""}">${esc(niceDate(d.date, { weekday: "narrow" }))}</span>`).join("")}</div>
      <div class="wk-legend"><span><i class="k"></i>kcal</span><span><i class="p"></i>protein</span></div>
    </div>`;
  box.querySelectorAll("[data-go]").forEach((b) => { b.onclick = () => { goTo(b.dataset.go); window.scrollTo({ top: 0, behavior: "smooth" }); }; });
}

// --- start ------------------------------------------------------------------------------------

const ACTIONS = {
  voice: () => { review = null; openVoice(); },
  photo: () => $("photo-input").click(),     // iOS asks: Photo Library / Take Photo / Choose File
  scan: startScan,
  search: () => openSearch(),
  copy: () => openCopy(),
  quick: () => openQuickAdd(),
};

function drawActions() {
  const actions = [
    ["voice", "f-mic", "Voice"], ["photo", "f-camera", "Photo"], ["scan", "f-barcode", ACCOUNTS ? "Barcode" : "Scan"], ["search", "f-search", "Search"],
    ["copy", "f-copy", "Copy"], ["quick", "f-plus", ACCOUNTS ? "Calories" : "Quick"],
  ];
  $("actions").innerHTML = actions.map(([key, ic, label]) =>
    `<button class="action" type="button" data-action="${key}"><span class="action-icon">${icon(ic, 24)}</span><span>${label}</span></button>`).join("");
  $("actions").querySelectorAll("[data-action]").forEach((b) => { b.onclick = ACTIONS[b.dataset.action]; });
  $("photo-input").addEventListener("change", (e) => {
    const f = e.target.files[0];
    e.target.value = "";                     // so the same photo can be picked twice
    if (f) { review = null; analyzePhoto(f); }
  });
}

$("prev-day").innerHTML = icon("left", 18);
$("next-day").innerHTML = icon("right", 18);
$("prev-day").onclick = () => goTo(addDays(state.date, -1));
$("next-day").onclick = () => goTo(addDays(state.date, 1));
$("to-today").onclick = () => goTo(todayIso());
// Swipe the meals sideways to change day (not while picking foods: you'd lose the selection).
onSwipe($("meals"), (dir) => goTo(addDays(state.date, dir)), (dir) => !state.picked && (dir < 0 || state.date < todayIso()));
if (typeof tabbar === "function") tabbar("food");
drawActions();
$("food-trouble").onclick = openHealth;
$("food-check").onclick = openHealth;
// "+ Food" on Today links here with ?add=1: point at the ways to add (pulse the action row).
if (new URLSearchParams(location.search).has("add")) {
  history.replaceState(null, "", "/food");   // a reload shouldn't pulse again
  setTimeout(() => $("actions").classList.add("pulse"), 450);
}
loadDay();
loadHistory();

// Back to the app after midnight (or hours later): if you were on "today", follow the new today.
let lastToday = todayIso();
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState !== "visible") return;
  if (state.date === lastToday && todayIso() !== lastToday) state.date = todayIso();
  lastToday = todayIso();
  for (const k of Object.keys(copyCache)) delete copyCache[k];
  loadDay();
  loadHistory();
});
