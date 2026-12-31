// Scrub charts, Apple Health style: a big readout above an SVG chart. Drag a finger
// (or move the mouse) across the chart and the readout shows the exact value and
// date under it; let go and it returns to the summary.
//
// Usage:
//   scrubChart(element, points, {
//     type: "line" | "bar",
//     unit: "kg",
//     decimals: 1,
//     summary: { value: 73.9, label: "7-day average" },  // readout when not scrubbing
//     detail: (p) => "80 kg × 6",                         // optional extra line per point
//     band: { low: 60, high: 70 },                        // optional shaded "normal" range
//     zero: true,                                         // bars: start the y-axis at 0
//     format: (p) => "2 of 3",                            // optional readout instead of value + unit
//   });
// A bar's point can carry `planned`: a pale bar behind it, up to that height.
// points = [{ date: "2026-11-28", value: 74.1 }, …] oldest → newest

function scrubChart(el, points, opts = {}) {
  const o = { type: "line", unit: "", decimals: 1, height: 150, ...opts };
  el.classList.add("scrub");
  el.innerHTML = `
    <div class="readout">
      <div class="rv"></div>
      <div class="rd"></div>
    </div>
    <div class="plot"></div>`;
  const rv = el.querySelector(".rv");
  const rd = el.querySelector(".rd");
  const plot = el.querySelector(".plot");

  const fmt = (v) => (v == null ? "–" : Number(v).toFixed(o.decimals));
  const longDate = (iso) => niceDate(iso, { weekday: "short", day: "numeric", month: "short", year: "numeric" });

  function showSummary() {
    if (!points.length) {
      rv.innerHTML = "–";
      rd.textContent = o.emptyText || "No data yet";
      return;
    }
    if (o.format && !o.summary) { showPoint(points[points.length - 1]); return; }
    const s = o.summary || { value: points[points.length - 1].value, label: longDate(points[points.length - 1].date) };
    rv.innerHTML = s.value === null ? "" : `${fmt(s.value)}<span class="u">${o.unit}</span>`;
    if (s.text) rv.textContent = s.text;
    rd.textContent = s.label;
  }

  function showPoint(p) {
    rv.innerHTML = `${fmt(p.value)}<span class="u">${o.unit}</span>`;
    if (o.format) rv.textContent = o.format(p);
    const extra = o.detail ? o.detail(p) : "";
    const when = o.when ? o.when(p) : longDate(p.date);
    rd.textContent = extra ? `${when} · ${extra}` : when;
  }

  // What a screen reader says instead of the picture.
  function spoken() {
    const say = (p) => `${niceDate(p.date, { day: "numeric", month: "long", year: "numeric" })}: ${o.format ? o.format(p) : `${fmt(p.value)} ${o.unit}`}`;
    return `${o.label || "Chart"}, ${points.length} points. ${say(points[0])}. ${say(points[points.length - 1])}.`;
  }

  let geometry = null;   // filled by draw(), used by the pointer handlers

  function draw() {
    const w = Math.max(plot.clientWidth, 200);
    const h = o.height;
    const right = 34, top = 10, bottom = 22;          // room for y labels (right) and dates (bottom)
    const pw = w - right, ph = h - top - bottom;
    // One point isn't a chart: the readout above says it all.
    if (points.length < (ACCOUNTS ? 2 : 1)) { plot.innerHTML = ""; plot.hidden = ACCOUNTS; geometry = null; return; }

    // y range: padded min..max (or 0..max for bars)
    const vals = points.map((p) => Math.max(p.value, p.planned || 0));
    if (o.band) vals.push(o.band.low, o.band.high);
    let lo = o.zero ? 0 : Math.min(...vals), hi = Math.max(...vals);
    if (hi === lo) {                                      // all the same: a flat line in the middle
      const air = ACCOUNTS ? Math.max(Math.abs(hi) * 0.05, 0.05) : 1;
      hi += air; lo -= o.zero ? 0 : air;
    }
    const pad = (hi - lo) * 0.12;
    if (!o.zero) lo -= pad;
    hi += pad;
    const y = (v) => top + (1 - (v - lo) / (hi - lo)) * ph;

    const n = points.length;
    // Lines are spaced by date, so two weeks off shows as a gap and not as the next day.
    const day = (p) => new Date(p.date + "T12:00:00").getTime();
    const span = day(points[n - 1]) - day(points[0]);
    const slot = pw / n;                                 // bars: one slot per point
    const x = o.type === "bar"
      ? (i) => slot * i + slot / 2
      : (i) => (n === 1 || !span ? pw / 2 : ((day(points[i]) - day(points[0])) / span) * pw);

    // three horizontal grid lines with labels on the right
    const round = ACCOUNTS ? roundTicks(lo, hi, o.zero, o.decimals === 0) : null;
    const ticks = round || [lo + (hi - lo) * 0.15, lo + (hi - lo) * 0.5, lo + (hi - lo) * 0.85];
    const tickDec = round ? Math.max(...ticks.map((t) => (String(t).split(".")[1] || "").length)) : hi - lo < 5 ? 1 : 0;
    let svg = ticks.map((t) => `
      <line class="grid" x1="0" x2="${pw}" y1="${y(t)}" y2="${y(t)}"/>
      <text class="ylab" x="${pw + 6}" y="${y(t) + 4}">${t.toFixed(tickDec)}</text>`).join("");

    if (o.band) {
      svg += `<rect class="band" x="0" width="${pw}" y="${y(o.band.high)}" height="${y(o.band.low) - y(o.band.high)}" rx="4"/>`;
    }

    if (o.type === "bar") {
      const bw = Math.max(3, Math.min(slot * 0.62, 26));
      svg += points.map((p, i) => {
        const top = y(p.value);
        const plan = p.planned ? `<rect class="plan" x="${x(i) - bw / 2}" y="${y(p.planned)}" width="${bw}" height="${y(lo) - y(p.planned)}" rx="${Math.min(4, bw / 2)}"/>` : "";
        if (ACCOUNTS && !p.value) return plan;                 // nothing done: no stub that looks like a bit
        return `${plan}<rect class="bar" data-i="${i}" x="${x(i) - bw / 2}" y="${top}" width="${bw}" height="${Math.max(2, y(lo) - top)}" rx="${Math.min(4, bw / 2)}"/>`;
      }).join("");
    } else {
      const at = (i) => `${x(i).toFixed(1)},${y(points[i].value).toFixed(1)}`;
      const d = points.map((p, i) => `${i ? "L" : "M"}${at(i)}`).join(" ");
      // Over three weeks without a point: a dashed bridge, because nobody knows what happened there.
      const bridge = (i) => ACCOUNTS && i > 0 && day(points[i]) - day(points[i - 1]) > 21.5 * 864e5;
      const solid = points.map((p, i) => `${i && !bridge(i) ? "L" : "M"}${at(i)}`).join(" ");
      svg += points.map((p, i) => (bridge(i) ? `<path class="bridge" d="M${at(i - 1)} L${at(i)}"/>` : "")).join("");
      svg += `<path class="area" d="${d} L${x(n - 1)},${top + ph} L${x(0)},${top + ph} Z"/>`;
      svg += `<path class="line" pathLength="1" d="${solid}"/>`;
      if (n <= 40) svg += points.map((p, i) => `<circle class="dot" cx="${x(i)}" cy="${y(p.value)}" r="2.5"/>`).join("");
      svg += `<circle class="last" cx="${x(n - 1)}" cy="${y(points[n - 1].value)}" r="4.5"/>`;
    }

    // date labels: first, middle, last
    const mid = Math.floor((n - 1) / 2);
    const room = 66;                                       // "30 Dec" plus air; closer labels would overlap
    const idx = n === 1 ? [0] : x(n - 1) - x(0) < room ? [n - 1]
      : n > 2 && x(mid) - x(0) > room && x(n - 1) - x(mid) > room ? [0, mid, n - 1] : [0, n - 1];
    const anchor = (i) => (o.type === "bar" && ACCOUNTS && n < 8 ? "middle" : i === 0 ? "start" : i === n - 1 ? "end" : "middle");
    const when = ACCOUNTS && span > 300 * 864e5 ? { month: "short", year: "numeric" } : { day: "numeric", month: "short" };
    svg += idx.map((i) => `<text class="xlab" x="${Math.min(Math.max(x(i), 0), pw)}" y="${h - 4}" text-anchor="${anchor(i)}">${niceDate(points[i].date, when)}</text>`).join("");

    // the scrub cursor (hidden until you touch the chart)
    svg += `<line class="cursor" x1="0" x2="0" y1="${top}" y2="${top + ph}" visibility="hidden"/>`;
    svg += `<circle class="cursor-dot" r="6" visibility="hidden"/>`;

    plot.innerHTML = `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" role="img" aria-label="${attr(spoken())}">${svg}</svg>`;
    geometry = { x, y, pw, n, slot };
  }

  // --- scrubbing --------------------------------------------------------------------------

  let active = -1;

  function indexAt(clientX) {
    const rect = plot.getBoundingClientRect();
    const px = Math.min(Math.max(clientX - rect.left, 0), geometry.pw);
    if (o.type === "bar") return Math.min(geometry.n - 1, Math.floor(px / geometry.slot));
    let best = 0;                                          // the point nearest to the finger
    for (let i = 1; i < geometry.n; i++) if (Math.abs(geometry.x(i) - px) < Math.abs(geometry.x(best) - px)) best = i;
    return best;
  }

  function scrubTo(i) {
    if (!geometry || i === active) return;
    active = i;
    const svg = plot.querySelector("svg");
    const cx = geometry.x(i), cy = geometry.y(points[i].value);
    const line = svg.querySelector(".cursor"), dot = svg.querySelector(".cursor-dot");
    line.setAttribute("x1", cx); line.setAttribute("x2", cx); line.setAttribute("visibility", "visible");
    if (o.type === "bar") {
      svg.classList.add("scrubbing");
      svg.querySelectorAll(".bar").forEach((b) => b.classList.toggle("on", Number(b.dataset.i) === i));
    } else {
      dot.setAttribute("cx", cx); dot.setAttribute("cy", cy); dot.setAttribute("visibility", "visible");
    }
    showPoint(points[i]);
  }

  function release() {
    active = -1;
    const svg = plot.querySelector("svg");
    if (svg) {
      svg.classList.remove("scrubbing");
      svg.querySelector(".cursor")?.setAttribute("visibility", "hidden");
      svg.querySelector(".cursor-dot")?.setAttribute("visibility", "hidden");
    }
    showSummary();
  }

  // On a phone, scrubbing starts once the finger moves sideways or rests for a moment, so
  // scrolling the page past a chart doesn't make the numbers jump.
  let dragging = false, x0 = 0, rest = null;
  const start = (e) => {
    clearTimeout(rest);
    dragging = true;
    haptic();
    scrubTo(indexAt(e.clientX));
  };
  plot.addEventListener("pointerdown", (e) => {
    if (!geometry) return;
    x0 = e.clientX;
    // Capture = keep getting moves even if the finger slides off the chart.
    // Wrapped in try: it can throw (e.g. for synthetic events) and must never stop the scrub.
    try { plot.setPointerCapture(e.pointerId); } catch { /* fine without capture */ }
    if (e.pointerType !== "touch") { dragging = true; scrubTo(indexAt(e.clientX)); }
    else rest = setTimeout(() => start(e), 160);
  });
  plot.addEventListener("pointermove", (e) => {
    // touch: only while the finger is down; mouse: hovering is enough
    if (!geometry) return;
    if (e.pointerType === "touch" && !dragging) {
      if (rest && Math.abs(e.clientX - x0) > 6) start(e);
      return;
    }
    scrubTo(indexAt(e.clientX));
  });
  const end = () => { clearTimeout(rest); rest = null; dragging = false; release(); };
  plot.addEventListener("pointerup", end);
  plot.addEventListener("pointercancel", end);
  plot.addEventListener("pointerleave", (e) => { if (e.pointerType !== "touch") end(); });

  // Keyboard: arrows walk along the points.
  if (ACCOUNTS && points.length > 1) {
    plot.tabIndex = 0;
    rd.setAttribute("aria-live", "polite");
    plot.addEventListener("keydown", (e) => {
      const step = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
      if (!step || !geometry) return;
      e.preventDefault();
      scrubTo(Math.min(points.length - 1, Math.max(0, (active < 0 ? points.length - (step < 0 ? 0 : 1) : active) + step)));
    });
    plot.addEventListener("blur", release);
  }

  // Redraw when the card changes width (phone rotation, window resize).
  new ResizeObserver(() => { draw(); if (active >= 0) { const i = active; active = -1; scrubTo(i); } }).observe(plot);
  if (!el.dataset.drawn) {                       // the line draws itself in, the first time only
    el.dataset.drawn = "1";
    el.classList.add("fresh");
    setTimeout(() => el.classList.remove("fresh"), 1000);
  }
  draw();
  showSummary();
}

// Two to four round numbers inside lo..hi, for the labels on the side: 60, 65, 70 and not 61.3, 64.8.
function roundTicks(lo, hi, zero, whole) {
  const rough = (hi - lo) / 3;
  const power = 10 ** Math.floor(Math.log10(rough));
  let step = [1, 2, 2.5, 5, 10].map((m) => m * power).find((s) => s >= rough * 0.8);
  if (whole) step = Math.max(1, Math.round(step));
  const out = [];
  for (let t = Math.ceil(lo / step - 1e-9) * step; t <= hi + 1e-9; t += step) out.push(Number(t.toFixed(4)));
  return zero ? out.filter((t) => t > 0) : out;
}
