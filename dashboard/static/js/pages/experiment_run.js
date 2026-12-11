// dashboard/static/js/pages/experiment_run.js — one run, live.
// Data: GET /api/experiment/runs/{id} for the header/summary/predictions,
// /api/experiment/runs/{id}/sidecars/{frame} and /outcomes/{frame} for the
// frame inspector, /api/experiment/definitions for the checker panel,
// /api/system/live for the hardware cards, and the run's SSE stream for stats
// and events. The stream ends with {"type": "done"}; EventSource would
// reconnect and replay, so the page closes on done and dedupes by seq.
//
// Layout order is the owner's: summary, frame inspector, stage timeline,
// metrics, then logs and raw details collapsed.
(function () {
  "use strict";
  const { escapeHtml: esc, getJson } = window.Dash;
  const Ex = window.Experiment;
  const panel = document.getElementById("experiment-run-panel");
  const DASH = Ex.DASH;
  const STAGES = ["tile", "detect", "nms", "tighten", "verify",
    "find_all", "track", "fuse"];
  const runId = new URLSearchParams(location.search).get("run") || "";

  if (!runId) {
    panel.classList.remove("pending");
    panel.innerHTML = '<p class="empty-state" id="run-empty">No run selected. ' +
      'Open one from the <a href="/experiment">experiment runs</a>.</p>';
    return;
  }

  const base = "/api/experiment/runs/" + encodeURIComponent(runId);
  const SSE_RETRY_MS = 10_000;
  const LIVE_MS = 2_000;
  const POLL_MS = 1_000;
  // Charts and tables only ever need a window, and a long run must not grow
  // the browser's memory without bound.
  const MAX_ROWS = 600;
  const ZOOM_MIN = 1;
  const ZOOM_MAX = 8;

  let detail = null;
  let stats = [];
  let events = [];
  let lastSeq = -1;
  let lastEventSeq = -1;
  let source = null;
  let pollTimer = null;
  let liveTimer = null;
  let sseRetryTimer = null;
  let sseFailed = false;
  let level = "";
  // One explicit owner for the GPU card: the stats display while the SSE
  // stream delivers rows, the live probe while polling. Two writers with an
  // implicit priority is exactly how the card used to freeze.
  let gpuOwner = "probe";
  let lastStatsDisplay = null;
  let liveGpu = null;
  let liveGpuDisplay = null;
  let renderPending = false;
  // The frame inspector: one frame selection shared by the preview, the
  // overlay and the outcome list, and filters that survive frame switches
  // (the server validates the values).
  let selectedFrame = null;
  let inspectorKey = null;
  let sidecarFilters = { class: "", reason: "" };
  let frameViews = { key: null, sidecar: null, outcome: null };
  let panelRenderKey = null;
  // Zoom and pan of the preview. The SVG overlay lives inside the same
  // transformed element as the image, so it stays aligned by construction.
  const zoom = { scale: 1, x: 0, y: 0 };

  function num(value) {
    return typeof value === "number" && isFinite(value) ? value : null;
  }

  function setText(id, value) {
    const el = document.getElementById(id);
    if (el) el.textContent = value;
  }

  function setWidth(id, value) {
    const el = document.getElementById(id);
    if (el) el.style.width = value;
  }

  // --- Skeleton --------------------------------------------------------------

  function hwCard(kind, title) {
    const gpu = kind === "gpu";
    return '<article class="exp-card" id="' + kind + '-card" data-metric="' + kind + '">' +
      "<h3>" + esc(title) + "</h3>" +
      '<div class="hw-value num" id="' + kind + '-value">' + DASH + "</div>" +
      '<div class="hw-sub num" id="' + kind + '-detail"></div>' +
      '<div class="bar-track"><div class="bar-fill" id="' + kind + '-fill"></div></div>' +
      (gpu ? '<div class="hw-sub num" id="gpu-temp"></div>' +
        '<div class="hw-sub num" id="gpu-power"></div>' : "") +
      '<svg class="spark" id="' + kind + '-spark" viewBox="0 0 120 28" ' +
      'role="img" aria-label="' + esc(title) + ' history"></svg>' +
      '<div class="hw-range muted" id="' + kind + '-range"></div></article>';
  }

  function chartFigure(id, title, legend) {
    return '<figure class="exp-chart" id="' + id + '">' +
      '<figcaption><b>' + esc(title) + "</b> <span class=\"muted\">" +
      esc(legend) + "</span></figcaption>" +
      '<div class="exp-chart-body" id="' + id + '-body"></div></figure>';
  }

  function skeleton() {
    panel.classList.remove("pending");
    panel.innerHTML =
      '<div class="exp-header" id="run-header"><div class="exp-title">' +
      '<h2 id="run-title">' + esc(runId) + "</h2>" +
      '<div class="exp-tags" id="run-tags"></div></div>' +
      '<div class="exp-header-stats" id="run-header-stats"></div>' +
      '<div class="exp-progress"><div class="bar-track">' +
      '<div class="bar-fill" id="run-progress-fill"></div></div>' +
      '<span class="muted num" id="run-progress-text"></span></div>' +
      '<div class="exp-last-sample muted num" id="last-sample"></div></div>' +

      '<section class="exp-section" id="frame-inspector"><h3>Frame inspector</h3>' +
      '<p class="exp-purpose">Pick a frame to see the image, the tiling plan and ' +
      'every box the pipeline recorded for it - correct, accepted or discarded.</p>' +
      '<div id="frame-inspector-body"></div></section>' +

      '<section class="exp-section" id="checker-definitions-host"></section>' +

      '<section class="exp-section" id="stage-timeline"><h3>Stage timeline</h3>' +
      '<p class="exp-purpose">The stages a frame goes through, in order, with ' +
      'their recorded timings and counts.</p>' +
      '<div class="stage-pipeline" id="stage-pipeline"></div>' +
      '<div id="stage-timeline-tables"></div></section>' +

      '<section class="exp-section" id="metrics"><h3>Metrics and charts</h3>' +
      '<p class="exp-purpose">Live hardware, throughput and scored quality for ' +
      'this run.</p>' +
      '<div class="exp-hw-grid" id="hardware-cards">' +
      hwCard("gpu", "GPU") + hwCard("ram", "RAM") +
      hwCard("cpu", "CPU") + hwCard("disk", "Disk") + "</div>" +
      '<div class="exp-charts">' +
      chartFigure("chart-gpu", "GPU utilisation and VRAM",
        "util % (left, solid) · VRAM (right, dashed)") +
      chartFigure("chart-temp", "GPU temperature", "°C") +
      chartFigure("chart-throughput", "Throughput", "frames/min") +
      chartFigure("chart-recall", "Per-class recall", "scored results") +
      "</div><div id=\"metrics-tables\"></div></section>" +

      '<details class="exp-section exp-details" id="log-details">' +
      '<summary>Log and raw details</summary>' +
      '<div class="exp-filters"><label>Level <select id="log-level">' +
      '<option value="">All</option><option value="info">info</option>' +
      '<option value="warning">warning</option><option value="error">error</option>' +
      '</select></label><label class="exp-check"><input type="checkbox" ' +
      'id="log-follow" checked> Follow</label></div>' +
      '<div class="exp-log-wrap" id="log-wrap">' +
      '<table class="data" id="log-table"><thead><tr><th>Time</th><th>Level</th>' +
      '<th>Stage</th><th>Message</th></tr></thead><tbody id="log-body"></tbody>' +
      "</table></div><div id=\"raw-details\"></div></details>";
    document.getElementById("log-level").addEventListener("change", (event) => {
      level = event.target.value;
      renderLog();
    });
  }

  // --- Header ----------------------------------------------------------------

  function currentStage() {
    const last = stats.length ? stats[stats.length - 1] : null;
    return (last && last.stage) || (detail.display && detail.display.stage) || DASH;
  }

  function renderHeader() {
    const display = detail.display || {};
    const counts = display.score_counts || {};
    document.getElementById("run-tags").innerHTML =
      Ex.chip("arm " + (detail.arm || DASH), "verdict") +
      Ex.chip(detail.split || DASH, "verdict") +
      Ex.chip(detail.status, Ex.statusState(detail.status));
    document.getElementById("run-header-stats").innerHTML = [
      ["started", display.started_at],
      ["wall time", display.elapsed],
      ["ETA", display.eta],
      ["frames", display.frames],
      ["stage", currentStage()],
      ["TP / FP / FN", counts.text],
      ["exit", display.exit_code],
      ["config", display.config_sha],
      ["git", display.git_sha],
    ].map(([label, value]) =>
      '<div class="job-stat"><span class="k">' + esc(label) + "</span>" +
      '<span class="v num">' + esc(value == null ? DASH : value) + "</span></div>"
    ).join("") + '<a class="exp-link" href="/experiment">← All runs</a>';
    setWidth("run-progress-fill", display.progress_pct || "0.0%");
    setText("run-progress-text", (display.progress_pct || "0.0%") +
      " · " + (display.frames || DASH) + " frames");
  }

  // --- Hardware cards --------------------------------------------------------

  function renderGpuCard(gpu) {
    if (!gpu) {
      setText("gpu-value", "unavailable");
      ["gpu-detail", "gpu-temp", "gpu-power"].forEach((id) => setText(id, ""));
      setWidth("gpu-fill", "0.0%");
      return;
    }
    setText("gpu-value", gpu.util);
    setText("gpu-detail", gpu.vram);
    setWidth("gpu-fill", gpu.vram_fill);
    setText("gpu-temp", gpu.temp);
    setText("gpu-power", gpu.power);
    const temp = document.getElementById("gpu-temp");
    if (temp) temp.dataset.level = gpu.temp_level;
  }

  function renderProbe(hardware, rawGpu) {
    if (!hardware) return;
    if (rawGpu !== undefined) liveGpu = rawGpu;
    liveGpuDisplay = hardware.gpu;
    // The probe only draws the GPU card while it owns it (polling mode); a
    // streamed stats display is the better source and keeps ownership.
    if (gpuOwner === "probe") renderGpuCard(hardware.gpu);
    setText("ram-value", hardware.ram ? hardware.ram.text : DASH);
    setWidth("ram-fill", hardware.ram ? hardware.ram.fill : "0.0%");
    setText("cpu-value", hardware.cpu ? hardware.cpu.text : DASH);
    setWidth("cpu-fill", hardware.cpu ? hardware.cpu.fill : "0.0%");
    setText("disk-value", hardware.disk ? hardware.disk.free + " free" : DASH);
    setText("disk-detail", hardware.disk
      ? "of " + hardware.disk.total + " · " + hardware.disk.text + " used" : "");
    setWidth("disk-fill", hardware.disk ? hardware.disk.fill : "0.0%");
    setText("disk-range", "no history");
    renderCardRanges();
  }

  function seriesFor(field, windowSeconds) {
    // The cards' min/avg/max cover the whole run; the sparkline only the last
    // 60 s, so the window filters rows before mapping.
    const lastTime = stats.length ? secondsSinceStart(stats[stats.length - 1]) : 0;
    return stats
      .filter((row) => !windowSeconds ||
        secondsSinceStart(row) >= lastTime - windowSeconds)
      .map((row) => {
        const gpu = row.gpu && typeof row.gpu === "object" ? row.gpu : {};
        if (field === "ram") return num(row.ram_used_mb);
        if (field === "cpu") return num(row.cpu_pct);
        return num(gpu[field]);
      }).filter((value) => value != null);
  }

  function rangeText(values, format) {
    if (!values.length) return "";
    return "min " + format(Math.min.apply(null, values)) +
      " · avg " + format(Ex.mean(values)) +
      " · max " + format(Math.max.apply(null, values));
  }

  function renderCardRanges() {
    const gpuParts = [
      rangeText(seriesFor("util_pct"), Ex.fmtPct100),
      rangeText(seriesFor("mem_used_mb"), Ex.fmtMemory),
    ].filter(Boolean);
    setText("gpu-range", gpuParts.join(" · "));
    setText("ram-range", rangeText(seriesFor("ram"), Ex.fmtMemory));
    setText("cpu-range", rangeText(seriesFor("cpu"), Ex.fmtPct100));
  }

  function renderSparks() {
    const entries = {
      gpu: seriesFor("util_pct", 60),
      ram: seriesFor("ram", 60),
      cpu: seriesFor("cpu", 60),
    };
    Object.keys(entries).forEach((key) => {
      const svg = document.getElementById(key + "-spark");
      if (!svg) return;
      const values = entries[key];
      svg.innerHTML = values.length
        ? '<polyline class="chart-line" points="' +
          Ex.plot(values, { width: 116, height: 24 }) + '"></polyline>'
        : "";
    });
  }

  // --- Stage pipeline and timeline -------------------------------------------

  function lastPrediction() {
    return (detail.display && detail.display.last_prediction) || null;
  }

  function renderPipeline() {
    const host = document.getElementById("stage-pipeline");
    if (!host) return;
    // Only a finished run may show every stage as done: a failed run stopped
    // wherever its last stage says, and a queued one has no stats at all.
    const finished = detail && detail.status === "done";
    const stageMs = {};
    ((detail.display && detail.display.summary && detail.display.summary.stages) || [])
      .forEach((row) => { stageMs[row.stage] = row; });
    const frameMs = {};
    ((lastPrediction() || {}).stages || []).forEach((row) => {
      frameMs[row.stage] = row.ms;
    });
    const current = currentStage();
    const currentIndex = STAGES.indexOf(current);
    host.innerHTML = STAGES.map((name) => {
      let state;
      if (finished) {
        state = Object.keys(stageMs).length && !stageMs[name] ? "skipped" : "done";
      } else if (currentIndex < 0) {
        state = "pending";
      } else {
        const index = STAGES.indexOf(name);
        state = index < currentIndex ? "done"
          : index === currentIndex ? "running" : "pending";
      }
      const timing = frameMs[name] || (stageMs[name] ? stageMs[name].per_frame : "");
      return '<div class="stage-chip" data-stage="' + esc(name) +
        '" data-state="' + esc(state) + '"><span class="shape" aria-hidden="true">' +
        esc(state === "running" ? "▲" : state === "done" ? "●"
          : state === "skipped" ? "□" : "○") +
        '</span><span class="stage-name">' + esc(name) + "</span>" +
        '<span class="stage-state">' + esc(state) + "</span>" +
        (timing ? '<span class="stage-ms num">' + esc(timing) + "</span>" : "") +
        "</div>";
    }).join('<span class="stage-arrow" aria-hidden="true">→</span>');
  }

  function stageTimelineRows() {
    // One row per recorded stage, in first-appearance order. "Time in stage"
    // is the span between its first and last stats sample - a measurement of
    // what was recorded, not the exact stage cost (summary.json has that).
    const order = [];
    const byStage = {};
    stats.forEach((row) => {
      const name = row.stage || "unknown";
      if (!byStage[name]) {
        byStage[name] = { stage: name, samples: 0, first: null, last: null,
          firstTs: "", lastTs: "" };
        order.push(name);
      }
      const entry = byStage[name];
      entry.samples += 1;
      const seconds = secondsSinceStart(row);
      if (entry.first == null || seconds < entry.first) {
        entry.first = seconds;
        entry.firstTs = row.ts || "";
      }
      if (entry.last == null || seconds > entry.last) {
        entry.last = seconds;
        entry.lastTs = row.ts || "";
      }
    });
    return order.map((name) => {
      const entry = byStage[name];
      const span = entry.first != null && entry.last != null
        ? entry.last - entry.first : null;
      return { stage: name, samples: String(entry.samples),
        span: span == null ? DASH : Ex.fmtDuration(span),
        first: entry.firstTs, last: entry.lastTs };
    });
  }

  function stageCountsTable(last) {
    if (!last || !last.stages.length) {
      return '<p class="muted" id="stage-counts-empty">no per-stage counts ' +
        "recorded for the last frame yet</p>";
    }
    return '<table class="data" id="stage-counts"><thead><tr><th>Stage</th>' +
      "<th>In</th><th>Out</th><th>Detail</th><th>ms</th></tr></thead><tbody>" +
      last.stages.map((row) =>
        "<tr><td>" + esc(row.stage) + '</td><td class="num">' + esc(row.in) +
        '</td><td class="num">' + esc(row.out) + "</td><td>" + esc(row.detail) +
        '</td><td class="num">' + esc(row.ms) + "</td></tr>").join("") +
      '</tbody></table><p class="muted chart-note" id="stage-counts-frame">' +
      "last frame " + esc(last.frame) + "</p>";
  }

  function stageRecordedTable() {
    const rows = stageTimelineRows();
    if (!rows.length) {
      return '<p class="muted" id="stage-recorded-empty">No stats samples ' +
        "recorded yet.</p>";
    }
    return '<table class="data" id="stage-recorded"><thead><tr><th>Stage</th>' +
      "<th>Samples</th><th>Time in stage</th><th>First sample</th>" +
      "<th>Last sample</th></tr></thead><tbody>" +
      rows.map((row) =>
        "<tr><td>" + esc(row.stage) + '</td><td class="num">' + esc(row.samples) +
        '</td><td class="num">' + esc(row.span) + "</td><td>" +
        esc(clock(row.first)) + '</td><td>' + esc(clock(row.last)) +
        "</td></tr>").join("") + "</tbody></table>" +
      '<p class="muted chart-note">Time in stage is the span between the first ' +
      "and last recorded sample of that stage; the exact per-stage totals " +
      "are in the run summary.</p>";
  }

  function stageTotalsTable(summary) {
    if (!summary || !summary.stages.length) return "";
    return '<table class="data" id="stage-totals"><thead><tr><th>Stage</th>' +
      "<th>Total</th><th>Per frame</th></tr></thead><tbody>" +
      summary.stages.map((row) =>
        "<tr><td>" + esc(row.stage) + '</td><td class="num">' + esc(row.total) +
        '</td><td class="num">' + esc(row.per_frame) + "</td></tr>").join("") +
      "</tbody></table>";
  }

  let timelineKey = null;

  function renderStageTimeline() {
    renderPipeline();
    const host = document.getElementById("stage-timeline-tables");
    if (!host) return;
    // The stats stream appends every second; only a new stage or a new row may
    // rebuild the table (the browser check keeps the rest of the DOM stable).
    const key = stats.length + "|" +
      (stats.length ? (stats[stats.length - 1].stage || "") : "") + "|" +
      (detail.display && detail.display.summary ? "summary" : "") + "|" +
      ((lastPrediction() || {}).frame || "");
    if (key === timelineKey) return;
    timelineKey = key;
    const summary = detail.display && detail.display.summary;
    host.innerHTML = stageRecordedTable() +
      '<div class="exp-tables">' + stageCountsTable(lastPrediction()) +
      stageTotalsTable(summary) + "</div>";
  }

  // --- Charts ----------------------------------------------------------------

  function chartFrame(id, width, height, body) {
    const host = document.getElementById(id + "-body");
    if (!host) return;
    host.innerHTML = '<svg viewBox="0 0 ' + width + " " + height +
      '" role="img" aria-label="' + esc(id) + '">' + body + "</svg>";
  }

  function gridLines(pad, plotW, plotH) {
    return [0, 0.5, 1].map((fraction) =>
      '<line class="chart-grid" x1="' + pad.l + '" y1="' + (pad.t + plotH * fraction) +
      '" x2="' + (pad.l + plotW) + '" y2="' + (pad.t + plotH * fraction) + '"></line>'
    ).join("");
  }

  function secondsSinceStart(row) {
    return num(row.mono_s) != null ? row.mono_s : num(row.elapsed_s) || 0;
  }

  function vramAxisInfo(vram) {
    // The label and the scale must come from the same reading: the last
    // streamed stats row, else the live probe, else the data itself.
    const last = stats.length ? stats[stats.length - 1] : null;
    const lastTotal = last && last.gpu ? num(last.gpu.mem_total_mb) : null;
    if (lastTotal != null && lastStatsDisplay && lastStatsDisplay.gpu) {
      return { total: lastTotal, label: lastStatsDisplay.gpu.vram_total };
    }
    if (liveGpu && num(liveGpu.mem_total_mb) != null && liveGpuDisplay) {
      return { total: num(liveGpu.mem_total_mb), label: liveGpuDisplay.vram_total };
    }
    const values = vram.filter((value) => value != null);
    return { total: values.length ? Math.max.apply(null, values) : 1, label: DASH };
  }

  function renderCharts() {
    if (!stats.length) return;
    const width = 420;
    const height = 150;
    const pad = { l: 52, r: 58, t: 14, b: 20 };
    const plotW = width - pad.l - pad.r;
    const plotH = height - pad.t - pad.b;
    const util = stats.map((row) => num(row.gpu && row.gpu.util_pct));
    const vram = stats.map((row) => num(row.gpu && row.gpu.mem_used_mb));
    const vramAxis = vramAxisInfo(vram);
    const total = vramAxis.total;
    const temp = stats.map((row) => num(row.gpu && row.gpu.temp_c));
    const throughput = throughputSeries();

    chartFrame("chart-gpu", width, height, gridLines(pad, plotW, plotH) +
      '<text class="chart-axis" x="1" y="' + (pad.t + 4) + '">100%</text>' +
      '<text class="chart-axis" x="1" y="' + (pad.t + plotH / 2 + 4) + '">50%</text>' +
      '<text class="chart-axis" x="1" y="' + (pad.t + plotH) + '">0%</text>' +
      '<text class="chart-axis" x="' + (width - pad.r + 3) + '" y="' + (pad.t + 4) + '">' +
      esc(vramAxis.label) + "</text>" +
      '<text class="chart-axis" x="' + (width - pad.r + 3) + '" y="' +
      (pad.t + plotH) + '">0</text>' +
      '<g transform="translate(' + pad.l + "," + pad.t + ')">' +
      '<polyline class="chart-line" points="' +
      Ex.plot(util, { width: plotW, height: plotH, min: 0, max: 100 }) + '"></polyline>' +
      '<polyline class="chart-band exp-vram" points="' +
      Ex.plot(vram, { width: plotW, height: plotH, min: 0, max: total }) + '"></polyline>' +
      "</g>");

    chartFrame("chart-temp", width, height, gridLines(pad, plotW, plotH) +
      '<text class="chart-axis" x="1" y="' + (pad.t + 4) + '">100 °C</text>' +
      '<text class="chart-axis" x="1" y="' + (pad.t + plotH / 2 + 4) + '">50 °C</text>' +
      '<text class="chart-axis" x="1" y="' + (pad.t + plotH) + '">0 °C</text>' +
      '<g transform="translate(' + pad.l + "," + pad.t + ')">' +
      '<polyline class="chart-line exp-temp" points="' +
      Ex.plot(temp, { width: plotW, height: plotH, min: 0, max: 100 }) + '"></polyline>' +
      "</g>");

    const peak = throughput.length ? Math.max.apply(null, throughput) : 1;
    chartFrame("chart-throughput", width, height, gridLines(pad, plotW, plotH) +
      '<text class="chart-axis" x="1" y="' + (pad.t + 4) + '">' +
      esc(peak.toFixed(0)) + "</text>" +
      '<text class="chart-axis" x="1" y="' + (pad.t + plotH) + '">0</text>' +
      '<g transform="translate(' + pad.l + "," + pad.t + ')">' +
      '<polyline class="chart-line exp-rate" points="' +
      Ex.plot(throughput, { width: plotW, height: plotH, min: 0, max: peak || 1 }) +
      '"></polyline></g>');
  }

  function throughputSeries() {
    const values = [];
    for (let index = 1; index < stats.length; index += 1) {
      const dt = secondsSinceStart(stats[index]) - secondsSinceStart(stats[index - 1]);
      const frames = (stats[index].frame_idx || 0) - (stats[index - 1].frame_idx || 0);
      if (dt > 0 && frames > 0) values.push(frames / dt * 60);
    }
    return values;
  }

  // The 4th chart: per-class recall from the scored results. A rolling recall
  // over frames needs per-frame references, which the API does not serve; the
  // caption says so instead of hiding the gap.
  function renderRecall(compareRows) {
    const host = document.getElementById("chart-recall-body");
    if (!host) return;
    const row = (compareRows || []).find((entry) => entry.run_id === runId);
    const perClass = row && row.display && row.display.per_class
      ? row.display.per_class : null;
    const classes = perClass ? Object.keys(perClass) : [];
    if (!classes.length) {
      host.innerHTML = '<p class="empty-state">not available: no scored ' +
        "per-class results for this run yet (rolling recall over frames " +
        "needs per-frame references, which the API does not serve).</p>";
      return;
    }
    host.innerHTML = classes.map((name) =>
      '<div class="bar-row recall-row" data-class="' + esc(name) + '">' +
      '<span class="recall-label">' + esc(name) + "</span>" +
      '<div class="bar-track"><div class="bar-fill" style="width:' +
      esc(perClass[name].recall_fill) + '"></div></div>' +
      '<span class="bar-value num">' + esc(perClass[name].recall) +
      "</span></div>").join("") +
      '<p class="muted chart-note">scored per-class recall; a rolling recall ' +
      "over frames is not served by the API.</p>";
  }

  // --- Metrics tables --------------------------------------------------------

  function classCountsTable(summary) {
    if (!summary || !summary.per_class.length) {
      return '<p class="muted">no per-class counts in this run yet</p>';
    }
    return '<table class="data" id="class-counts"><thead><tr><th>Class</th>' +
      "<th>Candidates</th><th>Accepted</th></tr></thead><tbody>" +
      summary.per_class.map((row) =>
        "<tr><td>" + esc(row.class) + '</td><td class="num">' +
        esc(row.candidates) + '</td><td class="num">' + esc(row.accepted) +
        "</td></tr>").join("") + "</tbody></table>";
  }

  function renderMetricsTables() {
    const host = document.getElementById("metrics-tables");
    if (!host) return;
    const summary = detail.display && detail.display.summary;
    const totals = summary
      ? '<p class="exp-totals muted">GPU time ' + esc(summary.gpu_time) +
        " · wall " + esc(summary.wall_time) + " · peak VRAM " +
        esc(summary.peak_vram) + "</p>"
      : "";
    host.innerHTML = totals + classCountsTable(summary);
  }

  // --- Raw details -----------------------------------------------------------

  function renderRawDetails() {
    const host = document.getElementById("raw-details");
    if (!host) return;
    const blocks = [
      ["Run metadata (run.json)", detail.run],
      ["Last stats sample", detail.last_stats],
      ["Run summary (summary.json)", detail.summary],
      ["Scored results (results.json)", detail.results],
    ].filter(([, value]) => value != null);
    host.innerHTML = blocks.map(([title, value]) =>
      '<details class="exp-raw"><summary>' + esc(title) + "</summary>" +
      "<pre>" + esc(JSON.stringify(value, null, 2)) + "</pre></details>"
    ).join("") || '<p class="muted">No raw artifacts recorded.</p>';
  }

  // --- Frame inspector -------------------------------------------------------

  function fmtZoom() {
    return Math.round(zoom.scale * 100) + "%";
  }

  function applyView() {
    const frame = document.getElementById("preview-frame");
    if (frame) {
      frame.style.transformOrigin = "0 0";
      frame.style.transform = "translate(" + zoom.x + "px," + zoom.y +
        "px) scale(" + zoom.scale + ")";
    }
    const label = document.getElementById("preview-zoom");
    if (label) label.textContent = fmtZoom();
    const viewport = document.getElementById("preview-viewport");
    if (viewport) viewport.classList.toggle("is-zoomed", zoom.scale > 1);
  }

  function resetView() {
    zoom.scale = 1;
    zoom.x = 0;
    zoom.y = 0;
    applyView();
  }

  function wireViewport() {
    const viewport = document.getElementById("preview-viewport");
    if (!viewport || viewport.dataset.wired === "1") return;
    viewport.dataset.wired = "1";
    // Wheel zooms around the cursor: the point under it stays under it.
    viewport.addEventListener("wheel", (event) => {
      event.preventDefault();
      const rect = viewport.getBoundingClientRect();
      const px = event.clientX - rect.left;
      const py = event.clientY - rect.top;
      const factor = event.deltaY < 0 ? 1.15 : 1 / 1.15;
      const next = Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, zoom.scale * factor));
      const ratio = next / zoom.scale;
      zoom.x = px - (px - zoom.x) * ratio;
      zoom.y = py - (py - zoom.y) * ratio;
      zoom.scale = next;
      applyView();
    }, { passive: false });
    let drag = null;
    viewport.addEventListener("pointerdown", (event) => {
      if (zoom.scale <= 1) return;
      drag = { x: event.clientX, y: event.clientY, ox: zoom.x, oy: zoom.y };
      viewport.setPointerCapture(event.pointerId);
      viewport.classList.add("is-panning");
    });
    viewport.addEventListener("pointermove", (event) => {
      if (!drag) return;
      zoom.x = drag.ox + event.clientX - drag.x;
      zoom.y = drag.oy + event.clientY - drag.y;
      applyView();
    });
    const end = () => {
      drag = null;
      viewport.classList.remove("is-panning");
    };
    viewport.addEventListener("pointerup", end);
    viewport.addEventListener("pointercancel", end);
  }

  function legendHtml() {
    return '<ul class="exp-legend" id="preview-legend">' +
      '<li><span class="legend-swatch legend-solid"></span>solid: predicted box</li>' +
      '<li><span class="legend-swatch legend-dashed"></span>dashed: gold (human) box</li>' +
      '<li><span class="legend-swatch legend-tile"></span>thin rectangle: tile window</li>' +
      '<li><span class="legend-swatch legend-kept"></span>green: kept by the checker</li>' +
      '<li><span class="legend-swatch legend-dropped"></span>red dashed: discarded by the checker</li>' +
      "</ul>";
  }

  function previewHtml(frame) {
    return '<figure class="exp-preview"><div class="exp-preview-viewport" ' +
      'id="preview-viewport"><div class="exp-preview-frame" id="preview-frame">' +
      '<img id="preview-image" alt="' + esc("Preview of " + frame) +
      '" src="' + base + "/preview/" + encodeURIComponent(frame) + '">' +
      '<svg class="exp-overlay" id="sidecar-overlay" aria-hidden="true"></svg>' +
      "</div></div>" +
      '<div class="exp-preview-controls">' +
      '<button type="button" id="preview-reset">Reset view</button>' +
      '<span class="num" id="preview-zoom">100%</span>' +
      '<span class="muted">scroll to zoom · drag to pan</span></div>' +
      '<figcaption class="muted">' + esc(frame) + "</figcaption>" +
      legendHtml() + "</figure>" +
      '<div class="exp-sidecar" id="sidecar-panel" aria-live="polite">' +
      "Loading the frame overlay…</div>";
  }

  function renderFrameInspector() {
    const host = document.getElementById("frame-inspector-body");
    if (!host) return;
    const frames = detail.run && Array.isArray(detail.run.frames)
      ? detail.run.frames : [];
    // The live detail refreshes every second while a run is writing; keep the
    // user's frame selection and the zoom instead of snapping back.
    const selected = selectedFrame && frames.indexOf(selectedFrame) >= 0
      ? selectedFrame : frames[0];
    const key = frames.join("\u0000") + "\u0001" + (selected || "");
    if (key === inspectorKey) {
      if (selected) showFrameDetails(selected);
      return;
    }
    inspectorKey = key;
    panelRenderKey = null;
    if (!frames.length) {
      host.innerHTML = '<p class="muted">this run has no manifest frames</p>';
      return;
    }
    host.innerHTML =
      '<label class="exp-frame-pick">Frame <select id="frame-select">' +
      frames.map((frame) =>
        '<option value="' + esc(frame) + '"' +
        (frame === selected ? " selected" : "") + ">" + esc(frame) +
        "</option>").join("") + "</select></label>" +
      previewHtml(selected);
    selectedFrame = selected;
    resetView();
    wireViewport();
    const reset = document.getElementById("preview-reset");
    if (reset) reset.addEventListener("click", resetView);
    const select = document.getElementById("frame-select");
    if (select) {
      select.addEventListener("change", () => {
        selectedFrame = select.value;
        const image = document.getElementById("preview-image");
        if (image) {
          image.src = base + "/preview/" + encodeURIComponent(select.value);
          image.alt = "Preview of " + select.value;
        }
        // Only the preview follows the selector: predictions are per frame and
        // the API serves one row, so say which frame the counts belong to -
        // and reset the note when the selection is that frame again.
        const note = document.getElementById("stage-counts-frame");
        const last = lastPrediction();
        if (note && last) {
          note.textContent = "last frame " + last.frame +
            (select.value === last.frame ? ""
              : " · stage counts are for the last processed frame, not the selection");
        }
        resetView();
        loadFrameDetails(select.value);
      });
    }
    loadFrameDetails(selected);
  }

  // --- Frame overlay, outcomes and checker definitions -----------------------
  // Every string printed below is built by dashboard/sidecars.py or
  // dashboard/outcomes.py and served by the experiment API; this section only
  // maps the views to SVG rectangles and DOM rows. Filters are server-side:
  // changing one re-reads both endpoints, so the rows and counts always agree.

  function filterQuery(filters) {
    const params = new URLSearchParams();
    if (filters.class) params.set("class", filters.class);
    if (filters.reason) params.set("reason", filters.reason);
    const query = params.toString();
    return query ? "?" + query : "";
  }

  function sidecarUrl(frame) {
    return base + "/sidecars/" + encodeURIComponent(frame) + filterQuery(sidecarFilters);
  }

  function outcomeUrl(frame) {
    return base + "/outcomes/" + encodeURIComponent(frame) + filterQuery(sidecarFilters);
  }

  function frameKey(frame) {
    return frame + "|" + sidecarFilters.class + "|" + sidecarFilters.reason;
  }

  function panelKey(frame, sidecar, outcome) {
    // The live detail refreshes every second: only a real change may rebuild
    // the panel, or every open row would collapse on each refresh.
    return frameKey(frame) + "|" + sidecar.verify.counts + "|" +
      (outcome ? outcome.summary.text + "|" + outcome.shown : "no-outcomes");
  }

  function showFrameDetails(frame) {
    const key = frameKey(frame);
    if (frameViews.key === key && frameViews.sidecar) {
      renderOverlay(frameViews.sidecar);
      const next = panelKey(frame, frameViews.sidecar, frameViews.outcome);
      if (next !== panelRenderKey) {
        panelRenderKey = next;
        renderSidecarPanel(frameViews.sidecar, frameViews.outcome);
      }
      return;
    }
    loadFrameDetails(frame);
  }

  function loadFrameDetails(frame) {
    const host = document.getElementById("sidecar-panel");
    if (!host) return;
    host.textContent = "Loading the frame overlay…";
    Promise.all([getJson(sidecarUrl(frame)), getJson(outcomeUrl(frame))])
      .then(([sidecar, outcome]) => {
        if (!sidecar) {
          host.textContent = "The frame overlay could not be loaded for " +
            frame + ".";
          return;
        }
        frameViews = { key: frameKey(frame), sidecar: sidecar, outcome: outcome };
        panelRenderKey = panelKey(frame, sidecar, outcome);
        renderOverlay(sidecar);
        renderSidecarPanel(sidecar, outcome);
      });
  }

  function rectAttrs(rect) {
    return ' x="' + rect.x + '" y="' + rect.y + '" width="' + rect.width +
      '" height="' + rect.height + '"';
  }

  function tilingRects(tiling) {
    if (!tiling || !tiling.recorded) return "";
    return tiling.windows.map((window) =>
      '<rect class="tile-window"' + rectAttrs(window) + "><title>" +
      esc(window.label) + "</title></rect>").join("");
  }

  function verifyRects(verify) {
    if (!verify || !verify.recorded) return "";
    return verify.rows.filter((row) => row.rect).map((row) =>
      '<rect class="verify-box" data-decision="' + esc(row.decision) +
      '" data-class="' + esc(row.class) + '" data-reason="' + esc(row.reason) +
      '"' + rectAttrs(row.rect) + "><title>" +
      esc(row.summary + " · box " + row.box_text + " · " + row.reply_display) +
      "</title></rect>").join("");
  }

  function renderOverlay(view) {
    const overlay = document.getElementById("sidecar-overlay");
    const frame = document.getElementById("preview-frame");
    const image = document.getElementById("preview-image");
    const canvas = view.canvas;
    if (overlay) {
      if (canvas) {
        overlay.setAttribute("viewBox",
          "0 0 " + canvas.width + " " + canvas.height);
        overlay.setAttribute("preserveAspectRatio", "none");
        overlay.innerHTML = tilingRects(view.tiling) + verifyRects(view.verify);
      } else {
        overlay.removeAttribute("viewBox");
        overlay.innerHTML = "";
      }
    }
    if (frame) {
      frame.classList.toggle("is-unserved", !view.image.servable);
      frame.style.aspectRatio = canvas && !view.image.servable
        ? canvas.width + " / " + canvas.height : "";
    }
    if (image) {
      if (view.image.servable) {
        image.hidden = false;
        image.alt = "Preview of " + view.frame;
        if (view.image.url && image.getAttribute("src") !== view.image.url) {
          image.src = view.image.url;
        }
      } else {
        // No servable image: say so (the note below does) instead of showing
        // a broken image, and keep the overlay on the recorded frame size.
        image.hidden = true;
        image.removeAttribute("src");
      }
    }
    applyView();
  }

  function notesHtml(notes) {
    if (!notes || !notes.length) return "";
    return '<ul class="sidecar-notes">' + notes.map((note) =>
      "<li>" + esc(note) + "</li>").join("") + "</ul>";
  }

  function optionsHtml(options) {
    return (options || []).map((option) =>
      '<option value="' + esc(option.value) + '"' +
      (option.selected ? " selected" : "") + ">" + esc(option.label) +
      "</option>").join("");
  }

  function filtersHtml(filters) {
    if (!filters || !filters.visible) return "";
    return '<div class="exp-filters sidecar-filters">' +
      '<label>Class <select id="sidecar-class">' +
      optionsHtml(filters.classes) + "</select></label>" +
      '<label>Reason <select id="sidecar-reason">' +
      optionsHtml(filters.reasons) + "</select></label>" +
      (filters.clear_visible
        ? '<button type="button" class="sidecar-clear" id="sidecar-clear">' +
          "Clear filters</button>"
        : "") +
      "</div>";
  }

  function sidecarSection(id, title, body) {
    return '<section class="sidecar-section" id="' + id + '">' +
      "<h4>" + title + "</h4>" + body + "</section>";
  }

  function tilingHtml(tiling) {
    if (!tiling.recorded) {
      return sidecarSection("sidecar-tiling", "Tiling plan",
        '<p class="sidecar-note">' + esc(tiling.note) + "</p>");
    }
    const windows = tiling.windows.length
      ? '<details class="tiling-list"><summary>' + tiling.windows.length +
        " window" + (tiling.windows.length === 1 ? "" : "s") + " recorded</summary>" +
        '<table class="data"><thead><tr><th>Tile</th><th>Position</th>' +
        "<th>Size</th></tr></thead><tbody>" +
        tiling.windows.map((window, index) =>
          "<tr><td>" + (index + 1) + '</td><td class="num">' +
          esc(window.x + ", " + window.y) + '</td><td class="num">' +
          esc(window.width + " × " + window.height) + "</td></tr>").join("") +
        "</tbody></table></details>"
      : "";
    return sidecarSection("sidecar-tiling", "Tiling plan",
      '<p class="sidecar-meta num">' + esc(tiling.meta) + "</p>" +
      (tiling.note
        ? '<p class="sidecar-note">' + esc(tiling.note) + "</p>" : "") +
      windows);
  }

  function verifyHtml(verify) {
    if (!verify.recorded) {
      return sidecarSection("sidecar-verify", "Recorded boxes",
        '<p class="sidecar-note">' + esc(verify.note) + "</p>");
    }
    const rows = verify.rows.map((row) =>
      '<details class="sidecar-row" data-decision="' + esc(row.decision) + '">' +
      '<summary><span class="sidecar-swatch" data-decision="' +
      esc(row.decision) + '"></span>' + esc(row.summary) + "</summary>" +
      '<div class="sidecar-detail"><p class="num">box ' + esc(row.box_text) +
      (row.clipped ? " · clipped to the frame" : "") + "</p>" +
      '<p class="sidecar-reply">' + esc(row.reply_display) + "</p>" +
      '<p><a href="#" class="exp-link" data-definition="' + esc(row.class) +
      '">Checker definition for ' + esc(row.class) + " →</a></p>" +
      "</div></details>").join("");
    return sidecarSection("sidecar-verify", "Recorded boxes",
      (verify.counts
        ? '<p class="sidecar-meta num">' + esc(verify.counts) + "</p>" : "") +
      (verify.note
        ? '<p class="sidecar-note">' + esc(verify.note) + "</p>" : "") +
      rows);
  }

  function outcomeRowHtml(row) {
    const verify = row.verify;
    const badges = ['<span class="outcome-badge">' + esc(row.outcome_label) +
      "</span>"];
    if (row.accepted) badges.push('<span class="outcome-badge">accepted</span>');
    if (row.discarded) badges.push('<span class="outcome-badge">discarded</span>');
    return '<details class="outcome-row" data-outcome="' + esc(row.outcome) +
      '" data-kind="' + esc(row.kind) + '" data-class="' + esc(row.class) +
      '" data-reason="' + esc(verify ? verify.reason : "") + '">' +
      "<summary><span class=\"outcome-swatch\"></span>" +
      badges.join("") +
      '<span class="outcome-class">' + esc(row.class_label) + "</span>" +
      '<span class="num">' + esc(row.score) + "</span>" +
      (row.iou ? '<span class="muted num">IoU ' + esc(row.iou) + "</span>" : "") +
      (verify
        ? '<span class="muted">' + esc(verify.decision_label) + " · " +
          esc(verify.reason) + "</span>"
        : '<span class="muted">no checker row</span>') +
      "</summary><div class=\"outcome-detail\">" +
      "<p><b>" + esc(row.kind_label) + "</b> · box " + esc(row.box_text) +
      (row.gold_text
        ? " · matched gold " + esc(row.gold_class) + " box " + esc(row.gold_text)
        : "") + "</p>" +
      (verify
        ? "<p>Checker: " + esc(verify.decision_label) + " · reason " +
          esc(verify.reason) + (verify.reason_documented ? "" : " (not documented)") +
          (verify.reply_truncated ? " · reply truncated" : "") + "</p>" +
          '<p class="sidecar-reply">' + esc(verify.reply_display) + "</p>"
        : "<p>This box has no verify record (the checker was skipped for it).</p>") +
      '<p><a href="#" class="exp-link" data-definition="' + esc(row.class) +
      '">Checker definition for ' + esc(row.class) + " →</a></p>" +
      "</div></details>";
  }

  function outcomesHtml(outcome) {
    if (!outcome) {
      return sidecarSection("sidecar-outcomes", "Box outcomes",
        '<p class="sidecar-note">The outcome list could not be loaded.</p>');
    }
    if (!outcome.gold.available) {
      return sidecarSection("sidecar-outcomes", "Box outcomes",
        '<p class="sidecar-meta num outcome-summary">' +
        esc(outcome.summary.text) + "</p>" +
        '<p class="sidecar-note">Gold labels are not available for this frame, ' +
        "so boxes are listed but not scored.</p>" +
        notesHtml(outcome.gold.notes) +
        outcome.rows.map(outcomeRowHtml).join(""));
    }
    const states = (outcome.gold.judged_classes || []).map((entry) =>
      entry.class + ": " + entry.state).join(" · ");
    const missed = outcome.missed.length
      ? '<h5 class="outcome-heading">Missed gold boxes (' + outcome.missed.length +
        ")</h5>" + outcome.missed.map((row) =>
          '<div class="outcome-missed" data-class="' + esc(row.class) + '">' +
          '<span class="outcome-badge">missed</span>' +
          esc(row.class_label) + " · box " + esc(row.box_text) +
          ' <span class="muted">(' + esc(row.state) + ")</span></div>").join("")
      : "";
    return sidecarSection("sidecar-outcomes", "Box outcomes",
      '<p class="sidecar-meta num outcome-summary" id="outcome-summary">' +
      esc(outcome.summary.text) + "</p>" +
      '<p class="sidecar-note">' + esc(outcome.summary.detail) +
      ". Compared with the gold boxes at IoU 0.5; a dropped box is listed " +
      "separately so a checker mistake stays visible.</p>" +
      (states ? '<p class="sidecar-note">Gold state: ' + esc(states) + "</p>" : "") +
      notesHtml(outcome.notes) +
      (outcome.filters.active
        ? '<p class="sidecar-note">showing ' + outcome.shown + " of " +
          outcome.total_rows + " recorded boxes</p>" : "") +
      outcome.rows.map(outcomeRowHtml).join("") + missed);
  }

  function wireFilters(frame) {
    const classSelect = document.getElementById("sidecar-class");
    const reasonSelect = document.getElementById("sidecar-reason");
    const clear = document.getElementById("sidecar-clear");
    if (classSelect) {
      classSelect.addEventListener("change", () => {
        sidecarFilters.class = classSelect.value;
        loadFrameDetails(frame);
      });
    }
    if (reasonSelect) {
      reasonSelect.addEventListener("change", () => {
        sidecarFilters.reason = reasonSelect.value;
        loadFrameDetails(frame);
      });
    }
    if (clear) {
      clear.addEventListener("click", () => {
        sidecarFilters = { class: "", reason: "" };
        loadFrameDetails(frame);
      });
    }
  }

  function renderSidecarPanel(view, outcome) {
    const host = document.getElementById("sidecar-panel");
    if (!host) return;
    host.innerHTML =
      (view.image.note
        ? '<p class="sidecar-note" id="sidecar-image-note">' +
          esc(view.image.note) + "</p>" : "") +
      notesHtml(view.notes) + filtersHtml(view.filters) +
      tilingHtml(view.tiling) + verifyHtml(view.verify) +
      outcomesHtml(outcome);
    wireFilters(view.frame);
  }

  function definitionHtml(entry) {
    return '<section class="exp-definition" id="definition-' + esc(entry.class) +
      '"><h4>' + esc(entry.label) + ' <span class="muted">(' +
      esc(entry.class) + ")</span></h4>" +
      '<p class="muted exp-definition-source">Questions from ' +
      esc(entry.file) + " · the verdict is computed from the answers, " +
      "never asked of the model.</p>" +
      '<pre class="exp-definition-question">' +
      esc(entry.feature_question || "No question text is recorded.") + "</pre>" +
      (entry.rule_text
        ? "<p><b>How the verdict is computed:</b> " + esc(entry.rule_text) + "</p>"
        : "") +
      (entry.labels.length
        ? '<p class="muted">Label menu: ' + esc(entry.labels.join(", ")) + "</p>"
        : "") +
      (entry.sharpened
        ? '<details class="exp-raw"><summary>Full discriminator text</summary>' +
          '<pre>' + esc(entry.sharpened) + "</pre></details>"
        : "") +
      (entry.note
        ? '<p class="sidecar-note">' + esc(entry.note) + "</p>" : "") +
      "</section>";
  }

  function renderDefinitions(payload) {
    const host = document.getElementById("checker-definitions-host");
    if (!host) return;
    const classes = payload.classes || [];
    host.innerHTML = '<details class="exp-definitions" id="checker-definitions">' +
      "<summary><b>Checker definitions</b> " +
      '<span class="muted">- the VLM questions behind the verify stage</span>' +
      "</summary>" +
      '<p class="exp-definition-intro">Each class has its own question set. ' +
      "Open one to see exactly what the checker was asked and how its answer " +
      "becomes a keep or drop decision.</p>" +
      classes.map(definitionHtml).join("") +
      notesHtml(payload.notes) + "</details>";
  }

  function loadDefinitions() {
    const host = document.getElementById("checker-definitions-host");
    if (!host) return;
    getJson("/api/experiment/definitions").then((payload) => {
      if (!payload) {
        host.innerHTML = '<p class="empty-state">Checker definitions could ' +
          "not be loaded.</p>";
        return;
      }
      renderDefinitions(payload);
    });
  }

  // One delegated handler: any "checker definition" link opens the panel and
  // scrolls to the class it names.
  document.addEventListener("click", (event) => {
    const link = event.target.closest("[data-definition]");
    if (!link) return;
    event.preventDefault();
    const details = document.getElementById("checker-definitions");
    if (details) details.open = true;
    const target = document.getElementById("definition-" + link.dataset.definition);
    if (target) target.scrollIntoView({ behavior: "smooth", block: "start" });
  });

  // --- Log -------------------------------------------------------------------

  function clock(ts) {
    if (!ts) return DASH;
    return String(ts).slice(11, 19) || DASH;
  }

  function renderLog() {
    const body = document.getElementById("log-body");
    if (!body) return;
    const rows = events.filter((row) => !level || row.level === level);
    body.innerHTML = rows.length ? rows.map((row) =>
      '<tr><td class="num">' + esc(clock(row.ts)) + "</td><td>" +
      Ex.chip(row.level || "info", row.level === "error" ? "down"
        : row.level === "warning" ? "warning" : "up") +
      "</td><td>" + esc(row.stage || DASH) + "</td><td>" + esc(row.message || "") +
      "</td></tr>").join("")
      : '<tr><td colspan="4" class="muted">No events recorded.</td></tr>';
    if (document.getElementById("log-follow").checked) {
      const wrap = document.getElementById("log-wrap");
      wrap.scrollTop = wrap.scrollHeight;
    }
  }

  // --- Data flow -------------------------------------------------------------

  function trim(rows) {
    if (rows.length > MAX_ROWS) rows.splice(0, rows.length - MAX_ROWS);
    return rows;
  }

  function scheduleRender() {
    // One repaint per animation frame, however many rows arrive in a drain.
    if (renderPending) return;
    renderPending = true;
    window.requestAnimationFrame(() => {
      renderPending = false;
      renderStageTimeline();
      renderCharts();
      renderCardRanges();
      renderSparks();
    });
  }

  function applyStats(row, display) {
    const seq = typeof row.seq === "number" ? row.seq : null;
    if (seq != null) {
      if (seq <= lastSeq) return; // a reconnect replays: never double-count
      lastSeq = seq;
    }
    trim(stats).push(row);
    if (display) {
      // Streaming owns the GPU card; a stats row with gpu:null says
      // "unavailable" on purpose and the probe must not overwrite it.
      lastStatsDisplay = display;
      gpuOwner = "stats";
      renderGpuCard(display.gpu || null);
      setText("last-sample", "sample " + clock(display.ts) +
        " · stage " + display.stage + " · frame " + display.frame +
        " · CPU " + display.cpu + " · RAM " + display.ram +
        " · elapsed " + display.elapsed + " · ETA " + display.eta);
    }
    scheduleRender();
  }

  function applyEvent(row) {
    const seq = typeof row.seq === "number" ? row.seq : null;
    if (seq != null) {
      if (seq <= lastEventSeq) return; // same replay rule as stats
      lastEventSeq = seq;
    }
    trim(events).push(row);
    renderLog();
  }

  // --- Detail-derived panels -------------------------------------------------

  function renderDetail() {
    renderHeader();
    renderFrameInspector();
    renderStageTimeline();
    renderMetricsTables();
    renderRawDetails();
  }

  function refreshCompare() {
    getJson("/api/experiment/compare").then(renderRecall);
  }

  function setDetail(next) {
    const previous = detail ? detail.status : null;
    detail = next;
    renderDetail();
    if (previous !== detail.status) refreshCompare();
    syncTimers();
  }

  // --- One owner for every timer ---------------------------------------------

  function syncTimers() {
    const visible = !document.hidden;
    const running = !detail || detail.status === "running";

    const wantLive = visible && running;
    if (wantLive && !liveTimer) {
      liveTimer = window.setInterval(refreshLive, LIVE_MS);
    } else if (!wantLive && liveTimer) {
      window.clearInterval(liveTimer);
      liveTimer = null;
    }

    // Polling is only the fallback for a failed stream, never a second reader.
    const wantPoll = visible && running && sseFailed && !source;
    if (wantPoll && !pollTimer) {
      pollTimer = window.setInterval(pollOnce, POLL_MS);
    } else if (!wantPoll && pollTimer) {
      window.clearInterval(pollTimer);
      pollTimer = null;
    }

    // SSE is retried while nothing else is streaming: seq dedupe makes a
    // replay safe, and the fallback keeps the page current in the meantime.
    const wantRetry = visible && running && sseFailed && !source;
    if (wantRetry && !sseRetryTimer) {
      sseRetryTimer = window.setTimeout(() => {
        sseRetryTimer = null;
        connect();
      }, SSE_RETRY_MS);
    } else if (!wantRetry && sseRetryTimer) {
      window.clearTimeout(sseRetryTimer);
      sseRetryTimer = null;
    }
  }

  function pollOnce() {
    getJson(base + "/stats?since=" + lastSeq).then((rows) => {
      (rows || []).forEach((row) => applyStats(row));
    });
    getJson(base + "/events?since=" + lastEventSeq).then((rows) => {
      (rows || []).forEach(applyEvent);
    });
    getJson(base).then((next) => { if (next) setDetail(next); });
  }

  function connect() {
    if (source) return;
    source = new EventSource(base + "/stream");
    source.onopen = () => {
      sseFailed = false; // the stream is back: polling and its retry can stop
      syncTimers();
    };
    source.onmessage = (event) => {
      let payload;
      try { payload = JSON.parse(event.data); } catch (e) { return; }
      if (payload.type === "stats") applyStats(payload.row, payload.display);
      else if (payload.type === "event") applyEvent(payload.row);
      else if (payload.type === "done" && source) {
        // EventSource reconnects and replays after the server closes; close
        // on done instead, and let the detail refresh report the final status.
        source.close();
        source = null;
        getJson(base).then((next) => { if (next) setDetail(next); });
        syncTimers();
      }
    };
    source.onerror = () => {
      if (source) { source.close(); source = null; }
      sseFailed = true;
      gpuOwner = "probe"; // no stream: the probe is the live GPU source again
      syncTimers();
    };
  }

  function refreshLive() {
    getJson("/api/system/live").then((payload) => {
      if (payload && payload.display) renderProbe(payload.display, payload.gpu);
    });
  }

  function load() {
    skeleton();
    loadDefinitions();
    getJson(base).then((payload) => {
      if (!payload) {
        panel.innerHTML = '<p class="empty-state">Run ' + esc(runId) +
          ' could not be loaded. <a href="/experiment">Back to the overview</a>.</p>';
        return;
      }
      setDetail(payload);
      renderProbe(payload.display && payload.display.hardware);
      renderLog();
      connect();
    });
  }

  load();
  refreshLive();
  syncTimers();
  document.addEventListener("visibilitychange", syncTimers);
  window.addEventListener("beforeunload", () => {
    if (source) source.close();
    if (pollTimer) window.clearInterval(pollTimer);
    if (liveTimer) window.clearInterval(liveTimer);
    if (sseRetryTimer) window.clearTimeout(sseRetryTimer);
  });
})();
