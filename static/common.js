// Shared helpers for every page (home + plan). Loaded before each page's own script.

const $ = (id) => document.getElementById(id);

// fetch() wrapper: parses JSON and turns error responses into exceptions
// carrying the server's own message ({"error": "..."}).
async function api(path, options = {}) {
  const res = await fetch(path, options);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
  return data;
}

function show(el, text, kind) {
  el.textContent = text;
  el.className = "msg " + (kind || "");
}

function niceDate(iso) {
  // "2026-11-28" → "Sat, Nov 28". T12:00 avoids timezone edge cases shifting the day.
  return new Date(iso + "T12:00:00").toLocaleDateString(undefined, {
    weekday: "short", day: "numeric", month: "short",
  });
}

// Escape text before putting it inside HTML, so a name like "Farmer's <Walk>"
// can never break the page (same idea as ? placeholders in SQL).
function esc(text) {
  const div = document.createElement("div");
  div.textContent = text ?? "";
  return div.innerHTML;
}

// "8-12" → "8–12" (a proper en dash reads better in a list)
const range = (r) => String(r).replace("-", "–");

// One planned day as HTML: lifts, runs and notes. Used by the Today card and
// by every day on the Plan page, so both always look the same.
function dayHtml(day) {
  const parts = [];
  if (day.lifts.length) {
    parts.push('<ul class="plan-list">' + day.lifts.map((l) => {
      const weight = l.weight_kg != null ? ` · ${l.weight_kg} kg` : "";
      const effort = l.effort === "last_set_failure"
        ? '<span class="tag">last set to failure</span>' : "";
      const notes = l.notes ? `<div class="muted small">${esc(l.notes)}</div>` : "";
      return `<li><div><strong>${esc(l.exercise)}</strong>${notes}</div>
        <div class="right">${l.sets} × ${esc(range(l.reps))}${weight}${effort}</div></li>`;
    }).join("") + "</ul>");
  }
  for (const r of day.runs) {
    parts.push(`<div class="run"><strong>🏃 ${esc(r.title)}</strong> · ${r.duration_min} min ·
      HR ${esc(r.heart_rate)}<div class="muted small">${esc(r.details)}</div></div>`);
  }
  if (day.notes) parts.push(`<p class="muted small">${esc(day.notes)}</p>`);
  return parts.join("");
}
