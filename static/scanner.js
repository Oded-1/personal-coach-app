// Live barcode scanner: a full-screen camera sheet that reads a product barcode.
//
//   Scanner.open({
//     onCode(digits)   { … },   // "7290000066318": read twice in a row, check digit OK
//     onCancel(info)   { … },   // {reason: "closed"} (✕) or {reason: "no-camera", detail}
//   });
//
// reason "no-camera" means "the live scanner can't help here": camera blocked or missing,
// the decoder failed to load, or the "Type it instead" button. The Food tab then offers its
// typed-barcode / label-photo fallbacks. Every way out stops the camera.
//
// Decoding: Chrome/Android have a built-in BarcodeDetector (fast, free). iPhone Safari
// doesn't, so there we use zxing-wasm (v3.1.9 from npm, MIT, vendored in
// static/vendor/zxing-wasm/). It's loaded only when the scanner first opens, because the
// .wasm file is ~1 MB and most page loads never scan anything.
//
// No external files at runtime: the library would fetch its .wasm from jsDelivr by
// default; the locateFile override below points it at our own copy instead.

(function () {
  const VENDOR = "/static/vendor/zxing-wasm/";
  const NATIVE_FORMATS = ["ean_13", "ean_8", "upc_a", "upc_e"];
  const ZXING_FORMATS = ["EAN13", "EAN8", "UPCA", "UPCE"];
  const FRAME_GAP_MS = 90;          // wait between decodes: ~8-10 reads a second
  const DECODER_WAIT_MS = 20000;    // the ~1 MB reader didn't arrive by then: offer typing instead
  const MAX_CROP_WIDTH = 800;       // shrink big crops: faster, and barcodes stay readable

  // --- check digits --------------------------------------------------------------------
  // A misread almost always breaks the check digit, so we only accept codes that pass it.

  // EAN-13, EAN-8 and UPC-A share one rule (GTIN): weights 3,1,3,1… from the right,
  // skipping the check digit; the check digit brings the sum up to a multiple of 10.
  function gtinValid(code) {
    if (!/^\d{8}$|^\d{12,13}$/.test(code)) return false;
    const digits = code.split("").map(Number);
    const check = digits.pop();
    let sum = 0;
    digits.reverse().forEach((d, i) => { sum += d * (i % 2 === 0 ? 3 : 1); });
    return (10 - (sum % 10)) % 10 === check;
  }

  // UPC-E is a squeezed UPC-A (zeros removed). Its check digit belongs to the full UPC-A,
  // so expand it first (standard rule, keyed on the 6th data digit), then check that.
  function upcEToA(code) {
    const d = code.split("");
    const [ns, d1, d2, d3, d4, d5, d6, check] = d;
    let body;
    if ("012".includes(d6)) body = `${d1}${d2}${d6}0000${d3}${d4}${d5}`;
    else if (d6 === "3") body = `${d1}${d2}${d3}00000${d4}${d5}`;
    else if (d6 === "4") body = `${d1}${d2}${d3}${d4}00000${d5}`;
    else body = `${d1}${d2}${d3}${d4}${d5}0000${d6}`;
    return `${ns}${body}${check}`;
  }

  function codeValid(code, isUpcE) {
    if (isUpcE) return /^[01]\d{7}$/.test(code) && gtinValid(upcEToA(code));
    return gtinValid(code);
  }

  // --- decoders: native BarcodeDetector, else zxing-wasm --------------------------------------
  // Both end up as one function: canvas → {code, upcE} or null.

  let decoderPromise = null;   // made once per page, reused by later scans

  async function nativeDecoder() {
    if (!("BarcodeDetector" in window)) return null;
    try {
      const supported = await window.BarcodeDetector.getSupportedFormats();
      const formats = NATIVE_FORMATS.filter((f) => supported.includes(f));
      if (!formats.includes("ean_13")) return null;   // not useful for groceries
      const detector = new window.BarcodeDetector({ formats });
      return async (canvas) => {
        const found = await detector.detect(canvas);
        const hit = found[0];
        return hit ? { code: hit.rawValue, upcE: hit.format === "upc_e" } : null;
      };
    } catch {
      return null;   // some browsers expose it but throw: fall back to zxing
    }
  }

  function loadScript(src) {
    return new Promise((resolve, reject) => {
      const s = document.createElement("script");
      s.src = src;
      s.onload = resolve;
      s.onerror = () => reject(new Error("Couldn't load the barcode reader."));
      document.head.appendChild(s);
    });
  }

  async function zxingDecoder() {
    if (!window.ZXingWASM) await loadScript(`${VENDOR}zxing-reader.iife.js`);
    const Z = window.ZXingWASM;
    // locateFile is Emscripten's hook for "where is file X?". Send the .wasm to our copy;
    // fireImmediately downloads + compiles it now, so the first frame isn't slow.
    await Z.prepareZXingModule({
      overrides: {
        locateFile: (path, prefix) => (path.endsWith(".wasm") ? `${VENDOR}${path}` : prefix + path),
      },
      fireImmediately: true,
    });
    const ctxCache = new WeakMap();
    return async (canvas) => {
      let ctx = ctxCache.get(canvas);
      if (!ctx) { ctx = canvas.getContext("2d", { willReadFrequently: true }); ctxCache.set(canvas, ctx); }
      const image = ctx.getImageData(0, 0, canvas.width, canvas.height);
      const results = await Z.readBarcodes(image, {
        formats: ZXING_FORMATS,
        tryHarder: true,           // slower per frame, but finds tilted/blurry codes
        maxNumberOfSymbols: 1,
      });
      const hit = results.find((r) => r.isValid);
      return hit ? { code: hit.text, upcE: hit.format === "UPCE" } : null;
    };
  }

  function getDecoder() {
    if (!decoderPromise) {
      decoderPromise = (async () => (await nativeDecoder()) || zxingDecoder())();
      decoderPromise.catch(() => { decoderPromise = null; });   // allow a retry next time
    }
    return decoderPromise;
  }

  // --- styles (kept here so the scanner is one self-contained file) -----------------------------

  const CSS = `
  .scanner { position: fixed; inset: 0; z-index: 100; background: #000; color: #fff;
    font-family: var(--font); overflow: hidden; touch-action: none; animation: fadein 0.2s var(--ease); }
  .scanner video { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
  /* The framing box: a clear window, everything around it dimmed by a huge shadow. */
  .scanner .scan-box { position: absolute; left: 50%; top: 42%; transform: translate(-50%, -50%);
    width: min(80vw, 420px); aspect-ratio: 16 / 9; border-radius: 16px;
    box-shadow: 0 0 0 100vmax rgba(0, 0, 0, 0.5); outline: 2px solid rgba(255, 255, 255, 0.9);
    transition: outline-color 0.15s var(--ease); }
  .scanner .scan-box.hit { outline-color: var(--green); }
  .scanner .scan-box::after { content: ""; position: absolute; left: 8%; right: 8%; top: 50%; height: 2px;
    border-radius: 1px; background: rgba(255, 59, 48, 0.7); }
  .scanner .scan-hint { position: absolute; left: 0; right: 0; top: calc(42% + min(80vw, 420px) * 9 / 32 + 22px);
    text-align: center; font-size: 17px; font-weight: 600; text-shadow: 0 1px 4px rgba(0, 0, 0, 0.6); padding: 0 24px; }
  .scanner .scan-sub { display: block; margin-top: 4px; font-size: 13px; font-weight: 400; opacity: 0.75; }
  .scanner .scan-top { position: absolute; left: 0; right: 0; top: 0; display: flex; justify-content: space-between;
    padding: calc(12px + env(safe-area-inset-top)) 16px 12px; }
  .scanner .scan-btn { width: 44px; height: 44px; border: 0; border-radius: 50%; display: grid; place-items: center;
    background: rgba(40, 40, 40, 0.7); color: #fff; font-size: 20px;
    -webkit-backdrop-filter: blur(12px); backdrop-filter: blur(12px); }
  .scanner .scan-btn[aria-pressed="true"] { background: #fff; color: #000; }
  .scanner .scan-bottom { position: absolute; left: 0; right: 0; bottom: 0; display: flex; justify-content: center;
    padding: 12px 16px calc(24px + env(safe-area-inset-bottom)); }
  .scanner .scan-link { border: 0; background: rgba(40, 40, 40, 0.7); color: #fff; height: 40px; padding: 0 18px;
    border-radius: 999px; font-size: 15px; font-weight: 600; -webkit-backdrop-filter: blur(12px); backdrop-filter: blur(12px); }
  /* "No camera" message: an ordinary app card in the middle of the dark screen. */
  .scanner .scan-msg { position: absolute; left: 50%; top: 50%; transform: translate(-50%, -50%);
    width: min(88vw, 380px); padding: 22px 20px 18px; border-radius: var(--radius);
    background: var(--cell); color: var(--label); text-align: center; display: grid; gap: 10px; }
  .scanner .scan-msg h2 { font-size: 20px; font-weight: 700; }
  .scanner .scan-msg p { color: var(--secondary); font-size: 15px; line-height: 1.4; }
  .scanner .scan-msg .button { margin-top: 6px; }
  `;

  function injectStyles() {
    if (document.getElementById("scanner-css")) return;
    const style = document.createElement("style");
    style.id = "scanner-css";
    style.textContent = CSS;
    document.head.appendChild(style);
  }

  // --- the sheet ----------------------------------------------------------------------------------

  let current = null;   // only one scanner at a time

  function open({ onCode = () => {}, onCancel = () => {} } = {}) {
    if (current) current.close({ reason: "closed" }, true);
    injectStyles();

    const root = document.createElement("div");
    root.className = "scanner";
    root.setAttribute("role", "dialog");
    root.setAttribute("aria-label", "Scan a barcode");
    // playsinline + muted: without them iPhone Safari opens the video full-screen
    // in its own player instead of inside our page.
    root.innerHTML = `
      <video playsinline muted autoplay></video>
      <div class="scan-box" aria-hidden="true"></div>
      <p class="scan-hint">Point at the barcode<span class="scan-sub">Starting the camera…</span></p>
      <div class="scan-top">
        <button class="scan-btn" type="button" data-close aria-label="Close">✕</button>
        <button class="scan-btn" type="button" data-torch aria-label="Flashlight" aria-pressed="false" hidden>
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"
            stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M7 3h10l-2 6v12H9V9z"/><path d="M12 13v3"/></svg>
        </button>
      </div>
      <div class="scan-bottom"><button class="scan-link" type="button" data-manual>Type it instead</button></div>`;
    document.body.appendChild(root);

    const video = root.querySelector("video");
    const box = root.querySelector(".scan-box");
    const sub = root.querySelector(".scan-sub");
    const torchBtn = root.querySelector("[data-torch]");
    const canvas = document.createElement("canvas");
    let stream = null;
    let closed = false;
    let timer = null;
    let lastCode = null;

    function stopCamera() {
      clearTimeout(timer);
      if (stream) stream.getTracks().forEach((t) => t.stop());   // turns the camera light off
      stream = null;
      video.srcObject = null;
    }

    // silent = true when a new scanner replaces this one (no callback for the old one).
    function close(info, silent = false) {
      if (closed) return;
      closed = true;
      stopCamera();
      root.remove();
      document.removeEventListener("visibilitychange", onHidden);
      if (current && current.root === root) current = null;
      if (!silent && info) onCancel(info);
    }

    // Leaving the app (home screen, lock): don't keep the camera running in the background.
    function onHidden() { if (document.hidden) close({ reason: "closed" }); }
    document.addEventListener("visibilitychange", onHidden);

    function showProblem(title, text, detail) {
      stopCamera();
      root.querySelector(".scan-box").remove();
      root.querySelector(".scan-hint").remove();
      root.querySelector(".scan-bottom").remove();
      torchBtn.hidden = true;
      const msg = document.createElement("div");
      msg.className = "scan-msg";
      msg.innerHTML = `<h2></h2><p></p>
        <button class="button filled large" type="button">Type the barcode or take a photo</button>`;
      msg.querySelector("h2").textContent = title;
      msg.querySelector("p").textContent = text;
      msg.querySelector("button").onclick = () => close({ reason: "no-camera", detail });
      root.appendChild(msg);
    }

    root.querySelector("[data-close]").onclick = () => close({ reason: "closed" });
    root.querySelector("[data-manual]").onclick = () => close({ reason: "no-camera", detail: "manual" });

    // Map the framing box (screen pixels) onto the video frame (camera pixels). The video
    // is drawn with object-fit: cover, so it's scaled up and its edges are cut off.
    function cropRect() {
      const vw = video.videoWidth, vh = video.videoHeight;
      const vr = video.getBoundingClientRect();
      const br = box.getBoundingClientRect();
      const scale = Math.max(vr.width / vw, vr.height / vh);
      const offX = (vr.width - vw * scale) / 2, offY = (vr.height - vh * scale) / 2;
      // A bit of margin around the box: people never line it up exactly.
      const padX = br.width * 0.15, padY = br.height * 0.25;
      let x = (br.left - vr.left - offX - padX) / scale;
      let y = (br.top - vr.top - offY - padY) / scale;
      let w = (br.width + 2 * padX) / scale;
      let h = (br.height + 2 * padY) / scale;
      x = Math.max(0, x); y = Math.max(0, y);
      w = Math.min(vw - x, w); h = Math.min(vh - y, h);
      return { x, y, w, h };
    }

    async function loop(decode) {
      if (closed) return;
      try {
        if (video.readyState >= 2 && video.videoWidth) {
          const r = cropRect();
          const k = Math.min(1, MAX_CROP_WIDTH / r.w);
          canvas.width = Math.round(r.w * k);
          canvas.height = Math.round(r.h * k);
          const ctx = canvas.getContext("2d", { willReadFrequently: true });
          ctx.drawImage(video, r.x, r.y, r.w, r.h, 0, 0, canvas.width, canvas.height);
          const hit = await decode(canvas);
          if (closed) return;
          const code = hit && hit.code.replace(/\D/g, "");
          if (code && codeValid(code, hit.upcE)) {
            // Accept only when two reads in a row agree: one blurry frame can't fool us.
            if (code === lastCode) {
              box.classList.add("hit");
              if (navigator.vibrate) navigator.vibrate(60);   // Android; iPhone ignores it
              closed = true;
              stopCamera();
              document.removeEventListener("visibilitychange", onHidden);
              current = null;
              setTimeout(() => root.remove(), 150);   // let the green box flash
              onCode(code);
              return;
            }
            lastCode = code;
          }
        }
      } catch { /* one bad frame: just try the next one */ }
      timer = setTimeout(() => loop(decode), FRAME_GAP_MS);
    }

    async function start() {
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        // Also what happens on plain http: browsers only allow the camera over https.
        showProblem("No camera here", "This browser can't use the camera on this page.", "unsupported");
        return;
      }
      try {
        // Start loading the decoder while the camera permission prompt is up.
        const decoderReady = getDecoder();
        stream = await navigator.mediaDevices.getUserMedia({
          audio: false,
          video: { facingMode: { ideal: "environment" }, width: { ideal: 1920 }, height: { ideal: 1080 } },
        });
        if (closed) { stopCamera(); return; }
        video.srcObject = stream;
        await video.play().catch(() => {});
        const track = stream.getVideoTracks()[0];
        const caps = track.getCapabilities ? track.getCapabilities() : {};
        if (caps.focusMode && caps.focusMode.includes("continuous")) {
          track.applyConstraints({ advanced: [{ focusMode: "continuous" }] }).catch(() => {});
        }
        if (caps.torch) {   // Android Chrome; iPhone Safari doesn't offer torch control
          torchBtn.hidden = false;
          torchBtn.onclick = async () => {
            const on = torchBtn.getAttribute("aria-pressed") !== "true";
            try {
              await track.applyConstraints({ advanced: [{ torch: on }] });
              torchBtn.setAttribute("aria-pressed", String(on));
            } catch { torchBtn.hidden = true; }
          };
        }
        sub.textContent = "Loading the reader…";
        let decode;
        try {
          // Without a limit a stalled download says "Loading the reader…" forever.
          decode = await Promise.race([decoderReady,
            new Promise((_, reject) => setTimeout(() => reject(new Error("timeout")), DECODER_WAIT_MS))]);
        } catch {
          decoderPromise = null;                     // load it afresh next time
          if (closed) return;
          showProblem("Scanner didn't load", "The barcode reader couldn't start. Type the number under the barcode instead.", "decoder");
          return;
        }
        if (closed) return;
        sub.textContent = "Fill the box with it and hold steady";
        loop(decode);
      } catch (err) {
        if (closed) return;
        const blocked = err && (err.name === "NotAllowedError" || err.name === "SecurityError");
        if (blocked) {
          showProblem("Camera is blocked",
            "Allow camera access for this app (iPhone: Settings → Safari → Camera), then try again.", "denied");
        } else {
          showProblem("No camera found", "Couldn't start a camera on this device.", "unavailable");
        }
      }
    }

    current = { root, close };
    start();
    return { close: () => close({ reason: "closed" }) };
  }

  window.Scanner = { open, _codeValid: codeValid };   // _codeValid: for the test page
})();
