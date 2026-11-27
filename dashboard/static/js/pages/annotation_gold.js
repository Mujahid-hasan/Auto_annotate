// dashboard/static/js/pages/annotation_gold.js — ported gold tool, dual write, opt-in import.
(function () {
  "use strict";
  const { chip } = window.Dash;
  const FRAMES = window.GOLD_FRAMES.frames;
  const CLS = [
    { key: "telehandler", name: "TELEHANDLER" },
    { key: "mixer", name: "MIXER" },
    { key: "person", name: "PERSON" },
  ];
  const KEY = "gold_annotation_v1";
  const PROGRESS_PATH = "/api/annotation/gold/progress";
  const $ = (id) => document.getElementById(id);
  let viewport, wrapper, img, overlay, preview;
  let state = loadLocal();
  let current = 0, activeClass = "telehandler", zoom = 1, fitZoom = 1;
  let selected = -1, mode = null, spaceDown = false, saveTimer = null;
  let revision = 0, postChain = Promise.resolve();
  const history = {};

  function nowIso() { return new Date().toISOString(); }
  function normalise(frames) {
    const out = {};
    Object.keys(frames || {}).forEach((k) => {
      const r = frames[k] || {};
      out[k] = {
        boxes: Array.isArray(r.boxes) ? r.boxes : [],
        none: (r.none && typeof r.none === "object") ? r.none : {},
        done: !!r.done,
      };
    });
    return out;
  }
  function loadLocal() {
    try {
      const raw = localStorage.getItem(KEY);
      if (raw) {
        const s = JSON.parse(raw);
        if (s && s.schema === 1 && s.frames && typeof s.frames === "object") {
          return { schema: 1, saved_at: s.saved_at || "", frames: normalise(s.frames) };
        }
      }
    } catch (e) { /* private mode or corrupt cache */ }
    return { schema: 1, saved_at: "", frames: {} };
  }
  function rec(f) {
    if (!state.frames[f.id]) state.frames[f.id] = { boxes: [], none: {}, done: false };
    return state.frames[f.id];
  }
  function statesOf(f) {
    const r = rec(f);
    const out = {};
    CLS.forEach((c) => {
      const n = r.boxes.filter((b) => b.class === c.key).length;
      out[c.key] = n > 0 ? "present" : (r.none[c.key] ? "verified absent" : "unannotated");
    });
    return out;
  }
  function snapshot(f) {
    const r = rec(f);
    return {
      boxes: r.boxes.map((b) => ({ class: b.class, box_xyxy: b.box_xyxy.slice() })),
      none: Object.assign({}, r.none),
    };
  }
  function pushHistory(f) { (history[f.id] ||= []).push(snapshot(f)); }
  function undo() {
    const f = FRAMES[current];
    const stack = history[f.id];
    if (!stack || !stack.length) return;
    const s = stack.pop(), r = rec(f);
    r.boxes = s.boxes; r.none = s.none; selected = -1;
    localSave(); renderBoxes(); updateInfo(); renderList();
  }
  function clamp(v, a, b) { return Math.max(a, Math.min(b, v)); }

  function setSaveChip(word, st, shape) {
    const el = $("gold-save-state");
    el.setAttribute("data-state", st);
    el.textContent = "";
    const s = document.createElement("span");
    s.className = "shape";
    s.setAttribute("aria-hidden", "true");
    s.textContent = shape;
    el.appendChild(s);
    el.appendChild(document.createTextNode(" " + word));
  }
  function setSavedChip(stamp) {
    const s = String(stamp || "");
    setSaveChip(s ? "SAVED " + s : "SAVED", "up", "●");
  }
  function warn(on) {
    const el = $("gold-save-warning");
    if (on) el.removeAttribute("hidden"); else el.setAttribute("hidden", "");
  }
  function localSave() {
    state.saved_at = nowIso();
    try { localStorage.setItem(KEY, JSON.stringify(state)); } catch (e) { /* private mode */ }
    revision++;
    const rev = revision;
    setSaveChip("BROWSER COPY ONLY", "flight", "▲");
    if (saveTimer) clearTimeout(saveTimer);
    saveTimer = setTimeout(() => { saveTimer = null; queuePost(rev); }, 500);
  }
  function queuePost(rev) {
    if (rev !== revision) return Promise.resolve();
    const body = {
      schema: 1,
      saved_at: state.saved_at || nowIso(),
      frames: JSON.parse(JSON.stringify(state.frames)),
    };
    postChain = postChain.then(() => sendPost(rev, body));
    return postChain;
  }
  function sendPost(rev, body) {
    if (rev !== revision) return Promise.resolve();
    return Promise.resolve().then(() => fetch(PROGRESS_PATH, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    })).then((r) => {
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    }).then((doc) => {
      if (rev !== revision) return;
      state.saved_at = (doc && doc.saved_at) || body.saved_at || nowIso();
      try { localStorage.setItem(KEY, JSON.stringify(state)); } catch (e) { /* private mode */ }
      setSavedChip(state.saved_at);
      warn(false);
    }).catch(() => {
      if (rev !== revision) return;
      setSaveChip("BROWSER COPY ONLY", "flight", "▲");
      warn(true);
    });
  }
  function loadServer() {
    const loadRev = revision;
    setSaveChip("LOADING SERVER COPY", "flight", "▲");
    return Promise.resolve().then(() => fetch(PROGRESS_PATH)).then((r) => {
      if (r.status === 404) return { status: "not_found" };
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    }).then((doc) => {
      if (loadRev !== revision) return;
      if (!doc || doc.status === "not_found") {
        setSaveChip("LOCAL COPY ONLY", "locked", "□");
      } else if (String(doc.saved_at || "") >= String(state.saved_at || "")) {
        const stamp = String(doc.saved_at || "");
        state = { schema: 1, saved_at: stamp, frames: normalise(doc.frames) };
        try { localStorage.setItem(KEY, JSON.stringify(state)); } catch (e) { /* private mode */ }
        setSavedChip(doc.saved_at);
        warn(false);
      } else {
        if (saveTimer) { clearTimeout(saveTimer); saveTimer = null; }
        setSaveChip("LOCAL COPY IS NEWER — POSTING", "flight", "▲");
        queuePost(revision);
      }
      renderList();
      if (img && img.naturalWidth) { renderBoxes(); updateInfo(); }
    }).catch(() => {
      if (loadRev !== revision) return;
      setSaveChip("BROWSER COPY ONLY", "flight", "▲");
      warn(true);
    });
  }

  function paintShellChip() {
    const done = FRAMES.filter((f) => rec(f).done).length;
    const st = done === FRAMES.length ? "up" : "locked";
    const glyph = done === FRAMES.length ? "●" : "□";
    const el = $("gold-progress");
    el.setAttribute("data-state", st);
    el.innerHTML = '<span class="shape" aria-hidden="true">' + glyph + "</span> " +
      done + " / " + FRAMES.length + " done";
    const host = $("page-chips");
    if (host) host.innerHTML = chip("GOLD " + done + "/" + FRAMES.length, st, glyph);
  }
  function renderList() {
    const el = $("gold-frame-list");
    el.innerHTML = "";
    FRAMES.forEach((f, i) => {
      const r = rec(f);
      const d = document.createElement("div");
      d.className = "frame" + (i === current ? " active" : "") +
        (r.done ? " done" : (r.boxes.length ? " partial" : ""));
      const n = document.createElement("span"); n.className = "num";
      n.textContent = String(i + 1).padStart(2, "0");
      const nm = document.createElement("span"); nm.className = "name"; nm.textContent = f.id;
      const st = document.createElement("span"); st.className = "set";
      st.textContent = r.done ? "DONE" : (r.boxes.length ? String(r.boxes.length)
        : (f.set === "shared" ? "SH" : "PE"));
      d.append(n, nm, st); d.onclick = () => loadFrame(i); el.appendChild(d);
    });
    paintShellChip();
  }
  function setZoom(z) {
    zoom = z;
    if (!img.naturalWidth) return;
    const w = img.naturalWidth * z, h = img.naturalHeight * z;
    img.style.width = w + "px"; img.style.height = h + "px";
    wrapper.style.width = w + "px"; wrapper.style.height = h + "px";
    renderBoxes(); renderPreview();
    $("gold-zoom").value = Math.round(clamp(z / fitZoom * 100, 10, 2000));
  }
  function fit() {
    if (!img.naturalWidth) return;
    fitZoom = Math.min((viewport.clientWidth - 40) / img.naturalWidth,
                       (viewport.clientHeight - 40) / img.naturalHeight);
    setZoom(fitZoom); viewport.scrollLeft = 0; viewport.scrollTop = 0;
  }
  function loadFrame(i) {
    current = clamp(i, 0, FRAMES.length - 1); selected = -1; mode = null;
    const f = FRAMES[current];
    wrapper.style.display = "none";
    img.onload = () => { wrapper.style.display = "block"; fit(); updateInfo(); renderList(); };
    img.onerror = () => { $("gold-info").textContent = "IMAGE FAILED TO LOAD: " + f.src; };
    img.src = f.src; renderList(); updateInfo();
  }
  function updateInfo() {
    const f = FRAMES[current], r = rec(f);
    $("gold-info").textContent = (current + 1) + " / " + FRAMES.length + " · " +
      f.set + " · " + img.naturalWidth + "×" + img.naturalHeight;
    const c = { telehandler: 0, mixer: 0, person: 0 };
    r.boxes.forEach((b) => { if (c[b.class] !== undefined) c[b.class]++; });
    $("gold-counts").textContent = "TH " + c.telehandler + " · MX " + c.mixer + " · PE " + c.person;
    document.querySelectorAll(".classbtn").forEach((b) =>
      b.classList.toggle("on", b.dataset.c === activeClass));
    document.querySelectorAll(".nonebtn").forEach((b) =>
      b.classList.toggle("on", !!r.none[b.dataset.c]));
    $("gold-undo").disabled = !(history[FRAMES[current].id] || []).length;
  }
  function renderBoxes() {
    overlay.innerHTML = "";
    if (!img.naturalWidth) return;
    rec(FRAMES[current]).boxes.forEach((b, i) => {
      const meta = CLS.find((c) => c.key === b.class) || CLS[0];
      const d = document.createElement("div");
      d.className = "box" + (i === selected ? " sel" : "");
      d.dataset.c = b.class;
      d.style.left = (b.box_xyxy[0] * zoom) + "px";
      d.style.top = (b.box_xyxy[1] * zoom) + "px";
      d.style.width = ((b.box_xyxy[2] - b.box_xyxy[0]) * zoom) + "px";
      d.style.height = ((b.box_xyxy[3] - b.box_xyxy[1]) * zoom) + "px";
      d.dataset.i = i;
      const s = document.createElement("span"); s.textContent = meta.name + " " + (i + 1);
      d.appendChild(s);
      if (i === selected) {
        ["nw", "ne", "sw", "se"].forEach((h) => {
          const hd = document.createElement("div");
          hd.className = "handle " + h; hd.dataset.handle = h; hd.dataset.i = i;
          d.appendChild(hd);
        });
      }
      overlay.appendChild(d);
    });
  }
  function renderPreview() {
    if (!mode || mode.type !== "draw") { preview.style.display = "none"; return; }
    const x = Math.min(mode.x0, mode.x1), y = Math.min(mode.y0, mode.y1);
    const w = Math.abs(mode.x1 - mode.x0), h = Math.abs(mode.y1 - mode.y0);
    preview.style.display = "block";
    preview.style.left = (x * zoom) + "px"; preview.style.top = (y * zoom) + "px";
    preview.style.width = (w * zoom) + "px"; preview.style.height = (h * zoom) + "px";
  }
  function pos(e) {
    const r = wrapper.getBoundingClientRect();
    return {
      x: clamp((e.clientX - r.left) / zoom, 0, img.naturalWidth),
      y: clamp((e.clientY - r.top) / zoom, 0, img.naturalHeight),
    };
  }
  function markDone(advance) {
    const r = rec(FRAMES[current]);
    const missing = CLS.filter((c) => statesOf(FRAMES[current])[c.key] === "unannotated")
      .map((c) => c.name);
    if (missing.length) { alert("Mark a class as None before finishing: " + missing.join(", ")); return; }
    r.done = true; localSave(); renderList(); if (advance) loadFrame(current + 1);
  }
  function buildExport() {
    const manifest = {
      schema_version: 1, frames: [], label_states: {
        present: "at least one box with status good for this class on this frame",
        "verified absent": "human scanned the frame and found no instance of this class",
        unannotated: "no human decision for this class on this frame",
      },
    };
    const references = {};
    FRAMES.forEach((f) => {
      const r = rec(f);
      manifest.frames.push({ image: f.id, states: statesOf(f), sets: [f.set] });
      r.boxes.forEach((b) => {
        (references[b.class] ||= {});
        (references[b.class][f.id] ||= []).push({ box_xyxy: b.box_xyxy, status: "good", drawn: true });
      });
    });
    return {
      schema: 1, selection: window.GOLD_FRAMES.rule,
      annotation: { schema: 1, frames: state.frames }, manifest: manifest, references: references,
    };
  }
  function download(name, obj) {
    const blob = new Blob([JSON.stringify(obj, null, 2)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob); a.download = name;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }

  function bind() {
    wrapper.addEventListener("dragstart", (e) => e.preventDefault());
    img.addEventListener("dragstart", (e) => e.preventDefault());
    viewport.addEventListener("auxclick", (e) => { if (e.button === 1) e.preventDefault(); });
    wrapper.addEventListener("pointerdown", (e) => {
      if (!img.naturalWidth) return;
      if (e.button === 1 || (e.button === 0 && spaceDown)) {
        e.preventDefault();
        mode = { type: "pan", sx: e.clientX, sy: e.clientY,
                 sl: viewport.scrollLeft, st: viewport.scrollTop };
        viewport.classList.add("panning"); wrapper.setPointerCapture(e.pointerId); return;
      }
      if (e.button !== 0) return;
      const h = e.target.closest(".handle");
      if (h) {
        const idx = +h.dataset.i, b = rec(FRAMES[current]).boxes[idx];
        selected = idx; renderBoxes();
        mode = { type: "resize", handle: h.dataset.handle, idx: idx,
                 orig: b.box_xyxy.slice(), before: snapshot(FRAMES[current]) };
        wrapper.setPointerCapture(e.pointerId); return;
      }
      const bd = e.target.closest(".box");
      if (bd) {
        const idx = +bd.dataset.i; selected = idx; renderBoxes();
        mode = { type: "move", idx: idx, p0: pos(e),
                 orig: rec(FRAMES[current]).boxes[idx].box_xyxy.slice(),
                 before: snapshot(FRAMES[current]) };
        wrapper.setPointerCapture(e.pointerId); return;
      }
      const p = pos(e); selected = -1;
      mode = { type: "draw", x0: p.x, y0: p.y, x1: p.x, y1: p.y };
      wrapper.setPointerCapture(e.pointerId); renderBoxes(); renderPreview();
    });
    wrapper.addEventListener("pointermove", (e) => {
      if (!mode) return;
      const r = rec(FRAMES[current]);
      if (mode.type === "pan") {
        viewport.scrollLeft = mode.sl - (e.clientX - mode.sx);
        viewport.scrollTop = mode.st - (e.clientY - mode.sy);
        return;
      }
      const p = pos(e);
      if (mode.type === "draw") { mode.x1 = p.x; mode.y1 = p.y; renderPreview(); return; }
      if (mode.type === "move") {
        const o = mode.orig, w = o[2] - o[0], h = o[3] - o[1];
        const x1 = clamp(o[0] + (p.x - mode.p0.x), 0, img.naturalWidth - w);
        const y1 = clamp(o[1] + (p.y - mode.p0.y), 0, img.naturalHeight - h);
        r.boxes[mode.idx].box_xyxy = [+x1.toFixed(1), +y1.toFixed(1),
                                     +(x1 + w).toFixed(1), +(y1 + h).toFixed(1)];
        renderBoxes(); return;
      }
      if (mode.type === "resize") {
        const o = mode.orig;
        let x1 = o[0], y1 = o[1], x2 = o[2], y2 = o[3];
        if (mode.handle.includes("w")) x1 = clamp(p.x, 0, x2 - 4);
        if (mode.handle.includes("e")) x2 = clamp(p.x, x1 + 4, img.naturalWidth);
        if (mode.handle.includes("n")) y1 = clamp(p.y, 0, y2 - 4);
        if (mode.handle.includes("s")) y2 = clamp(p.y, y1 + 4, img.naturalHeight);
        r.boxes[mode.idx].box_xyxy = [+x1.toFixed(1), +y1.toFixed(1),
                                     +x2.toFixed(1), +y2.toFixed(1)];
        renderBoxes(); return;
      }
    });
    function endPointer(commit) {
      if (!mode) return;
      if (commit) {
        if (mode.type === "draw") {
          const x1 = Math.min(mode.x0, mode.x1), y1 = Math.min(mode.y0, mode.y1);
          const x2 = Math.max(mode.x0, mode.x1), y2 = Math.max(mode.y0, mode.y1);
          if (x2 - x1 > 3 && y2 - y1 > 3) {
            const r = rec(FRAMES[current]);
            pushHistory(FRAMES[current]);
            r.boxes.push({ class: activeClass,
                           box_xyxy: [+x1.toFixed(1), +y1.toFixed(1), +x2.toFixed(1), +y2.toFixed(1)] });
            r.none[activeClass] = false; selected = r.boxes.length - 1; localSave();
          }
        } else if (mode.type === "move" || mode.type === "resize") {
          if (JSON.stringify(rec(FRAMES[current]).boxes) !== JSON.stringify(mode.before.boxes))
            pushHistory(FRAMES[current]);
          localSave();
        }
      }
      mode = null; viewport.classList.remove("panning");
      renderPreview(); renderBoxes(); updateInfo(); renderList();
    }
    wrapper.addEventListener("pointerup", () => endPointer(true));
    wrapper.addEventListener("pointercancel", () => endPointer(false));
    wrapper.addEventListener("lostpointercapture", () => endPointer(false));
    viewport.addEventListener("wheel", (e) => {
      if (!img.naturalWidth) return;
      e.preventDefault();
      const p = pos(e);
      const factor = e.deltaY < 0 ? 1.12 : 1 / 1.12;
      const nz = clamp(zoom * factor, fitZoom * 0.1, fitZoom * 20);
      setZoom(nz);
      const r = wrapper.getBoundingClientRect();
      viewport.scrollLeft += (r.left + p.x * nz - e.clientX);
      viewport.scrollTop += (r.top + p.y * nz - e.clientY);
    }, { passive: false });
    document.addEventListener("keydown", (e) => {
      if (!$("gold-panel") || $("gold-panel").hasAttribute("hidden")) return;
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      const ae = document.activeElement;
      if (ae && (/^(INPUT|TEXTAREA|BUTTON|SELECT|A)$/.test(ae.tagName) || ae.isContentEditable)) return;
      if (e.code === "Space") { e.preventDefault(); spaceDown = true; return; }
      if (e.key === "1") { activeClass = "telehandler"; updateInfo(); }
      if (e.key === "2") { activeClass = "mixer"; updateInfo(); }
      if (e.key === "3") { activeClass = "person"; updateInfo(); }
      if (e.key.toLowerCase() === "z") { undo(); return; }
      if (e.key === "Delete" && selected >= 0) {
        pushHistory(FRAMES[current]); rec(FRAMES[current]).boxes.splice(selected, 1);
        selected = -1; localSave(); renderBoxes(); updateInfo(); renderList();
      }
      if (e.key === "Enter") { markDone(true); }
      if (e.key === "ArrowRight") { loadFrame(current + 1); }
      if (e.key === "ArrowLeft") { loadFrame(current - 1); }
      if (e.key === "Escape") { mode = null; renderPreview(); }
    });
    document.addEventListener("keyup", (e) => { if (e.code === "Space") spaceDown = false; });
    document.querySelectorAll(".classbtn").forEach((b) => {
      b.onclick = () => { activeClass = b.dataset.c; updateInfo(); };
    });
    document.querySelectorAll(".nonebtn").forEach((b) => {
      b.onclick = () => {
        const r = rec(FRAMES[current]); pushHistory(FRAMES[current]);
        r.none[b.dataset.c] = !r.none[b.dataset.c];
        localSave(); updateInfo(); renderList();
      };
    });
    $("gold-zoom").oninput = (e) => setZoom(fitZoom * (+e.target.value) / 100);
    $("gold-fit").onclick = fit;
    $("gold-native").onclick = () => setZoom(1);
    $("gold-delete").onclick = () => {
      if (selected >= 0) {
        pushHistory(FRAMES[current]); rec(FRAMES[current]).boxes.splice(selected, 1);
        selected = -1; localSave(); renderBoxes(); updateInfo(); renderList();
      }
    };
    $("gold-undo").onclick = undo;
    $("gold-prev").onclick = () => loadFrame(current - 1);
    $("gold-next").onclick = () => loadFrame(current + 1);
    $("gold-done").onclick = () => markDone(true);
    $("gold-export").onclick = () => download("gold_annotation.json", buildExport());
    $("gold-import").onclick = () => $("gold-import-file").click();
    $("gold-import-file").onchange = (e) => {
      const file = e.target.files[0];
      if (!file) return;
      const reader = new FileReader();
      reader.onload = () => {
        try {
          const o = JSON.parse(reader.result);
          const ann = (o.annotation && o.annotation.frames) ? o.annotation : o;
          state = { schema: 1, saved_at: nowIso(), frames: normalise(ann.frames) };
          Object.keys(history).forEach((k) => delete history[k]);
          localSave(); renderList(); loadFrame(current);
        } catch (err) { alert("Could not import: " + err.message); }
      };
      reader.readAsText(file);
    };
  }

  function mount() {
    viewport = $("gold-viewport"); wrapper = $("gold-wrapper");
    img = $("gold-image"); overlay = $("gold-overlay"); preview = $("gold-preview");
    bind(); renderList(); loadFrame(0); loadServer();
  }

  window.DashAnnotationGold = { mount: mount };
})();
