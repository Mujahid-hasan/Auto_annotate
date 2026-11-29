// dashboard/static/js/operator.js — top-right host/GPU widget, shared by every page.
// Same-origin fetch only: no remote shell commands, foreign origins or extra storage.
(function () {
  "use strict";
  const { escapeHtml: esc, getJson } = window.Dash;
  const HOSTS_PATH = "/api/operator/hosts";
  const HISTORY_PATH = "/api/operator/gpu/history";
  const SAMPLE_PATH = "/api/operator/gpu/sample";
  const SELECT_PATH = "/api/operator/gpu/select";
  const SHAPES = { RUNNING: "▲", IDLE: "□", STALE: "⊘", DISCONNECTED: "⊘",
                   BLOCKED: "□", OCCUPIED: "▲", FREE: "●" };

  let hostEl = null;
  let hosts = [];
  let history = [];
  let timer = null;

  function postJson(path, body) {
    return fetch(path, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {})
    }).then((r) => r.json().then((value) => ({ ok: r.ok, body: value })))
      .catch(() => ({ ok: false, body: null }));
  }

  function token(word, state) {
    return `<span class="state-token" data-state="${esc(state.toLowerCase())}">` +
      `<span class="shape" aria-hidden="true">${esc(SHAPES[state] || "□")}</span>` +
      `${esc(word)}</span>`;
  }

  function ageText(host) {
    if (host.sample_age_s == null) return "updated age unknown";
    return `updated ${esc(host.sample_age_s)}s ago${host.stale ? " · STALE" : ""}`;
  }

  function gpuRows(host) {
    const cards = ((host.latest && host.latest.gpus) || []);
    if (!cards.length) return `<p class="muted">no timestamped samples yet · ${ageText(host)}</p>`;
    return cards.map((g) => {
      const occupied = (g.mib || 0) > 256 || (g.util_pct || 0) >= 5;
      const selected = host.selected && host.selected.index === g.index;
      const word = occupied ? "OCCUPIED" : "FREE";
      const util = g.util_pct == null ? "null" : `${g.util_pct}%`;
      return `<button type="button" class="gpu-row" data-host="${esc(host.id)}" ` +
        `data-index="${esc(g.index)}" aria-pressed="${selected ? "true" : "false"}">` +
        token(word, word) + ` GPU ${esc(g.index)} · ${esc(g.mib)} MiB · ${esc(util)}` +
        `${selected ? " · SELECTED" : ""}</button>`;
    }).join("") + `<p class="muted">${ageText(host)}</p>`;
  }

  function hostRows() {
    return hosts.map((h) => {
      const name = token(h.connected ? "CONNECTED" : "DISCONNECTED",
                         h.connected ? "RUNNING" : "DISCONNECTED");
      const target = h.selected ? `GPU ${h.selected.index}` : "no GPU selected";
      const action = h.connected
        ? '<button type="button" class="widget-btn" data-disconnect="1">Disconnect</button>'
        : `<button type="button" class="widget-btn" data-connect="${esc(h.id)}">Connect</button>`;
      return `<div class="widget-host" data-host="${esc(h.id)}">` +
        `<div class="widget-host-head"><strong>${esc(h.name)}</strong>${name}${action}</div>` +
        `<div class="muted">${esc(h.address)} · ${esc(target)} · ${esc(h.user)}</div>` +
        `<div class="widget-gpus">${gpuRows(h)}</div></div>`;
    }).join("");
  }

  function polyline(rows, index, field, max) {
    return rows.map((s, n) => {
      const card = (s.gpus || []).find((g) => g.index === index);
      const value = card && card[field] != null ? card[field] : null;
      if (value == null) return null;
      const x = (n / Math.max(1, rows.length - 1) * 300).toFixed(1);
      const y = (58 - Math.min(1, value / max) * 52).toFixed(1);
      return `${x},${y}`;
    }).filter(Boolean).join(" ");
  }

  function charts() {
    const rows = history.filter((s) => (s.gpus || []).length);
    if (!rows.length) return '<p class="muted">no timestamped samples yet</p>';
    const indices = [...new Set(rows.reduce((all, s) =>
      all.concat((s.gpus || []).map((g) => g.index)), []))].sort((a, b) => a - b);
    const parts = indices.map((index) => {
      const series = rows.filter((s) => (s.gpus || []).some((g) => g.index === index));
      const peak = Math.max.apply(null, series.map((s) => {
        const card = s.gpus.find((g) => g.index === index);
        return card && card.mib != null ? card.mib : 0;
      }));
      const mem = polyline(series, index, "mib", Math.max(1, peak));
      const util = polyline(series, index, "util_pct", 100);
      const tail = series[series.length - 1];
      return `<div class="spec-tile gpu-chart"><h5>GPU ${esc(index)}</h5>` +
        `<svg viewBox="0 0 300 60" role="img" aria-label="GPU ${esc(index)} memory and utilisation history">` +
        `<title>${esc(series[0].ts)} → ${esc(tail.ts)}</title>` +
        `<line class="chart-grid" x1="0" y1="58" x2="300" y2="58"></line>` +
        `<polyline class="chart-line" points="${esc(mem)}"></polyline>` +
        `<polyline class="chart-band" points="${esc(util)}"></polyline></svg>` +
        `<p class="muted">MiB (solid) · util % (dashed) · ${esc(series.length)} samples` +
        ` · last ${esc(tail.ts)}</p></div>`;
    });
    return `<div class="spec-tiles">${parts.join("")}</div>`;
  }

  function sampleTable() {
    const rows = history.slice(-5).reverse();
    if (!rows.length) return "";
    return `<table class="data"><thead><tr><th>ts</th><th>host</th><th>gpu</th>` +
      `<th>MiB</th><th>util %</th></tr></thead><tbody>` +
      rows.map((s) => (s.gpus || []).map((g) =>
        `<tr><td>${esc(s.ts)}</td><td>${esc(s.host)}</td>` +
        `<td>${esc(g.index)}</td><td>${esc(g.mib == null ? "null" : g.mib)}</td>` +
        `<td>${esc(g.util_pct == null ? "null" : g.util_pct)}</td></tr>`).join("") ||
        `<tr><td>${esc(s.ts)}</td><td>${esc(s.host)}</td><td colspan="3">` +
        `${esc(s.error || "probe failed — no values")}</td></tr>`).join("") +
      `</tbody></table>`;
  }

  function legend() {
    return `<details class="state-legend"><summary>State legend</summary>` +
      Object.keys(SHAPES).map((word) => token(word, word)).join(" ") +
      `<p class="muted">Availability decides. GPU 0 and GPU 5 are usable when free; ` +
      `ownership is informational. Occupied GPUs require explicit confirm.</p></details>`;
  }

  function render() {
    if (!hostEl) return;
    hostEl.querySelector("#widget-hosts").innerHTML = hostRows();
    hostEl.querySelector("#widget-charts").innerHTML = charts() + sampleTable();
  }

  function syncPolling() {
    const connected = hosts.some((h) => h.connected);
    if (connected && !timer) timer = setInterval(refresh, 60000);
    if (!connected && timer) { clearInterval(timer); timer = null; }
  }

  function load() {
    return Promise.all([getJson(HOSTS_PATH), getJson(HISTORY_PATH + "?limit=120")])
      .then(([h, sampleRows]) => {
        if (Array.isArray(h)) hosts = h;
        history = Array.isArray(sampleRows) ? sampleRows : [];
        render();
        syncPolling();
      });
  }

  function refresh() {
    const message = hostEl && hostEl.querySelector("#widget-message");
    if (message) message.textContent = "Sampling…";
    return postJson(SAMPLE_PATH, {}).then((result) => {
      if (message) {
        message.textContent = result.ok && result.body && !result.body.error
          ? "Sampled " + result.body.ts
          : "Sampling failed — last stored sample kept";
      }
      return load();
    });
  }

  function select(host, index, confirm) {
    return postJson(SELECT_PATH, { host: host, index: index, confirm: confirm === true })
      .then((result) => {
        const box = hostEl.querySelector("#widget-confirm");
        if (result.ok) { box.innerHTML = ""; return load(); }
        const detail = (result.body && result.body.detail) || "selection refused";
        box.innerHTML = `<p class="attention-line">${esc(detail)} ` +
          `<button type="button" class="widget-btn" data-confirm-gpu="${esc(host)}" ` +
          `data-index="${esc(index)}">Confirm occupied GPU ${esc(index)}</button></p>`;
        return null;
      });
  }

  function onClick(event) {
    const button = event.target.closest("button");
    if (!button || !hostEl) return;
    if (button.dataset.connect) {
      postJson("/api/operator/hosts/" + button.dataset.connect + "/connect", {})
        .then(load);
    } else if (button.hasAttribute("data-disconnect")) {
      postJson("/api/operator/hosts/disconnect", {}).then(load);
    } else if (button.id === "widget-refresh") {
      refresh();
    } else if (button.id === "widget-toggle") {
      const details = hostEl.querySelector("#widget-detail");
      details.open = !details.open;
      button.setAttribute("aria-expanded", details.open ? "true" : "false");
    } else if (button.dataset.confirmGpu) {
      select(button.dataset.confirmGpu, button.dataset.index, true);
    } else if (button.classList.contains("gpu-row")) {
      select(button.dataset.host, button.dataset.index, false);
    }
  }

  function onUpdate(snapshot, sseState) {
    if (!hostEl) return;
    const dot = hostEl.querySelector("#widget-sse");
    if (!dot) return;
    const live = sseState === "LIVE";
    dot.textContent = live ? "SSE LIVE" : (sseState === "OFFLINE" ? "SSE OFFLINE" : "SSE CONNECTING");
    dot.dataset.state = live ? "up" : (sseState === "OFFLINE" ? "down" : "flight");
  }

  function mount(el) {
    if (!el) return Promise.resolve();
    hostEl = el;
    hostEl.innerHTML =
      '<section class="compute-widget" id="compute-widget" aria-label="Host and GPU connection">' +
      '<div class="widget-head"><strong>COMPUTE</strong>' +
      '<span id="widget-sse" class="widget-sse">SSE CONNECTING</span>' +
      '<button type="button" id="widget-refresh" class="widget-btn">Refresh</button>' +
      '<button type="button" id="widget-toggle" class="widget-btn" aria-expanded="false">' +
      'Charts</button></div>' +
      '<div id="widget-message" class="muted" role="status"></div>' +
      '<div id="widget-hosts"></div><div id="widget-confirm"></div>' +
      '<details id="widget-detail"><summary>GPU history &amp; legend</summary>' +
      '<div id="widget-charts"></div>' + legend() + '</details></section>';
    hostEl.addEventListener("click", onClick);
    return load();
  }

  window.Operator = { mount: mount, refresh: refresh, onUpdate: onUpdate,
                      postJson: postJson, token: token };
})();
