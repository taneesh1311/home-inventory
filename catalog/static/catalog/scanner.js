/* Live label scanner, in the style of smart-home pairing scanners: the camera opens as soon
   as the page does, frames are read continuously on this device, and the first inventory
   label found closes the camera and opens the item. Only the eight-digit ID leaves the page. */
(() => {
  const root = document.getElementById("scanner");
  const video = document.getElementById("scan-video");
  const frame = document.getElementById("scan-window");
  const status = document.getElementById("scan-status");
  const startButton = document.getElementById("scan-start");
  const torch = document.getElementById("scan-torch");
  const photo = document.getElementById("scan-photo");
  const photoFile = document.getElementById("scan-photo-file");
  const entry = document.getElementById("scan-entry");
  const input = document.getElementById("scan-input");
  if (!root || !video || !status || !entry || !input) return;

  const canvas = document.createElement("canvas");
  const context = canvas.getContext("2d", { willReadFrequently: true });
  let stream = null;
  let generation = 0;
  let frames = 0;
  let found = false;
  let detector = null;

  // Stickers hold HTTPS://EXAMPLE.COM/I/21000001 or HTTP(S)://HOST/21000001 (upper case for a
  // smaller QR). Older ones hold
  // only the eight digits or /items/<id>/. Only the ID is used, and it is looked up in
  // this app, so a sticker printed from any of the NAS's addresses works here.
  function assetNumber(text) {
    text = (text || "").trim();
    if (/^[0-9]{8}$/.test(text)) return text;
    try {
      const url = new URL(text);
      if (url.protocol === "https:" || url.protocol === "http:")
        return url.pathname.match(/^\/(?:items\/|i\/)?([0-9]{8})\/?$/i)?.[1] || null;
    } catch {}
    return null;
  }

  function say(text) { status.textContent = text; }
  function notOurs(text) {
    const shown = text.length > 48 ? text.slice(0, 45) + "…" : text;
    return "That QR code isn't an inventory label (" + shown + ")";
  }

  // The platform decoder (Android Chrome) copes best with blur and glare; jsQR covers iPhone.
  async function makeDetector() {
    if (detector !== null) return;
    detector = false;
    try {
      if ("BarcodeDetector" in window && (await BarcodeDetector.getSupportedFormats()).includes("qr_code"))
        detector = new BarcodeDetector({ formats: ["qr_code"] });
    } catch {}
  }

  async function decode(source, x, y, width, height, limit) {
    const scale = Math.min(1, limit / Math.max(width, height));
    const w = Math.max(1, Math.round(width * scale));
    const h = Math.max(1, Math.round(height * scale));
    if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
    context.drawImage(source, x, y, width, height, 0, 0, w, h);
    if (detector) {
      try {
        const codes = await detector.detect(canvas);
        if (codes.length) return codes[0].rawValue;
        return null;
      } catch { detector = false; }
    }
    if (!window.jsQR) return null;
    return window.jsQR(context.getImageData(0, 0, w, h).data, w, h, { inversionAttempts: "dontInvert" })?.data ?? null;
  }

  // The part of the video frame that sits under the on-screen window (video uses object-fit: cover).
  function windowRegion() {
    const vw = video.videoWidth, vh = video.videoHeight;
    const box = video.getBoundingClientRect(), target = frame.getBoundingClientRect();
    const scale = Math.max(box.width / vw, box.height / vh);
    const offsetX = (vw * scale - box.width) / 2, offsetY = (vh * scale - box.height) / 2;
    // Read a margin around the window too, so a label that is slightly off-centre still counts.
    const margin = target.width * 0.25;
    let x = (target.left - box.left - margin + offsetX) / scale;
    let y = (target.top - box.top - margin + offsetY) / scale;
    let size = (target.width + 2 * margin) / scale;
    x = Math.max(0, x); y = Math.max(0, y);
    size = Math.min(size, vw - x, vh - y);
    return [x, y, size, size];
  }

  function stopCamera() {
    generation++;
    stream?.getTracks().forEach(track => track.stop());
    stream = null;
    video.srcObject = null;
    torch.hidden = true;
    torch.setAttribute("aria-pressed", "false");
    root.classList.remove("live");
  }

  function finish(number) {
    found = true;
    frame.classList.add("found");
    navigator.vibrate?.(60);
    stopCamera();
    say("Found " + number.slice(0, 4) + " " + number.slice(4) + ". Opening…");
    location.assign("/scan/?code=" + number);
  }

  async function scanLoop(current) {
    if (current !== generation || found || !stream) return;
    if (video.readyState >= 2 && video.videoWidth) {
      try {
        // Mostly read the window at full detail; every third frame read the whole picture.
        frames++;
        const text = frames % 3
          ? await decode(video, ...windowRegion(), 720)
          : await decode(video, 0, 0, video.videoWidth, video.videoHeight, 960);
        if (current !== generation || found) return;
        const number = text && assetNumber(text);
        if (number) return finish(number);
        if (text) say(notOurs(text));
      } catch {}
    }
    if ("requestVideoFrameCallback" in video) video.requestVideoFrameCallback(() => scanLoop(current));
    else setTimeout(() => scanLoop(current), 90);
  }

  async function startCamera() {
    if (stream || found) return;
    if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
      const secure = root.dataset.secureUrl;
      say(secure
        ? "Live scanning only works on the app's secure address."
        : "The live camera needs the app's secure (https) address. Use a photo or type the number.");
      document.getElementById("scan-secure").hidden = !secure;
      startButton.hidden = true;
      photo.hidden = false;
      return;
    }
    const current = ++generation;
    startButton.hidden = true;
    say("Opening camera…");
    try {
      const acquired = await navigator.mediaDevices.getUserMedia({
        audio: false,
        video: { facingMode: { ideal: "environment" }, width: { ideal: 1920 }, height: { ideal: 1080 } },
      });
      if (current !== generation) { acquired.getTracks().forEach(track => track.stop()); return; }
      stream = acquired;
      await makeDetector();
      const track = stream.getVideoTracks()[0];
      // Ask for continuous focus where supported; close-up labels need it.
      try { await track.applyConstraints({ advanced: [{ focusMode: "continuous" }] }); } catch {}
      torch.hidden = !track?.getCapabilities?.().torch;
      video.srcObject = stream;
      await video.play();
      if (current !== generation) return;
      root.classList.add("live");
      say("Point the camera at an inventory label");
      scanLoop(current);
    } catch (error) {
      if (current !== generation) return;
      stopCamera();
      photo.hidden = false;
      startButton.hidden = false;
      say(error.name === "NotAllowedError"
        ? "Camera access is off. Allow the camera for this app, then tap Turn on camera."
        : "The camera couldn't start. Tap Turn on camera to try again.");
    }
  }

  torch.addEventListener("click", async () => {
    const track = stream?.getVideoTracks()[0];
    if (!track) return;
    const enabled = torch.getAttribute("aria-pressed") !== "true";
    try {
      await track.applyConstraints({ advanced: [{ torch: enabled }] });
      torch.setAttribute("aria-pressed", String(enabled));
    } catch { say("Torch unavailable."); }
  });
  startButton.addEventListener("click", startCamera);

  document.getElementById("scan-type").addEventListener("click", () => {
    stopCamera();
    entry.hidden = false;
    input.focus();
  });
  document.getElementById("scan-back").addEventListener("click", () => {
    entry.hidden = true;
    startCamera();
  });
  entry.addEventListener("submit", event => {
    const number = input.value.replace(/\s/g, "");
    if (/^[0-9]{8}$/.test(number)) { event.preventDefault(); location.assign("/scan/?code=" + number); }
  });

  photo.addEventListener("click", () => photoFile.click());
  photoFile.addEventListener("change", async () => {
    const file = photoFile.files[0];
    photoFile.value = "";
    if (!file) return;
    const url = URL.createObjectURL(file);
    const image = new Image();
    say("Reading photo…");
    try {
      await new Promise((resolve, reject) => { image.onload = resolve; image.onerror = reject; image.src = url; });
      await makeDetector();
      const w = image.naturalWidth, h = image.naturalHeight, cw = Math.round(w / 2), ch = Math.round(h / 2);
      const text = await decode(image, 0, 0, w, h, 1440)
        || await decode(image, Math.floor((w - cw) / 2), Math.floor((h - ch) / 2), cw, ch, 1440);
      const number = text && assetNumber(text);
      if (number) finish(number);
      else say(text ? notOurs(text) : "No label found in that photo. Try a closer, sharper one.");
    } catch {
      say("Couldn't read that photo. Try another.");
    } finally {
      URL.revokeObjectURL(url);
    }
  });

  // Like a native scanner: pause when the app goes to the background, resume when it returns.
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) stopCamera();
    else if (entry.hidden && !found) startCamera();
  });
  window.addEventListener("pagehide", stopCamera);
  window.addEventListener("pageshow", event => {
    if (event.persisted) { found = false; frame.classList.remove("found"); if (entry.hidden) startCamera(); }
  });

  if (entry.hidden) startCamera();
  else if (!window.isSecureContext) photo.hidden = false;
})();
