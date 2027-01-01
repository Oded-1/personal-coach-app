// Track a workout: start from today's plan or empty, tick off sets, swap an exercise when the
// machine is taken, Finish. Every tap is saved on the phone first (localStorage), so no signal
// in the gym or a closed app loses nothing; the server gets it once, on Finish (app/tracker.py).

const TRACK_KEY = `track-${document.body.dataset.me || "me"}`;
const LIST_KEY = `${TRACK_KEY}-list`;               // the plan + exercise list, for a gym without signal

const MOVED_KEY = `${TRACK_KEY}-moved`;             // you know how to move an exercise: stop saying it

const keep = {
  get(key) { try { return JSON.parse(localStorage.getItem(key)); } catch { return null; } },
  set(key, value) { try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* full or private: it still works while open */ } },
  drop(key) { try { localStorage.removeItem(key); } catch { /* same */ } },
};

// {started, opened, name, note, exercises: [{name, plan, last, swaps, load, hold, sets: [{kg, reps, sec, done}]}], editing, changed}
let workout = keep.get(TRACK_KEY);
let trackData = null;                    // the answer of /api/track
let onTracked = () => {};

// The workout you're in the middle of. One from an earlier day where nothing got ticked was
// never really started, so it goes away instead of standing in front of today's.
function trackingNow() {
  const w = keep.get(TRACK_KEY);
  if (!w) return null;
  const old = (w.opened || w.started.slice(0, 10)) < isoDate(new Date());
  if (old && !w.editing && !w.exercises.some((e) => e.sets.some((s) => s.done))) { keep.drop(TRACK_KEY); return null; }
  return w;
}
const saveWorkout = () => { workout.changed = true; keep.set(TRACK_KEY, workout); };
const localTime = (d) => `${isoDate(d)}T${d.toTimeString().slice(0, 8)}`;
const kgText = (kg) => (kg === 0 ? "bodyweight" : kg < 0 ? `${-kg} kg help` : `${kg} kg`);
const nSets = (n) => `${n} set${n === 1 ? "" : "s"}`;

// Ticked and total sets, for "4 of 12 sets".
const setsDone = (w) => w.exercises.reduce((n, e) => n + e.sets.filter((s) => s.done).length, 0);
const setsAll = (w) => w.exercises.reduce((n, e) => n + e.sets.length, 0);
const setsLine = (w) => (setsAll(w) ? `${setsDone(w)} of ${nSets(setsAll(w))}` : "No exercises yet");

// The button to go on: green with a live dot, so it can't be mistaken for "Track workout".
const continueButton = (w = trackingNow()) => `<button class="tk-go" type="button" data-track><i class="tk-live"></i><span>${continueLabel()}</span><small>${setsLine(w)}</small></button>`;

// The same on every page: a card above the tab bar while a workout is going on.
function drawTrackBar() {
  const w = ACCOUNTS ? trackingNow() : null;
  document.body.classList.toggle("tracking", !!w);
  let bar = $("track-bar");
  if (!w) { bar?.remove(); return; }
  if (!bar) {
    bar = document.createElement("button");
    bar.id = "track-bar";
    bar.type = "button";
    bar.onclick = () => { haptic(); openTrack(onTracked); };
    document.body.append(bar);
  }
  bar.innerHTML = `<i class="tk-live"></i><span class="tb-text"><b>${esc(w.name)}</b><small>${setsLine(w)}</small></span><span class="tb-go">Continue</span>`;
}
// Something about the workout changed: the card, and whatever this page shows.
function tracked() { drawTrackBar(); onTracked(); }

function continueLabel() {
  const w = trackingNow(), day = w.started.slice(0, 10);
  if (w.editing) return "Finish your changes";
  return day === isoDate(new Date()) ? "Continue workout" : `Continue ${niceDate(day, { weekday: "long" })}'s workout`;
}

function lastText(last, e = {}) {
  if (!last?.length) return "";
  if (e.hold) return last.some((s) => s.seconds) ? `Last time ${last.map((s) => s.seconds || "–").join(", ")} sec` : "";
  if (last.every((s) => !s.weight_kg)) return `Last time ${last.map((s) => s.reps).join(", ")} reps`;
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
    return { kg: kg === 0 ? "" : kg, reps: e.hold ? 1 : e.first_reps ?? l?.reps ?? 10, sec: e.hold ? l?.seconds ?? e.hold : undefined, done: false };
  });
  const plan = e.sets ? `Plan ${trackDose(e)}${e.weight_kg ? ` · ${e.weight_kg} kg` : ""}` : "";
  const startLight = e.load === "weight" && !last.length && !e.weight_kg && !document.body.classList.contains("experienced");
  const notes = e.hold && /^hold (for )?\d+ sec(ond)?s?\.?$/i.test(e.notes || "") ? "" : e.notes || "";      // the plan line says it
  return { name: e.name, plan, notes, last: lastText(last, e), swaps: e.swaps || [], reps: e.hold ? undefined : e.first_reps, load: e.load, hold: e.hold, startLight, sets };
}

// "3 × 10–12", and "2 × 20 sec" for a plank.
const trackDose = (e) => (e.hold ? `${e.sets} × ${e.hold} sec` : doseText(e));

// --- starting --------------------------------------------------------------------------------------

// opts.day: for a day that's over ("I did it"), with that day's plan as opts.lifts and opts.title.
// opts.extra: today's plan is already done, this is one more workout.
// opts.marked: already marked as done, only the details are missing.
async function openTrack(done, opts = {}) {
  onTracked = done;
  workout = trackingNow();
  if (workout) {
    if (opts.day && opts.day !== workout.started.slice(0, 10)) toast("Finish this one first.");
    trackData = keep.get(LIST_KEY);
    loadTrackData().catch(() => {});
    drawWorkout();
    return;
  }
  const wait = openLoading("Track workout", "Getting your plan…");
  try { await loadTrackData(); }
  catch (err) {
    if (gone(wait)) return;
    trackData = keep.get(LIST_KEY);
    if (!trackData || (trackData.day !== isoDate(new Date()) && !opts.lifts)) {
      const sheet = openSheet({ title: "Track workout", body: `<p>${esc(err.message)}</p>`,
        foot: `<button class="button filled large" type="button" data-retry>Try again</button>` });
      sheet.querySelector("[data-retry]").onclick = () => openTrack(done, opts);
      return;
    }
  }
  if (!gone(wait)) drawStart(opts);
}

async function loadTrackData() {
  trackData = { ...(await api("/api/track", { timeoutMs: 15000, quiet: true })), day: isoDate(new Date()) };
  keep.set(LIST_KEY, trackData);
}

const knownExercise = (name) => trackData?.known?.find((x) => x.name.toLowerCase() === name.toLowerCase());

// The planned lifts of another day, with what the exercise list knows about them.
const plannedFrom = (lifts) => lifts.map((l) => {
  const k = knownExercise(l.exercise);
  const seconds = String(l.reps) === "1" ? Number(l.notes.match(/(\d+)\s*s(ec|\b)/i)?.[1]) || k?.hold || null : null;     // like exercises.hold_seconds
  return { swaps: [], last: [], ...k, name: l.exercise, sets: l.sets, reps: l.reps, weight_kg: l.weight_kg, notes: l.notes,
    first_reps: parseInt(l.reps, 10) || null, hold: seconds };
});

function drawStart({ day, lifts, title, extra, marked } = {}) {
  const today = isoDate(new Date());
  const past = day && day !== today;
  const p = extra ? [] : lifts ? plannedFrom(lifts) : trackData.planned;
  const name = shortTitle(title || trackData.title);
  const when = past ? niceDate(day, { weekday: "long", day: "numeric", month: "long" }) : "";
  const sheet = openSheet({
    title: p.length ? name : extra ? "Another workout" : "Track workout",
    body: p.length ? `<p class="footnote secondary">${past ? `For ${when}.` : "Today's plan."} You can swap, add or remove anything after you start.</p>
      <ul class="tk-plan">${p.map((e) => `<li><span>${esc(e.name)}</span><span class="secondary">${trackDose(e)}</span></li>`).join("")}</ul>`
      : `<p>${past ? `For ${when}. ` : extra || trackData.planned.length ? "" : "No exercises planned for today. "}Start empty and add what you ${past ? "did" : "do"}.</p>`,
    foot: `${p.length ? `<button class="button filled large" type="button" data-use>${past || marked ? "Fill in what I did" : "Use this workout"}</button>` : ""}
      <button class="button large${p.length ? "" : " filled"}" type="button" data-empty>${p.length ? (past || marked ? "I did something else" : "Do something else") : "Start"}</button>
      ${p.length && !marked ? `<button class="tk-quiet" type="button" data-just>Just mark it as done, without details</button>` : ""}`,
  });
  const begin = (exercises, called) => {
    const now = localTime(new Date());
    workout = { started: past ? day + now.slice(10) : now, opened: today, name: called, exercises };
    saveWorkout();
    haptic();
    drawWorkout();
    tracked();                                  // Today now says "Continue"
  };
  const use = sheet.querySelector("[data-use]");
  if (use) use.onclick = () => begin(p.map(newExercise), name);
  sheet.querySelector("[data-empty]").onclick = () => { begin([], "Workout"); pickExercise(null); };
  const just = sheet.querySelector("[data-just]");
  if (just) just.onclick = () => busy(just, async () => {
    await markDone(day || today);
    closeSheet(sheet);
    tracked();
  }).catch((err) => toast(err.message, "bad"));
}

// Done, in your own words: a workout without details, or a walk without a watch.
async function markDone(day) {
  await api("/api/checkin", postJson({ status: "done", date: day }));
  haptic("success");
  toast("Well done!");
}

// --- the workout itself ------------------------------------------------------------------------------

const ticked = () => setsDone(workout);
const allSets = () => setsAll(workout);
const showsKg = (e) => e.load !== "body" || e.kg || e.sets.some((s) => Number(s.kg));       // just you: no weight to fill in, unless you ask
const countField = (e) => (e.hold ? "sec" : "reps");

function setRow(e, s, j) {
  const label = `set ${j + 1}`, f = countField(e);
  return `<div class="tk-set${s.done ? " done" : ""}" data-set="${j}">
    <span class="tk-n">${j + 1}</span>
    ${showsKg(e) ? `<input data-f="kg" type="number" inputmode="decimal" step="0.5" min="-200" max="1000" value="${attr(String(s.kg))}" placeholder="–" aria-label="Weight in kg, ${label}">` : ""}
    <input data-f="${f}" type="number" inputmode="numeric" min="1" max="1000" value="${attr(String(s[f] ?? ""))}" placeholder="–" aria-label="${e.hold ? "Seconds" : "Reps"}, ${label}">
    <button class="tk-tick" type="button" data-tick aria-pressed="${s.done}" aria-label="Done, ${label}">${icon("check", 20)}</button>
  </div>`;
}

let menuFor = null;                               // the exercise whose ⋯ is open
let noteFor = null;                               // the exercise you're writing a note for

const exerciseDone = (e) => e.sets.every((s) => s.done);

function exerciseHtml(e, i) {
  const kg = showsKg(e), noting = e.note || noteFor === e;
  const sub = [e.plan?.replace(/^Plan /, ""), e.last].filter(Boolean).join(" · ");
  return `<section class="tk-ex${exerciseDone(e) ? " all" : ""}" data-ex="${i}">
    <div class="tk-top">
      <div class="tk-name" data-hold><span class="tk-num"><b>${i + 1}</b>${icon("check", 15)}</span><h3>${esc(e.name)}</h3></div>
      <button class="tk-note${e.note ? " on" : ""}" type="button" data-note aria-expanded="${!!noting}" aria-label="Note for your coach about ${attr(e.name)}">${icon("note", 21)}</button>
    </div>
    <div class="tk-more-info">${sub ? `<p class="tk-sub">${esc(sub)}</p>` : ""}${e.notes ? `<p class="tk-sub">${esc(e.notes)}</p>` : ""}
    ${noting ? `<textarea class="tk-note-text" rows="1" maxlength="300" placeholder="Note for your coach" aria-label="Note for your coach about ${attr(e.name)}">${esc(e.note || "")}</textarea>` : ""}
    <div class="tk-sets${kg ? "" : " one"}">
      <div class="tk-cols" aria-hidden="true"><span>Set</span>${kg ? "<span>kg</span>" : ""}<span>${countField(e)}</span><span></span></div>
      ${e.sets.map((s, j) => setRow(e, s, j)).join("")}</div>
    <div class="tk-actions"><button type="button" data-add-set>+ Set</button><button type="button" data-swap>Swap</button>
      <button type="button" class="tk-dots" data-menu aria-expanded="${menuFor === e}" aria-label="More for ${attr(e.name)}">${icon("more", 20)}</button></div>
    ${menuFor === e ? `<div class="tk-menu">
      ${e.sets.length > 1 ? '<button type="button" data-less>Remove a set</button>' : ""}
      ${kg ? "" : '<button type="button" data-kg>Add weight</button>'}
      ${i ? '<button type="button" data-up>Move up</button>' : ""}
      <button type="button" class="negative" data-remove>Remove exercise</button></div>` : ""}</div>
  </section>`;
}

let trackScroll = 0;                              // where you were, for coming back from the exercise list

function workoutHint() {
  if (!workout.exercises.length) return `<p class="secondary">Add your first exercise.</p>`;
  const day = workout.started.slice(0, 10), past = day !== isoDate(new Date());
  return `<p class="footnote secondary">${past ? `${niceDate(day, { weekday: "long", day: "numeric", month: "long" })}. ` : ""}${workout.editing ? "Change what's not right, then save."
    : past ? "Tap ✓ on every set you did." : "Tap ✓ after each set."}${
    !past && !ticked() && workout.exercises.some((e) => e.startLight) ? " New exercise? Start light: at the end you could still do 2 or 3 more." : ""}${
    workout.exercises.length > 1 && !keep.get(MOVED_KEY) ? " Hold an exercise's name to move it." : ""}</p>`;
}

// showIndex = scroll to this exercise (you just added it).
function drawWorkout(showIndex = null) {
  const open = current?.sheet.querySelector(".tk")?.parentElement;
  if (open) trackScroll = open.scrollTop;
  menuFor = noteFor = null;
  const sheet = openSheet({
    title: workout.name, wide: true, guard: true, swipe: !workout.editing,      // a new workout is kept when you close it
    onDismiss: leaveWorkout,
    body: `<div class="tk">
      ${workoutHint()}
      <div class="tk-all"></div>
      <button class="tk-add" type="button" id="tk-add">+ Add exercise</button>
      ${workout.note ? `<input class="note-input" id="tk-note" placeholder="Note for your coach" aria-label="Note for your coach about the workout" maxlength="300" autocomplete="off" value="${attr(workout.note)}">` : ""}
      <button class="tk-quiet negative" type="button" id="tk-drop">Delete this workout</button>
    </div>`,
    foot: `<button class="button filled large" type="button" id="tk-finish"></button>`,
  });
  sheet.classList.add("tk-sheet");
  sheet.querySelector(".fs-head").insertAdjacentHTML("afterend", '<div class="tk-bar" aria-hidden="true"><span></span></div>');
  const body = sheet.querySelector(".fs-body"), list = body.querySelector(".tk-all");
  drawAllSets(sheet);
  body.scrollTop = trackScroll;
  if (showIndex != null) list.children[showIndex]?.scrollIntoView({ block: "center" });
  holdToMove(sheet, body, list);

  // Tapping a number selects it, so you type the new one straight over it.
  body.addEventListener("focusin", (ev) => { if (ev.target.dataset.f) ev.target.select(); });
  body.addEventListener("input", (ev) => {
    if (ev.target.id === "tk-note") { workout.note = ev.target.value; saveWorkout(); return; }
    if (ev.target.matches(".tk-note-text")) {
      const box = ev.target.closest("[data-ex]"), e = workout.exercises[Number(box.dataset.ex)];
      e.note = ev.target.value;
      noteFor = e;                                // emptied it: the field stays while you're in it
      box.querySelector("[data-note]").classList.toggle("on", !!e.note.trim());
      growNote(ev.target);
      saveWorkout();
      return;
    }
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
        input.closest(".tk-sets").querySelector(`[data-set="${j}"] [data-f="kg"]`).value = input.value;
      });
      delete s.follows;
    }
    if (s.done && wrongIn(e, s)) {                // emptied after the ✓: it isn't done until there's a number
      s.done = false;
      drawTick(input.closest("[data-set]"), e, s);
      drawFinish(sheet);
    }
    saveWorkout();
  });
  body.addEventListener("click", (ev) => {
    const b = ev.target.closest("button");
    if (!b) return;
    if (b.id === "tk-add") { trackScroll = body.scrollTop; pickExercise(null); return; }
    if (b.id === "tk-drop") { deleteWorkout(sheet, b); return; }
    const box = b.closest("[data-ex]");
    if (!box) return;
    const i = Number(box.dataset.ex), e = workout.exercises[i];
    if ("tick" in b.dataset) { tick(sheet, b); return; }
    if ("swap" in b.dataset) { trackScroll = body.scrollTop; pickExercise(i); return; }
    if ("menu" in b.dataset) {
      const was = workout.exercises.indexOf(menuFor);
      menuFor = menuFor === e ? null : e;
      if (was >= 0 && was !== i) drawOneExercise(sheet, was);
      drawOneExercise(sheet, i);
      return;
    }
    if ("note" in b.dataset) {
      noteFor = noteFor === e && !e.note ? null : e;
      const text = drawOneExercise(sheet, i).querySelector(".tk-note-text");
      text?.focus({ preventScroll: true });
      text?.setSelectionRange(text.value.length, text.value.length);
      return;
    }
    if ("up" in b.dataset) { menuFor = null; moveExercise(i, i - 1); drawAllSets(sheet); list.children[i - 1].scrollIntoView({ block: "nearest" }); return; }
    if ("remove" in b.dataset) {
      if (e.sets.some((s) => s.done) && !confirm(`Remove ${e.name}? Its ticked sets go too.`)) return;
      workout.exercises.splice(i, 1);
      saveWorkout();
      drawAllSets(sheet);
      return;
    }
    if ("addSet" in b.dataset) {
      if (e.sets.length >= 30) { toast("That's the most sets for one exercise."); return; }
      const l = e.sets.at(-1);
      e.sets.push({ kg: l?.kg ?? "", reps: l?.reps ?? "", sec: l?.sec, done: false });
    } else if ("less" in b.dataset) {
      const open = e.sets.findLastIndex((s) => !s.done);          // one you didn't do goes first
      e.sets.splice(open < 0 ? e.sets.length - 1 : open, 1);
    } else if ("kg" in b.dataset) e.kg = true;
    saveWorkout();
    drawOneExercise(sheet, i);
  });
  sheet.querySelector("#tk-finish").onclick = (ev) => finish(sheet, ev.currentTarget);
}

// Only what changed is drawn again, so nothing jumps or blinks.
function drawAllSets(sheet) {
  sheet.querySelector(".tk-all").innerHTML = workout.exercises.map(exerciseHtml).join("");
  sheet.querySelectorAll(".tk-note-text").forEach(growNote);
  drawFinish(sheet);
}
function drawOneExercise(sheet, i) {
  const list = sheet.querySelector(".tk-all");
  list.children[i].outerHTML = exerciseHtml(workout.exercises[i], i);
  list.children[i].querySelectorAll(".tk-note-text").forEach(growNote);
  drawFinish(sheet);
  return list.children[i];
}
function growNote(el) { el.style.height = "auto"; el.style.height = `${el.scrollHeight}px`; }

// --- hold a name to move the exercise ----------------------------------------------------------------

function moveExercise(from, to) {
  workout.exercises.splice(to, 0, ...workout.exercises.splice(from, 1));
  keep.set(MOVED_KEY, true);
  saveWorkout();
}

// Hold: every exercise folds to its name, so the whole list fits, and the one you hold follows your
// finger. The others make room with transforms; the list itself changes only when you let go
// (moving the element you're touching makes phones drop the touch).
function holdToMove(sheet, body, list) {
  let timer = null, drag = null, x0 = 0, y0 = 0;

  const place = () => {
    const last = list.children.length - 1;
    const moved = Math.max(-drag.from * drag.step, Math.min((last - drag.from) * drag.step, drag.y - drag.y0 + body.scrollTop - drag.scroll0));
    const to = drag.from + Math.round(moved / drag.step);
    drag.card.style.transform = `translateY(${moved}px) scale(1.03)`;
    if (to === drag.to) return;
    drag.to = to;
    haptic();
    [...list.children].forEach((c, k) => {
      if (c === drag.card) return;
      const shift = k > drag.from && k <= to ? -1 : k < drag.from && k >= to ? 1 : 0;
      c.style.transform = shift ? `translateY(${shift * drag.step}px)` : "";
    });
  };
  // Near the top or bottom edge the list scrolls along.
  const edge = () => {
    if (!drag) return;
    const r = body.getBoundingClientRect(), speed = drag.y < r.top + 50 ? -7 : drag.y > r.bottom - 50 ? 7 : 0;
    const first = list.getBoundingClientRect().top + drag.pad, last = first + list.children.length * drag.step;
    if ((speed < 0 && first < r.top + 10) || (speed > 0 && last > r.bottom - 10)) { body.scrollTop += speed; place(); }
    drag.frame = requestAnimationFrame(edge);
  };
  const start = (card) => {
    document.activeElement?.blur?.();
    const before = card.getBoundingClientRect().top;
    sheet.classList.add("sorting");
    const from = [...list.children].indexOf(card);
    const step = list.children[1].offsetTop - list.children[0].offsetTop;
    // Folding moves everything, so scroll (or add room on top) until the card is under the finger again.
    list.style.paddingBottom = `${body.clientHeight}px`;
    let off = card.getBoundingClientRect().top - before;
    body.scrollTop += off;
    off = card.getBoundingClientRect().top - before;
    const pad = Math.max(0, -off);
    list.style.paddingTop = `${pad}px`;
    card.classList.add("held");
    drag = { card, from, to: from, step, pad, y: y0, y0, scroll0: body.scrollTop };
    haptic();
    place();
    drag.frame = requestAnimationFrame(edge);
  };
  const stop = (drop) => {
    clearTimeout(timer);
    timer = null;
    if (!drag) return;
    const { from, to, frame } = drag;
    cancelAnimationFrame(frame);
    drag = null;
    sheet.classList.remove("sorting");
    list.style.padding = "";
    if (drop && to !== from) { moveExercise(from, to); haptic(); }
    drawAllSets(sheet);
    const card = list.children[drop ? to : from];
    card.scrollIntoView({ block: "center" });
    card.classList.add("landed");
  };
  body.addEventListener("pointerdown", (ev) => {
    const name = ev.target.closest("[data-hold]");
    if (!name || ev.button || !ev.isPrimary || drag || workout.exercises.length < 2) return;
    x0 = ev.clientX; y0 = ev.clientY;
    clearTimeout(timer);
    timer = setTimeout(() => { timer = null; if (name.isConnected) start(name.closest("[data-ex]")); }, 380);
  });
  body.addEventListener("pointermove", (ev) => {
    if (timer && Math.hypot(ev.clientX - x0, ev.clientY - y0) > 10) { clearTimeout(timer); timer = null; }     // scrolling
    if (drag) { drag.y = ev.clientY; place(); }
  });
  body.addEventListener("pointerup", () => stop(true));
  body.addEventListener("pointercancel", () => stop(false));
  body.addEventListener("pointerleave", (ev) => { if (ev.pointerType === "mouse") stop(true); });
  body.addEventListener("touchmove", (ev) => { if (drag && ev.cancelable) ev.preventDefault(); }, { passive: false });     // it's a drag, not a scroll
  body.addEventListener("contextmenu", (ev) => { if (ev.target.closest("[data-hold]")) ev.preventDefault(); });
}

// Closed with ✕ or a swipe. A new workout is kept; changes to a saved one are kept or dropped.
function leaveWorkout() {
  if (workout.editing) {
    if (workout.changed && !confirm("Leave without saving your changes?")) { drawWorkout(); return; }
    workout = null;
    keep.drop(TRACK_KEY);
  } else if (!workout.exercises.length) {
    workout = null;
    keep.drop(TRACK_KEY);
  }                                               // otherwise it's kept: the card above the tab bar says so
  tracked();
}

function find(el) {
  const e = workout.exercises[Number(el.closest("[data-ex]").dataset.ex)];
  return [e, e.sets[Number(el.closest("[data-set]").dataset.set)]];
}

// What's wrong with this set's numbers: the field, or null.
function wrongIn(e, s) {
  const n = Number(s[countField(e)]), kg = Number(s.kg);
  return !(Math.round(n) >= 1 && n <= 1000) ? countField(e) : !(kg >= -200 && kg <= 1000) ? "kg" : null;
}

function drawTick(row, e, s) {
  row.closest("[data-ex]").classList.toggle("all", exerciseDone(e));
  row.classList.toggle("done", s.done);
  row.querySelector("[data-tick]").setAttribute("aria-pressed", String(s.done));
}

function tick(sheet, b) {
  const [e, s] = find(b);
  const row = b.closest("[data-set]");
  if (!s.done) {
    const wrong = wrongIn(e, s);
    const noKg = !wrong && e.load === "weight" && s.kg === "" && !e.askedKg;       // asked once: some machines show no number
    if (noKg) e.askedKg = true;
    if (wrong || noKg) {
      row.querySelector(`[data-f="${wrong || "kg"}"]`).focus();
      toast(noKg ? "How many kg? If you don't know, tap ✓ again." : wrong === "kg" ? "That weight can't be right." : wrong === "sec" ? "How many seconds?" : "How many reps?");
      return;
    }
  }
  s.done = !s.done;
  drawTick(row, e, s);
  if (s.done) { haptic(); document.activeElement?.blur?.(); }                      // the keyboard goes away
  saveWorkout();
  drawFinish(sheet);
}

function drawFinish(sheet) {
  const n = ticked(), all = allSets(), word = workout.editing ? "Save" : "Finish";
  const b = sheet.querySelector("#tk-finish");
  b.textContent = !n ? word : n < all ? `${word} · ${n} of ${all} sets` : `${word} · ${nSets(n)}`;
  b.disabled = !all;
  b.classList.toggle("filled", n > 0);           // loud only once there's something to finish
  sheet.querySelector(".tk-bar span").style.width = `${all ? (n / all) * 100 : 0}%`;
  // The next set to do gets a blue ✓, so you find your place again after a rest.
  sheet.querySelector(".tk-set.next")?.classList.remove("next");
  if (!workout.editing) sheet.querySelector(".tk-set:not(.done)")?.classList.add("next");
}

async function deleteWorkout(sheet, b) {
  if (!confirm("Delete this workout? You can't get it back.")) return;
  if (workout.editing) {
    try { await busy(b, () => api("/api/track/delete", postJson({ workout_start: workout.editing })), "Deleting…"); }
    catch (err) { toast(err.message, "bad"); return; }
  }
  workout = null;
  keep.drop(TRACK_KEY);
  closeSheet(sheet);
  toast("Workout deleted");
  tracked();
}

async function finish(sheet, b) {
  if (b.dataset.busy) return;
  const n = ticked(), open = allSets() - n;
  if (!n && workout.editing) { toast("Nothing is ticked. To remove it, use “Delete this workout”."); return; }
  if (!n) {
    // Did everything and never touched a ✓: the most likely mistake the first time.
    if (workout.exercises.some((e) => e.sets.some((s) => wrongIn(e, s)))) { toast("Tap ✓ on the sets you did."); return; }
    if (!confirm(`You haven't ticked anything yet. Did you do ${open === 1 ? "this set" : `all ${open} sets`} as written?`)) return;
    workout.exercises.forEach((e) => e.sets.forEach((s) => { s.done = true; }));
    saveWorkout();
    drawWorkout();
    sheet = current.sheet;
    b = sheet.querySelector("#tk-finish");
  } else if (open && !confirm(`${open} set${open === 1 ? " isn't" : "s aren't"} ticked, so ${open === 1 ? "it won't" : "they won't"} be saved. ${workout.editing ? "Save" : "Finish"}?`)) return;
  const editing = workout.editing;
  const body = {
    started_at: workout.started, name: workout.name, note: (workout.note || "").trim(),
    exercises: workout.exercises.map((e) => ({
      name: e.name, note: e.note || "",
      sets: e.sets.filter((s) => s.done).map((s) => ({ weight_kg: Number(s.kg) || 0, reps: e.hold ? 1 : Math.round(Number(s.reps)), ...(e.hold && Number(s.sec) >= 1 ? { seconds: Math.round(Number(s.sec)) } : {}) })),
    })).filter((e) => e.sets.length),
  };
  try {
    const r = await busy(b, () => api("/api/track", { ...postJson(body), timeoutMs: 20000, quiet: true }));
    workout = null;
    keep.drop(TRACK_KEY);
    haptic("success");
    tracked();
    if (gone(sheet)) return;
    if (editing) { closeSheet(sheet); toast("Changes saved"); }
    else drawSummary(r);
  } catch (err) {
    toast(err.kind === "offline" || err.kind === "timeout" ? "No connection. Your workout is safe on your phone: tap Finish again later." : err.message, "bad");
  }
}

function drawSummary(r) {
  // "spot" bests (best when done later in the workout) are for the charts: here "best" means best.
  const best = r.first ? [] : r.prs.filter((p) => p.kind !== "spot");
  const kg = r.volume_kg ? `<div><div class="v">${int(r.volume_kg)}</div><div class="k">kg lifted</div></div>` : "";
  const sheet = openSheet({
    title: r.first ? "Your first workout!" : "Workout saved",
    body: `<div class="hero">${coachPicture(best.length ? "muscle" : "happy", 130)}</div><div class="stats tk-stats${kg ? "" : " two"}"><div><div class="v">${r.exercises}</div><div class="k">exercise${r.exercises === 1 ? "" : "s"}</div></div>
      <div><div class="v">${r.sets}</div><div class="k">set${r.sets === 1 ? "" : "s"}</div></div>${kg}</div>
      ${best.length ? `<p>🏆 New best: ${best.map((p) => `${esc(p.exercise)}, ${esc(p.set)}`).join(" · ")}</p>` : ""}
      <p class="footnote secondary">${r.first ? "Next time you'll see these numbers here, so you know where to start." : "Your coach sees this and uses it for your next plan."}</p>`,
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
    onDismiss: () => drawWorkout(),
    body: `${swapping ? `<p class="footnote secondary">Instead of ${esc(swapping.name)}</p>` : ""}
      <input class="note-input" id="tk-q" type="search" placeholder="Search or type a new one" aria-label="Search exercises" maxlength="80" autocomplete="off">
      <div class="card" id="tk-list"></div>`,
  });
  const q = sheet.querySelector("#tk-q"), list = sheet.querySelector("#tk-list");
  const choose = (name) => {
    const e = newExercise({ ...(knownExercise(name) || { name }), first_reps: swapping?.reps });
    let at = index;
    if (swapping) {
      // Same number of sets as planned; what you already ticked on the old one stays, on the old one.
      const done = swapping.sets.filter((s) => s.done);
      while (e.sets.length < swapping.sets.length - done.length) e.sets.push({ ...e.sets.at(-1), done: false });
      e.sets.length = Math.max(1, swapping.sets.length - done.length);
      e.plan = `Instead of ${swapping.name}`;
      if (done.length) { swapping.sets = done; at = index + 1; workout.exercises.splice(at, 0, e); }
      else workout.exercises[index] = e;
    } else at = workout.exercises.push(e) - 1;
    saveWorkout();
    haptic();
    drawWorkout(at);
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

// Change a workout that's already saved. Two on one day: ask which.
async function editTracked(done, day = isoDate(new Date())) {
  onTracked = done;
  if (trackingNow()) { openTrack(done, { day }); return; }
  try {
    const [{ workouts }] = await Promise.all([api(`/api/track/day?day=${day}`), loadTrackData()]);
    if (!workouts.length) { toast("This workout came from Strong, so change it there."); return; }
    if (workouts.length === 1) { editOne(workouts[0]); return; }
    const sheet = openSheet({ title: "Which workout?", body: `<div class="card">${workouts.map((w, i) => `<button class="row stalled-row" type="button" data-w="${i}">
      <div><div class="what">${esc(w.name)}</div><div class="sub">${w.workout_start.slice(11, 16)} · ${esc(w.exercises.map((e) => e.name).join(", "))}</div></div></button>`).join("")}</div>` });
    sheet.querySelectorAll("[data-w]").forEach((b) => { b.onclick = () => editOne(workouts[b.dataset.w]); });
  } catch (err) { toast(err.message, "bad"); }
}

function editOne(w) {
  workout = { started: w.workout_start.replace(" ", "T"), opened: isoDate(new Date()), name: w.name, note: w.note, editing: w.workout_start,
    exercises: w.exercises.map((e) => {
      const k = knownExercise(e.name), hold = e.sets.some((s) => s.seconds) || (k?.hold && e.sets.every((s) => s.reps === 1)) ? k?.hold || 20 : null;
      return { name: e.name, note: e.note, plan: "", notes: "", last: "", swaps: k?.swaps || [], load: k?.load, hold,
        sets: e.sets.map((s) => ({ kg: s.weight_kg || "", reps: s.reps, sec: hold ? s.seconds ?? "" : undefined, done: true })) };
    }) };
  trackScroll = 0;
  keep.set(TRACK_KEY, workout);
  drawWorkout();
}

// --- shared by Today and Week ----------------------------------------------------------------------------

// A walk or run planned next to a workout: the watch ticks it off, or you do.
function alsoRunHtml(day, runs, checkin) {
  const left = day.runs.slice(runs.length);
  if (!left.length || !day.lifts.length) return "";
  const names = esc(left.map((r) => r.title).join(", "));
  return checkin?.status === "done" ? `<div class="state-line done also">${icon("check", 16)}<span><strong>Done</strong> · ${names}</span><button class="button small" type="button" data-undo>Undo</button></div>`
    : `<button class="row row-button quiet" type="button" data-did>I did this too: ${names}</button>`;
}

// The bars: workouts, and walks or runs under the name the plan gives them.
function weekRowsHtml(s) {
  const titles = s.days.filter((d) => d.runs_planned).map((d) => d.title);
  const walks = titles.filter((t) => /walk/i.test(t)).length;
  const label = !walks ? "Runs" : titles.some((t) => !/walk/i.test(t) || /run/i.test(t)) ? "Walks and runs" : "Walks";
  const row = (name, x) => (x.planned ? progressRow(name, x.done, x.planned)
    : `<div class="prow-top"><span>${name}</span><span class="count">${x.done}</span></div>`);       // extra: never "1 of 0"
  return ((s.lifts.planned || s.days.some((d) => d.lifted)
    ? row("Workouts", s.lifts.planned ? s.lifts : { done: s.days.filter((d) => d.lifted).length }) : "")
    + (s.runs.planned || s.runs.done ? row(label, s.runs) : "")) || `<p class="secondary">Nothing planned this week.</p>`;
}

// "Next: Monday · Full body A", or "" when nothing is coming.
async function nextUp() {
  const today = isoDate(new Date()), later = new Date();
  later.setDate(later.getDate() + 7);
  for (const day of [today, isoDate(later)]) {
    const p = await api(`/api/plan?day=${day}`, { quiet: true });
    const d = p.days.find((x) => x.date > today && (x.lifts.length || x.runs.length));
    if (d) return `Next: ${d.weekday} · ${shortTitle(d.title)}`;
  }
  return "";
}

drawTrackBar();
addEventListener("pageshow", (e) => { if (e.persisted) drawTrackBar(); });      // back to a page the browser kept
