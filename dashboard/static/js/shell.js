// dashboard/static/js/shell.js — the only SSE owner and the shared UI shell.
(function () {
  "use strict";

  const PAGES = [
    { n: "01", label: "Overview", href: "/", holds: "pulse, KPIs, destination table" },
    { n: "02", label: "Progress", href: "/progress", holds: "live frames, latency, dial curve" },
    { n: "03", label: "Crop Verification", href: "/crop-verification", holds: "settings, runs, verdicts" },
    { n: "04", label: "Full-image Annotation", href: "/annotation", holds: "tiling settings, boxes" },
    { n: "05", label: "Single-image Inference", href: "/inference", holds: "crop and full-image probes" },
    { n: "06", label: "Classifier Results", href: "/classifier/results", holds: "score tables, baseline" },
    { n: "07", label: "Classifier Analysis", href: "/classifier/analysis", holds: "PR, confusion, latency, VRAM" },
    { n: "08", label: "Export", href: "/export", holds: "JSON/CSV/Markdown results" },
    { n: "09", label: "Logs", href: "/logs", holds: "tailed logs, run history" },
    { n: "10", label: "Controls", href: "/controls", holds: "allowlisted actions, audit" },
  ];
  const GROUPS = [
    ["Monitor", "01", "02"], ["Workflows", "03", "05"],
    ["Results", "06", "08"], ["System", "09", "10"],
  ];
  const LEGEND = [
    ["UP", "up", "●"], ["IN-FLIGHT", "flight", "▲"], ["DOWN", "down", "◆"],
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

  function statusHtml(s) {
    if (!s) return chip("SSE CONNECTING", "flight", "▲");
    const server = s.server || {};
    const lock = s.lock || {};
    const rows = [chip(server.healthy ? "UP" : "DOWN",
                       server.healthy ? "up" : "down", server.healthy ? "●" : "◆")];
    rows.push(chip(`LOCK ${lock.state || "unknown"}`, "locked", "□"));
    for (const [name, task] of Object.entries(s.tasks || {})) {
      const running = task && task.state === "running";
      rows.push(chip(`${name}: ${running ? "IN-FLIGHT" : "IDLE"}`,
                     running ? "flight" : "locked", running ? "▲" : "□"));
    }
    rows.push(chip("GPU 0,5: LOCKED", "locked", "□"));
    rows.push(chip("SSE LIVE", "live", "◎"));
    return rows.join("");
  }

  function gpuHtml(g) {
    if (!g) return '<p class="muted">GPU snapshot pending…</p>';
    const rows = (g.gpus || []).map((card) => {
      const ours = !!card.ours;
      const forbidden = !!card.forbidden;
      const state = forbidden ? "locked" : (ours ? "up" : "locked");
      const word = forbidden ? "RESTRICTED" : (ours ? "OURS" : "NOT OURS");
      return `<span class="chip" data-state="${state}">GPU ${escapeHtml(card.index)} · ` +
        `${escapeHtml(word)} · ${numOrNull(card.mib)} MiB</span>`;
    }).join(" ");
    const age = g.age_s == null ? "age unknown" : `${escapeHtml(g.age_s)}s old`;
    return `<div>${rows || '<span class="muted">no GPU rows</span>'}</div>` +
      `<p class="muted">GPU snapshot ${escapeHtml(age)} — refresh is one-shot, never polled.</p>`;
  }

  function mount() {
    const page = document.body.dataset.page || "overview";
    const current = PAGES.find((p) => p.href === location.pathname);
    const title = current ? current.label : page;
    document.getElementById("shell").innerHTML =
      `<aside class="rail">${railHtml(location.pathname)}</aside>` +
      `<div class="canvas"><header><div class="eyebrow">OPERATOR CONSOLE / 01–10</div>` +
      `<h1>${escapeHtml(title)}</h1>` +
      `<p class="lede">${escapeHtml(current ? current.holds : "local instrument ledger")}</p>` +
      `<div class="status-strip" id="status-strip"></div>` +
      `<div id="gpu-snapshot"></div></header>` +
      `<main id="page"></main>` +
      `<footer class="legend">${LEGEND.map(([w, st, sh]) => chip(w, st, sh)).join("")}</footer>` +
      `</div>`;
    document.getElementById("theme-toggle").addEventListener("click", () => {
      const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
      document.documentElement.dataset.theme = next;
      try { localStorage.setItem("ls-theme", next); } catch (e) { /* private mode */ }
    });
  }

  function boot() {
    initTheme();
    mount();
    getJson("/api/state").then((s) => { if (s) publish(s); });
    const es = new EventSource("/api/stream");
    es.onmessage = (event) => {
      try { publish(JSON.parse(event.data)); } catch (e) { /* keep last good snapshot */ }
    };
    onSnapshot((s) => {
      document.getElementById("status-strip").innerHTML = statusHtml(s);
      document.getElementById("gpu-snapshot").innerHTML = gpuHtml(s && s.gpu);
    });
  }

  window.Dash = { escapeHtml, numOrNull, chip, getJson, onSnapshot, PAGES, LEGEND };
  window.Dash.onSnapshot = onSnapshot; // explicit exposure: shell contract asserts the literal Dash.onSnapshot
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
