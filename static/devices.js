// Connecting a watch: the same choices and steps in the setup (welcome.js) and in Settings.

const WATCHES = {
  garmin: ["Garmin", "Any Garmin watch"],
  fitbit: ["Fitbit", "Fitbit Air and other Fitbits"],
  apple: ["Apple Watch", "Through an app on your iPhone"],
};

function watchListHtml(status) {
  if (status.device) {
    // An Apple Watch only counts once something arrived: picking it here is just the first step.
    const waiting = status.device === "apple" && !status.last_synced;
    return `<div class="row"><span>${esc(status.name)}</span><span class="value${waiting ? "" : " positive"}">${waiting ? "Not finished yet" : "Connected ✓"}</span></div>
      <div class="row"><span>Last data</span><span class="value">${status.last_synced ? timeAgo(status.last_synced) : waiting ? "Waiting for your iPhone" : "Not yet"}</span></div>
      ${status.device === "apple" ? '<button class="row row-button" type="button" data-watch-pick="apple">Show the steps again…</button>' : '<button class="row row-button" type="button" data-watch-sync>Sync now</button>'}
      <button class="row row-button negative" type="button" data-watch-off>Disconnect</button>`;
  }
  const ready = { garmin: true, fitbit: status.fitbit_ready, apple: status.apple_ready };
  return Object.entries(WATCHES).map(([k, [name, sub]]) => `<button class="row stalled-row" type="button" data-watch-pick="${k}"${ready[k] ? "" : " disabled"}>
    <div><div class="what">${name}</div><div class="sub">${ready[k] ? sub : "Not ready yet"}</div></div>${ready[k] ? icon("right", 14) : ""}</button>`).join("");
}

// Draws the list into `box`; changed(status) runs after every change.
function drawWatches(box, status, changed) {
  box.innerHTML = watchListHtml(status);
  const update = (s) => { document.body.classList.toggle("no-watch", !s.device); drawWatches(box, s, changed); changed?.(s); };
  box.querySelectorAll("[data-watch-pick]").forEach((b) => {
    b.onclick = () => ({ garmin: connectGarmin, fitbit: connectFitbit, apple: connectApple })[b.dataset.watchPick](status, update);
  });
  box.querySelector("[data-watch-sync]")?.addEventListener("click", (e) => syncWatch(e.target, update));
  box.querySelector("[data-watch-off]")?.addEventListener("click", (e) => {
    if (!confirm("Disconnect your watch? What's already here stays.")) return;
    busy(e.target, async () => update(await api("/api/devices/none", { method: "POST" })), "Disconnecting…").catch((err) => toast(err.message, "bad"));
  });
}

async function syncWatch(btn, update) {
  await busy(btn, async () => {
    try {
      const r = await api("/api/sync", { method: "POST", timeoutMs: 180000 });
      const { sleep, activities } = r.counts;
      toast(`Got ${sleep} night${sleep === 1 ? "" : "s"} and ${activities} activit${activities === 1 ? "y" : "ies"}`);
      update(await api("/api/devices"));
    } catch (err) { toast(err.message, "bad"); }
  }, "Getting your data…");
}

const stepsHtml = (steps) => `<ol class="how">${steps.map((s) => `<li>${s}</li>`).join("")}</ol>`;

function connectGarmin(status, update) {
  const sheet = openSheet({
    title: "Connect Garmin", guard: true,
    body: `${stepsHtml([
      `Open <a href="${attr(status.garmin_key_page)}" target="_blank" rel="noopener">Garmin's key page</a> and log in to Garmin there.`,
      "Create a personal API key and copy it. It's like a spare key that can only read your data.",
      "Paste it here.",
    ])}
      <input class="note-input" id="g-key" type="password" placeholder="Your Garmin key" aria-label="Your Garmin key" autocomplete="off" autocapitalize="off" spellcheck="false">
      <p class="footnote secondary">We never see your Garmin password. You can delete the key at Garmin whenever you want.</p>`,
    foot: `<button class="button filled large" type="button" id="g-save">Connect</button>`,
  });
  sheet.querySelector("#g-save").onclick = (e) => busy(e.currentTarget, async () => {
    const key = sheet.querySelector("#g-key").value.trim();
    if (!key) { toast("Paste your key first."); return; }
    const s = await api("/api/devices/garmin", { ...postJson({ key }), timeoutMs: 60000 });
    haptic("success");
    toast("Garmin connected. Getting your last 30 days…");
    closeSheet(sheet);
    update(s);
    api("/api/sync", { method: "POST" }).then(async () => update(await api("/api/devices"))).catch((err) => toast(err.message, "bad"));
  }, "Checking…").catch((err) => toast(err.message, "bad"));
}

function connectFitbit() {
  const sheet = openSheet({
    title: "Connect Fitbit",
    body: `${stepsHtml([
      "You need a normal Google account that's signed in to the Google Health app (it used to be the Fitbit app).",
      "On the next page pick that account.",
      "Google says it hasn't checked this app. That's right: it's a private one. Tap Advanced, then continue.",
      "Tick all the boxes: sleep, health and activity.",
    ])}
      <p class="footnote secondary">Read only: this app can't change anything in your Google account, and you can stop it there at any time.</p>`,
    foot: `<button class="button filled large" type="button" id="f-go">Continue to Google</button>`,
  });
  sheet.querySelector("#f-go").onclick = (e) => busy(e.currentTarget, async () => {
    const { url } = await api("/api/devices/fitbit", { method: "POST" });
    location.href = url;
  }, "Opening…").catch((err) => toast(err.message, "bad"));
}

// Says what it takes first: looking at it shouldn't already connect it.
function connectApple(status, update) {
  if (status.device === "apple") return appleSteps(status, update);
  const sheet = openSheet({
    title: "Connect Apple Watch",
    body: `<p>Apple only lets apps on your iPhone read your health data, so a small app called Health Auto Export sends it here.</p>
      <p style="margin-top: 12px">It takes about 5 minutes, once, and it's the most work of the three. Sending by itself needs that app's paid version.</p>
      <p style="margin-top: 12px">Not your thing? Ask somebody to help, or do it another day in Settings.</p>`,
    foot: `<button class="button filled large" type="button" id="a-go">Show me the steps</button>`,
  });
  sheet.querySelector("#a-go").onclick = () => appleSteps(status, update);
}

async function appleSteps(status, update) {
  if (status.device === "apple" && !confirm("This makes a new key, so you'll have to paste it again on your iPhone. Go on?")) return;
  const wait = openLoading("Connect Apple Watch", "Making your key…");
  let c;
  try { c = await api("/api/devices/apple", { method: "POST" }); }
  catch (err) { closeSheet(wait); toast(err.message, "bad"); return; }
  if (gone(wait)) return;
  const copy = (name, value) => `<div class="copy-row"><div><div class="footnote secondary">${esc(name)}</div><div class="mono">${esc(value)}</div></div>
    <button class="button" type="button" data-copy="${attr(value)}">Copy</button></div>`;
  const sheet = openSheet({
    title: "Connect Apple Watch", wide: true, guard: true,
    onDismiss: async () => update(await api("/api/devices").catch(() => status)),
    body: `${stepsHtml([
        "Install <strong>Health Auto Export</strong> from the App Store and let it read Sleep, Heart Rate Variability, Resting Heart Rate, Steps and Workouts.",
        "In it, make a new automation of the type <strong>REST API</strong>, and paste this address:",
      ])}
      ${copy("Address", c.url)}
      <ol class="how" start="3"><li>Add these three headers. Each has a name and a value:</li></ol>
      ${Object.entries(c.headers).map(([k, v]) => copy("Name", k) + copy("Value", v)).join("")}
      <ol class="how" start="4"><li>Data type <strong>Health Metrics</strong>, with only the five above. Format JSON, version 2, Summarize on, grouped by day.</li>
      <li>Make a second automation just like it with data type <strong>Workouts</strong>.</li>
      <li>Tap a manual export in the app to test it. Then come back here.</li></ol>
      <p class="footnote secondary">These values are your personal key: don't share them. Your iPhone has to be unlocked to send, so last night can arrive a bit after you wake up.</p>`,
    foot: `<button class="button filled large" type="button" id="a-check">Check if something arrived</button>`,
  });
  sheet.querySelectorAll("[data-copy]").forEach((b) => {
    b.onclick = async () => { toast(await copyText(b.dataset.copy) ? "Copied" : "Couldn't copy. Hold the text to select it."); };
  });
  sheet.querySelector("#a-check").onclick = (e) => busy(e.currentTarget, async () => {
    const s = await api("/api/devices");
    if (!s.last_synced) { toast("Nothing yet. Run the export in Health Auto Export, then check again.", "bad"); return; }
    haptic("success");
    toast("It works! Your data is coming in.");
    closeSheet(sheet);
    update(s);
  }, "Checking…").catch((err) => toast(err.message, "bad"));
}

// Back from Google's page: ?watch=fitbit or ?watch=failed.
async function watchResult() {
  const result = new URLSearchParams(location.search).get("watch");
  if (!result) return;
  history.replaceState(null, "", location.pathname);
  if (result === "fitbit") { haptic("success"); toast("Fitbit connected. Your last 30 days are coming in."); return; }
  const { error } = await api("/api/devices/error").catch(() => ({}));
  toast(error || "That didn't work. Try again.", "bad");
}
