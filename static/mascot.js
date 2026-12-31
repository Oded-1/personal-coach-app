// The coach as a little character: a sky-blue balloon dumbbell with a face. The body and its shadow are
// two small pictures (made by design/mascot/layers.py), the face is drawn on top here, so it can blink and
// change mood. mascot.css moves it. Only in the version with accounts.
//   coachPicture("strict")        the character in one mood
//   coachMoment("happy", "Nice!") a short full-screen reaction between two screens

const COACH_BODY = "/static/coach-body.webp?v=1", COACH_SHADOW = "/static/coach-shadow.webp?v=1";   // new picture = new number
// The character stays invisible until its body has loaded: a face floating alone looks broken.
{
  const img = new Image();
  img.onload = () => document.documentElement.classList.add("coach-ready");
  img.src = COACH_BODY;
}

// The face, drawn flat around 0,0 (x -60 to 60). FACE_PLACE lays it on the tilted front of the dumbbell.
const FACE_PLACE = "matrix(2.185 0.696 0.127 2.753 173.5 482.9)", INK = "#16305c";
// Measured in the approved picture (design/mascot/final.png); design/mascot/compare.html lays the two on top of each other.
const eye = (x, y, rx) => `<g transform="translate(${x} ${y})"><ellipse rx="${rx}" ry="13.800" fill="${INK}"/><ellipse cx="2" cy="-8" rx="3.500" ry="3" fill="#fff" opacity=".16"/><ellipse cx="-7" cy="-3.300" rx="2.800" ry="3.600" fill="#fff"/></g>`;
const LEFT = eye(-29.4, -12.8, 9.2), RIGHT = eye(29.8, -13.2, 10.3);
const line = (d, w = 5.6) => `<path d="${d}" fill="none" stroke="${INK}" stroke-width="${w}" stroke-linecap="round" stroke-linejoin="round"/>`;
const EYES = {
  open: `<g class="m-blink">${LEFT}${RIGHT}</g>`,
  look: `<g class="m-look">${LEFT}${RIGHT}</g>`,
  smile: line("M-38-9q9-14 18 0") + line("M19-9q10-14 20 0"),
  wink: `<g class="m-blink">${LEFT}</g>` + line("M19-11q10 9 20 0"),
  shut: line("M-37-20l15 8-15 8") + line("M38-20l-16 8 16 8"),
};
const MOUTH = {
  smile: line("M-17 9a17 17 0 0 0 34 0"),
  grin: `<path d="M-20 8h40a20 21 0 0 1-40 0z" fill="${INK}" stroke="${INK}" stroke-width="4" stroke-linejoin="round"/><path d="M-11 23q11-8 22 0-4 6-11 6t-11-6z" fill="#ff7a86"/>`,
  stern: line("M-14 23q14-12 28 0"),
  small: `<ellipse cx="4" cy="18" rx="5.500" ry="5" fill="${INK}"/>`,
  effort: `<rect x="-17" y="9" width="34" height="15" rx="7" fill="#fff" stroke="${INK}" stroke-width="4.500"/><path d="M-15 16.500h30M-6 10v13M6 10v13" stroke="${INK}" stroke-width="2"/>`,
};
const BROWS = {
  angry: line("M-37-37l18 8", 6.5) + line("M41-38l-21 8", 6.5),
  worried: line("M-37-32l15-7", 5) + line("M40-31l-17-8", 5),
  curious: line("M-36-33h16", 5) + line("M20-41q10-7 20 0", 5),
  proud: line("M-37-36l17 5", 5.5) + line("M40-37l-19 5", 5.5),
};
const CHEEKS = '<g fill="#ff8fb0" opacity=".55"><ellipse cx="-39" cy="10" rx="6.500" ry="5.500"/><ellipse cx="45" cy="9" rx="8" ry="5.500"/></g>';

// Small things floating around it, on the same 860 x 760 canvas as the body.
const floating = (x, y, size, i, cls, inner) => `<g transform="translate(${x} ${y}) scale(${size})"><g class="${cls}" style="--i: ${i}">${inner}</g></g>`;
const HEART = (x, y, i, size = 5) => floating(x, y, size, i, "m-float", '<path d="M0 0c-5-7-14-1-9 6l9 8 9-8c5-7-4-13-9-6z" fill="#ff5c7a"/>');
const SPARK = (x, y, i, c) => floating(x, y, 5, i, "m-twinkle", `<path d="M0-9l2.500 6.500 6.500 2.500-6.500 2.500-2.500 6.500-2.500-6.500-6.500-2.500 6.500-2.500z" fill="${c}"/>`);
const DROP = (x, y, i) => floating(x, y, 5, i, "m-drop", '<path d="M0-7q6 7 6 10a6 6 0 0 1-12 0q0-3 6-10z" fill="#4db4ff" stroke="#fff" stroke-width="1"/>');
const DOT = (x, y, i, r) => floating(x, y, 1, i, "m-dot", `<circle r="${r}" fill="#8e8e93"/>`);
const PUFF = (x, y, i) => floating(x, y, 5, i, "m-puff", '<g fill="#aeb4bf"><circle r="6"/><circle cx="8" cy="2" r="4.500"/><circle cx="-7" cy="3" r="4"/></g>');
const WIND = '<g class="m-wind" stroke="#8e8e93" stroke-width="16" stroke-linecap="round"><path d="M690 560h120"/><path d="M640 620h150"/><path d="M700 680h90"/></g>';

// face = drawn on the dumbbell, around = floating next to it. The movement of each mood is in mascot.css.
const MOODS = {
  hello: { face: CHEEKS + EYES.open + MOUTH.grin },
  listen: { face: EYES.open + MOUTH.smile },
  happy: { face: CHEEKS + EYES.smile + MOUTH.grin, around: SPARK(90, 110, 0, "#ff9f0a") + SPARK(330, 40, 1, "#34c759") + SPARK(800, 50, 2, "#ff5c7a") + SPARK(690, 620, 3, "#af52de") },
  care: { face: CHEEKS + BROWS.worried + EYES.open + MOUTH.smile, around: HEART(330, 60, 0) },
  gentle: { face: CHEEKS + EYES.smile + MOUTH.smile, around: HEART(110, 110, 0) + HEART(320, 40, 1, 6.5) + HEART(810, 60, 2) },
  direct: { face: EYES.wink + MOUTH.grin },
  strict: { face: BROWS.angry + EYES.open + MOUTH.stern, around: PUFF(110, 130, 0) + PUFF(370, 70, 1) },
  think: { face: BROWS.curious + EYES.look + MOUTH.small, around: DOT(330, 125, 0, 13) + DOT(290, 70, 1, 21) + DOT(215, 5, 2, 32) },
  muscle: { face: BROWS.proud + EYES.open + MOUTH.grin, around: SPARK(90, 110, 0, "#ff9f0a") + SPARK(810, 40, 1, "#ff9f0a") },
  strength: { face: BROWS.angry + EYES.shut + MOUTH.effort, around: DROP(60, 170, 0) + DROP(340, 60, 1) },
  running: { face: EYES.open + MOUTH.grin, around: WIND },
  fat_loss: { face: CHEEKS + EYES.open + MOUTH.grin, around: SPARK(90, 110, 0, "#34c759") + SPARK(690, 640, 1, "#34c759") },
  health: { face: CHEEKS + EYES.smile + MOUTH.smile, around: '<g transform="translate(300 40) scale(4.500)"><g class="m-sun"><circle r="11" fill="#ffcc00"/><path d="M0-18v-5M0 18v5M-18 0h-5M18 0h5M-13-13l-4-4M13-13l4-4M-13 13l-4 4M13 13l4 4" stroke="#ffcc00" stroke-width="4" stroke-linecap="round"/></g></g>' },
};

function coachPicture(mood, size = 120) {
  const name = MOODS[mood] ? mood : "listen", m = MOODS[name];
  return `<div class="mascot ${name}" style="--w: ${size}px" aria-hidden="true">
    <img class="m-shadow" src="${COACH_SHADOW}" alt="">
    <div class="m-body"><img src="${COACH_BODY}" alt=""><svg viewBox="0 0 860 760"><g transform="${FACE_PLACE}">${m.face}</g></svg></div>
    ${m.around ? `<svg viewBox="0 0 860 760">${m.around}</svg>` : ""}
  </div>`;
}

// A reaction that fills the screen for a moment: fades in, stays, fades out. Tap = skip the rest.
// covered = what to do once it hides the page (drawing the next screen), so nobody sees that happen.
// stay = keep covering the page, because another page is about to open.
const MOMENT_FADE = 240;                                  // the same as .moment's transition in mascot.css
async function coachMoment(mood, title, text = "", { ms = 1300, stay = false, covered = null } = {}) {
  const wait = (t) => new Promise((r) => setTimeout(r, t));
  const el = document.createElement("div");
  el.className = `moment ${mood}`;
  el.setAttribute("role", "status");
  el.innerHTML = `<div>${coachPicture(mood, 210)}<h2>${esc(title)}</h2>${text ? `<p>${esc(text)}</p>` : ""}</div>`;
  const skipped = new Promise((r) => { el.onclick = r; });
  document.body.append(el);
  void el.offsetWidth;                                    // so the fade starts from invisible
  el.classList.add("in");
  haptic(mood === "happy" ? "success" : "tap");
  await wait(MOMENT_FADE);
  try {
    await Promise.all([covered?.(), Promise.race([wait(ms), skipped])]);
  } catch (err) { el.remove(); throw err; }
  if (stay) return;
  el.classList.remove("in");
  el.classList.add("bye");
  await wait(MOMENT_FADE);
  el.remove();
}

// "Your coach is working": the character writing, with lines that change. Stops when it's removed.
function coachWorking(box, title, lines, note = "") {
  box.innerHTML = `<div class="coach-working" role="status">${coachPicture("think", 170)}<h2>${esc(title)}</h2><p class="cw-line">${esc(lines[0])}</p>${note ? `<p class="footnote secondary">${esc(note)}</p>` : ""}</div>`;
  const line = box.querySelector(".cw-line");
  let n = 0;
  const timer = setInterval(() => {
    if (!line.isConnected) { clearInterval(timer); return; }
    n = (n + 1) % lines.length;
    line.textContent = lines[n];
    line.classList.remove("in");
    void line.offsetWidth;
    line.classList.add("in");
  }, 2600);
}
