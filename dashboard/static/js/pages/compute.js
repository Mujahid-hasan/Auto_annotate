// dashboard/static/js/pages/compute.js — the Compute page renderer.
// It maps the server-built view (dashboard/compute.py) to HTML and SVG and
// formats nothing: every number, unit, word and coordinate arrives formatted.
// Host/GPU actions go through the same narrow same-origin endpoints as before.
(function () {
  "use strict";
  const { escapeHtml: esc, getJson } = window.Dash;
  const ENDPOINT = "/api/operator/compute";
  const panel = document.getElementById("compute-panel");
  let view = null;
  let hours = "1";
  let confirm = null;
  let message = "";
  let requestId = 0;

  function post(path, body) {
    return window.Operator.postJson(path, body);
  }

  function withTimeout(promise, ms) {
    return Promise.race([promise, new Promise((resolve) => {
      setTimeout(() => resolve({ ok: false, body: null, timedOut: true }), ms);
    })]);
  }

  function refreshStrip() {
    window.Operator.mountStrip(document.getElementById("gpu-strip"));
  }

  function sparkSvg(spark, title) {
    return `<svg class="gpu-spark" viewBox="${esc(spark.view_box)}" role="img" ` +
      `aria-label="${esc(title)} last-hour memory">` +
      `<polyline points="${esc(spark.points)}"></polyline></svg>` +
      `<span class="spark-values">${esc(spark.values_label)}</span>`;
  }

  function vramCell(vram) {
    return `<span class="vram-cell">` +
      `<span class="vram-bar" role="img" aria-label="${esc(vram.aria_label)}">` +
      `<span class="vram-used" style="width:${vram.used_pct}%"></span></span>` +
      `<span class="vram-free-total">${esc(vram.free_total_label)}</span></span>`;
  }

  function gpuRow(gpu, host) {
    const badge = gpu.badge
      ? `<span class="gpu-badge" data-tone="${esc(gpu.badge.tone)}">` +
        `${esc(gpu.badge.word)}</span>`
      : "";
    return `<tr class="compute-gpu" data-host="${esc(host.id)}" ` +
      `data-index="${esc(gpu.index)}" data-selected="${gpu.selected}">` +
      `<td class="gpu-title">${esc(gpu.title)}</td>` +
      `<td class="gpu-state">${badge}</td>` +
      `<td class="gpu-vram">${gpu.vram ? vramCell(gpu.vram) : ""}</td>` +
      `<td class="gpu-util">${esc(gpu.util || "")}</td>` +
      `<td class="gpu-temp">${esc(gpu.temp || "")}</td>` +
      `<td class="gpu-spark-cell">${gpu.spark ? sparkSvg(gpu.spark, gpu.title) : ""}</td>` +
      `<td class="gpu-action"><button type="button" class="widget-btn gpu-select" ` +
      `data-gpu-select="${esc(host.id)}" data-index="${esc(gpu.index)}" ` +
      `aria-pressed="${gpu.selected}" aria-label="${esc(gpu.aria_label)}">` +
      `${esc(gpu.select_label)}</button></td></tr>`;
  }

  function hostCard(host) {
    const actions = host.connected
      ? `<button type="button" class="widget-btn" data-disconnect="${esc(host.id)}">` +
        `${esc(host.connect_label)}</button>` +
        `<button type="button" class="widget-btn" data-sample="${esc(host.id)}"` +
        (host.ssh_retry_label ? ` disabled aria-disabled="true"` : "") + `>` +
        `${esc(host.ssh_retry_label || "Sample now")}</button>`
      : `<button type="button" class="widget-btn" data-connect="${esc(host.id)}">` +
        `${esc(host.connect_label)}</button>`;
    const gpus = host.gpus.length
      ? `<table class="gpu-table"><thead><tr>` +
        `<th>GPU</th><th>state</th><th>free / total</th><th>util</th>` +
        `<th>temp</th><th class="spark-col">sparkline</th><th>Select</th>` +
        `</tr></thead><tbody>` +
        host.gpus.map((gpu) => gpuRow(gpu, host)).join("") +
        `</tbody></table>`
      : `<p class="compute-empty">${esc(host.empty_text || "")}</p>`;
    return `<article class="compute-host" data-host="${esc(host.id)}">` +
      `<header class="compute-host-head">` +
      `<h2 class="compute-host-name">${esc(host.name)}</h2>` +
      `<span class="host-state" data-state="${esc(host.state_tone)}">` +
      `${esc(host.state_word)}</span>` +
      `<span class="host-age">${esc(host.age_label)}</span>` +
      `<span class="host-summary">${esc(host.summary)}</span>` +
      `<span class="host-actions">${actions}</span></header>` +
      `<p class="host-meta">${esc(host.meta)}</p>` +
      (host.probe_note
        ? `<p class="host-meta host-probe" role="status">${esc(host.probe_note)}</p>`
        : "") +
      `<div class="compute-gpus">${gpus}</div>` +
      `</article>`;
  }

  function selectionBlock(selection) {
    if (!selection || !selection.selected) return "";
    const confirmButton = selection.confirm_label
      ? `<button type="button" class="widget-btn" ` +
        `data-confirm-gpu="${esc(selection.host)}" data-index="${esc(selection.index)}">` +
        `${esc(selection.confirm_label)}</button>`
      : "";
    return `<div id="selection-note" class="selection-note" ` +
      `data-tone="${esc(selection.tone)}">` +
      `<p class="selection-text">${esc(selection.text)}</p>` +
      (selection.note
        ? `<p class="selection-note-line">${esc(selection.note)}</p>` : "") +
      confirmButton + `</div>`;
  }

  function confirmBlock(state) {
    return `<div class="selection-note selection-confirm-note" data-tone="warning">` +
      `<p class="selection-text">${esc(state.text)}</p>` +
      `<button type="button" class="widget-btn" ` +
      `data-confirm-gpu="${esc(state.host)}" data-index="${esc(state.index)}">` +
      `${esc(state.label)}</button></div>`;
  }

  function chartTile(chart) {
    const size = chart.full ? "is-full" : "is-small";
    if (chart.placeholder) {
      return `<article class="compute-chart ${size}" data-chart="${esc(chart.key)}">` +
        `<h3 class="chart-label">${esc(chart.label)}</h3>` +
        `<div class="chart-empty">${esc(chart.placeholder)} ` +
        `<span class="chart-empty-reason">${esc(chart.reason)}</span></div></article>`;
    }
    if (!chart.full) {
      return `<article class="compute-chart is-small" data-chart="${esc(chart.key)}">` +
        `<h3 class="chart-label">${esc(chart.label)}</h3>` +
        `<svg class="compute-svg compute-svg-small" viewBox="${esc(chart.view_box)}" ` +
        `role="img" aria-label="${esc(chart.aria_label)}">` +
        `<polyline class="chart-line" data-series="vram" ` +
        `points="${esc(chart.vram_points)}"></polyline>` +
        `<polyline class="chart-line chart-line-util" data-series="util" ` +
        `points="${esc(chart.util_points)}"></polyline></svg></article>`;
    }
    const plot = chart.plot;
    const grid = chart.left_axis.map((tick) =>
      `<line class="chart-grid" x1="${plot.left}" y1="${tick.y}" ` +
      `x2="${plot.right}" y2="${tick.y}"></line>`).join("");
    const left = chart.left_axis.map((tick) =>
      `<text class="chart-axis" x="1" y="${tick.y}">${esc(tick.label)}</text>`).join("");
    const right = chart.right_axis.map((tick) =>
      `<text class="chart-axis" x="${plot.right + 4}" y="${tick.y}">` +
      `${esc(tick.label)}</text>`).join("");
    const xLabels = chart.x_labels.map((tick) =>
      `<text class="chart-axis" x="${tick.x}" y="${tick.y}" ` +
      `text-anchor="${esc(tick.anchor)}">${esc(tick.label)}</text>`).join("");
    const marks = chart.annotations.map((mark) =>
      `<g class="chart-annotation" data-kind="${esc(mark.kind)}">` +
      `<line class="chart-annotation-line" x1="${mark.x}" y1="${plot.top}" ` +
      `x2="${mark.x}" y2="${plot.bottom}"></line>` +
      `<text class="chart-annotation-label" x="${mark.x}" y="${mark.y}" ` +
      `text-anchor="${esc(mark.anchor)}">${esc(mark.label)}</text></g>`).join("");
    return `<article class="compute-chart is-full" data-chart="${esc(chart.key)}">` +
      `<h3 class="chart-label">${esc(chart.label)}</h3>` +
      `<p class="chart-context">${esc(chart.context)}</p>` +
      `<svg class="compute-svg" viewBox="0 0 ${plot.width} ${plot.height}" ` +
      `role="img" aria-label="${esc(chart.aria_label)}">` +
      `${grid}` +
      `<polyline class="chart-line" data-series="vram" ` +
      `points="${esc(chart.vram_points)}"></polyline>` +
      `<polyline class="chart-line chart-line-util" data-series="util" ` +
      `points="${esc(chart.util_points)}"></polyline>` +
      `${marks}${left}${right}${xLabels}</svg></article>`;
  }

  function rangeBar(range) {
    return `<div class="range-select" role="group" aria-label="History range">` +
      range.options.map((option) =>
        `<button type="button" data-hours="${option.hours}" ` +
        `aria-pressed="${option.active}">${esc(option.label)}</button>`).join("") +
      `</div>`;
  }

  // The range sits on the h1 row; the shell owns the page head, so the page
  // adds its one control there instead of printing a second heading row.
  function rangeHost() {
    let host = document.getElementById("compute-range");
    if (!host) {
      const head = document.querySelector(".page-head");
      if (!head) return panel;
      host = document.createElement("div");
      host.id = "compute-range";
      host.className = "head-range";
      head.appendChild(host);
    }
    return host;
  }

  function render() {
    if (!view) return;
    panel.classList.remove("pending");
    const history = view.history;
    const charts = history.charts.length
      ? history.charts.map(chartTile).join("")
      : `<p class="compute-empty">${esc(history.empty_text || "")}</p>`;
    rangeHost().innerHTML = rangeBar(view.range);
    panel.innerHTML =
      `<p class="compute-status">${esc(view.status.text)}</p>` +
      (message ? `<p class="compute-message" role="status">${esc(message)}</p>` : "") +
      selectionBlock(view.selection) +
      (confirm ? confirmBlock(confirm) : "") +
      `<div class="compute-hosts">${view.hosts.map(hostCard).join("")}</div>` +
      `<section class="compute-history" aria-label="GPU history">` +
      `<h2 class="compute-history-title">${esc(history.title)} <span class="muted">` +
      `· ${esc(history.subtitle)}</span></h2>` +
      `<p class="chart-caption">${esc(history.caption)}</p>` +
      `<div class="compute-charts">${charts}</div></section>`;
  }

  function renderError() {
    panel.classList.remove("pending");
    panel.innerHTML = `<div class="compute-error"><p>Compute could not load.</p>` +
      `<button type="button" data-retry="true">Retry</button></div>`;
  }

  function load(nextHours) {
    if (nextHours != null) hours = String(nextHours);
    const id = ++requestId;
    return getJson(ENDPOINT + "?hours=" + encodeURIComponent(hours))
      .then((payload) => {
        if (id !== requestId) return;  // a newer range was picked meanwhile
        if (payload) { view = payload; render(); } else { renderError(); }
      });
  }

  function findGpu(hostId, index) {
    for (const host of (view && view.hosts) || []) {
      if (host.id !== hostId) continue;
      for (const gpu of host.gpus || []) {
        if (String(gpu.index) === String(index)) return gpu;
      }
    }
    return null;
  }

  function selectGpu(hostId, index, confirmed) {
    return post("/api/operator/gpu/select",
                { host: hostId, index: index, confirm: confirmed === true })
      .then((result) => {
        if (result.ok) { confirm = null; message = ""; return load(view.range.hours); }
        const gpu = findGpu(hostId, index);
        confirm = {
          host: hostId, index: index,
          text: (gpu && gpu.occupied_note) || "This GPU is occupied.",
          label: (gpu && gpu.confirm_label) || "Confirm selection",
        };
        render();
        return null;
      });
  }

  panel.addEventListener("click", (event) => {
    const connect = event.target.closest("[data-connect]");
    if (connect) {
      post("/api/operator/hosts/" + connect.dataset.connect + "/connect", {})
        .then(() => { refreshStrip(); load(view ? view.range.hours : hours); });
      return;
    }
    const disconnect = event.target.closest("[data-disconnect]");
    if (disconnect) {
      post("/api/operator/hosts/" + disconnect.dataset.disconnect + "/disconnect", {})
        .then(() => { refreshStrip(); load(view ? view.range.hours : hours); });
      return;
    }
    const sample = event.target.closest("[data-sample]");
    if (sample) {
      message = "Sampling…";
      if (view) render();
      // The explicit click is the only request that may spend the SSH
      // fallback; the server still enforces its cooldown.
      withTimeout(post("/api/operator/gpu/sample",
                       { host: sample.dataset.sample, allow_ssh: true }),
                  75000).then((result) => {
        message = result.ok ? "" : "Sampling failed — the last stored sample is kept.";
        refreshStrip();
        load(view ? view.range.hours : hours);
      });
      return;
    }
    const gpu = event.target.closest("[data-gpu-select]");
    if (gpu) { selectGpu(gpu.dataset.gpuSelect, gpu.dataset.index, false); return; }
    const confirmButton = event.target.closest("[data-confirm-gpu]");
    if (confirmButton) {
      selectGpu(confirmButton.dataset.confirmGpu, confirmButton.dataset.index, true);
      return;
    }
    if (event.target.closest("[data-retry]")) load(hours);
  });

  // The range lives in the page head, outside the panel.
  document.addEventListener("click", (event) => {
    const range = event.target.closest("#compute-range [data-hours]");
    if (range) load(range.dataset.hours);
  });

  // The automatic tick is HTTP-only by construction: every connected host is
  // sampled with allow_ssh false, then the server-built view is reloaded.
  function refreshTelemetry() {
    const connected = ((view && view.hosts) || []).filter((h) => h.connected);
    return Promise.all(connected.map((h) =>
      post("/api/operator/gpu/sample", { host: h.id, allow_ssh: false })));
  }

  setInterval(() => {
    if (document.hidden) return;
    const nextHours = view ? view.range.hours : hours;
    refreshTelemetry().then(() => load(nextHours));
  }, 60000);

  load(hours);
})();
