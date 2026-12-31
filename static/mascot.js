// The coach as a little character: a kettlebell with a face. Drawn here in code (one SVG per
// mood), moved by mascot.css. Only in the version with accounts.
//   coachSvg("strict")            the picture
//   coachMoment("happy", "Nice!") a short full-screen reaction between two screens

const HAND = (x, y) => `<circle cx="${x}" cy="${y}" r="6.5" fill="#0a63d6"/>`;
const ARM = (d, cls = "") => `<path class="${cls}" d="${d}" fill="none" stroke="#0a63d6" stroke-width="8" stroke-linecap="round"/>`;

const EYES = {
  open: '<g class="m-blink"><ellipse cx="46" cy="75" rx="8" ry="9.500" fill="#fff"/><ellipse cx="74" cy="75" rx="8" ry="9.500" fill="#fff"/><circle cx="47" cy="76" r="4.600" fill="#10233f"/><circle cx="73" cy="76" r="4.600" fill="#10233f"/><circle cx="48.700" cy="74" r="1.500" fill="#fff"/><circle cx="74.700" cy="74" r="1.500" fill="#fff"/></g>',
  up: '<g><ellipse cx="46" cy="75" rx="8" ry="9.500" fill="#fff"/><ellipse cx="74" cy="75" rx="8" ry="9.500" fill="#fff"/><g class="m-look"><circle cx="46" cy="74" r="4.600" fill="#10233f"/><circle cx="74" cy="74" r="4.600" fill="#10233f"/></g></g>',
  smile: '<g fill="none" stroke="#10233f" stroke-width="4" stroke-linecap="round"><path d="M39 77q7-9 14 0"/><path d="M67 77q7-9 14 0"/></g>',
  shut: '<g fill="none" stroke="#10233f" stroke-width="4" stroke-linecap="round"><path d="M39 72l10 4-10 4"/><path d="M81 72l-10 4 10 4"/></g>',
};
const MOUTH = {
  smile: '<path d="M50 92q10 9 20 0" fill="none" stroke="#10233f" stroke-width="4" stroke-linecap="round"/>',
  grin: '<path d="M47 90h26q-2 14-13 14t-13-14z" fill="#10233f"/><path d="M53 100q7-4 14 0-3 4-7 4t-7-4z" fill="#ff7a86"/>',
  flat: '<path d="M52 95h16" stroke="#10233f" stroke-width="4" stroke-linecap="round"/>',
  stern: '<path d="M50 98q10-8 20 0" fill="none" stroke="#10233f" stroke-width="4" stroke-linecap="round"/>',
  small: '<ellipse cx="60" cy="95" rx="4" ry="3.500" fill="#10233f"/>',
};
const CHEEKS = '<g fill="#ff8fa3" opacity=".75"><ellipse cx="34" cy="88" rx="6" ry="4"/><ellipse cx="86" cy="88" rx="6" ry="4"/></g>';
const ANGRY = '<g stroke="#10233f" stroke-width="5" stroke-linecap="round"><path d="M37 60l15 7"/><path d="M83 60l-15 7"/></g>';
const BAND = '<path d="M20.500 66q39.500-17 79 0l-1.500-8q-38-16-76 0z" fill="#ff3b30"/><path class="m-tail" d="M99 62l15-6-4 9 6 5-17-1z" fill="#d92a20"/>';
const DOWN_L = ARM("M22 86q-12 6-10 20") + HAND(12, 107), DOWN_R = ARM("M98 86q12 6 10 20") + HAND(108, 107);
const HIPS = ARM("M22 84q-18 8-8 20l10 4") + ARM("M98 84q18 8 8 20l-10 4");
const HEART = (x, y, i) => `<path class="m-float" style="--i: ${i}" d="M${x} ${y}c-5-7-14-1-9 6l9 8 9-8c5-7-4-13-9-6z" fill="#ff5c7a"/>`;
const SPARK = (x, y, i, c) => `<path class="m-twinkle" style="--i: ${i}" d="M${x} ${y - 9}l2.500 6.500 6.500 2.500-6.500 2.500-2.500 6.500-2.500-6.500-6.500-2.500 6.500-2.500z" fill="${c}"/>`;
const BAR = (y, plate) => `<path d="M-12 ${y}h144" stroke="#8e8e93" stroke-width="5" stroke-linecap="round"/><g fill="#3a3a3c"><rect x="-10" y="${y - plate}" width="9" height="${plate * 2}" rx="3"/><rect x="121" y="${y - plate}" width="9" height="${plate * 2}" rx="3"/></g><g fill="#ff9f0a"><rect x="0" y="${y - plate + 5}" width="7" height="${plate * 2 - 10}" rx="3"/><rect x="113" y="${y - plate + 5}" width="7" height="${plate * 2 - 10}" rx="3"/></g>`;

// before = behind the body, after = in front of it
const MOODS = {
  hello: { eyes: "open", mouth: "grin", after: CHEEKS + DOWN_L + `<g class="m-wave">${ARM("M98 84q16-4 18-24") + HAND(116, 58)}</g>` },
  listen: { eyes: "open", mouth: "smile", after: DOWN_L + DOWN_R },
  happy: { eyes: "smile", mouth: "grin", after: CHEEKS + ARM("M23 80q-16-6-18-26") + HAND(5, 52) + ARM("M97 80q16-6 18-26") + HAND(115, 52) + SPARK(4, 18, 0, "#ff9f0a") + SPARK(118, 10, 1, "#34c759") + SPARK(100, -8, 2, "#ff5c7a") + SPARK(20, -8, 3, "#af52de") },
  care: { eyes: "open", mouth: "smile", after: CHEEKS + DOWN_L + ARM("M98 86q4 14-20 22") + HAND(76, 109) + HEART(108, 38, 0) },
  gentle: { eyes: "smile", mouth: "smile", after: CHEEKS + ARM("M22 88q2 16 24 18") + ARM("M98 88q-2 16-24 18") + '<path class="m-beat" d="M60 105c-6-8-17-1-11 7l11 10 11-10c6-8-5-15-11-7z" fill="#ff5c7a"/>' + HEART(14, 34, 0) + HEART(108, 26, 1) },
  direct: { eyes: "open", mouth: "smile", after: DOWN_L + `<g class="m-thumb">${ARM("M98 88q14 2 16-10")}<path d="M108 66q0-14 5-14t4 12h8q4 0 3 4l-2 11q-1 4-5 4h-10q-4 0-4-4z" fill="#ffd25e" stroke="#e0a92e" stroke-width="1.500"/></g>` },
  strict: { eyes: "open", mouth: "stern", after: BAND + ANGRY + HIPS + '<g class="m-steam" fill="none" stroke="#ff3b30" stroke-width="4" stroke-linecap="round"><path d="M8 40q-6-6 0-12"/><path d="M112 40q6-6 0-12"/></g>' },
  think: { eyes: "up", mouth: "small", after: ARM("M22 88q0 18 22 20") + '<g transform="translate(0 6)"><rect x="34" y="98" width="38" height="30" rx="4" fill="#fff" stroke="#c7c7cc" stroke-width="2"/><rect x="46" y="95" width="14" height="6" rx="3" fill="#8e8e93"/><g stroke="#007aff" stroke-width="3" stroke-linecap="round" class="m-lines"><path pathLength="1" d="M41 107h24"/><path pathLength="1" d="M41 114h18"/><path pathLength="1" d="M41 121h22"/></g></g>' + `<g class="m-write">${ARM("M98 88q6 18-18 22")}<path d="M70 124l13-13 4 4-13 13-6 2z" fill="#ff9f0a"/></g>` + '<g class="m-idea"><circle cx="104" cy="22" r="3.500" fill="#8e8e93"/><circle cx="113" cy="10" r="5.500" fill="#8e8e93"/></g>' },
  muscle: { eyes: "smile", mouth: "grin", after: CHEEKS + `<g class="m-flex">${ARM("M23 82q-22 2-20-20")}<circle cx="6" cy="74" r="9" fill="#0a63d6"/>${HAND(5, 56)}</g><g class="m-flex">${ARM("M97 82q22 2 20-20")}<circle cx="114" cy="74" r="9" fill="#0a63d6"/>${HAND(115, 56)}</g>` + SPARK(-4, 34, 0, "#ff9f0a") + SPARK(124, 34, 1, "#ff9f0a") },
  strength: { eyes: "shut", mouth: "grin", after: `<g class="m-press">${ARM("M23 78q-20-20-9-62") + ARM("M97 78q20-20 9-62")}${BAR(14, 17)}${HAND(14, 15)}${HAND(106, 15)}</g>` },
  running: { eyes: "open", mouth: "grin", run: true, after: ARM("M24 86q-14 0-16-12", "m-swing") + ARM("M96 86q12 6 18-6", "m-swing b") + '<g class="m-wind" stroke="#8e8e93" stroke-width="4" stroke-linecap="round"><path d="M-14 60h18"/><path d="M-18 78h14"/><path d="M-12 96h16"/></g>' },
  fat_loss: { eyes: "open", mouth: "smile", run: true, after: CHEEKS + DOWN_L + ARM("M98 86q14 0 14-14") + '<g><path d="M108 58q-9-5-13 3t6 17q4 2 7 0 3 2 7 0 10-9 6-17t-13-3z" fill="#ff3b30"/><path d="M108 58q0-6 5-8" stroke="#6b4a2b" stroke-width="3" fill="none" stroke-linecap="round"/><path d="M110 53q6-6 11-2-4 5-11 2z" fill="#34c759"/></g>' },
  health: { eyes: "smile", mouth: "smile", after: CHEEKS + ARM("M22 88q-14 4-22-4") + HAND(-1, 83) + ARM("M98 88q14 4 22-4") + HAND(121, 83) + '<g class="m-sun"><circle cx="112" cy="8" r="11" fill="#ffcc00"/><g stroke="#ffcc00" stroke-width="4" stroke-linecap="round"><path d="M112-10v-5M112 26v5M94 8h-5M130 8h5M99-5l-4-4M125-5l4-4M99 21l-4 4M125 21l4 4"/></g></g>' },
};

function coachSvg(mood, size = 120) {
  const m = MOODS[mood] || MOODS.listen, id = `mg-${mood}`;
  const leg = (x, cls) => `<g class="${cls}"><path d="M${x} 116v16" stroke="#0a4fae" stroke-width="8" stroke-linecap="round"/><ellipse cx="${x + (x < 60 ? -3 : 3)}" cy="135" rx="9" ry="5" fill="#10233f"/></g>`;
  return `<svg class="mascot ${mood}" viewBox="-24 -26 168 172" width="${size}" height="${size}" aria-hidden="true">
    <defs><linearGradient id="${id}" x1="0" y1="0" x2="0.3" y2="1"><stop offset="0" stop-color="#5db2ff"/><stop offset="1" stop-color="#0a7aff"/></linearGradient></defs>
    <ellipse class="m-shadow" cx="60" cy="140" rx="36" ry="4" fill="#000" opacity=".16"/>
    <g class="${m.run ? "m-legs" : ""}">${leg(46, "la")}${leg(74, "lb")}</g>
    <g class="m-body">
      <path d="M38 50C30 8 90 8 82 50" fill="none" stroke="#0a63d6" stroke-width="13" stroke-linecap="round"/>
      <circle cx="60" cy="82" r="42" fill="url(#${id})"/><path d="M30 66q4-12 17-17" fill="none" stroke="#fff" stroke-width="7" stroke-linecap="round" opacity=".35"/>
      ${EYES[m.eyes]}${MOUTH[m.mouth]}${m.after}
    </g></svg>`;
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
  el.innerHTML = `<div>${coachSvg(mood, 210)}<h2>${esc(title)}</h2>${text ? `<p>${esc(text)}</p>` : ""}</div>`;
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
  box.innerHTML = `<div class="coach-working" role="status">${coachSvg("think", 170)}<h2>${esc(title)}</h2><p class="cw-line">${esc(lines[0])}</p>${note ? `<p class="footnote secondary">${esc(note)}</p>` : ""}</div>`;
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
