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
      `<span class="spark-values">min ${esc(spark.min_label)} · ` +
      `max ${esc(spark.max_label)} · now ${esc(spark.latest_label)}</span>`;
  }

  function vramBar(vram) {
    return `<span class="vram-bar" role="img" aria-label="VRAM ${esc(vram.used_label)}">` +
      `<span class="vram-used" style="width:${vram.used_pct}%"></span>` +
      `<span class="vram-free-label">${esc(vram.free_label)}</span></span>` +
      `<span class="vram-values">${esc(vram.used_label)}</span>`;
  }

  function gpuRow(gpu, host) {
    const badge = gpu.badge
      ? `<span class="gpu-badge" data-tone="${esc(gpu.badge.tone)}">` +
        `${esc(gpu.badge.word)}</span>`
      : "";
    const facts = (gpu.util || gpu.secondary)
      ? `<span class="gpu-facts">` +
        (gpu.util ? `<span class="gpu-util">util ${esc(gpu.util)}</span>` : "") +
        (gpu.secondary
          ? `<span class="gpu-secondary">${esc(gpu.secondary)}</span>` : "") +
        `</span>`
      : "";
    return `<button type="button" class="compute-gpu" data-host="${esc(host.id)}" ` +
      `data-index="${esc(gpu.index)}" aria-pressed="${gpu.selected}" ` +
      `aria-label="${esc(gpu.aria_label)}">` +
      `<span class="gpu-head"><span class="gpu-title">${esc(gpu.title)}</span>` +
      `${badge}</span>` +
      (gpu.vram ? vramBar(gpu.vram) : "") + facts +
      (gpu.spark ? sparkSvg(gpu.spark, gpu.title) : "") +
      `<span class="gpu-select-label">${esc(gpu.select_label)}</span></button>`;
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
    return `<article class="compute-host" data-host="${esc(host.id)}">` +
      `<header class="compute-host-head">` +
      `<h2 class="compute-host-name">${esc(host.name)}</h2>` +
      `<span class="host-state" data-state="${esc(host.state_tone)}">` +
      `${esc(host.state_word)}</span>` +
      `<span class="host-age">${esc(host.age_label)}</span>` +
      `<span class="host-actions">${actions}</span></header>` +
      `<p class="host-meta">${esc(host.meta)}</p>` +
      (host.probe_note
        ? `<p class="host-meta host-probe" role="status">${esc(host.probe_note)}</p>`
        : "") +
      `<div class="compute-gpus">` +
      `${host.gpus.map((gpu) => gpuRow(gpu, host)).join("") ||
        `<p class="compute-empty">${esc(host.empty_text || "")}</p>`}</div>` +
      `</article>`;
  }

  function selectionNote(selection) {
    const block = confirm
      ? `<p class="selection-confirm">${esc(confirm.text)} ` +
        `<button type="button" class="widget-btn" ` +
        `data-confirm-gpu="${esc(confirm.host)}" data-index="${esc(confirm.index)}">` +
        `${esc(confirm.label)}</button></p>`
      : "";
    return `<div id="selection-note" class="selection-note" ` +
      `data-tone="${esc(selection.tone)}">` +
      `<p class="selection-text">${esc(selection.text)}</p>` +
      `<p class="selection-consequence">${esc(selection.consequence)}</p>` +
      `${block}</div>`;
  }

  function chartTile(chart) {
    if (chart.placeholder) {
      return `<article class="compute-chart" data-chart="${esc(chart.key)}">` +
        `<h3 class="chart-question">${esc(chart.question)}</h3>` +
        `<p class="chart-context">${esc(chart.context)}</p>` +
        `<div class="chart-empty">${esc(chart.placeholder)} ` +
        `<span class="chart-empty-reason">${esc(chart.reason)}</span></div></article>`;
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
    const legend = chart.legend.map((item) =>
      `<span><i class="${esc(item.style)}"></i>${esc(item.label)}</span>`).join("");
    return `<article class="compute-chart" data-chart="${esc(chart.key)}">` +
      `<h3 class="chart-question">${esc(chart.question)}</h3>` +
      `<p class="chart-context">${esc(chart.context)}</p>` +
      `<div class="chart-legend">${legend}</div>` +
      `<svg class="compute-svg" viewBox="0 0 ${plot.width} ${plot.height}" ` +
      `role="img" aria-label="${esc(chart.aria_label)}">` +
      `${grid}` +
      `<polyline class="chart-line" data-series="vram" ` +
      `points="${esc(chart.vram_points)}"></polyline>` +
      `<polyline class="chart-line chart-line-util" data-series="util" ` +
      `points="${esc(chart.util_points)}"></polyline>` +
      `${marks}${left}${right}${xLabels}</svg>` +
      `<p class="chart-note">${esc(chart.annotation_note)}</p></article>`;
  }

  function rangeBar(range) {
    return `<div class="range-select" role="group" aria-label="History range">` +
      range.options.map((option) =>
        `<button type="button" data-hours="${option.hours}" ` +
        `aria-pressed="${option.active}">${esc(option.label)}</button>`).join("") +
      `</div>`;
  }

  function render() {
    if (!view) return;
    panel.classList.remove("pending");
    const charts = view.charts.length
      ? view.charts.map(chartTile).join("")
      : `<p class="compute-empty">${esc(view.charts_empty_text || "")}</p>`;
    panel.innerHTML =
      `<div class="compute-toolbar">` +
      `<p class="lede">Which GPU can I use, and what happened on it?</p>` +
      rangeBar(view.range) + `</div>` +
      (message ? `<p class="compute-message" role="status">${esc(message)}</p>` : "") +
      selectionNote(view.selection) +
      `<div class="compute-hosts">${view.hosts.map(hostCard).join("")}</div>` +
      `<section class="compute-history" aria-label="GPU history">` +
      `<h2 class="compute-history-title">History <span class="muted">` +
      `${esc(view.range.label)} · ${esc(view.annotations.note)}</span></h2>` +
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
    const range = event.target.closest("[data-hours]");
    if (range) { load(range.dataset.hours); return; }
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
    const gpu = event.target.closest(".compute-gpu");
    if (gpu) { selectGpu(gpu.dataset.host, gpu.dataset.index, false); return; }
    const confirmButton = event.target.closest("[data-confirm-gpu]");
    if (confirmButton) {
      selectGpu(confirmButton.dataset.confirmGpu, confirmButton.dataset.index, true);
      return;
    }
    if (event.target.closest("[data-retry]")) load(hours);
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
