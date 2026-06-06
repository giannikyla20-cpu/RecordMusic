/* RecordMusic — UI controller
 * Polls the backend for the active track, drives the record player, and
 * recolors the whole unit in shades of the album-art's dominant color. */

(() => {
  "use strict";

  const el = {
    scene: document.querySelector(".scene"),
    record: document.getElementById("record"),
    tonearm: document.getElementById("tonearm"),
    label: document.querySelector(".label"),
    art: document.getElementById("art"),
    title: document.getElementById("title"),
    artist: document.getElementById("artist"),
    fill: document.getElementById("progress-fill"),
    ppIcon: document.getElementById("pp-icon"),
    playpause: document.getElementById("playpause"),
    prev: document.getElementById("prev"),
    next: document.getElementById("next"),
    volRail: document.getElementById("vol-rail"),
    volFill: document.getElementById("vol-fill"),
    volKnob: document.getElementById("vol-knob"),
  };

  const root = document.documentElement;
  let currentArtTag = null;

  function rgbToHsl(r, g, b) {
    r /= 255; g /= 255; b /= 255;
    const max = Math.max(r, g, b), min = Math.min(r, g, b);
    const l = (max + min) / 2;
    let h = 0, s = 0;
    const d = max - min;
    if (d !== 0) {
      s = l > 0.5 ? d / (2 - max - min) : d / (max + min);
      switch (max) {
        case r: h = ((g - b) / d + (g < b ? 6 : 0)); break;
        case g: h = (b - r) / d + 2; break;
        default: h = (r - g) / d + 4;
      }
      h *= 60;
    }
    return [h, s, l];
  }

  function setTheme(h, s) {
    root.style.setProperty("--p-h", h.toFixed(0));
    root.style.setProperty("--p-s", `${s.toFixed(0)}%`);
    root.style.setProperty("--accent", `hsl(${h.toFixed(0)}, ${s.toFixed(0)}%, 78%)`);
  }

  /* Derive a PASTEL hue from the cover. Black/white/grayscale covers have no
     real hue (which used to collapse to red), so detect those and fall back to
     a soft neutral pastel instead. */
  function applyArtColor(img) {
    try {
      const n = 28;
      const c = document.createElement("canvas");
      c.width = c.height = n;
      const ctx = c.getContext("2d", { willReadFrequently: true });
      ctx.drawImage(img, 0, 0, n, n);
      const data = ctx.getImageData(0, 0, n, n).data;

      let sx = 0, sy = 0, satW = 0, vivid = 0, total = 0;
      for (let i = 0; i < data.length; i += 4) {
        if (data[i + 3] < 128) continue;
        total++;
        const [h, s, l] = rgbToHsl(data[i], data[i + 1], data[i + 2]);
        if (l < 0.1 || l > 0.95) continue;       // skip near-black / near-white
        if (s < 0.18) continue;                  // skip greys (don't bias hue)
        const wv = s;
        const rad = (h * Math.PI) / 180;
        sx += Math.cos(rad) * wv;
        sy += Math.sin(rad) * wv;
        satW += s * wv;
        vivid += wv;
      }

      // Mostly grey / black & white cover -> soft neutral pastel, never red.
      if (total === 0 || vivid < total * 0.03) {
        setTheme(232, 14);
        return;
      }

      let hue = (Math.atan2(sy, sx) * 180) / Math.PI;
      if (hue < 0) hue += 360;
      // Keep it firmly in pastel territory.
      const sat = Math.max(38, Math.min(60, (satW / vivid) * 100));
      setTheme(hue, sat);
    } catch (_) {
      /* canvas read failed — keep current colors */
    }
  }

  // Soft default pastel when nothing is playing.
  function resetTheme() {
    setTheme(250, 40);
  }

  // ---- album art ------------------------------------------------------
  function setArt(tag) {
    if (tag === currentArtTag) return;
    currentArtTag = tag;
    if (!tag) {
      el.label.classList.remove("has-art");
      el.art.removeAttribute("src");
      return;
    }
    el.art.onload = () => {
      el.label.classList.add("has-art");
      applyArtColor(el.art);
    };
    el.art.onerror = () => {
      el.label.classList.remove("has-art");
      currentArtTag = null;
    };
    el.art.src = `/api/art?v=${encodeURIComponent(tag)}`;
  }

  // ---- volume fader ---------------------------------------------------
  let draggingVol = false;
  let volLastSent = 0;
  let volTimer = null;

  function paintVol(v) {
    v = Math.max(0, Math.min(1, v));
    el.volFill.style.height = `${v * 100}%`;
    el.volKnob.style.bottom = `${v * 100}%`;
  }

  function sendVol(v) {
    fetch(`/api/volume?level=${v.toFixed(3)}`, { method: "POST" }).catch(() => {});
  }

  function throttleVol(v) {
    const now = performance.now();
    if (now - volLastSent > 120) {
      volLastSent = now;
      sendVol(v);
    } else {
      clearTimeout(volTimer);
      volTimer = setTimeout(() => { volLastSent = performance.now(); sendVol(v); }, 120);
    }
  }

  function volFromEvent(e) {
    const r = el.volRail.getBoundingClientRect();
    return Math.max(0, Math.min(1, 1 - (e.clientY - r.top) / r.height));
  }

  el.volRail.addEventListener("pointerdown", (e) => {
    draggingVol = true;
    el.volRail.setPointerCapture(e.pointerId);
    const v = volFromEvent(e);
    paintVol(v); throttleVol(v);
  });
  el.volRail.addEventListener("pointermove", (e) => {
    if (!draggingVol) return;
    const v = volFromEvent(e);
    paintVol(v); throttleVol(v);
  });
  const endVol = (e) => {
    if (!draggingVol) return;
    draggingVol = false;
    const v = volFromEvent(e);
    paintVol(v); sendVol(v);
  };
  el.volRail.addEventListener("pointerup", endVol);
  el.volRail.addEventListener("pointercancel", endVol);

  // ---- render ---------------------------------------------------------
  function render(state) {
    const active = state && state.active;
    const playing = active && state.playing;

    el.scene.classList.toggle("idle", !active);
    el.record.classList.toggle("spinning", !!playing);
    el.tonearm.classList.toggle("down", !!playing);

    el.ppIcon.textContent = playing ? "❚❚" : "▶";
    el.playpause.classList.toggle("playing", !!playing);

    if (!active) {
      el.title.textContent = "Nothing playing";
      el.artist.textContent = "Start a song on your device";
      el.fill.style.width = "0%";
      setArt(null);
      resetTheme();
      return;
    }

    el.title.textContent = state.title || "Unknown Track";
    el.artist.textContent = state.artist || "—";

    const len = state.length || 0;
    const pos = Math.min(state.position || 0, len || Infinity);
    el.fill.style.width = len > 0 ? `${Math.min(100, (pos / len) * 100)}%` : "0%";

    if (!draggingVol && typeof state.volume === "number") paintVol(state.volume);

    setArt(state.artTag || null);
  }

  async function poll() {
    try {
      const res = await fetch("/api/status", { cache: "no-store" });
      if (res.ok) render(await res.json());
    } catch (_) {}
  }

  async function command(path) {
    try {
      const res = await fetch(path, { method: "POST" });
      if (res.ok) {
        const data = await res.json();
        if (data.state) render(data.state);
      }
    } catch (_) {}
    setTimeout(poll, 180);
  }

  el.playpause.addEventListener("click", () => command("/api/playpause"));
  el.prev.addEventListener("click", () => command("/api/previous"));
  el.next.addEventListener("click", () => command("/api/next"));

  document.addEventListener("keydown", (e) => {
    if (e.code === "Space") { e.preventDefault(); command("/api/playpause"); }
    else if (e.code === "ArrowRight") command("/api/next");
    else if (e.code === "ArrowLeft") command("/api/previous");
  });

  poll();
  setInterval(poll, 1000);
})();
