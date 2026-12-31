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
const pills = (key, options, { many = false } = {}) => `<div class="pick" data-key="${key}"${many ? " data-many" : ""} role="group">${options.map(([v, title]) =>
  `<button type="button" data-value="${attr(String(v))}" aria-pressed="${many ? (a[key] || []).includes(v) : String(a[key]) === String(v)}">${esc(title)}</button>`).join("")}</div>`;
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
      ${point("🍽️", "Eating", "Tap <strong>+ Food</strong> and take a photo, or just say what you ate.")}
      ${point("📅", "Weekend review", "On Friday or Saturday, tap <strong>weekly review</strong> in the Coach tab. You see how your week went, and your coach plans the next one.")}</ul>` },
  { next: "Sounds good", draw: () => h1("About your coach", "It's an AI, and it knows your plan, your workouts and your goals.") +
    `<ul class="points">${point("💬", "Ask it anything", "“My knee hurts, what now?” “I only have 20 minutes today.”")}
      ${point("✅", "You decide", "It suggests, you tap Apply. Nothing in your plan changes without you.")}
      ${point("🩺", "It's not a doctor", "It can be wrong. Pain, dizziness or anything that worries you: stop, and ask a real one.")}</ul>` },
  { next: "Let's set it up", draw: () => h1("Your data", "It's personal, so here's exactly who can see what.") +
    `<ul class="points">${point("🔒", "Your own locked space", "Your data is kept apart from everyone else's. Other people who use the app can't see it.")}
      ${point("👤", `${esc(info.owner_name)} runs the server`, "The app only shows them that you have an account and what your AI costs. But whoever runs a server could technically open what's on it.")}
      ${point("✨", "Google's AI", `It reads your food photos, voice notes and what your coach needs. ${info.ai_paid
        ? "Google doesn't train its AI on them."
        : "<strong>For now, people at Google may read them too,</strong> so skip anything private."}`)}</ul>` },
];

// Whole years, counted like the server does (profile.years_old).
function yearsOld(iso) {
  const [y, m, d] = String(iso || "").split("-").map(Number), now = new Date();
  return now.getFullYear() - y - ((now.getMonth() + 1 < m) || (now.getMonth() + 1 === m && now.getDate() < d) ? 1 : 0);
}
const isYoung = () => { const n = yearsOld(a.birth_date); return n >= info.min_age && n < 18; };
const QUESTIONS = [
  { draw: () => h1("About you", "For your plan and your calories.") +
      `<div class="flow-card">${field("birth_date", "Date of birth", `type="date" min="1930-01-01" max="${isoDate(new Date())}"`)}
        <div class="flow-two">${field("height_cm", "Height (cm)", 'type="number" inputmode="numeric" min="120" max="230" placeholder="165"')}
        ${field("weight_kg", "Weight (kg)", 'type="number" inputmode="decimal" step="0.1" min="30" max="250" placeholder="65"')}</div></div>
      <h2 class="flow-h">Sex <small>only for the calorie formula</small></h2>${pills("sex", [["female", "Female"], ["male", "Male"], ["", "Skip"]])}
      <h2 class="flow-h">How much do you move besides training?</h2>${choices("activity", [["sitting", "Mostly sitting", "Desk, car, sofa"], ["standing", "On my feet a lot", "Teacher, shop, small kids"], ["physical", "Physical work", "Lifting and walking all day"]])}
      <p class="flow-note" id="young"${isYoung() ? "" : " hidden"}>You're under 18, so your coach skips diets and heavy maximum lifts. Tell a parent you're using this.</p>`,
    check: () => (!a.birth_date ? "Fill in your date of birth." : !(yearsOld(a.birth_date) >= info.min_age) ? `You need to be at least ${info.min_age} to use this app. Check your date of birth.` : !(a.height_cm >= 120 && a.height_cm <= 230) ? "Check your height, in cm."
      : !(a.weight_kg >= 30 && a.weight_kg <= 250) ? "Check your weight, in kg." : !a.activity ? "Pick how much you move." : "") },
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
      <h2 class="flow-h">Days you'd rather rest <small>optional, pick as many as you like</small></h2>${pills("rest_days", ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"].map((d) => [d, d.slice(0, 3)]), { many: true })}
      <div class="flow-card">${area("equipment_notes", "Anything about your equipment? (optional)", "Two 5 kg dumbbells and a mat. Or: my gym has no leg press.", 300)}
      ${area("likes", "What do you like doing? (optional)", "Walking, pilates, the rowing machine…", 300)}${area("dislikes", "What would you rather not do? (optional)", "Running, burpees…", 300)}</div>`,
    check: () => (!a.experience ? "Pick how much you've trained." : !a.days_per_week ? "Pick how many days a week." : !a.session_minutes ? "Pick how many minutes." : !a.equipment ? "Pick where you'll train."
      : a.days_per_week + (a.rest_days || []).length > 7 ? `${a.days_per_week} training days and ${a.rest_days.length} rest days don't fit in one week. Take one off.` : "") },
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
      <div id="targets"${a.track_food ? "" : " hidden"}>${recommendedHtml()}
      <h2 class="flow-h">Your daily goal <small>change it if you like</small></h2>
      <div class="flow-card"><div class="flow-two">${field("kcal", "Calories a day", 'type="number" inputmode="numeric" min="1200" max="6000" step="50"')}
        ${field("protein", "Protein (g) a day", 'type="number" inputmode="numeric" min="30" max="350" step="5"')}</div></div>
      </div>`,
    check: () => (a.track_food && !(a.kcal && a.protein) ? "Fill in both, or switch tracking off." : ""),
    next: "Save", leave: async () => { info.profile = await api("/api/setup/finish", postJson(answers())); info.setup_done = true; } },
];

// What the food numbers are and where they come from, big enough to read.
function recommendedHtml() {
  const s = a.suggested, diff = s.kcal - s.maintenance_kcal, n = (x) => x.toLocaleString("en-US");
  const basis = [info.goals[a.goal_kind], `${yearsOld(a.birth_date)} years old`, `${a.height_cm} cm`, `${a.weight_kg} kg`, { female: "Female", male: "Male" }[a.sex],
    `${a.days_per_week} workout${a.days_per_week === 1 ? "" : "s"} a week`, { sitting: "Mostly sitting", standing: "On your feet a lot", physical: "Physical work" }[a.activity]].filter(Boolean);
  const why = s.note ? esc(s.note) : `You use about <strong>${n(s.maintenance_kcal)}</strong> calories a day. ${
    diff > 0 ? `The extra ${n(diff)} helps you build muscle.` : diff < 0 ? `Eating ${n(-diff)} less makes you lose fat slowly and safely.` : "Eating the same keeps your weight steady."} The protein helps your muscles recover.`;
  return `<h2 class="flow-h">Recommended for you</h2>
    <div class="flow-card reco"><div class="reco-nums"><div><b>${n(s.kcal)}</b><span>calories a day</span></div><div><b>${n(s.protein)} g</b><span>protein a day</span></div></div>
      <p>${why}</p>
      <p class="reco-h">Based on your answers</p><ul class="chips-list">${basis.map((b) => `<li>${esc(b)}</li>`).join("")}</ul></div>
    <p class="flow-note">It's a starting point. Your coach adjusts it to what your weight really does.</p>`;
}

// --- "make it a real app": a small phone that acts out the steps ------------------------------------------

const SHARE = '<svg viewBox="0 0 24 24" width="1em" height="1em" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 15V3.5M8 7l4-4 4 4M7 10.5H6A1.500 1.500 0 0 0 4.500 12v7A1.500 1.500 0 0 0 6 20.500h12a1.500 1.500 0 0 0 1.500-1.500v-7a1.500 1.500 0 0 0-1.500-1.500h-1"/></svg>';
const PLUS = '<svg viewBox="0 0 24 24" width="1em" height="1em" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><rect x="4" y="4" width="16" height="16" rx="4"/><path d="M12 8.500v7M8.500 12h7"/></svg>';
const APP_STEPS = {
  ios: [`Open this page in <strong>Safari</strong> and tap <strong>Share</strong> <span class="ic">${SHARE}</span>. Don't see it? Tap <strong>•••</strong> first.`,
    `Scroll down and tap <strong>Add to Home Screen</strong> <span class="ic">${PLUS}</span>.`, "Tap <strong>Add</strong> at the top.",
    "Open <strong>Coach</strong> from your home screen. It asks you to log in once more; your answers are already there."],
  android: ["Open this page in <strong>Chrome</strong> and tap <strong>⋮</strong> at the top.", `Tap <strong>Add to Home screen</strong> <span class="ic">${PLUS}</span>.`, "Tap <strong>Install</strong>.",
    "Open <strong>Coach</strong> from your home screen. If it asks you to log in, your answers are already there."],
};
let phoneKind = /Android/.test(navigator.userAgent) ? "android" : "ios";
let phoneTimer = 0;

function phoneHtml() {
  const ios = phoneKind === "ios";
  return `<div class="pick" id="phone-kind" role="group"><button type="button" data-phone="ios" aria-pressed="${ios}">iPhone</button><button type="button" data-phone="android" aria-pressed="${!ios}">Android</button></div>
    <div class="phone ${phoneKind}" id="phone" data-step="0" aria-hidden="true">
      <div class="ph-page"><i></i><i></i><i></i><b></b></div>
      <div class="ph-bar"><span>coachbeta…</span><em>${ios ? SHARE : "⋮"}</em></div>
      <div class="ph-sheet"><i></i><i></i><div class="ph-add">${PLUS}<span>Add to Home ${ios ? "Screen" : "screen"}</span></div>${ios ? "<i></i>" : ""}</div>
      <div class="ph-confirm"><div><img src="/static/icon-180.png" alt=""><span>Coach</span></div><u>${ios ? "Add" : "Install"}</u></div>
      <div class="ph-home">${"<i></i>".repeat(7)}<div class="ph-app"><img src="/static/icon-180.png" alt=""><span>Coach</span></div></div>
    </div>
    <ol class="how ph-steps">${APP_STEPS[phoneKind].map((s, i) => `<li data-ph="${i}"><span>${s}</span></li>`).join("")}</ol>`;
}

// Plays the steps in a loop. Tap a step to stop there and look at it.
function playPhone() {
  const box = $("phone-box");
  if (!box) return;
  clearInterval(phoneTimer);
  box.innerHTML = phoneHtml();
  const phone = $("phone"), items = [...box.querySelectorAll("[data-ph]")];
  const to = (n) => { phone.dataset.step = n; items.forEach((li, i) => li.classList.toggle("on", i === n)); };
  to(0);
  if (!matchMedia("(prefers-reduced-motion: reduce)").matches) {
    phoneTimer = setInterval(() => { if (phone.isConnected) to((Number(phone.dataset.step) + 1) % 4); else clearInterval(phoneTimer); }, 2400);
  }
  items.forEach((li, i) => { li.onclick = () => { clearInterval(phoneTimer); to(i); }; });
  box.querySelectorAll("[data-phone]").forEach((b) => { b.onclick = () => { phoneKind = b.dataset.phone; playPhone(); }; });
}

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
      const installed = navigator.standalone || matchMedia("(display-mode: standalone)").matches;
      return (installed ? h1("You're in the real app", "It's on your home screen already. Nice.")
        : h1("Make it a real app", "Put it on your home screen: its own icon, full screen, one tap to open. Takes 10 seconds.") + '<div id="phone-box"></div>')
        + `<p class="flow-note">Want reminders? Turn on notifications in Settings, in the app from your home screen. One or two a week if you keep up.</p>`;
    }, after: playPhone, check: () => "" },
  { plan: true, draw: () => h1("Your first plan", "Your coach writes your first week from everything you just told it. You can change it before you use it.") + `<div id="plan"></div>`,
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
  if (el.dataset.in === "birth_date") $("young").hidden = !isYoung();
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
    const runs = (await api("/api/coach/runs?limit=10")).filter((r) => r.kind === "first");      // came back to this page
    const ready = runs.find((r) => r.status === "done" && r.plan_status === "proposed");
    if (runs[0]?.status === "running") waitForPlan(runs[0].id, runs[0].question ? ready : null);
    else if (ready) previewPlan(ready);
    else planButton("Write my first plan");
  } catch { planButton("Write my first plan"); }
}

// `before` is the plan they already had, when this is a change to it: if it fails, they get that back.
function waitForPlan(id, before = null) {
  $("plan").innerHTML = `<div class="card working"><div class="spinner" aria-hidden="true"></div><div><div style="font-weight: 600">${before ? "Your coach is changing your plan…" : "Your coach is writing your week…"}</div>
    <p class="footnote secondary">Usually 10 to 60 seconds.</p></div></div>`;
  const tick = async () => {
    try {
      const run = await api(`/api/coach/runs/${id}`, { quiet: true });
      if (run.status === "running") { setTimeout(tick, 2000); return; }
      if (run.status === "error" && before) { previewPlan(before); toast(`Nothing changed. ${run.error}`, "bad"); }
      else if (run.status === "error") planButton("Try again", run.error);
      else { haptic("success"); previewPlan(run); }
    } catch { setTimeout(tick, 4000); }
  };
  setTimeout(tick, 1500);
}

// "5 exercises", "Walk · 30 min", "Rest": what's behind a day before you open it.
function daySummary(d) {
  const parts = [];
  if (d.lifts.length) parts.push(`${d.lifts.length} exercise${d.lifts.length === 1 ? "" : "s"}`);
  d.runs.forEach((r) => parts.push(`${r.duration_min} min`));
  return parts.join(" · ");
}

function previewPlan(run) {
  const warnings = (run.response.warnings || []).map((w) => `<p class="flow-note">⚠ ${esc(w)}</p>`).join("");
  const changes = run.question && run.response.plan_changes?.length
    ? `<ul class="plan-changes">${run.response.plan_changes.map((c) => `<li><strong>${esc(c.change)}</strong><span>${esc(c.why)}</span></li>`).join("")}</ul>` : "";
  let first = true;                                    // one day starts open, so it's clear there's something inside
  const days = run.plan.days.map((d) => {
    if (!d.lifts.length && !d.runs.length) return `<div class="fday rest"><span>${esc(d.weekday)}</span><strong>Rest</strong></div>`;
    const open = first;
    first = false;
    return `<details class="fday"${open ? " open" : ""}><summary><span>${esc(d.weekday)}</span><div><strong>${esc(d.title)}</strong><small>${esc(daySummary(d))}</small></div><i>${icon("right", 16)}</i></summary>${dayHtml(d)}</details>`;
  }).join("");
  $("plan").innerHTML = `<div class="card padded">${richText(run.response.answer)}${changes}</div>${warnings}
    <h2 class="flow-h">Your week</h2><p class="tap-hint">👆 Tap a day to see its exercises, sets and reps.</p>
    <div class="card">${days}</div>
    <div class="flow-foot"><button class="button filled large" type="button" id="use">Looks good, use it</button>
      <button class="button large" type="button" id="change">Change something</button></div>
    <p class="flow-note">Not sure? Use it. You can ask your coach to change anything later.</p>`;
  $("use").onclick = (e) => busy(e.currentTarget, async () => {
    await api(`/api/coach/runs/${run.id}/apply`, { method: "POST" });
    haptic("success");
    location.href = "/";
  }).catch((err) => toast(err.message, "bad"));
  $("change").onclick = () => askChange(run);
}

const CHANGE_IDEAS = ["Make it easier", "Make it harder", "Shorter workouts", "Other days", "More walking", "Swap an exercise: "];

function askChange(run) {
  const sheet = openSheet({ title: "Change your plan", guard: true,
    body: `<p class="footnote secondary">Say what should be different, in your own words. The rest stays the same.</p>
      <textarea class="note-input" id="ch-text" rows="3" maxlength="500" aria-label="What should be different" placeholder="Train on Monday instead of Sunday, and no lunges because of my knee."></textarea>
      <div class="idea-chips">${CHANGE_IDEAS.map((t) => `<button class="uchip" type="button" data-idea="${attr(t)}">${esc(t.replace(": ", "…"))}</button>`).join("")}</div>`,
    foot: `<button class="button filled large" type="button" id="ch-go">Change my plan</button>` });
  const box = sheet.querySelector("#ch-text");
  sheet.querySelectorAll("[data-idea]").forEach((b) => {
    b.onclick = () => { box.value = [box.value.trim(), b.dataset.idea].filter(Boolean).join(". ").slice(0, 500); box.focus(); };
  });
  sheet.querySelector("#ch-go").onclick = (e) => {
    const change = box.value.trim();
    if (!change) { toast("Say what should be different first.", "bad"); return; }
    busy(e.currentTarget, async () => {
      const { id } = await api("/api/coach/first-plan", postJson({ change }));
      closeSheet(sheet);
      waitForPlan(id, run);
      scrollTo(0, 0);
    }, "Starting…").catch((err) => toast(err.message, "bad"));
  };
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
  a = { ...info.draft };
  if (!a.rest_days && a.rest_day) a.rest_days = [a.rest_day];        // answers from when it was one fixed day
  if (editing && info.setup_done) screens = QUESTIONS;
  else if (info.setup_done) screens = AFTER;                     // the questions are done: watch, home screen, plan
  else { screens = [...INTRO, ...QUESTIONS, ...AFTER]; at = Math.min(a.at || 0, INTRO.length + QUESTIONS.length - 1); }
  if (info.setup_done && !editing && new URLSearchParams(location.search).has("plan")) at = AFTER.length - 1;
  await show();
  watchResult();
}
start();
