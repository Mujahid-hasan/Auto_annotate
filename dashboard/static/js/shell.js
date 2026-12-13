// dashboard/static/js/shell.js — the only SSE owner and the shared UI shell.
// Navigation comes from /api/nav (dashboard/routes.py is the one manifest);
// host/GPU state lives in operator.js, which mounts the strip here and the full
// widget only on the Compute page.
(function () {
  "use strict";

  let NAV = { groups: [], pages: [] };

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
  function initCollapse() {
    collapsed = readStorage("ls-collapsed") === "1";
    // Below 900 px the rail starts collapsed so the page content is the first
    // screen; this is a viewport default, not a stored preference.
    if (window.matchMedia && window.matchMedia("(max-width: 900px)").matches) {
      collapsed = true;
    }
  }
  function themeGlyph() {
    return document.documentElement.dataset.theme === "dark" ? "☀" : "☾";
  }

  let last = null;
  let sseState = "CONNECTING";
  const subs = [];
  function onSnapshot(fn) { subs.push(fn); if (last) fn(last); }
  function publish(s) { last = s; subs.forEach((fn) => fn(s)); }

  // The manifest route for the current location ("/" for the root), so one
  // entry is active and the title comes from the same source.
  function currentRoute() {
    const path = location.pathname.replace(/\/+$/, "");
    return path || "/";
  }

  function titleFor(route) {
    const page = NAV.pages.find((p) => p.route === route);
    return page ? page.title : (document.body.dataset.page || "");
  }

  // The page head's breadcrumb slot: detail pages call Dash.setBreadcrumb
  // ([{label, href}, ..., {label}]) with the existing query state; a page in
  // the rail leaves it empty and hidden.
  function setBreadcrumb(items) {
    const el = document.getElementById("breadcrumb");
    if (!el) return;
    const list = (items || []).filter((item) => item && item.label);
    if (!list.length) {
      el.hidden = true;
      el.innerHTML = "";
      return;
    }
    el.innerHTML = list.map((item, index) => {
      const sep = index
        ? '<span class="breadcrumb-sep" aria-hidden="true">/</span>' : "";
      const label = escapeHtml(item.label);
      const crumb = item.href
        ? `<a href="${escapeHtml(item.href)}">${label}</a>`
        : `<span aria-current="page">${label}</span>`;
      return sep + crumb;
    }).join("");
    el.hidden = false;
  }

  function navRow(page, route) {
    const active = page.route === route ? ' aria-current="page"' : "";
    return `<a class="nav-row" href="${escapeHtml(page.route)}"${active}>` +
      `${escapeHtml(page.title)}</a>`;
  }

  function navHtml(route) {
    let html = "";
    // Ungrouped pages (Overview) come first, above the group labels. Detail
    // pages ride the payload for their titles; only opt-in pages are listed.
    for (const page of NAV.pages) {
      if (page.nav === false || page.group) continue;
      html += navRow(page, route);
    }
    for (const group of NAV.groups) {
      const pages = NAV.pages.filter((p) => p.group === group && p.nav !== false);
      if (!pages.length) continue;
      html += `<div class="nav-group">${escapeHtml(group)}</div>`;
      for (const page of pages) html += navRow(page, route);
    }
    return html;
  }

  function loadNav() {
    return getJson("/api/nav").then((nav) => {
      if (!nav || !Array.isArray(nav.pages) || !Array.isArray(nav.groups)) return;
      NAV = nav;
      const route = currentRoute();
      const navEl = document.getElementById("nav");
      if (navEl) navEl.innerHTML = navHtml(route);
      const title = document.querySelector(".head-title h1");
      if (title) title.textContent = titleFor(route);
    });
  }

  function toggleTitle(button, expanded) {
    button.title = expanded ? "Collapse navigation" : "Expand navigation";
  }

  function mount() {
    const page = document.body.dataset.page || "overview";
    const root = document.getElementById("shell");
    root.classList.add("shell");
    if (collapsed) root.classList.add("is-collapsed");
    root.innerHTML =
      `<section id="gpu-strip" class="gpu-strip" aria-label="GPU status"></section>` +
      `<aside class="rail">` +
      `<div class="rail-top"><button id="collapse-toggle" class="collapse-toggle" type="button" ` +
      `aria-expanded="${collapsed ? "false" : "true"}" aria-label="Collapse or expand navigation" ` +
      `title="${collapsed ? "Expand navigation" : "Collapse navigation"}">` +
      `${collapsed ? "»" : "«"}</button></div>` +
      `<div class="brand">AUTO-ANNOTATE</div>` +
      `<nav id="nav" aria-label="Pages"></nav>` +
      `<div class="rail-bottom"><button id="theme-toggle" class="theme-icon" type="button" ` +
      `aria-label="Toggle light or dark theme" title="Toggle light or dark theme">` +
      `${themeGlyph()}</button></div></aside>` +
      `<div class="canvas"><header class="page-head"><div class="head-title">` +
      `<nav id="breadcrumb" class="breadcrumb" aria-label="Breadcrumb" hidden></nav>` +
      `<h1>${escapeHtml(titleFor(currentRoute()) || page)}</h1></div></header>` +
      `<main id="page"></main></div>`;
    const panels = document.getElementById("page-panels");
    if (panels) document.getElementById("page").appendChild(panels);
    setStripMode();

    document.getElementById("collapse-toggle").addEventListener("click", (event) => {
      const next = !root.classList.contains("is-collapsed");
      root.classList.toggle("is-collapsed", next);
      event.currentTarget.setAttribute("aria-expanded", next ? "false" : "true");
      event.currentTarget.textContent = next ? "»" : "«";
      toggleTitle(event.currentTarget, !next);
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
    runLive = isRunLive(s);
    setStripMode();
    if (window.Operator) window.Operator.onUpdate(s, sseState);
  }

  // The GPU strip is capacity context: the full line belongs to Compute. On
  // every other page it is an unreachable-host alert only (shell.css hides
  // the rest), or the full line again while a run is live. "Live" uses the
  // same evidence as dashboard.state.active_job: a held runner lock or a
  // fresh, unstalled progress write.
  let runLive = false;
  function isRunLive(s) {
    if (!s) return false;
    if (String((s.lock || {}).state) === "held") return true;
    const p = s.progress || {};
    return Boolean(p.last_write) && p.stalled === false;
  }
  function setStripMode() {
    const strip = document.getElementById("gpu-strip");
    if (!strip) return;
    strip.dataset.mode =
      (currentRoute() === "/compute" || runLive) ? "full" : "alert";
  }

  function boot() {
    initTheme();
    initCollapse();
    mount();
    loadNav();
    if (window.Operator) {
      window.Operator.mountStrip(document.getElementById("gpu-strip"));
    }
    getJson("/api/state").then((s) => { if (s) publish(s); });
    const es = new EventSource("/api/stream");
    es.onopen = () => { sseState = "LIVE"; renderStatus(last); };
    es.onerror = () => { sseState = "OFFLINE"; renderStatus(last); };
    es.onmessage = (event) => {
      try { publish(JSON.parse(event.data)); } catch (e) { /* keep last good snapshot */ }
    };
    onSnapshot(renderStatus);
  }

  window.Dash = { escapeHtml, numOrNull, chip, getJson, onSnapshot, setBreadcrumb };
  window.Dash.onSnapshot = onSnapshot; // contract asserts the literal Dash.onSnapshot
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
