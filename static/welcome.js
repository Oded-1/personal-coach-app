// The first visit: a short intro, a few questions, connect a watch, first plan.
// Answers are saved on the server after every screen, so you can stop and go on later.
// /welcome?edit=1 (from Settings) goes through the questions again with your answers filled in.

let info = null;                 // GET /api/setup
let a = {};                      // the answers so far
let at = 0;                      // the screen we're on
const editing = new URLSearchParams(location.search).has("edit");

// --- building blocks ----------------------------------------------------------------------------------

const h1 = (title, sub = "") => `<h1 class="flow-title">${title}</h1>${sub ? `<p class="flow-sub">${sub}</p>` : ""}`;

// Big buttons to pick one from. options: [[value, title, small line]]
function choices(key, options, { many = false } = {}) {
  const on = (v) => (many ? (a[key] || []).includes(v) : a[key] === v);
  return `<div class="choices" data-key="${key}"${many ? " data-many" : ""} role="group">${options.map(([v, title, sub]) =>
    `<button type="button" class="choice" data-value="${attr(String(v))}" aria-pressed="${on(v)}"><span><strong>${esc(title)}</strong>${sub ? `<small>${esc(sub)}</small>` : ""}</span><i>${icon("check", 16)}</i></button>`).join("")}</div>`;
}
const pills = (key, options) => `<div class="pick" data-key="${key}" role="group">${options.map(([v, title]) =>
  `<button type="button" data-value="${attr(String(v))}" aria-pressed="${String(a[key]) === String(v)}">${esc(title)}</button>`).join("")}</div>`;
const field = (key, label, extra) => `<label class="flow-field"><span>${label}</span><input data-in="${key}" value="${attr(String(a[key] ?? ""))}" ${extra}></label>`;
const area = (key, label, placeholder, max) => `<label class="flow-field"><span>${label}</span><textarea data-in="${key}" rows="2" maxlength="${max}" placeholder="${attr(placeholder)}">${esc(a[key] || "")}</textarea></label>`;
const point = (emoji, title, text) => `<li><span class="pt">${emoji}</span><div><strong>${title}</strong><p>${text}</p></div></li>`;

// --- the screens -----------------------------------------------------------------------------------------
// draw() gives the HTML, check() a problem to show or nothing, next is the button's text.

const INTRO = [
  { next: "How does it work?", draw: () => h1(`Hi ${esc(info.name)} 👋`, "This is your own training coach. It writes a plan that fits you, and changes it as you go.") +
    `<ul class="points">${point("🏋️", "A plan made for you", "Your goal, your days, your equipment, and what you'd rather not do.")}
      ${point("🥗", "Food without the fuss", "Take a photo or just say what you ate. It works out calories and protein.")}
      ${point("⌚", "Your watch helps", "Sleep, heart rate and runs come in by themselves. No watch? Works too.")}</ul>` },
  { next: "And the coach?", draw: () => h1("A normal day", "A few minutes in total.") +
    `<ul class="points">${point("☀️", "Morning", "Open <strong>Today</strong>: your workout, and whether to go easy after a bad night.")}
      ${point("💪", "Training", "Tap <strong>Track workout</strong> and tick off your sets. Machine taken? Swap it in two taps.")}
      ${point("🍽️", "Eating", "Tap <strong>+ Food</strong>. Only if you want to track food.")}
      ${point("📅", "Saturday", "Tap <strong>weekly review</strong>: how it went, and next week's plan.")}</ul>` },
  { next: "Sounds good", draw: () => h1("About your coach", "It's an AI, and it knows your plan, your workouts and your goals.") +
    `<ul class="points">${point("💬", "Ask it anything", "“My knee hurts, what now?” “I only have 20 minutes today.”")}
      ${point("✅", "You decide", "It suggests, you tap Apply. Nothing in your plan changes without you.")}
      ${point("🩺", "It's not a doctor", "It can be wrong. Pain, dizziness or anything that worries you: stop, and ask a real one.")}</ul>` },
  { next: "Let's set it up", draw: () => h1("Your data", "It's personal, so here's exactly who can see what.") +
    `<ul class="points">${point("🔒", "Your own locked space", "Your data is kept apart from everyone else's. Other people who use the app can't see it.")}
      ${point("👤", `${esc(info.owner_name)} runs the server`, "The app only shows them that you have an account and what your AI costs. But whoever runs a server could technically open what's on it.")}
      ${point("✨", "Google's AI", `Food photos, what you say, and what the coach needs to know go to Google's AI when you use them. It's already set up, nothing for you to do. ${info.ai_paid
        ? "It's the paid version, which Google doesn't use to train its AI."
        : "<strong>This test version uses Google's free AI: people at Google may read what's sent and use it to improve their products.</strong> Don't write anything private yet."}`)}</ul>` },
];

const thisYear = new Date().getFullYear();
const QUESTIONS = [
  { draw: () => h1("About you", "For your plan and your calories.") +
      `<div class="flow-card">${field("birth_date", "Date of birth", `type="date" min="1930-01-01" max="${thisYear - 18}-12-31"`)}
        <div class="flow-two">${field("height_cm", "Height (cm)", 'type="number" inputmode="numeric" min="120" max="230" placeholder="165"')}
        ${field("weight_kg", "Weight (kg)", 'type="number" inputmode="decimal" step="0.1" min="30" max="250" placeholder="65"')}</div></div>
      <h2 class="flow-h">Sex <small>only for the calorie formula</small></h2>${pills("sex", [["female", "Female"], ["male", "Male"], ["", "Skip"]])}
      <h2 class="flow-h">How much do you move besides training?</h2>${choices("activity", [["sitting", "Mostly sitting", "Desk, car, sofa"], ["standing", "On my feet a lot", "Teacher, shop, small kids"], ["physical", "Physical work", "Lifting and walking all day"]])}
      <label class="flow-check"><input type="checkbox" class="toggle" data-in="adult"${a.adult ? " checked" : ""}><span>I'm 18 or older</span></label>`,
    check: () => (!a.birth_date ? "Fill in your date of birth." : !(a.height_cm >= 120 && a.height_cm <= 230) ? "Check your height, in cm."
      : !(a.weight_kg >= 30 && a.weight_kg <= 250) ? "Check your weight, in kg." : !a.activity ? "Pick how much you move." : !a.adult ? "This app is only for people of 18 and older." : "") },
  { draw: () => h1("What do you want most?", "Pick one. You can change it later.") +
      choices("goal_kind", [["health", "Feel fit and healthy", "More energy, stronger, fewer aches"], ["fat_loss", "Lose fat", "Slowly, and keep your muscle"], ["muscle", "Build muscle", "Get visibly bigger"],
        ["strength", "Get stronger", "Lift heavier over time"], ["running", "Run better", "Further or faster"]]) +
      `<div class="flow-card">${area("goal", "In your own words (optional)", "Carry the groceries without back pain, do my first pull-up, look good in summer…", 200)}</div>`,
    check: () => (a.goal_kind ? "" : "Pick one goal.") },
  { draw: () => h1("Your training") +
      `<h2 class="flow-h">How much have you done?</h2>${choices("experience", [["new", "New to it", "Or it's been a long time"], ["some", "Some experience", "I know the basic exercises"], ["experienced", "Experienced", "I've trained steadily for a year or more"]])}
      <h2 class="flow-h">Days a week <small>what you'll really do</small></h2>${pills("days_per_week", [1, 2, 3, 4, 5, 6].map((n) => [n, String(n)]))}
      <h2 class="flow-h">Minutes each time</h2>${pills("session_minutes", [20, 30, 45, 60, 75, 90].map((n) => [n, String(n)]))}
      <h2 class="flow-h">Where?</h2>${choices("equipment", [["gym", "At a gym", "Machines, cables, weights"], ["home", "At home with some equipment", "Dumbbells, a band…"], ["none", "Anywhere, no equipment", "Just me"]])}
      <h2 class="flow-h">Always a rest day on</h2>${pills("rest_day", ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"].map((d) => [d, d.slice(0, 3)]))}
      <div class="flow-card">${area("equipment_notes", "Anything about your equipment? (optional)", "Two 5 kg dumbbells and a mat. Or: my gym has no leg press.", 300)}
      ${area("likes", "What do you like doing? (optional)", "Walking, pilates, the rowing machine…", 300)}${area("dislikes", "What would you rather not do? (optional)", "Running, burpees…", 300)}</div>`,
    check: () => (!a.experience ? "Pick how much you've trained." : !a.days_per_week ? "Pick how many days a week." : !a.session_minutes ? "Pick how many minutes." : !a.equipment ? "Pick where you'll train." : "") },
  { draw: () => h1("Your body", "So your plan is safe for you.") +
      `<div class="flow-card">${area("limits", "Any pain, injuries or things you can't do?", "My right knee hurts on stairs. Bad lower back.", 400)}</div>
      <h2 class="flow-h">Does any of this apply to you?</h2>${choices("health", Object.entries(info.health).map(([k, v]) => [k, v]), { many: true })}
      <div id="doctor"${a.health?.length ? "" : " hidden"}><p class="flow-note">Please ask your doctor before you start training. Until then, your coach only plans easy walks.</p>
      <label class="flow-check"><input type="checkbox" class="toggle" data-in="doctor_ok"${a.doctor_ok ? " checked" : ""}><span>My doctor said training is fine</span></label></div>`,
    check: () => "" },
  { draw: () => h1("How should your coach talk?") +
      choices("tone", [["gentle", "Gentle", "“You trained twice this week, lovely. Shall we try three?”"], ["direct", "Direct", "“Two of three workouts done. Get the third in tomorrow.”"], ["strict", "Strict", "“You skipped leg day again. No excuses this week.”"]]),
    check: () => (a.tone ? "" : "Pick one.") },
  { enter: async () => {
      a.track_food ??= true;
      const s = await api("/api/setup/suggest", postJson({ sex: a.sex || null, birth_date: a.birth_date, height_cm: a.height_cm, weight_kg: a.weight_kg,
        goal_kind: a.goal_kind, days_per_week: a.days_per_week, activity: a.activity }));
      const basis = JSON.stringify([a.sex, a.birth_date, a.height_cm, a.weight_kg, a.goal_kind, a.days_per_week, a.activity]);
      if (a.basis !== basis) { a.kcal = s.kcal; a.protein = s.protein; a.basis = basis; }        // your answers changed: a new suggestion
      a.suggested = s;
    },
    draw: () => h1("Food", "Tracking helps most people, but it's up to you.") +
      `<label class="flow-check"><input type="checkbox" class="toggle" data-in="track_food"${a.track_food ? " checked" : ""}><span>Track what I eat</span></label>
      <div id="targets"${a.track_food ? "" : " hidden"}><div class="flow-card"><div class="flow-two">${field("kcal", "Calories a day", 'type="number" inputmode="numeric" min="1200" max="6000" step="50"')}
        ${field("protein", "Protein (g) a day", 'type="number" inputmode="numeric" min="30" max="350" step="5"')}</div></div>
      <p class="flow-note">${esc(a.suggested?.note || "A starting point from your answers. Your coach adjusts it to what your weight really does.")}</p></div>`,
    check: () => (a.track_food && !(a.kcal && a.protein) ? "Fill in both, or switch tracking off." : ""),
    next: "Save", leave: async () => { info.profile = await api("/api/setup/finish", postJson(answers())); info.setup_done = true; } },
];

const AFTER = [
  { next: () => (info.watch.device ? "Next" : "Skip for now"), draw: () => h1("Connect your watch", "So your coach knows how you slept and what you did. You can always do this later in Settings.") +
      `<div class="card flow-card" id="watches"></div>
      <div class="card flow-gap"><div class="row"><span>AI coach</span><span class="value ${info.ai_ready ? "positive" : "negative"}">${info.ai_ready ? "Ready ✓" : "Not ready yet"}</span></div></div>
      <h2 class="flow-h">Do you use the Strong app?</h2>
      <label class="flow-check"><input type="checkbox" class="toggle" data-in="uses_strong"${a.uses_strong ? " checked" : ""}><span>Yes, I log my workouts in Strong</span></label>
      <p class="flow-note">Never heard of it? Leave this off. You track workouts right here.</p>`,
    after: () => drawWatches($("watches"), info.watch, (s) => { info.watch = s; $("next").textContent = "Next"; }),
    check: () => "", leave: () => api("/api/profile", postJson({ uses_strong: !!a.uses_strong })) },
  { next: "Next", draw: () => {
      const ios = /iPhone|iPad/.test(navigator.userAgent), installed = navigator.standalone || matchMedia("(display-mode: standalone)").matches;
      return h1("Put it on your home screen", installed ? "Already done. Nice." : "Then it opens like a normal app.") + (installed ? "" : ios
        ? stepsHtml(["Open this page in <strong>Safari</strong>.", "Tap the <strong>Share</strong> button (a square with an arrow).", "Tap <strong>Add to Home Screen</strong>, then Add.", "Open the app from its new icon."])
        : stepsHtml(["Open the browser's menu (<strong>⋮</strong>).", "Tap <strong>Add to Home screen</strong> or <strong>Install app</strong>.", "Open the app from its new icon."]))
        + `<p class="flow-note">Want a reminder now and then? After that, turn on notifications in Settings. At most one or two a week if you keep up.</p>`;
    }, check: () => "" },
  { plan: true, draw: () => h1("Your first plan", "Your coach writes your first week from everything you just told it. It takes up to a minute.") + `<div id="plan"></div>`,
    after: () => drawPlan() },
];

let screens = [];

// --- moving between them ------------------------------------------------------------------------------------

const answers = () => { const { basis, suggested, at: _, ...rest } = a; return { ...rest, sex: a.sex || null }; };
const saveAnswers = () => api("/api/setup/draft", postJson({ ...a, at }));

async function show(dir = 0) {
  const s = screens[at], box = $("flow");
  if (s.enter) {
    try { await s.enter(); }
    catch (err) { toast(err.message, "bad"); at = Math.max(0, at - 1); if (screens[at] !== s) return show(-1); }
  }
  const next = typeof s.next === "function" ? s.next() : s.next || "Next";
  box.innerHTML = s.draw() + (s.plan ? "" : `<div class="flow-foot"><button class="button filled large" id="next" type="button">${next}</button></div>`);
  $("bar").style.width = `${((at + 1) / screens.length) * 100}%`;
  $("bar").parentElement.setAttribute("aria-valuenow", Math.round(((at + 1) / screens.length) * 100));
  $("back").hidden = at === 0;
  scrollTo(0, 0);
  slideIn(box, dir);
  s.after?.();
  if (!s.plan) $("next").onclick = (e) => busy(e.currentTarget, () => go(1), next).catch((err) => toast(err.message, "bad"));
}

async function go(dir) {
  const s = screens[at];
  if (dir > 0) {
    const problem = s.check?.();
    if (problem) { toast(problem, "bad"); return; }
    await s.leave?.();
    if (editing && at === screens.length - 1) { toast("Saved. Your coach uses it from now on."); setTimeout(() => { location.href = "/settings"; }, 900); return; }
  }
  at = Math.min(screens.length - 1, Math.max(0, at + dir));
  haptic();
  // Saving the draft must never keep you on a screen: the last step sends everything anyway.
  saveAnswers().catch(() => {});
  await show(dir);
}

$("flow").addEventListener("click", (e) => {
  const b = e.target.closest("[data-value]"), group = b?.closest("[data-key]");
  if (!group) return;
  const key = group.dataset.key, v = b.dataset.value;
  haptic();
  if ("many" in group.dataset) {
    const set = new Set(a[key] || []);
    if (!set.delete(v)) set.add(v);
    a[key] = [...set];
    b.setAttribute("aria-pressed", String(set.has(v)));
    if (key === "health") { $("doctor").hidden = !set.size; if (!set.size) a.doctor_ok = false; }
    return;
  }
  a[key] = ["days_per_week", "session_minutes"].includes(key) ? Number(v) : v;
  group.querySelectorAll("[data-value]").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
});
$("flow").addEventListener("input", (e) => {
  const el = e.target.closest("[data-in]");
  if (!el) return;
  a[el.dataset.in] = el.type === "checkbox" ? el.checked : el.type === "number" ? (el.value === "" ? null : Number(el.value)) : el.value;
  if (el.dataset.in === "track_food") $("targets").hidden = !el.checked;
});
$("back").innerHTML = icon("left", 20);
$("back").onclick = () => go(-1);

// --- the first plan --------------------------------------------------------------------------------------------

function planButton(text, error = "") {
  $("plan").innerHTML = `${error ? `<p class="flow-note negative">${esc(error)}</p>` : ""}<button class="button filled large" type="button" id="make">${text}</button>
    <a class="tk-quiet" href="/">Not now, show me the app</a>`;
  $("make").onclick = (e) => busy(e.currentTarget, async () => {
    const { id } = await api("/api/coach/first-plan", { method: "POST" });
    waitForPlan(id);
  }, "Starting…").catch((err) => planButton("Try again", err.message));
}

async function drawPlan() {
  $("plan").innerHTML = '<span class="skeleton"></span>';
  try {
    const run = (await api("/api/coach/runs?limit=10")).find((r) => r.kind === "first");      // came back to this page
    if (run?.status === "running") waitForPlan(run.id);
    else if (run?.status === "done" && run.plan_status === "proposed") previewPlan(run);
    else planButton("Write my first plan");
  } catch { planButton("Write my first plan"); }
}

function waitForPlan(id) {
  $("plan").innerHTML = `<div class="card working"><div class="spinner" aria-hidden="true"></div><div><div style="font-weight: 600">Your coach is writing your week…</div>
    <p class="footnote secondary">Usually 10 to 60 seconds.</p></div></div>`;
  const tick = async () => {
    try {
      const run = await api(`/api/coach/runs/${id}`, { quiet: true });
      if (run.status === "running") { setTimeout(tick, 2000); return; }
      if (run.status === "error") planButton("Try again", run.error);
      else { haptic("success"); previewPlan(run); }
    } catch { setTimeout(tick, 4000); }
  };
  setTimeout(tick, 1500);
}

function previewPlan(run) {
  const warnings = (run.response.warnings || []).map((w) => `<p class="flow-note">⚠ ${esc(w)}</p>`).join("");
  $("plan").innerHTML = `<div class="card padded">${richText(run.response.answer)}</div>${warnings}
    <div class="card flow-gap">${run.plan.days.map((d) => `<details class="fday"><summary><span>${esc(d.weekday)}</span><strong>${esc(d.title)}</strong></summary>${d.lifts.length || d.runs.length ? dayHtml(d) : `<p class="day-note">${esc(d.focus || "Rest")}</p>`}</details>`).join("")}</div>
    <div class="flow-foot"><button class="button filled large" type="button" id="use">Looks good, use it</button>
      <button class="tk-quiet" type="button" id="again">Write a different one</button></div>
    <p class="flow-note">Not sure? Use it. You can ask your coach to change anything later.</p>`;
  $("use").onclick = (e) => busy(e.currentTarget, async () => {
    await api(`/api/coach/runs/${run.id}/apply`, { method: "POST" });
    haptic("success");
    location.href = "/";
  }).catch((err) => toast(err.message, "bad"));
  $("again").onclick = () => planButton("Write a different plan");
}

// --- start-up ---------------------------------------------------------------------------------------------------

async function start() {
  try {
    info = await api("/api/setup");
  } catch (err) {
    $("flow").innerHTML = `${h1("Couldn't load")}<p class="flow-sub">${esc(err.message)}</p><button class="button filled large" type="button" id="retry">Try again</button>`;
    $("retry").onclick = start;
    return;
  }
  a = { rest_day: "Saturday", ...info.draft };
  if (editing && info.setup_done) screens = QUESTIONS;
  else if (info.setup_done) screens = AFTER;                     // the questions are done: watch, home screen, plan
  else { screens = [...INTRO, ...QUESTIONS, ...AFTER]; at = Math.min(a.at || 0, INTRO.length + QUESTIONS.length - 1); }
  if (info.setup_done && !editing && new URLSearchParams(location.search).has("plan")) at = AFTER.length - 1;
  await show();
  watchResult();
}
start();
