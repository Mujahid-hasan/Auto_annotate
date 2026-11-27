// dashboard/static/js/shell.js — the only SSE owner and the shared UI shell.
(function () {
  "use strict";

  const PAGES = [
    { n: "01", label: "Overview", href: "/", holds: "pulse, KPIs, destination table", state: "READY" },
    { n: "02", label: "Progress", href: "/progress", holds: "live frames, latency, dial curve", state: "READY" },
    { n: "03", label: "Crop Verification", href: "/crop-verification", holds: "settings, runs, verdicts", state: "READY" },
    { n: "04", label: "Full-image Annotation", href: "/annotation", holds: "tiling settings, boxes", state: "READY" },
    { n: "05", label: "Single-image Inference", href: "/inference", holds: "crop and full-image probes", state: "PLANNED" },
    { n: "06", label: "Classifier Results", href: "/classifier/results", holds: "score tables, baseline", state: "READY" },
    { n: "07", label: "Classifier Analysis", href: "/classifier/analysis", holds: "PR, confusion, latency, VRAM", state: "READY" },
    { n: "08", label: "Export", href: "/export", holds: "JSON/CSV/Markdown results", state: "PLANNED" },
    { n: "09", label: "Logs", href: "/logs", holds: "tailed logs, run history", state: "READY" },
    { n: "10", label: "Controls", href: "/controls", holds: "allowlisted actions, audit", state: "READY" },
  ];
  const GROUPS = [
    ["Monitor", "01", "02"], ["Workflows", "03", "05"],
    ["Results", "06", "08"], ["System", "09", "10"],
  ];
  const LEGEND = [
    ["UP", "up", "●"], ["IN-FLIGHT", "flight", "▲"], ["DOWN", "down", "⊘"],
    ["LIVE", "live", "◎"], ["LOCKED", "locked", "□"],
    ["BASELINE", "baseline", "▮"], ["GOOD / BAD", "verdict", "✓ / ✕"],
  ];

  function escapeHtml(v) {
    return String(v == null ? "-" : v).replace(/[&<>"']/g, (c) => (
      { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }
  function numOrNull(v) {
    return (v == null || !Number.isFinite(Number(v))) ? "null" : String(v);
  }
  function chip(word, state, shape) {
    const glyph = shape == null ? "" : shape;
    return `<span class="chip" data-state="${escapeHtml(state)}">` +
      `<span class="shape" aria-hidden="true">${escapeHtml(glyph)}</span>` +
      `${escapeHtml(word)}</span>`;
  }
  function getJson(path) {
    return fetch(path).then((r) => (r.ok ? r.json() : null)).catch(() => null);
  }

  function initTheme() {
    let saved = null;
    try { saved = localStorage.getItem("ls-theme"); } catch (e) { saved = null; }
    const dark = saved === "dark" ||
      (saved !== "light" && window.matchMedia &&
       window.matchMedia("(prefers-color-scheme: dark)").matches);
    document.documentElement.dataset.theme = dark ? "dark" : "light";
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
          `<span>${escapeHtml(page.label)}</span>` +
          `<span class="state">${active ? "LIVE" : "—"}</span></a>`;
      }
    }
    html += '<div class="session-meta"><span class="muted">local operator · single session</span>' +
      '<button id="theme-toggle" class="theme-toggle" type="button">Toggle light / dark</button></div>';
    return html;
  }

  function statusHtml(s, connection) {
    if (!s) return chip("SSE CONNECTING", "flight", "▲");
    const server = s.server || {};
    const lock = s.lock || {};
    const rows = [chip(server.healthy ? "UP" : "DOWN",
                       server.healthy ? "up" : "down", server.healthy ? "●" : "⊘")];
    rows.push(chip(`LOCK ${lock.state || "unknown"}`, "locked", "□"));
    if (lock.state === "held") rows.push(chip("IN-FLIGHT", "flight", "▲"));
    for (const [name, task] of Object.entries(s.tasks || {})) {
      const word = String(task && task.state || "unknown").toUpperCase();
      rows.push(chip(`${name}: ${word}`, "locked", "□"));
    }
    const live = connection === "LIVE";
    const offline = connection === "OFFLINE";
    rows.push(chip(live ? "SSE LIVE" : (offline ? "SSE OFFLINE" : "SSE CONNECTING"),
                   live ? "live" : (offline ? "down" : "flight"), live ? "◎" : "◆"));
    return rows.join("");
  }

  function gpuHtml(g) {
    if (!g) return '<p class="muted">GPU snapshot pending…</p>';
    const rows = (g.gpus || []).map((card) => {
      const ours = !!card.ours;
      const forbidden = !!card.forbidden;
      const state = "locked"; // tenancy is a neutral fact, never an UP/DOWN health hue
      const word = forbidden ? "RESTRICTED" : (ours ? "OURS" : "NOT OURS");
      return chip(`GPU ${escapeHtml(card.index)} · ${word} · ${numOrNull(card.mib)} MiB`,
                  state, "□");
    }).join(" ");
    const age = g.age_s == null ? "age unknown" : `${escapeHtml(g.age_s)}s old`;
    return `<div>${rows || '<span class="muted">no GPU rows</span>'}</div>` +
      `<p class="muted">GPU snapshot ${escapeHtml(age)} — refresh is one-shot, never polled.</p>`;
  }

  function mount() {
    const page = document.body.dataset.page || "overview";
    const current = PAGES.find((p) => p.href === location.pathname);
    const title = current ? current.label : page;
    const root = document.getElementById("shell");
    root.classList.add("shell");
    root.innerHTML =
      `<aside class="rail">${railHtml(location.pathname)}</aside>` +
      `<div class="canvas"><header><div class="eyebrow">OPERATOR CONSOLE / 01–10</div>` +
      `<h1>${escapeHtml(title)}</h1>` +
      `<p class="lede">${escapeHtml(current ? current.holds : "local instrument ledger")}</p>` +
      `<div class="status-strip" id="status-strip"></div>` +
      `<div id="page-chips"></div>` +
      `<div id="gpu-snapshot"></div></header>` +
      `<main id="page"></main>` +
      `<footer class="legend">${LEGEND.map(([w, st, sh]) => chip(w, st, sh)).join("")}</footer>` +
      `</div>`;
    const panels = document.getElementById("page-panels");
    if (panels) document.getElementById("page").appendChild(panels);
    document.getElementById("theme-toggle").addEventListener("click", () => {
      const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
      document.documentElement.dataset.theme = next;
      try { localStorage.setItem("ls-theme", next); } catch (e) { /* private mode */ }
    });
  }

  function renderStatus(s) {
    document.getElementById("status-strip").innerHTML = statusHtml(s, sseState);
    document.getElementById("gpu-snapshot").innerHTML = gpuHtml(s && s.gpu);
  }

  function boot() {
    initTheme();
    mount();
    getJson("/api/state").then((s) => { if (s) publish(s); });
    const es = new EventSource("/api/stream");
    es.onopen = () => { sseState = "LIVE"; renderStatus(last); };
    es.onerror = () => { sseState = "OFFLINE"; renderStatus(last); };
    es.onmessage = (event) => {
      try { publish(JSON.parse(event.data)); } catch (e) { /* keep last good snapshot */ }
    };
    onSnapshot(renderStatus);
  }

  window.Dash = { escapeHtml, numOrNull, chip, getJson, onSnapshot, PAGES, LEGEND };
  window.Dash.onSnapshot = onSnapshot; // explicit exposure: shell contract asserts the literal Dash.onSnapshot
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
