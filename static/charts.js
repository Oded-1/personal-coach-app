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
//   });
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
    const s = o.summary || { value: points[points.length - 1].value, label: longDate(points[points.length - 1].date) };
    rv.innerHTML = `${fmt(s.value)}<span class="u">${o.unit}</span>`;
    rd.textContent = s.label;
  }

  function showPoint(p) {
    rv.innerHTML = `${fmt(p.value)}<span class="u">${o.unit}</span>`;
    const extra = o.detail ? o.detail(p) : "";
    rd.textContent = extra ? `${longDate(p.date)} · ${extra}` : longDate(p.date);
  }

  let geometry = null;   // filled by draw(), used by the pointer handlers

  function draw() {
    const w = Math.max(plot.clientWidth, 200);
    const h = o.height;
    const right = 34, top = 10, bottom = 22;          // room for y labels (right) and dates (bottom)
    const pw = w - right, ph = h - top - bottom;
    if (!points.length) { plot.innerHTML = ""; geometry = null; return; }

    // y range: padded min..max (or 0..max for bars)
    const vals = points.map((p) => p.value);
    if (o.band) vals.push(o.band.low, o.band.high);
    let lo = o.zero ? 0 : Math.min(...vals), hi = Math.max(...vals);
    if (hi === lo) { hi += 1; lo -= o.zero ? 0 : 1; }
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
    const ticks = [lo + (hi - lo) * 0.15, lo + (hi - lo) * 0.5, lo + (hi - lo) * 0.85];
    const tickDec = hi - lo < 5 ? 1 : 0;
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
        return `<rect class="bar" data-i="${i}" x="${x(i) - bw / 2}" y="${top}" width="${bw}" height="${Math.max(2, y(lo) - top)}" rx="${Math.min(4, bw / 2)}"/>`;
      }).join("");
    } else {
      const d = points.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.value).toFixed(1)}`).join(" ");
      svg += `<path class="area" d="${d} L${x(n - 1)},${top + ph} L${x(0)},${top + ph} Z"/>`;
      svg += `<path class="line" pathLength="1" d="${d}"/>`;
      if (n <= 40) svg += points.map((p, i) => `<circle class="dot" cx="${x(i)}" cy="${y(p.value)}" r="2.5"/>`).join("");
      svg += `<circle class="last" cx="${x(n - 1)}" cy="${y(points[n - 1].value)}" r="4.5"/>`;
    }

    // date labels: first, middle, last
    const idx = n > 2 ? [0, Math.floor((n - 1) / 2), n - 1] : n === 2 ? [0, 1] : [0];
    const anchor = (i) => (i === 0 ? "start" : i === n - 1 ? "end" : "middle");
    svg += idx.map((i) => `<text class="xlab" x="${Math.min(Math.max(x(i), 0), pw)}" y="${h - 4}" text-anchor="${anchor(i)}">${niceDate(points[i].date, { day: "numeric", month: "short" })}</text>`).join("");

    // the scrub cursor (hidden until you touch the chart)
    svg += `<line class="cursor" x1="0" x2="0" y1="${top}" y2="${top + ph}" visibility="hidden"/>`;
    svg += `<circle class="cursor-dot" r="6" visibility="hidden"/>`;

    plot.innerHTML = `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" role="img" aria-label="${esc(o.label || "chart")}">${svg}</svg>`;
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
