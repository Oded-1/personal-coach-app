// The first visit: a short intro, a few questions, connect a watch, first plan.
// Answers are saved on the server after every screen, so you can stop and go on later.
// /welcome?edit=1 (from Settings) goes through the questions again with your answers filled in.

let info = null;                 // GET /api/setup
let a = {};                      // the answers so far
let at = 0;                      // the screen we're on
let editing = false;             // changing the answers later, from Settings
let before = {};                 // the answers as they were when you started changing them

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
// Numbers are text fields with the number keyboard: type="number" loses "65,5" on many phones.
const number = (key, label, extra) => `<label class="flow-field"><span>${label}</span><input data-in="${key}" data-number type="text" autocomplete="off" maxlength="6" value="${attr(String(a[key] ?? ""))}" ${extra}></label>`;
const area = (key, label, placeholder, max) => `<label class="flow-field"><span>${label}</span><textarea data-in="${key}" rows="2" maxlength="${max}" placeholder="${attr(placeholder)}">${esc(a[key] || "")}</textarea></label>`;
const point = (emoji, title, text) => `<li><span class="pt">${emoji}</span><div><strong>${title}</strong><p>${text}</p></div></li>`;

const hero = (mood) => `<div class="hero">${coachPicture(mood, 112)}</div>`;

// --- the coach reacts -------------------------------------------------------------------------------------
// On some questions the character sits on top and says something about your last tap: SAY[screen](key)
// gives [mood, text]. Screens with `says` get a big reaction after Next, on the way to the next screen.

const and = (list) => list.length < 2 ? list.join("") : `${list.slice(0, -1).join(", ")} and ${list.at(-1)}`;
const GOAL_SAYS = { health: ["health", "Fit and healthy", "More energy, one good day at a time."], fat_loss: ["fat_loss", "Slow and steady", "You keep the muscle, the rest can go."],
  muscle: ["muscle", "Let's grow!", "Lift, eat, sleep, repeat."], strength: ["strength", "Heavy things, beware", "We add a little every time."], running: ["running", "Lace up!", "Easy first, fast later."] };
const TONE_SAYS = { gentle: ["gentle", "We've got this", "No pressure. I'm on your side."], direct: ["direct", "Deal", "I'll tell you how it is. Nicely."], strict: ["strict", "No excuses!", "I'm watching those leg days."] };

const goalSays = () => (a.goal_kind === "fat_loss" && isYoung() ? ["health", "Fit and strong", "No diets. Moving more and eating well."] : GOAL_SAYS[a.goal_kind]);

const SAY = {
  about: (key) => (key === "activity" ? { sitting: ["direct", "Lots of sitting? I'll get you moving."], standing: ["happy", "On your feet all day, nice. That counts!"], physical: ["muscle", "That's half a workout already!"] }[a.activity]
    : key === "sex" ? ["listen", "Thanks. That makes the numbers fit you better."] : ["hello", editing ? `What's new, ${info.name}?` : `Nice to meet you, ${info.name}! First the basics.`]),
  training: (key) => {
    const n = a.days_per_week;
    if (key === "experience") return { new: ["gentle", "Everybody starts somewhere. We'll go easy."], some: ["direct", "Good, you know the basics."], experienced: ["strength", "Oh, you're serious. Me too."] }[a.experience];
    if (key === "days_per_week") return n === 1 ? ["care", "One good day beats zero."] : n < 5 ? ["happy", `${n} days a week? I can work with that!`] : ["muscle", `${n} days! I'll keep some of them light.`];
    if (key === "session_minutes") return a.session_minutes <= 30 ? ["running", "Short and sweet. No time to waste!"] : ["direct", `${a.session_minutes} minutes. Plenty.`];
    if (key === "equipment") return { gym: ["strength", "A gym! So many toys."], home: ["happy", "Home it is. No waiting for machines."], none: ["health", "Just you and the floor. Works great."] }[a.equipment];
    return ["listen", "Tell me what fits your life."];
  },
  wishes: (key) => {
    const rest = a.rest_days || [];
    if (key === "rest_days") return rest.length ? ["gentle", `I'll try to keep ${and(rest.map((d) => d.slice(0, 3)))} free.`] : ["listen", "Any day works? Then I'll choose."];
    return ["listen", "Anything I should know? You can skip all of this."];
  },
  tone: () => ["listen", "And how do you like your coach?"],
  food: () => (a.track_food ? ["fat_loss", "Food is half the work. Here's your target."] : ["health", "No problem, we'll leave food out of it."]),
};

function buddy(key) {
  const name = screens[at].buddy, said = name && SAY[name](key);
  if (!said) return;
  $("buddy").innerHTML = `${coachPicture(said[0], 80)}<p${key ? ' class="in"' : ""}>${esc(said[1])}</p>`;
}

// --- the screens -----------------------------------------------------------------------------------------
// draw() gives the HTML, check() nothing or [the question, what's wrong], next is the button's text.

const INTRO = [
  { id: "hi", next: "How does it work?", draw: () => hero("hello") + h1(`Hi ${esc(info.name)} 👋`, "This is your own training coach. It writes a plan that fits you, and changes it as you go.") +
    `<ul class="points">${point("🏋️", "A plan made for you", "Your goal, your days, your equipment, and what you'd rather not do.")}
      ${point("🥗", "Food without the fuss", "Take a photo or just say what you ate. It works out calories and protein.")}
      ${point("⌚", "Your watch helps", "Sleep, heart rate and runs come in by themselves. No watch? Works too.")}</ul>` },
  { id: "day", next: "And the coach?", draw: () => hero("health") + h1("A normal day", "The app only takes a few minutes of it.") +
    `<ul class="points">${point("☀️", "Morning", "Open <strong>Today</strong>: your workout, and whether to go easy after a bad night.")}
      ${point("💪", "Training", "Tap <strong>Track workout</strong> and tick off your sets. Machine taken? Swap it in two taps.")}
      ${point("🍽️", "Eating", "Tap <strong>+ Food</strong> and take a photo, or just say what you ate.")}
      ${point("📅", "Weekend review", "On Friday or Saturday, tap <strong>weekly review</strong> in the Coach tab. You see how your week went, and your coach plans the next one.")}</ul>` },
  { id: "coach", next: "Sounds good", draw: () => hero("direct") + h1("About your coach", "It's an AI, and it knows your plan, your workouts and your goals.") +
    `<ul class="points">${point("💬", "Ask it anything", "“My knee hurts, what now?” “I only have 20 minutes today.”")}
      ${point("✅", "You decide", "It suggests, you tap Apply. Nothing in your plan changes without you.")}
      ${point("🩺", "It's not a doctor", "It can be wrong. Pain, dizziness or anything that worries you: stop, and ask a real one.")}</ul>` },
  { id: "data", next: "Let's set it up", draw: () => hero("care") + h1("Your data", "It's personal, so here's exactly who can see what.") +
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
// Short words for the buttons, in an order that fills the rows. The coach gets the full ones (profile.HEALTH).
const HEALTH_SHORT = [["heart", "Heart or chest pain"], ["dizzy", "Dizziness"], ["pressure", "High blood pressure"], ["diabetes", "Diabetes"],
  ["pregnant", "Pregnant or gave birth lately"], ["surgery", "Recent surgery"], ["other", "Something else"]];
const QUESTIONS = [
  { id: "about", buddy: "about", draw: () => h1("About you", "For your plan and your calories.") +
      `<div class="flow-card">${bornHtml()}
        <div class="flow-two">${number("height_cm", "Height (cm)", 'inputmode="numeric" placeholder="165"')}
        ${number("weight_kg", "Weight (kg)", 'inputmode="decimal" placeholder="65"')}</div></div>
      <p class="flow-note" id="young"${isYoung() ? "" : " hidden"}>You're under 18, so your coach skips diets and heavy maximum lifts. Tell a parent you're using this.</p>
      <h2 class="flow-h">Sex <small>only for the calorie formula</small></h2>${pills("sex", [["female", "Female"], ["male", "Male"], ["", "Skip"]])}
      <h2 class="flow-h">How much do you move besides training?</h2>${choices("activity", [["sitting", "Mostly sitting", "Desk, car, sofa"], ["standing", "On my feet a lot", "Teacher, shop, small kids"], ["physical", "Physical work", "Lifting and walking all day"]])}`,
    check: () => {
      const h = a.height_cm, w = a.weight_kg;
      if (!a.birth_date) return ["birth_date", (a.born || []).every(Boolean) && a.born?.length === 3 ? "That date doesn't exist. Check the day and month." : "Fill in your date of birth."];
      if (!(yearsOld(a.birth_date) >= info.min_age)) return ["birth_date", `You need to be at least ${info.min_age} to use this app. Check your date of birth.`];
      if (!h) return ["height_cm", "Fill in your height."];
      if (h >= 1.2 && h <= 2.3) return ["height_cm", `Your height in centimeters, please: ${Math.round(h * 100)}, not ${h}.`];
      if (!(h >= 120 && h <= 230)) return ["height_cm", "Check your height. It should be in centimeters, like 165."];
      if (!w) return ["weight_kg", "Fill in your weight."];
      if (!(w >= 30 && w <= 250)) return ["weight_kg", "Check your weight. It should be in kilos, like 65."];
      return a.activity ? null : ["activity", "Pick how much you move."];
    },
    leave: () => { a.height_cm = Math.round(a.height_cm); if (a.sex === "male") a.health = (a.health || []).filter((k) => k !== "pregnant"); } },
  { id: "goal", says: goalSays, draw: () => h1("What do you want most?", "You can change it later.") +
      choices("goal_kind", [["health", "Feel fit and healthy", "More energy, stronger, fewer aches"], ["fat_loss", "Lose fat", "Slowly, and keep your muscle"], ["muscle", "Build muscle", "Get visibly bigger"],
        ["strength", "Get stronger", "Lift heavier over time"], ["running", "Run better", "Further or faster"]]),
    check: () => (a.goal_kind ? null : ["goal_kind", "Pick one goal."]) },
  { id: "training", buddy: "training", draw: () => h1("Your training") +
      `<h2 class="flow-h">How much have you done?</h2>${choices("experience", [["new", "New to it", "Or it's been a long time"], ["some", "Some experience", "I know the basic exercises"], ["experienced", "Experienced", "I've trained steadily for a year or more"]])}
      <h2 class="flow-h">Days a week <small>what you'll really do</small></h2>${pills("days_per_week", [1, 2, 3, 4, 5, 6].map((n) => [n, String(n)]))}
      <h2 class="flow-h">Minutes each time</h2>${pills("session_minutes", [20, 30, 45, 60, 75, 90].map((n) => [n, String(n)]))}
      <h2 class="flow-h">Where?</h2>${choices("equipment", [["gym", "At a gym", "Machines, cables, weights"], ["home", "At home with some equipment", "Dumbbells, a band…"], ["none", "Anywhere, no equipment", "Just me"]])}`,
    check: () => (!a.experience ? ["experience", "Pick how much you've trained."] : !a.days_per_week ? ["days_per_week", "Pick how many days a week."]
      : !a.session_minutes ? ["session_minutes", "Pick how many minutes."] : !a.equipment ? ["equipment", "Pick where you'll train."] : null) },
  { id: "wishes", buddy: "wishes", draw: () => h1("Make it yours") +
      `<h2 class="flow-h">Days you'd rather rest</h2>${pills("rest_days", ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"].map((d) => [d, d.slice(0, 3)]), { many: true })}
      <div class="flow-card">${area("goal", "Anything special you're aiming for?", "My first pull-up, or carrying the groceries without back pain.", 200)}
      ${a.equipment === "none" ? "" : area("equipment_notes", "Anything about your equipment?", a.equipment === "home" ? "Two 5 kg dumbbells and a mat." : "My gym has no leg press.", 300)}
      ${area("likes", "What do you like doing?", "Walking, pilates, the rowing machine…", 300)}${area("dislikes", "What would you rather not do?", "Running, burpees…", 300)}</div>
      ${a.experience === "new" && !a.uses_strong ? "" : `<label class="flow-check"><input type="checkbox" class="toggle" data-in="uses_strong"${a.uses_strong ? " checked" : ""}><span>I log my workouts in the Strong app<small>Never heard of it? Leave this off. You track workouts right here.</small></span></label>`}`,
    check: () => (a.days_per_week + (a.rest_days || []).length > 7
      ? ["rest_days", `${a.days_per_week} training days and ${a.rest_days.length} rest days don't fit in one week. Take one off.`] : null) },
  { id: "body", draw: () => h1("Your body", "So your plan is safe for you.") +
      `<div class="flow-card">${area("limits", "Any pain, injuries or things you can't do?", "My right knee hurts on stairs. Bad lower back.", 400)}</div>
      <h2 class="flow-h">Does any of this apply to you? <small>tap all that do</small></h2>${pills("health", HEALTH_SHORT.filter(([k]) => k in info.health && !(k === "pregnant" && a.sex === "male")), { many: true })}
      <div id="doctor"${a.health?.length ? "" : " hidden"}><p class="flow-note">Please ask your doctor before you start training. Until then, your coach only plans easy walks.</p>
      <label class="flow-check"><input type="checkbox" class="toggle" data-in="doctor_ok"${a.doctor_ok ? " checked" : ""}><span>My doctor said training is fine</span></label></div>`,
    check: () => null },
  { id: "tone", says: () => TONE_SAYS[a.tone], draw: () => h1("How should your coach talk?") +
      choices("tone", [["gentle", "Gentle", "“You trained twice this week, lovely. Shall we try three?”"], ["direct", "Direct", "“Two of three workouts done. Get the third in tomorrow.”"], ["strict", "Strict", "“You skipped leg day again. No excuses this week.”"]]),
    check: () => (a.tone ? null : ["tone", "Pick one."]) },
  { id: "food", buddy: "food", enter: async () => {
      a.track_food ??= true;
      const s = await api("/api/setup/suggest", postJson({ sex: a.sex || null, birth_date: a.birth_date, height_cm: a.height_cm, weight_kg: a.weight_kg,
        goal_kind: a.goal_kind, days_per_week: a.days_per_week, activity: a.activity, health: a.health || [] }));
      if (a.basis !== foodBasis() || !a.kcal || !a.protein) { a.kcal = s.kcal; a.protein = s.protein; a.basis = foodBasis(); }        // your answers changed: a new suggestion
      a.suggested = s;
    },
    draw: () => h1("Food", "Tracking helps most people, but it's up to you.") +
      `<label class="flow-check"><input type="checkbox" class="toggle" data-in="track_food"${a.track_food ? " checked" : ""}><span>Track what I eat</span></label>
      <div id="targets"${a.track_food ? "" : " hidden"}>${recommendedHtml()}
      <details class="own"${ownNumbers() ? " open" : ""}><summary>Use my own numbers</summary>
      <div class="flow-card"><div class="flow-two">${number("kcal", "Calories a day", 'inputmode="numeric"')}
        ${number("protein", "Protein (g) a day", 'inputmode="numeric"')}</div></div>
      <p class="flow-note" id="little" hidden></p>
      <button class="tk-quiet" type="button" id="reco-back">Back to the recommended ones</button></details>
      </div>`,
    after: () => {
      littleFood();
      $("reco-back").onclick = () => {
        for (const k of ["kcal", "protein"]) { a[k] = a.suggested[k]; document.querySelector(`[data-in="${k}"]`).value = a[k]; }
        littleFood();
        document.querySelector(".own").open = false;
      };
    },
    check: () => (!a.track_food ? null : !a.kcal ? ["kcal", "Fill in your calories, or switch tracking off."] : !a.protein ? ["protein", "Fill in your protein, or switch tracking off."] : null),
    next: "Save", leave: async () => { info.profile = await api("/api/setup/finish", postJson(answers())); info.setup_done = true; },
    says: () => (editing ? null : ["happy", `All set, ${info.name}!`, `${installed() ? "One quick thing" : "Two quick things"}, then I'll write your plan.`]) },
];

const foodBasis = () => JSON.stringify([a.sex || null, a.birth_date, a.height_cm, a.weight_kg, a.goal_kind, a.days_per_week, a.activity, (a.health || []).includes("pregnant")]);
const ownNumbers = () => a.kcal !== a.suggested.kcal || a.protein !== a.suggested.protein;

// Typed something far under what they use: say so, but it's their number.
function littleFood() {
  const el = $("little"), low = a.kcal && a.kcal < a.suggested.maintenance_kcal * 0.7;
  el.hidden = !low;
  if (low) el.textContent = `That's very little: you use about ${int(a.suggested.maintenance_kcal)} a day. Eating this little is hard to keep up and costs muscle.`;
}

// Date of birth as three lists: the phone's own calendar starts today, a long way from 1968.
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
function bornHtml() {
  const [y, m, d] = a.born || String(a.birth_date || "").split("-").map(Number), now = new Date().getFullYear();
  const list = (name, auto, chosen, options) => `<select data-born aria-label="${name}" autocomplete="${auto}"><option value="">${name}</option>${options.map(([v, t]) => `<option value="${v}"${v === chosen ? " selected" : ""}>${t}</option>`).join("")}</select>`;
  const upTo = (n, first = 1) => Array.from({ length: n }, (_, i) => [first + i, first + i]);
  return `<div class="flow-field" data-ask="birth_date" role="group" aria-label="Date of birth"><span>Date of birth</span><div class="born">
    ${list("Day", "bday-day", d, upTo(31))}${list("Month", "bday-month", m, MONTHS.map((t, i) => [i + 1, t]))}${list("Year", "bday-year", y, upTo(now - 1929, 1930).reverse())}</div></div>`;
}
function readBorn() {
  const [d, m, y] = [...document.querySelectorAll("[data-born]")].map((el) => Number(el.value));
  a.born = [y, m, d];
  const real = y && m && d && new Date(y, m - 1, d).getDate() === d;             // 31 February rolls over to March
  a.birth_date = real ? `${y}-${String(m).padStart(2, "0")}-${String(d).padStart(2, "0")}` : "";
  $("young").hidden = !isYoung();
}

// What the food numbers are and where they come from, big enough to read.
function recommendedHtml() {
  const s = a.suggested, diff = s.kcal - s.maintenance_kcal, bulk = ["muscle", "strength"].includes(a.goal_kind);
  const basis = [info.goals[a.goal_kind], `${yearsOld(a.birth_date)} years old`, `${a.height_cm} cm`, `${a.weight_kg} kg`, { female: "Female", male: "Male" }[a.sex],
    `${a.days_per_week} workout${a.days_per_week === 1 ? "" : "s"} a week`, { sitting: "Mostly sitting", standing: "On your feet a lot", physical: "Physical work" }[a.activity]].filter(Boolean);
  const why = s.note ? esc(s.note) : `You use about <strong>${int(s.maintenance_kcal)}</strong> calories a day. ${
    diff > 0 && bulk ? `The extra ${int(diff)} helps you build muscle.`
      : a.goal_kind === "fat_loss" && diff > -200 ? "Eating much less than that isn't healthy for you, so moving more does the rest."
        : diff > 0 ? "A little more than that makes sure you get everything you need."
          : diff < 0 ? `Eating ${int(-diff)} less makes you lose fat slowly and safely.` : "Eating the same keeps your weight steady."} The protein helps your muscles recover.`;
  return `<h2 class="flow-h">Recommended for you</h2>
    <div class="flow-card reco"><div class="reco-nums"><div><b>${int(s.kcal)}</b><span>calories a day</span></div><div><b>${int(s.protein)} g</b><span>protein a day</span></div></div>
      <p>${why}</p>
      <p class="reco-h">Based on your answers</p><ul class="chips-list">${basis.map((b) => `<li>${esc(b)}</li>`).join("")}</ul></div>
    <p class="flow-note">It's a starting point. Your coach adjusts it to what your weight really does.</p>`;
}

// --- "Put Coach on your phone": a small phone that does it in front of you ----------------------------------

const SHARE = '<svg viewBox="0 0 24 24" width="1em" height="1em" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 15V3.500M8 7l4-4 4 4M8 10H6.500A1.500 1.500 0 0 0 5 11.500v7.500a1.500 1.500 0 0 0 1.500 1.500h11a1.500 1.500 0 0 0 1.500-1.500v-7.500a1.500 1.500 0 0 0-1.500-1.500H16"/></svg>';
const PLUS = '<svg viewBox="0 0 24 24" width="1em" height="1em" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" aria-hidden="true"><rect x="4" y="4" width="16" height="16" rx="4"/><path d="M12 8.500v7M8.500 12h7"/></svg>';
const APP_ICON = '<img src="/static/icon-180.png" alt="">';
const PHONES = {
  ios: { other: "I have Android", hint: "Can't see Share? Tap <strong>•••</strong> first. The app asks you to log in once more, that's normal.",
    steps: [`Tap <span class="ic">${SHARE}</span> <strong>Share</strong>`, "Tap <strong>Add to Home Screen</strong>", "Tap <strong>Add</strong>", "Done! Open it like any app"] },
  android: { other: "I have an iPhone", hint: "Easiest in Chrome. The app asks you to log in once more, that's normal.",
    steps: ["Tap <strong>⋮</strong> at the top", "Tap <strong>Add to Home screen</strong>", "Tap <strong>Install</strong>", "Done! Open it like any app"] },
};
const installed = () => navigator.standalone || matchMedia("(display-mode: standalone)").matches;
const onComputer = () => matchMedia("(hover: hover) and (pointer: fine)").matches && !navigator.maxTouchPoints;
let phoneKind = /Android/.test(navigator.userAgent) ? "android" : "ios";
let phoneRun = 0;                                        // goes up to stop an older loop

function phoneHtml() {
  const ios = phoneKind === "ios", row = (t, ic = "") => `<div class="p-row"><span>${t}</span>${ic}</div>`;
  const apps = [["📷", "#d9d9de"], ["🎵", "#ff5c7a"], ["🗺️", "#cdeccb"], ["☀️", "#6db9ff"], ["📝", "#ffe38a"], ["🎧", "#b18cff"], ["🛒", "#ffb977"]];
  return `<div class="phone ${phoneKind}" id="phone" data-step="0" aria-hidden="true"><div class="scr">
      <div class="p-page"><b>Today</b><div class="p-card"><i></i><i></i><u></u></div><div class="p-card"><i></i><i></i></div></div>
      <div class="p-bar"><span>${esc(location.hostname)}</span><em data-hit="0">${ios ? SHARE : "⋮"}</em></div>
      <div class="p-sheet">${row("Copy")}${row("Add Bookmark")}<div class="p-row me" data-hit="1"><span>Add to Home ${ios ? "Screen" : "screen"}</span>${PLUS}</div>${ios ? row("Print") : ""}</div>
      <div class="p-dialog"><div class="p-head"><span>Cancel</span><strong data-hit="2">${ios ? "Add" : "Install"}</strong></div><div class="p-app">${APP_ICON}<span>Coach</span></div></div>
      <div class="p-home">${apps.map(([e, c]) => `<i style="background: ${c}">${e}</i>`).join("")}<div class="p-new" data-hit="3">${APP_ICON}<span>Coach</span></div></div>
      <div class="p-open">${coachPicture("hello", 96)}<b>Hi!</b></div>
      <div class="p-time">9:41</div><div class="p-island"></div><div class="p-finger"></div>
    </div></div>`;
}

function playPhone() {
  const box = $("phone-box");
  if (!box) return;
  const kind = PHONES[phoneKind], mine = ++phoneRun, wait = (ms) => new Promise((r) => setTimeout(r, ms));
  box.innerHTML = `<div class="put">${phoneHtml()}<ol>${kind.steps.map((s, i) => `<li><button type="button" data-ph="${i}"><i>${i < 3 ? i + 1 : "✓"}</i><span>${s}</span></button></li>`).join("")}</ol></div>
    <p class="flow-note">${kind.hint}</p><button class="tk-quiet" type="button" id="phone-other">${kind.other}</button>`;
  const phone = $("phone"), finger = phone.querySelector(".p-finger"), items = [...box.querySelectorAll("[data-ph]")];
  // One step: the screen changes, the finger moves to the button, and taps it.
  const step = async (n, run) => {
    const alive = () => run === phoneRun && phone.isConnected;
    phone.dataset.step = n;
    items.forEach((b, i) => b.classList.toggle("on", i === n));
    await wait(650);
    if (!alive()) return false;
    const scr = phone.firstElementChild, to = phone.querySelector(`[data-hit="${n}"]`).getBoundingClientRect(), from = scr.getBoundingClientRect(), k = from.width / scr.offsetWidth;
    finger.style.transform = `translate(${(to.left + to.width / 2 - from.left) / k}px, ${(to.top + to.height / 2 - from.top) / k}px)`;
    finger.classList.add("on");
    await wait(900);
    finger.classList.add("tap");
    await wait(320);
    finger.classList.remove("tap");
    if (n === 3 && alive()) { finger.classList.remove("on"); phone.dataset.step = 4; await wait(1700); }
    return alive();
  };
  items.forEach((b, i) => { b.onclick = () => step(i, ++phoneRun); });                 // tap a step to see just that one
  $("phone-other").onclick = () => { phoneKind = phoneKind === "ios" ? "android" : "ios"; playPhone(); };
  (async () => { if (calm.matches) return step(0, mine); for (let n = 0; await step(n, mine); n = (n + 1) % 4) { /* round and round */ } })();
}

const AFTER = [
  { id: "watch", next: () => (info.watch.device ? "Next" : "Skip for now"), draw: () => h1("Do you have a watch?", "It tells your coach how you slept and moved. No watch? Skip this, your coach works without one too.") +
      `<div class="card flow-card" id="watches"></div>
      <p class="flow-note">You can always connect one later, in Settings.</p>`,
    after: () => drawWatches($("watches"), info.watch, (s) => { info.watch = s; if ($("watches")) $("next").textContent = s.device ? "Next" : "Skip for now"; }),
    check: () => null },
  { id: "phone", draw: () => h1("Put Coach on your phone", onComputer() ? `Open <strong>${esc(location.host)}</strong> on your phone, then it's three taps.` : "Three taps, and it opens like any other app.") + '<div id="phone-box"></div>',
    after: playPhone, check: () => null },
  { id: "plan", plan: true, draw: () => h1("Your first plan", " ") + '<div id="plan"></div>',
    after: () => drawPlan() },
];

let screens = [];

// --- moving between them ------------------------------------------------------------------------------------

const where = (id) => screens.findIndex((s) => s.id === id);
const answers = () => {
  const { basis, suggested, screen, born, ...rest } = a;
  if (!a.track_food) delete rest.kcal, delete rest.protein;            // switched off: nobody sees these, so they can't be wrong
  return { ...rest, sex: a.sex || null };
};
// While you change your answers from Settings nothing is saved until the end.
const saveAnswers = (extra) => (editing ? Promise.resolve() : api("/api/setup/draft", { ...postJson({ ...a, screen: screens[at].id }), quiet: true, ...extra }));
// Closing the app halfway through a screen keeps what you typed.
document.addEventListener("visibilitychange", () => { if (document.hidden && screens.length) saveAnswers({ keepalive: true }).catch(() => {}); });

async function show(dir = 0) {
  const s = screens[at], box = $("flow");
  if (s.enter) {
    try { await s.enter(); }
    catch (err) { toast(err.message, "bad"); at = Math.max(0, at - 1); if (screens[at] !== s) return show(-1); }
  }
  const next = typeof s.next === "function" ? s.next() : s.next || "Next";
  box.innerHTML = (s.buddy ? '<div class="buddy" id="buddy"></div>' : "") + s.draw() + (s.plan ? "" : `<div class="flow-foot pinned"><button class="button filled large" id="next" type="button">${next}</button>${
    editing && at < screens.length - 1 ? '<button class="tk-quiet" id="done" type="button">Save and close</button>' : ""}</div>`);
  $("bar").style.width = `${((at + 1) / screens.length) * 100}%`;
  $("bar").parentElement.setAttribute("aria-valuenow", Math.round(((at + 1) / screens.length) * 100));
  $("back").hidden = at === 0 && !editing;
  scrollTo(0, 0);
  slideIn(box, dir);
  if (s.buddy) buddy();
  s.after?.();
  if (s.plan) return;
  $("next").onclick = (e) => busy(e.currentTarget, () => go(1), next).catch((err) => toast(err.message, "bad"));
  if ($("done")) $("done").onclick = (e) => busy(e.currentTarget, saveNow).catch((err) => toast(err.message, "bad"));
}

// Nothing wrong on this screen? Otherwise say what, and bring the question into view.
function complete() {
  const problem = screens[at].check?.();
  if (!problem) { $("toast")?.classList.remove("show"); return true; }
  const [key, text] = problem, el = document.querySelector(`[data-key="${key}"], [data-ask="${key}"]`) || document.querySelector(`[data-in="${key}"]`)?.closest("label");
  toast(text, "bad");
  if (el) {
    el.closest("details")?.setAttribute("open", "");
    el.classList.add("missing");
    el.scrollIntoView({ block: "center", behavior: calm.matches ? "auto" : "smooth" });
  }
  return false;
}

async function go(dir) {
  const s = screens[at];
  if (dir > 0) {
    if (!complete()) return;
    await s.leave?.();
    if (editing && at === screens.length - 1) return saved();
  } else if (at === 0) { if (editing) location.href = "/settings"; return; }
  const move = (slide) => {
    at = Math.min(screens.length - 1, Math.max(0, at + dir));
    // Saving the draft must never keep you on a screen: the last step sends everything anyway.
    saveAnswers().catch(() => {});
    return show(slide);
  };
  const says = dir > 0 && s.says?.();
  if (says) await coachMoment(...says, { covered: () => move(0) });       // the screens change while it covers them
  else { haptic(); await move(dir); }
}

// "Save and close" while changing your answers. New calorie numbers are shown before they're saved.
async function saveNow() {
  if (!complete()) return;
  const s = screens[at];
  if (s.id !== "food") await s.leave?.();
  if (a.track_food && a.basis !== foodBasis()) {
    at = where("food");
    await show(1);
    toast("Your calories changed with your answers. Have a look.");
    return;
  }
  await screens[where("food")].leave();
  saved();
}

// Changed something the plan is built on? This week's plan doesn't change by itself, so say so.
const PLAN_ANSWERS = { goal_kind: "my goal", goal: "what I'm aiming for", experience: "my experience", days_per_week: "how many days I train", session_minutes: "how long I train",
  equipment: "where I train", equipment_notes: "my equipment", rest_days: "my rest days", likes: "what I like", dislikes: "what I don't like", limits: "my pain or injuries", health: "my health", doctor_ok: "my doctor's OK" };
function saved() {
  const changed = Object.keys(PLAN_ANSWERS).filter((k) => JSON.stringify(a[k] || null) !== JSON.stringify(before[k] || null));
  const leave = () => { location.href = "/settings"; }, doctor = a.health?.length && !a.doctor_ok;
  haptic("success");
  if (!changed.length || !info.has_plan) { toast("Saved."); setTimeout(leave, 900); return; }
  const ask = doctor ? "I marked a health condition and haven't talked to my doctor yet. Change this week's plan to easy walks."
    : changed.join() === "doctor_ok" && a.doctor_ok ? "My doctor said training is fine. Change the rest of this week's plan so it fits."
      : `I changed ${and(changed.map((k) => PLAN_ANSWERS[k]))} in Settings. Change the rest of this week's plan so it fits.`;
  const sheet = openSheet({ title: "Saved", onDismiss: leave,
    body: `<p>${doctor ? "Please ask your doctor before your next workout. This week's plan is still the old one." : "Your next plans follow your new answers. This week's plan is still the old one."}</p>`,
    foot: '<a class="button filled large" id="s-ask">Ask my coach to change it</a><button class="button large" type="button" id="s-keep">${doctor ? "Not now" : "Keep this week as it is"}</button>' });
  sheet.querySelector("#s-ask").href = `/coach?ask=${encodeURIComponent(ask)}`;
  sheet.querySelector("#s-keep").onclick = leave;
}

$("flow").addEventListener("click", (e) => {
  const b = e.target.closest("[data-value]"), group = b?.closest("[data-key]");
  if (!group) return;
  const key = group.dataset.key, v = b.dataset.value;
  group.classList.remove("missing");
  haptic();
  if ("many" in group.dataset) {
    const set = new Set(a[key] || []);
    if (!set.delete(v)) set.add(v);
    a[key] = [...set];
    b.setAttribute("aria-pressed", String(set.has(v)));
    if (key === "health") { $("doctor").hidden = !set.size; if (!set.size) a.doctor_ok = false; }
    buddy(key);
    return;
  }
  a[key] = ["days_per_week", "session_minutes"].includes(key) ? Number(v) : v;
  group.querySelectorAll("[data-value]").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
  buddy(key);
});

$("flow").addEventListener("input", (e) => {
  e.target.closest(".missing")?.classList.remove("missing");
  if (e.target.closest("[data-born]")) return readBorn();
  const el = e.target.closest("[data-in]");
  if (!el) return;
  a[el.dataset.in] = el.type === "checkbox" ? el.checked : "number" in el.dataset ? Number(el.value.trim().replace(",", ".")) || null : el.value;
  if (el.dataset.in === "track_food") { $("targets").hidden = !el.checked; buddy("track_food"); }
  if (el.dataset.in === "kcal") littleFood();
});
$("back").innerHTML = icon("left", 20);
$("back").onclick = () => go(-1);
// The phone's own back button (Android) or swipe goes one screen back too, not out of the setup.
const holdBack = () => history.pushState({ flow: true }, "");
addEventListener("popstate", () => {
  if (document.body.classList.contains("sheet-open")) { holdBack(); dismissSheet(); }
  else if (at > 0) { holdBack(); go(-1); }
  else history.back();
});

// --- the first plan --------------------------------------------------------------------------------------------

const planText = (text) => { document.querySelector("#flow .flow-sub").textContent = text; };
// What the plan was written from: change an answer and the old one doesn't fit any more.
const planBasis = () => JSON.stringify(Object.keys(PLAN_ANSWERS).map((k) => a[k] || null));

function planButton(text, error = "") {
  const doctor = /doctor/.test(error) && a.health?.length && !a.doctor_ok;
  planText("Your coach writes your first week from everything you told it. You can change it before you use it.");
  if (!info.ai_ready) {
    $("plan").innerHTML = `<div class="hero">${coachPicture("care", 150)}</div><p class="flow-note">Your coach isn't connected yet, so it can't write your plan now. Look around, and try again later from Today.</p><a class="button filled large" href="/">Show me the app</a>`;
    return;
  }
  $("plan").innerHTML = `<div class="hero">${coachPicture(error ? "care" : "direct", 150)}</div>${error ? `<p class="flow-note negative" role="alert">${esc(doctor ? "You marked a health condition, so please talk to your doctor before you start training. Did your doctor say it's fine? Then change that in your answers." : error)}</p>` : ""}<button class="button filled large" type="button" id="make">${text}</button>
    ${error ? '<button class="tk-quiet" type="button" id="fix">Change my answers</button>' : ""}<a class="tk-quiet" href="/">Not now, show me the app</a>`;
  if (error) $("fix").onclick = () => { at = where(doctor ? "body" : "training"); show(-1); };
  $("make").onclick = (e) => busy(e.currentTarget, async () => {
    const { id } = await api("/api/coach/first-plan", { method: "POST" });
    a.planned = planBasis();
    saveAnswers().catch(() => {});
    waitForPlan(id);
  }, "Starting…").catch((err) => planButton("Try again", err.message));
}

async function drawPlan() {
  $("plan").innerHTML = '<span class="skeleton"></span>';
  try {
    const runs = (await api("/api/coach/runs?limit=10")).filter((r) => r.kind === "first");      // came back to this page
    if (!$("plan")) return;
    const ready = runs.find((r) => r.status === "done" && r.plan_status === "proposed");
    if (runs[0]?.status === "running") waitForPlan(runs[0].id, runs[0].question ? ready : null);
    else if (ready && (!a.planned || a.planned === planBasis())) previewPlan(ready);
    else planButton(ready ? "Write it again with my new answers" : "Write my first plan");
  } catch { if ($("plan")) planButton("Write my first plan"); }
}

// What the character mutters while it works. From your answers, so it's about you.
const CHANGING = ["Reading what you want different…", "Moving things around…", "Rubbing something out…", "Checking that the week still fits…"];
function workingLines() {
  const rest = a.rest_days || [];
  return ["Reading your answers…", { gym: "Walking past all the machines…", home: "Looking at what you have at home…", none: "Clearing some space on the floor…" }[a.equipment],
    a.limits && "Working around what hurts…", a.dislikes && "Crossing out what you don't like…", rest.length && `Trying to keep ${and(rest.map((d) => d.slice(0, 3)))} free…`,
    "Counting sets and reps…", "Sharpening my pencil…", "Almost there…"].filter(Boolean);
}

// `old` is the plan they already had, when this is a change to it: if it fails, they get that back.
function waitForPlan(id, old = null) {
  planText("You can close the app. Your coach keeps writing.");
  $("plan").innerHTML = '<div class="card"></div>';
  const card = $("plan").firstElementChild, began = Date.now();
  coachWorking(card, old ? "Changing your plan…" : "Writing your plan…", old ? CHANGING : workingLines(), "Usually 10 to 60 seconds.");
  const note = (text) => { card.querySelector(".footnote").textContent = text; };
  const tick = async () => {
    let run;
    try { run = await api(`/api/coach/runs/${id}`, { quiet: true, timeoutMs: 15000 }); }
    catch { if (card.isConnected) { note("No connection right now. Trying again…"); setTimeout(tick, 4000); } return; }
    if (!card.isConnected) return;                       // they went back a screen
    if (run.status === "running") {
      note(Date.now() - began > 60000 ? "Taking a bit longer than usual. Still writing…" : "Usually 10 to 60 seconds.");
      setTimeout(tick, 2000);
    } else if (run.status === "error" && old) { previewPlan(old); toast(`Nothing changed. ${run.error}`, "bad"); }
    else if (run.status === "error") planButton("Try again", run.error);
    else { haptic("success"); previewPlan(run); }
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
  planText("Have a look. You can still change it.");
  const warnings = (run.response.warnings || []).map((w) => `<p class="flow-note">⚠ ${esc(w)}</p>`).join("");
  const changes = run.question && run.response.plan_changes?.length
    ? `<ul class="plan-changes">${run.response.plan_changes.map((c) => `<li><strong>${esc(c.change)}</strong><span>${esc(c.why)}</span></li>`).join("")}</ul>` : "";
  let first = true;                                    // one day starts open, so it's clear there's something inside
  // It starts today. The days of this week that already went by come around next week.
  const now = Math.max(0, run.plan.days.findIndex((d) => d.is_today));
  const days = [...run.plan.days.slice(now), ...run.plan.days.slice(0, now)].map((d, i) => {
    const later = now && i === 7 - now ? '<div class="fday-next">Next week</div>' : "";
    return later + dayRow({ ...d, weekday: d.is_today ? "Today" : d.weekday });
  }).join("");
  function dayRow(d) {
    if (!d.lifts.length && !d.runs.length) return `<div class="fday rest"><span>${esc(d.weekday)}</span><strong>Rest</strong></div>`;
    const open = first;
    first = false;
    return `<details class="fday"${open ? " open" : ""}><summary><span>${esc(d.weekday)}</span><div><strong>${esc(d.title)}</strong><small>${esc(daySummary(d))}</small></div><i>${icon("right", 16)}</i></summary>${dayHtml(d)}</details>`;
  }
  $("plan").innerHTML = `<div class="card padded">${richText(run.response.answer)}${changes}</div>${warnings}
    <h2 class="flow-h">Your week</h2><p class="tap-hint">👆 Tap a day to see its exercises, sets and reps.</p>
    <div class="card">${days}</div>
    <div class="flow-foot"><button class="button filled large" type="button" id="use">Looks good, use it</button>
      <button class="button large" type="button" id="change">Change something</button></div>
    <p class="flow-note">Not sure? Use it. You can ask your coach to change anything later.</p>`;
  $("use").onclick = (e) => busy(e.currentTarget, async () => {
    await api(`/api/coach/runs/${run.id}/apply`, { method: "POST" });
    await coachMoment("happy", "Let's go!", "Your plan is ready on Today.", { ms: 1700, stay: true });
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
  editing = info.setup_done && new URLSearchParams(location.search).has("edit");
  if (info.setup_done && info.has_plan && !editing) { location.replace("/"); return; }        // an old link or bookmark: all done here
  a = { ...info.draft };
  if (!a.rest_days && a.rest_day) a.rest_days = [a.rest_day];        // answers from when it was one fixed day
  screens = editing ? QUESTIONS : [...INTRO, ...QUESTIONS, ...AFTER.filter((s) => s.id !== "phone" || !installed())];
  if (editing) { before = structuredClone(a); a.basis = foodBasis(); }     // keep your own calories unless an answer changes them
  else {
    // Go on where you stopped. Questions done: from the watch on, but Back still reaches the answers.
    const link = new URLSearchParams(location.search), saved = where(a.screen);
    const [first, last] = info.setup_done ? [where("watch"), screens.length - 1] : [0, where("food")];
    at = Math.min(last, Math.max(first, link.has("plan") ? last : link.has("watch") ? where("watch") : saved < 0 ? a.at || 0 : saved));
  }
  holdBack();
  await show();
  watchResult();
}
start();
