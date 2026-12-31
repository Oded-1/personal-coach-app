// Track a workout: start from today's plan or empty, tick off sets, swap an exercise when the
// machine is taken, Finish. Every tap is saved on the phone first (localStorage), so no signal
// in the gym or a closed app loses nothing; the server gets it once, on Finish (app/tracker.py).

const TRACK_KEY = `track-${document.body.dataset.me || "me"}`;
const LIST_KEY = `${TRACK_KEY}-list`;               // the plan + exercise list, for a gym without signal

const keep = {
  get(key) { try { return JSON.parse(localStorage.getItem(key)); } catch { return null; } },
  set(key, value) { try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* full or private: it still works while open */ } },
  drop(key) { try { localStorage.removeItem(key); } catch { /* same */ } },
};

let workout = keep.get(TRACK_KEY);       // {started, name, exercises: [{name, plan, last, swaps, sets: [{kg, reps, done}]}], editing}
let trackData = null;                    // the answer of /api/track
let onTracked = () => {};

const trackingNow = () => keep.get(TRACK_KEY);
const saveDraft = () => keep.set(TRACK_KEY, workout);
const localTime = (d) => `${isoDate(d)}T${d.toTimeString().slice(0, 8)}`;
const kgText = (kg) => (kg === 0 ? "bodyweight" : kg < 0 ? `${-kg} kg help` : `${kg} kg`);

function lastText(last) {
  if (!last?.length) return "";
  const same = last.every((s) => s.weight_kg === last[0].weight_kg);
  return same ? `Last time ${kgText(last[0].weight_kg)} × ${last.map((s) => s.reps).join(", ")}`
    : `Last time ${last.map((s) => `${kgText(s.weight_kg)} × ${s.reps}`).join(", ")}`;
}

// An exercise with its rows filled in: the plan decides how many, last time fills in the weight.
function newExercise(e) {
  const last = e.last || [];
  const count = e.sets || last.length || 3;
  const sets = Array.from({ length: count }, (_, i) => {
    const l = last[Math.min(i, last.length - 1)];
    const kg = e.weight_kg ?? l?.weight_kg ?? "";
    return { kg: kg === 0 ? "" : kg, reps: e.first_reps ?? l?.reps ?? 10, done: false };
  });
  const plan = e.sets ? `Plan ${doseText(e)}${e.weight_kg != null ? ` · ${e.weight_kg} kg` : ""}` : "";
  return { name: e.name, plan, notes: e.notes || "", last: lastText(last), swaps: e.swaps || [], reps: e.first_reps, sets };
}

// --- starting --------------------------------------------------------------------------------------

async function openTrack(done) {
  onTracked = done;
  workout = keep.get(TRACK_KEY);
  if (workout) { trackData = keep.get(LIST_KEY); loadTrackData().catch(() => {}); drawWorkout(); return; }
  const wait = openLoading("Track workout", "Getting today's plan…");
  try { await loadTrackData(); }
  catch (err) {
    if (gone(wait)) return;
    trackData = keep.get(LIST_KEY);
    if (!trackData || trackData.day !== isoDate(new Date())) {
      const sheet = openSheet({ title: "Track workout", body: `<p>${esc(err.message)}</p>`,
        foot: `<button class="button filled large" type="button" data-retry>Try again</button>` });
      sheet.querySelector("[data-retry]").onclick = () => openTrack(done);
      return;
    }
  }
  if (!gone(wait)) drawStart();
}

async function loadTrackData() {
  trackData = { ...(await api("/api/track", { timeoutMs: 15000, quiet: true })), day: isoDate(new Date()) };
  keep.set(LIST_KEY, trackData);
}

function drawStart() {
  const p = trackData.planned;
  const sheet = openSheet({
    title: p.length ? shortTitle(trackData.title) : "Track workout",
    body: p.length ? `<p class="footnote secondary">Today's plan. You can swap, add or remove anything after you start.</p>
      <ul class="tk-plan">${p.map((e) => `<li><span>${esc(e.name)}</span><span class="secondary">${doseText(e)}</span></li>`).join("")}</ul>`
      : `<p>No exercises planned for today. Start empty and add what you do.</p>`,
    foot: `${p.length ? `<button class="button filled large" type="button" data-use>Use this workout</button>` : ""}
      <button class="button large${p.length ? "" : " filled"}" type="button" data-empty>${p.length ? "Do something else" : "Start"}</button>
      ${p.length ? `<button class="tk-quiet" type="button" data-just>Just mark it as done, without details</button>` : ""}`,
  });
  const begin = (exercises, name) => {
    workout = { started: localTime(new Date()), name, exercises };
    saveDraft();
    haptic();
    drawWorkout();
    onTracked();                                  // Today now says "Continue"
  };
  const use = sheet.querySelector("[data-use]");
  if (use) use.onclick = () => begin(p.map(newExercise), shortTitle(trackData.title));
  sheet.querySelector("[data-empty]").onclick = () => { begin([], "Workout"); pickExercise(null); };
  const just = sheet.querySelector("[data-just]");
  if (just) just.onclick = () => busy(just, async () => {
    await api("/api/checkin", postJson({ status: "done", date: isoDate(new Date()) }));
    haptic("success");
    toast("Well done!");
    closeSheet(sheet);
    onTracked();
  }).catch((err) => toast(err.message, "bad"));
}

// --- the workout itself ------------------------------------------------------------------------------

const ticked = () => workout.exercises.reduce((n, e) => n + e.sets.filter((s) => s.done).length, 0);

function setRow(s, i, j) {
  const label = `set ${j + 1}`;
  return `<div class="tk-set${s.done ? " done" : ""}" data-set="${j}">
    <span class="tk-n">${j + 1}</span>
    <label><input data-f="kg" type="number" inputmode="decimal" step="0.5" min="-200" max="1000" value="${attr(String(s.kg))}" placeholder="–" aria-label="Weight in kg, ${label}"><span>kg</span></label>
    <label><input data-f="reps" type="number" inputmode="numeric" min="1" max="1000" value="${attr(String(s.reps))}" placeholder="–" aria-label="Reps, ${label}"><span>reps</span></label>
    <button class="tk-tick" type="button" data-tick aria-pressed="${s.done}" aria-label="Done, ${label}">${icon("check", 18)}</button>
  </div>`;
}

function exerciseHtml(e, i) {
  return `<section class="tk-ex" data-ex="${i}">
    <h3>${esc(e.name)}</h3>
    ${[e.plan, e.last].filter(Boolean).map((t) => `<p class="tk-sub">${esc(t)}</p>`).join("")}
    ${e.notes ? `<p class="tk-sub">${esc(e.notes)}</p>` : ""}
    <div class="tk-sets">${e.sets.map((s, j) => setRow(s, i, j)).join("")}</div>
    <div class="tk-actions"><button type="button" data-add-set>+ Set</button>
      ${e.sets.length > 1 ? '<button type="button" data-less>− Set</button>' : ""}
      <button type="button" data-swap>Swap</button><button type="button" class="negative" data-remove>Remove</button></div>
  </section>`;
}

function drawWorkout() {
  const scroll = current?.sheet.querySelector(".tk")?.parentElement.scrollTop || 0;
  const sheet = openSheet({
    title: workout.name, wide: true, guard: true,
    onDismiss: () => { toast("Your workout is kept. Tap Continue to go on."); onTracked(); },
    body: `<div class="tk">
      ${workout.exercises.length ? `<p class="footnote secondary">Tap ✓ after each set. No weight? Leave kg empty.</p>` : `<p class="secondary">Add your first exercise.</p>`}
      ${workout.exercises.map(exerciseHtml).join("")}
      <button class="button large" type="button" id="tk-add">+ Add exercise</button>
      <button class="tk-quiet negative" type="button" id="tk-drop">${workout.editing ? "Delete this workout" : "Throw this workout away"}</button>
    </div>`,
    foot: `<button class="button filled large" type="button" id="tk-finish"></button>`,
  });
  const body = sheet.querySelector(".fs-body");
  body.scrollTop = scroll;
  drawFinish(sheet);

  body.addEventListener("input", (ev) => {
    const input = ev.target.closest("[data-f]");
    if (!input) return;
    const [e, s] = find(input);
    s[input.dataset.f] = input.value;
    // The same weight for the sets below that are still empty: less typing.
    if (input.dataset.f === "kg") {
      const from = e.sets.indexOf(s);
      e.sets.forEach((x, j) => {
        if (j <= from || x.done || (x.kg !== "" && !x.follows)) return;
        x.kg = input.value; x.follows = true;
        input.closest(".tk-sets").children[j].querySelector('[data-f="kg"]').value = input.value;
      });
      delete s.follows;
    }
    saveDraft();
  });
  body.addEventListener("click", (ev) => {
    const b = ev.target.closest("button");
    if (!b) return;
    if (b.id === "tk-add") { pickExercise(null); return; }
    if (b.id === "tk-drop") { throwAway(sheet, b); return; }
    const box = b.closest("[data-ex]");
    if (!box) return;
    const i = Number(box.dataset.ex), e = workout.exercises[i];
    if ("tick" in b.dataset) { tick(sheet, b); return; }
    if ("addSet" in b.dataset) { const l = e.sets.at(-1); e.sets.push({ kg: l?.kg ?? "", reps: l?.reps ?? "", done: false }); }
    else if ("less" in b.dataset) e.sets.pop();
    else if ("swap" in b.dataset) { pickExercise(i); return; }
    else if ("remove" in b.dataset) {
      if (e.sets.some((s) => s.done) && !confirm(`Remove ${e.name}? Its ticked sets go too.`)) return;
      workout.exercises.splice(i, 1);
    }
    saveDraft();
    drawWorkout();
  });
  sheet.querySelector("#tk-finish").onclick = (ev) => finish(sheet, ev.currentTarget);
}

function find(el) {
  const e = workout.exercises[Number(el.closest("[data-ex]").dataset.ex)];
  return [e, e.sets[Number(el.closest("[data-set]").dataset.set)]];
}

function tick(sheet, b) {
  const [, s] = find(b);
  const row = b.closest("[data-set]");
  if (!s.done && !(Number(s.reps) >= 1)) { row.querySelector('[data-f="reps"]').focus(); toast("How many reps?"); return; }
  s.done = !s.done;
  row.classList.toggle("done", s.done);
  b.setAttribute("aria-pressed", String(s.done));
  if (s.done) haptic();
  saveDraft();
  drawFinish(sheet);
}

function drawFinish(sheet) {
  const n = ticked();
  const b = sheet.querySelector("#tk-finish");
  b.textContent = n ? `${workout.editing ? "Save" : "Finish"} · ${n} set${n === 1 ? "" : "s"}` : workout.editing ? "Save" : "Finish";
  b.disabled = !n;
}

async function throwAway(sheet, b) {
  if (!confirm(workout.editing ? "Delete this workout? You can't get it back." : "Throw this workout away? Nothing is saved.")) return;
  if (workout.editing) {
    try { await busy(b, () => api("/api/track/delete", postJson({ workout_start: workout.editing })), "Deleting…"); }
    catch (err) { toast(err.message, "bad"); return; }
  }
  workout = null;
  keep.drop(TRACK_KEY);
  closeSheet(sheet);
  onTracked();
}

async function finish(sheet, b) {
  const open = workout.exercises.reduce((n, e) => n + e.sets.filter((s) => !s.done).length, 0);
  if (open && !confirm(`${open} set${open === 1 ? " isn't" : "s aren't"} ticked, so ${open === 1 ? "it won't" : "they won't"} be saved. Finish?`)) return;
  const body = {
    started_at: workout.started, name: workout.name,
    exercises: workout.exercises.map((e) => ({
      name: e.name, sets: e.sets.filter((s) => s.done).map((s) => ({ weight_kg: Number(s.kg) || 0, reps: Math.round(Number(s.reps)) })),
    })).filter((e) => e.sets.length),
  };
  try {
    const r = await busy(b, () => api("/api/track", { ...postJson(body), timeoutMs: 20000, quiet: true }));
    workout = null;
    keep.drop(TRACK_KEY);
    haptic("success");
    onTracked();
    if (!gone(sheet)) drawSummary(r);
  } catch (err) {
    toast(err.kind === "offline" || err.kind === "timeout" ? "No connection. Your workout is safe on your phone: tap Finish again later." : err.message, "bad");
  }
}

function drawSummary(r) {
  const kg = r.volume_kg ? `<div><div class="v">${int(r.volume_kg)}</div><div class="k">kg lifted</div></div>` : "";
  const sheet = openSheet({
    title: "Workout saved",
    body: `<div class="hero">${coachPicture(r.prs.length ? "muscle" : "happy", 130)}</div><div class="stats tk-stats${kg ? "" : " two"}"><div><div class="v">${r.exercises}</div><div class="k">exercise${r.exercises === 1 ? "" : "s"}</div></div>
      <div><div class="v">${r.sets}</div><div class="k">set${r.sets === 1 ? "" : "s"}</div></div>${kg}</div>
      ${r.prs.length ? `<p>🏆 New best: ${r.prs.map((p) => esc(typeof p === "string" ? p : p.exercise)).join(", ")}</p>` : ""}
      <p class="footnote secondary">Your coach sees this and uses it for your next plan.</p>`,
    foot: `<button class="button filled large" type="button" data-ok>Done</button>`,
  });
  sheet.querySelector("[data-ok]").onclick = () => closeSheet(sheet);
}

// --- adding and swapping ----------------------------------------------------------------------------------

function pickExercise(index) {
  const swapping = index != null ? workout.exercises[index] : null;
  const all = trackData?.known || [];
  const used = new Set(workout.exercises.map((e) => e.name.toLowerCase()));
  const sheet = openSheet({
    title: swapping ? "Swap exercise" : "Add exercise", wide: true,
    onDismiss: drawWorkout,
    body: `${swapping ? `<p class="footnote secondary">Instead of ${esc(swapping.name)}</p>` : ""}
      <input class="note-input" id="tk-q" type="search" placeholder="Search or type a new one" aria-label="Search exercises" maxlength="80" autocomplete="off">
      <div class="card" id="tk-list"></div>`,
  });
  const q = sheet.querySelector("#tk-q"), list = sheet.querySelector("#tk-list");
  const choose = (name) => {
    const e = newExercise({ ...(all.find((x) => x.name.toLowerCase() === name.toLowerCase()) || { name }), first_reps: swapping?.reps });
    if (swapping) {
      // Same number of sets as planned; what you already ticked on the old one stays, on the old one.
      const done = swapping.sets.filter((s) => s.done);
      while (e.sets.length < swapping.sets.length - done.length) e.sets.push({ ...e.sets.at(-1), done: false });
      e.sets.length = Math.max(1, swapping.sets.length - done.length);
      e.plan = `Instead of ${swapping.name}`;
      if (done.length) { swapping.sets = done; workout.exercises.splice(index + 1, 0, e); }
      else workout.exercises[index] = e;
    } else workout.exercises.push(e);
    saveDraft();
    haptic();
    drawWorkout();
  };
  const draw = () => {
    const words = q.value.toLowerCase().trim().split(/\s+/).filter(Boolean);
    const hits = all.filter((e) => !used.has(e.name.toLowerCase()) && words.every((w) => `${e.name} ${e.group || ""}`.toLowerCase().includes(w)));
    const row = (e) => `<button class="row stalled-row" type="button" data-name="${attr(e.name)}"><div><div class="what">${esc(e.name)}</div>
      ${e.group ? `<div class="sub">${esc(e.group)}</div>` : ""}</div></button>`;
    const part = (title, items) => (items.length ? `<div class="note-group">${title}</div>${items.map(row).join("")}` : "");
    const typed = q.value.trim();
    const isNew = typed.length > 1 && !all.some((e) => e.name.toLowerCase() === typed.toLowerCase());
    const swaps = swapping && !words.length ? (swapping.swaps || []).filter((n) => !used.has(n.toLowerCase())).map((name) => ({ name })) : [];
    list.innerHTML = part("Works the same muscles", swaps) + part(words.length ? "" : "Done before", hits.filter((e) => e.mine))
      + part(words.length ? "" : "All exercises", hits.filter((e) => !e.mine))
      + (isNew ? `<button class="row row-button" type="button" data-name="${attr(typed)}">Add “${esc(typed)}”</button>` : "")
      || `<div class="row"><span class="secondary">Type the name of your exercise.</span></div>`;
  };
  list.addEventListener("click", (ev) => { const b = ev.target.closest("[data-name]"); if (b) choose(b.dataset.name); });
  q.addEventListener("input", draw);
  draw();
}

// Change a workout that's already saved.
async function editTracked(done) {
  onTracked = done;
  if (trackingNow()) { openTrack(done); return; }
  try {
    const [{ workouts }] = await Promise.all([api("/api/track/day"), loadTrackData()]);
    const w = workouts.at(-1);
    if (!w) { toast("This workout came from Strong, so change it there."); return; }
    workout = { started: w.workout_start.replace(" ", "T"), name: w.name, editing: w.workout_start,
      exercises: w.exercises.map((e) => ({ name: e.name, plan: "", notes: "", last: "", swaps: [],
        sets: e.sets.map((s) => ({ kg: s.weight_kg || "", reps: s.reps, done: true })) })) };
    saveDraft();
    drawWorkout();
  } catch (err) { toast(err.message, "bad"); }
}
