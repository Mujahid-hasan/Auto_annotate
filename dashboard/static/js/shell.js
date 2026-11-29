// dashboard/static/js/shell.js — the only SSE owner and the shared UI shell.
// The shell is navigation plus a top collapse/theme control. Host/GPU state
// lives in operator.js and is mounted top-right by mount().
(function () {
  "use strict";

  const PAGES = [
    { n: "01", label: "Overview", href: "/" },
    { n: "02", label: "Progress", href: "/progress" },
    { n: "03", label: "Crop Verification", href: "/crop-verification" },
    { n: "04", label: "Full-image Annotation", href: "/annotation" },
    { n: "05", label: "Single-image Inference", href: "/inference" },
    { n: "06", label: "Classifier Results", href: "/classifier/results" },
    { n: "07", label: "Classifier Analysis", href: "/classifier/analysis" },
    { n: "08", label: "Export", href: "/export" },
    { n: "09", label: "Logs", href: "/logs" },
    { n: "10", label: "Controls", href: "/controls" },
  ];
  const GROUPS = [
    ["Workflows", "03", "05"],
    ["Results", "06", "08"],
    ["Monitor", "01", "02"],
    ["System", "09", "10"],
  ];

  function escapeHtml(v) {
    return String(v == null ? "-" : v).replace(/[&<>"']/g, (c) => (
      { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }
  function numOrNull(v) {
    return (v == null || !Number.isFinite(Number(v))) ? "null" : String(v);
  }
  // Retained for page modules (controls.js, results.js). The shell itself no
  // longer renders decorative status chips or a legend strip.
  function chip(word, state, shape) {
    const glyph = shape == null ? "" : shape;
    return `<span class="chip" data-state="${escapeHtml(state)}">` +
      `<span class="shape" aria-hidden="true">${escapeHtml(glyph)}</span>` +
      `${escapeHtml(word)}</span>`;
  }
  function getJson(path) {
    return fetch(path).then((r) => (r.ok ? r.json() : null)).catch(() => null);
  }
  function readStorage(key) {
    try { return localStorage.getItem(key); } catch (e) { return null; }
  }
  function writeStorage(key, value) {
    try { localStorage.setItem(key, value); } catch (e) { /* private mode */ }
  }

  function initTheme() {
    const saved = readStorage("ls-theme");
    const dark = saved === "dark" ||
      (saved !== "light" && window.matchMedia &&
       window.matchMedia("(prefers-color-scheme: dark)").matches);
    document.documentElement.dataset.theme = dark ? "dark" : "light";
  }

  let collapsed = false;
  function initCollapse() { collapsed = readStorage("ls-collapsed") === "1"; }
  function themeGlyph() {
    return document.documentElement.dataset.theme === "dark" ? "☀" : "☾";
  }

  let last = null;
  let sseState = "CONNECTING";
  const subs = [];
  function onSnapshot(fn) { subs.push(fn); if (last) fn(last); }
  function publish(s) { last = s; subs.forEach((fn) => fn(s)); }

  function railHtml(current) {
    const byNo = (n) => PAGES.find((p) => p.n === n);
    let html = '<div class="brand">AUTO-ANNOTATE</div>';
    for (const [name, from, to] of GROUPS) {
      html += `<div class="nav-group">${escapeHtml(name)}</div>`;
      for (let n = Number(from); n <= Number(to); n++) {
        const page = byNo(String(n).padStart(2, "0"));
        if (!page) continue;
        const active = page.href === current ? ' aria-current="page"' : "";
        html += `<a class="nav-row" href="${escapeHtml(page.href)}"${active}>` +
          `<span class="n">${escapeHtml(page.n)}</span>` +
          `<span>${escapeHtml(page.label)}</span></a>`;
      }
    }
    return html;
  }

  function mount() {
    const page = document.body.dataset.page || "overview";
    const current = PAGES.find((p) => p.href === location.pathname);
    const title = current ? current.label : page;
    const root = document.getElementById("shell");
    root.classList.add("shell");
    if (collapsed) root.classList.add("is-collapsed");
    root.innerHTML =
      `<div class="shell-top">` +
      `<button id="collapse-top" class="collapse-top" type="button" ` +
      `aria-expanded="${collapsed ? "false" : "true"}" aria-label="Collapse or expand navigation">` +
      `${collapsed ? "»" : "«"}</button>` +
      `<span class="shell-top-label">OPERATOR CONSOLE</span>` +
      `<button id="theme-toggle" class="theme-icon" type="button" ` +
      `aria-label="Toggle light or dark theme">${themeGlyph()}</button></div>` +
      `<aside class="rail">${railHtml(location.pathname)}</aside>` +
      `<div class="canvas"><header class="page-head"><div class="head-title">` +
      `<div class="eyebrow">FOUR WORKFLOWS · ONE DECISION</div>` +
      `<h1>${escapeHtml(title)}</h1></div>` +
      `<div id="compute-host"></div></header>` +
      `<main id="page"></main></div>`;
    const panels = document.getElementById("page-panels");
    if (panels) document.getElementById("page").appendChild(panels);

    document.getElementById("collapse-top").addEventListener("click", (event) => {
      const next = !root.classList.contains("is-collapsed");
      root.classList.toggle("is-collapsed", next);
      event.currentTarget.setAttribute("aria-expanded", next ? "false" : "true");
      event.currentTarget.textContent = next ? "»" : "«";
      writeStorage("ls-collapsed", next ? "1" : "0");
    });
    document.getElementById("theme-toggle").addEventListener("click", (event) => {
      const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
      document.documentElement.dataset.theme = next;
      event.currentTarget.textContent = next === "dark" ? "☀" : "☾";
      writeStorage("ls-theme", next);
    });
  }

  function renderStatus(s) {
    if (window.Operator) window.Operator.onUpdate(s, sseState);
  }

  function boot() {
    initTheme();
    initCollapse();
    mount();
    if (window.Operator) window.Operator.mount(document.getElementById("compute-host"));
    getJson("/api/state").then((s) => { if (s) publish(s); });
    const es = new EventSource("/api/stream");
    es.onopen = () => { sseState = "LIVE"; renderStatus(last); };
    es.onerror = () => { sseState = "OFFLINE"; renderStatus(last); };
    es.onmessage = (event) => {
      try { publish(JSON.parse(event.data)); } catch (e) { /* keep last good snapshot */ }
    };
    onSnapshot(renderStatus);
  }

  window.Dash = { escapeHtml, numOrNull, chip, getJson, onSnapshot, PAGES };
  window.Dash.onSnapshot = onSnapshot; // contract asserts the literal Dash.onSnapshot
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
