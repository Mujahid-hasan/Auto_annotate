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
  const CHART_H = 104;
  const PAD = { l: 36, r: 38, t: 12, b: 20 };

  let hostEl = null;
  let stripEl = null;
  let hosts = [];
  let history = [];
  let timer = null;
  let loading = null;
  let lastChartWidth = 0;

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

  function fmt(value, suffix) {
    if (value == null) return "null";
    return `${esc(value)}${suffix || ""}`;
  }

  function gpuRows(host) {
    const cards = ((host.latest && host.latest.gpus) || []);
    if (!cards.length) return `<p class="muted">no timestamped samples yet · ${ageText(host)}</p>`;
    return cards.map((g) => {
      const occupied = (g.mib || 0) > 256 || (g.util_pct || 0) >= 5 ||
        (g.util_mem_pct || 0) >= 5;
      const selected = host.selected && host.selected.index === g.index;
      const word = occupied ? "OCCUPIED" : "FREE";
      const util = g.util_pct == null ? "null" : `${g.util_pct}%`;
      const used = g.used_mib == null ? g.mib : g.used_mib;
      return `<button type="button" class="gpu-row" data-host="${esc(host.id)}" ` +
        `data-index="${esc(g.index)}" aria-pressed="${selected ? "true" : "false"}">` +
        token(word, word) + ` GPU ${esc(g.index)} · ${fmt(g.name, "")} · ` +
        `${fmt(used, " MiB")} / ${fmt(g.total_mib, " MiB")} · util ${esc(util)} · ` +
        `VRAM ${fmt(g.util_mem_pct, "%")} · ${fmt(g.power_w, " W")} · ` +
        `${fmt(g.temp_c, " C")}` + `${selected ? " · SELECTED" : ""}</button>`;
    }).join("") + `<p class="muted">${ageText(host)}</p>`;
  }

  function hostRows() {
    return hosts.map((h) => {
      const name = token(h.connected ? "CONNECTED" : "DISCONNECTED",
                          h.connected ? "RUNNING" : "DISCONNECTED");
      const target = h.selected ? `GPU ${h.selected.index}` : "no GPU selected";
      const action = h.connected
        ? `<button type="button" class="widget-btn" data-disconnect="${esc(h.id)}">Disconnect</button>`
        : `<button type="button" class="widget-btn" data-connect="${esc(h.id)}">Connect</button>`;
      return `<div class="widget-host" data-host="${esc(h.id)}">` +
        `<div class="widget-host-head"><strong>${esc(h.name)}</strong>${name}${action}</div>` +
        `<div class="muted">${esc(h.address)} · ${esc(target)} · ${esc(h.user)}</div>` +
        `<div class="widget-gpus">${gpuRows(h)}</div></div>`;
    }).join("");
  }

  function clock(ts) {
    if (!ts) return "?";
    const parsed = new Date(ts);
    if (!isNaN(parsed.getTime())) return parsed.toISOString().slice(11, 19);
    const tail = String(ts).slice(11, 19);
    return tail || "?";
  }

  function niceMax(value) {
    if (!value || value <= 0) return 1;
    const power = Math.pow(10, Math.floor(Math.log10(value)));
    return Math.ceil(value / power) * power;
  }

  function chartWidth() {
    const box = hostEl && hostEl.querySelector("#widget-charts");
    const width = box ? box.clientWidth : 0;
    return Math.max(240, Math.min(420, width || 300));
  }

  function chartTile(hostId, index, rows, width) {
    const cards = rows.filter((s) => s.host === hostId &&
      (s.gpus || []).some((g) => g.index === index))
      .map((s) => ({ ts: s.ts, card: s.gpus.find((g) => g.index === index) }))
      .filter((row) => row.card);
    const values = cards.map((row) => row.card.used_mib == null
      ? row.card.mib : row.card.used_mib).filter((v) => v != null);
    const peak = niceMax(Math.max(1, ...values));
    const plotW = width - PAD.l - PAD.r;
    const plotH = CHART_H - PAD.t - PAD.b;
    const x = (i) => PAD.l + (cards.length < 2 ? plotW / 2 : i / (cards.length - 1) * plotW);
    const yMem = (v) => PAD.t + plotH - (v / peak) * plotH;
    const yUtil = (v) => PAD.t + plotH - (v / 100) * plotH;
    const points = (field, scale) => cards.map((row, i) => {
      const value = row.card[field] == null ? row.card.mib : row.card[field];
      return value == null ? null : `${x(i).toFixed(1)},${scale(value).toFixed(1)}`;
    }).filter(Boolean).join(" ");
    const first = cards[0];
    const last = cards[cards.length - 1];
    const now = values.length ? values[values.length - 1] : null;
    const low = values.length ? Math.min(...values) : null;
    const high = values.length ? Math.max(...values) : null;
    const mid = Math.round(peak / 2);
    const note = cards.length < 2
      ? `<p class="muted chart-note">1 sample — no trend yet · current ${esc(now)} MiB</p>`
      : "";
    return `<div class="spec-tile gpu-chart" data-host="${esc(hostId)}" data-index="${esc(index)}">` +
      `<h5>${esc(hostId)} · GPU ${esc(index)}</h5>` +
      `<div class="chart-values"><span>now <b>${esc(now)} MiB</b></span>` +
      `<span>min ${esc(low)}</span><span>max ${esc(high)}</span>` +
      `<span>util ${fmt(last.card.util_pct, "%")}</span></div>${note}` +
      `<svg viewBox="0 0 ${width} ${CHART_H}" role="img" ` +
      `aria-label="${esc(hostId)} GPU ${esc(index)} memory and utilisation history">` +
      `<text class="chart-axis" x="1" y="${PAD.t + 4}">${peak} MiB</text>` +
      `<text class="chart-axis" x="1" y="${(PAD.t + plotH / 2 + 4).toFixed(1)}">${mid}</text>` +
      `<text class="chart-axis" x="1" y="${PAD.t + plotH}">0</text>` +
      `<text class="chart-axis" x="${width - PAD.r + 3}" y="${PAD.t + 4}">100%</text>` +
      `<text class="chart-axis" x="${width - PAD.r + 3}" y="${(PAD.t + plotH / 2 + 4).toFixed(1)}">50%</text>` +
      `<text class="chart-axis" x="${width - PAD.r + 3}" y="${PAD.t + plotH}">0%</text>` +
      `<line class="chart-grid" x1="${PAD.l}" y1="${PAD.t}" x2="${width - PAD.r}" y2="${PAD.t}"></line>` +
      `<line class="chart-grid" x1="${PAD.l}" y1="${(PAD.t + plotH / 2).toFixed(1)}" ` +
      `x2="${width - PAD.r}" y2="${(PAD.t + plotH / 2).toFixed(1)}"></line>` +
      `<line class="chart-grid" x1="${PAD.l}" y1="${PAD.t + plotH}" x2="${width - PAD.r}" y2="${PAD.t + plotH}"></line>` +
      `<polyline class="chart-line" points="${esc(points("used_mib", yMem))}"></polyline>` +
      `<polyline class="chart-band" points="${esc(points("util_pct", yUtil))}"></polyline>` +
      `<text class="chart-axis" x="${PAD.l}" y="${CHART_H - 2}">${esc(clock(first.ts))}</text>` +
      `<text class="chart-axis" x="${width - PAD.r}" y="${CHART_H - 2}" text-anchor="end">` +
      `${esc(clock(last.ts))}</text></svg></div>`;
  }

  function chartLegend() {
    return '<div class="chart-legend" role="note">' +
      '<span><i></i>VRAM MiB (solid)</span>' +
      '<span><i class="dashed"></i>util % (dashed)</span></div>';
  }

  function charts() {
    const rows = history.filter((s) => (s.gpus || []).length);
    if (!rows.length) return '<p class="muted">no timestamped samples yet</p>';
    const keys = [];
    rows.forEach((s) => (s.gpus || []).forEach((g) => {
      const key = JSON.stringify([s.host || "?", g.index]);
      if (!keys.some((existing) => existing === key)) keys.push(key);
    }));
    keys.sort();
    const width = chartWidth();
    lastChartWidth = width;
    return chartLegend() + '<div class="spec-tiles">' + keys.map((key) => {
      const parts = JSON.parse(key);
      return chartTile(parts[0], parts[1], rows, width);
    }).join("") + "</div>";
  }

  function sampleTable() {
    const rows = history.slice(-5).reverse();
    if (!rows.length) return "";
    return `<table class="data"><thead><tr><th>ts</th><th>host</th><th>gpu</th>` +
      `<th>MiB</th><th>util %</th><th>VRAM %</th><th>W</th><th>C</th></tr></thead><tbody>` +
      rows.map((s) => (s.gpus || []).map((g) =>
        `<tr><td>${esc(s.ts)}</td><td>${esc(s.host)}</td>` +
        `<td>${esc(g.index)}</td><td>${esc(g.mib == null ? "null" : g.mib)}</td>` +
        `<td>${esc(g.util_pct == null ? "null" : g.util_pct)}</td>` +
        `<td>${fmt(g.util_mem_pct, "")}</td><td>${fmt(g.power_w, "")}</td>` +
        `<td>${fmt(g.temp_c, "")}</td></tr>`).join("") ||
        `<tr><td>${esc(s.ts)}</td><td>${esc(s.host)}</td><td colspan="6">` +
        `${esc(s.error || "probe failed — no values")}</td></tr>`).join("") +
      `</tbody></table>`;
  }

  function legend() {
    return `<details class="state-legend"><summary>State legend</summary>` +
      Object.keys(SHAPES).map((word) => token(word, word)).join(" ") +
      `<p class="muted">Availability decides. GPU 0 and GPU 5 are usable when free; ` +
      `ownership is informational. Occupied GPUs require explicit confirm.</p></details>`;
  }

  // The strip is the only GPU surface on nine pages: one compact line per
  // connected host, formatted server-side (dashboard.gpu_strip). Unknown
  // values were already omitted there, so this renderer never invents one.
  function renderStrip() {
    if (!stripEl) return;
    const lines = hosts.filter((h) => h.connected && h.strip).map((h) => h.strip);
    const link = '<a class="gpu-strip-link" href="/compute">Compute →</a>';
    if (!lines.length) {
      stripEl.innerHTML =
        '<span class="gpu-strip-hosts"><span class="gpu-strip-empty">' +
        'No host connected</span></span>' + link;
      return;
    }
    const rows = lines.map((line) =>
      '<span class="gpu-strip-host">' +
      `<span class="gpu-strip-name">${esc(line.name)}</span> ` +
      `<span class="gpu-strip-dot" data-state="${esc(line.state)}" aria-hidden="true">●</span> ` +
      `<span class="gpu-strip-state">${esc(line.state)}</span>` +
      (line.detail ? ` <span class="gpu-strip-detail">· ${esc(line.detail)}</span>` : "") +
      "</span>").join("");
    stripEl.innerHTML = `<span class="gpu-strip-hosts">${rows}</span>` + link;
  }

  function render() {
    if (!hostEl) return;
    const details = hostEl.querySelector("#widget-detail");
    const wasOpen = details ? details.open : false;
    hostEl.querySelector("#widget-hosts").innerHTML = hostRows();
    hostEl.querySelector("#widget-charts").innerHTML = charts() + sampleTable();
    const current = hostEl.querySelector("#widget-detail");
    if (current) current.open = wasOpen;
    const toggle = hostEl.querySelector("#widget-toggle");
    if (toggle) toggle.setAttribute("aria-expanded", wasOpen ? "true" : "false");
  }

  function syncPolling() {
    const connected = hosts.some((h) => h.connected);
    if (connected && !timer) timer = setInterval(refresh, 60000);
    if (!connected && timer) { clearInterval(timer); timer = null; }
  }

  function load() {
    // The strip and the Compute widget share this one fetch: both mount
    // functions may call load() in the same tick, and one request serves both.
    if (loading) return loading;
    loading = Promise.all([getJson(HOSTS_PATH), getJson(HISTORY_PATH + "?limit=120")])
      .then(([h, sampleRows]) => {
        if (Array.isArray(h)) hosts = h;
        history = Array.isArray(sampleRows) ? sampleRows : [];
        renderStrip();
        render();
        syncPolling();
      })
      .finally(() => { loading = null; });
    return loading;
  }

  function withTimeout(promise, ms) {
    return Promise.race([promise, new Promise((resolve) => {
      setTimeout(() => resolve({ ok: false, body: null, timedOut: true }), ms);
    })]);
  }

  function refresh() {
    const message = hostEl && hostEl.querySelector("#widget-message");
    if (message) message.textContent = "Sampling…";
    const connected = hosts.filter((h) => h.connected);
    const requests = connected.length
      ? connected.map((h) => withTimeout(postJson(SAMPLE_PATH, { host: h.id }), 75000))
      : [withTimeout(postJson(SAMPLE_PATH, {}), 75000)];
    return Promise.all(requests).then((results) => {
      if (message) {
        const ok = results.filter((r) => r.ok && r.body && !r.body.error).length;
        message.textContent = ok === results.length
          ? `Sampled ${ok} host${ok === 1 ? "" : "s"} — last sample ` +
            `${(results[results.length - 1].body || {}).ts || "unknown"}`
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
    } else if (button.dataset.disconnect) {
      postJson("/api/operator/hosts/" + button.dataset.disconnect + "/disconnect", {})
        .then(load);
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

  function mountStrip(el) {
    if (!el) return Promise.resolve();
    stripEl = el;
    renderStrip();
    return load();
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
    window.addEventListener("resize", () => {
      if (hostEl && Math.abs(chartWidth() - lastChartWidth) >= 12) render();
    });
    return load();
  }

  window.Operator = { mount: mount, mountStrip: mountStrip, refresh: refresh,
                      onUpdate: onUpdate, postJson: postJson, token: token };
})();
