// dashboard/static/js/pages/experiment_run.js — one run, live.
// Data: GET /api/experiment/runs/{id} for the header/summary/predictions and
// the staged narrative, /api/experiment/runs/{id}/sidecars/{frame} and
// /outcomes/{frame} for the frame viewer, /api/system/live for the hardware
// cards, and the run's SSE stream for stats and events. The stream ends with
// {"type": "done"}; EventSource would reconnect and replay, so the page closes
// on done and dedupes by seq.
//
// Layout order is the owner's: summary, frame viewer, stages, metrics, then
// logs and raw details collapsed. Every display string is built by the Python
// modules (experiment_view.py, sidecars.py, outcomes.py); this page maps them
// to DOM and SVG.
(function () {
  "use strict";
  const { escapeHtml: esc, getJson } = window.Dash;
  const Ex = window.Experiment;
  const panel = document.getElementById("experiment-run-panel");
  const DASH = Ex.DASH;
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
  const ZOOM_MIN = 0.1;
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
  // The frame viewer's client-only state: the active tab, the layers the owner
  // hid, and the zoom/pan of the preview. The overlay rides in the transformed
  // element, so it stays aligned by construction.
  let matchView = null;
  let viewerTab = "ground_truth";
  const hiddenLayers = {};
  const seenLayers = {};
  // Full detail: the viewer asks the preview endpoint for the recorded frame
  // itself (native resolution) instead of the 1600 px thumbnail. Off by
  // default; the gallery is unaffected and keeps its small thumbnails.
  let fullDetail = false;
  let detailPending = false;
  // Master layer switches are per tab (the tab's own layer starts on, the
  // other off, so truth and output are separate by default and comparable
  // when both are on). Key: "<tab>:<layer>".
  const masterState = {};
  // The stage strip above the image: the active stage and its server model.
  let stageTabs = null;
  let activeStage = "";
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

      '<section class="exp-section" id="frame-inspector"><h3>Frame viewer</h3>' +
      '<p class="exp-purpose">Pick a frame. Ground truth is the human boxes; ' +
      'the experiment result marks every proposed box right or wrong against ' +
      'them, with the recorded checker decisions.</p>' +
      '<div id="frame-inspector-body"></div></section>' +

      '<section class="exp-section" id="stages"><h3>Stages</h3>' +
      '<p class="exp-purpose" id="stage-purpose">The stages this run has been ' +
      'through, in pipeline order: what each one does, the numbers it recorded ' +
      'and the definitions the docs give.</p>' +
      '<div id="stage-cards"></div></section>' +

      '<section class="exp-section" id="metrics"><h3>Metrics and charts</h3>' +
      '<p class="exp-purpose">Live hardware, throughput and scored quality for ' +
      'this run.</p>' +
      '<div class="exp-hw-grid" id="hardware-cards">' +
      hwCard("gpu", "GPU") + hwCard("ram", "RAM") +
      hwCard("cpu", "CPU") + "</div>" +
      '<div class="exp-charts">' +
      chartFigure("chart-gpu", "GPU utilisation and VRAM",
        "util % (left, solid) · VRAM (right, dashed)") +
      chartFigure("chart-temp", "GPU temperature", "°C") +
      chartFigure("chart-throughput", "Throughput", "frames/min") +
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

  // --- Stages ----------------------------------------------------------------
  // The staged narrative is built by dashboard/experiment_view.py; this maps
  // it to cards (shared renderer) and keeps the purpose line.

  function renderStages() {
    const host = document.getElementById("stage-cards");
    if (!host) return;
    const stages = detail.stages || { stages: [], missing: [], purpose: "" };
    const purpose = document.getElementById("stage-purpose");
    if (purpose && stages.purpose) purpose.textContent = stages.purpose;
    const html = Ex.stageCardsHtml(stages.stages, stages.missing_text,
      stages.missing);
    if (host.innerHTML === html) return;
    // The live detail refreshes every 2 s: keep the definition rows the owner
    // opened instead of collapsing them on every repaint.
    const open = Array.from(host.querySelectorAll("details")).map((el) => el.open);
    host.innerHTML = html;
    host.querySelectorAll("details").forEach((el, index) => {
      if (open[index]) el.open = true;
    });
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

  // A chart is only drawn when it has data (the review's rule): an empty
  // frame with axes teaches nothing. `hidden` keeps the figure out of the
  // layout instead of drawing an empty grid.
  function showChart(id, visible) {
    const figure = document.getElementById(id);
    if (figure) figure.hidden = !visible;
    if (!visible) {
      const body = document.getElementById(id + "-body");
      if (body) body.innerHTML = "";
    }
  }

  function renderCharts() {
    const util = stats.map((row) => num(row.gpu && row.gpu.util_pct));
    const vram = stats.map((row) => num(row.gpu && row.gpu.mem_used_mb));
    const temp = stats.map((row) => num(row.gpu && row.gpu.temp_c));
    const throughput = throughputSeries();
    const hasGpu = util.some((value) => value != null) ||
      vram.some((value) => value != null);
    showChart("chart-gpu", hasGpu);
    showChart("chart-temp", temp.some((value) => value != null));
    showChart("chart-throughput", throughput.length >= 2);
    if (!stats.length) return;
    const width = 420;
    const height = 150;
    const pad = { l: 52, r: 58, t: 14, b: 20 };
    const plotW = width - pad.l - pad.r;
    const plotH = height - pad.t - pad.b;
    const vramAxis = vramAxisInfo(vram);
    const total = vramAxis.total;

    if (hasGpu) {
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
    }

    if (temp.some((value) => value != null)) {
      chartFrame("chart-temp", width, height, gridLines(pad, plotW, plotH) +
        '<text class="chart-axis" x="1" y="' + (pad.t + 4) + '">100 °C</text>' +
        '<text class="chart-axis" x="1" y="' + (pad.t + plotH / 2 + 4) + '">50 °C</text>' +
        '<text class="chart-axis" x="1" y="' + (pad.t + plotH) + '">0 °C</text>' +
        '<g transform="translate(' + pad.l + "," + pad.t + ')">' +
        '<polyline class="chart-line exp-temp" points="' +
        Ex.plot(temp, { width: plotW, height: plotH, min: 0, max: 100 }) + '"></polyline>' +
        "</g>");
    }

    if (throughput.length >= 2) {
      const peak = Math.max.apply(null, throughput);
      chartFrame("chart-throughput", width, height, gridLines(pad, plotW, plotH) +
        '<text class="chart-axis" x="1" y="' + (pad.t + 4) + '">' +
        esc(peak.toFixed(0)) + "</text>" +
        '<text class="chart-axis" x="1" y="' + (pad.t + plotH) + '">0</text>' +
        '<g transform="translate(' + pad.l + "," + pad.t + ')">' +
        '<polyline class="chart-line exp-rate" points="' +
        Ex.plot(throughput, { width: plotW, height: plotH, min: 0, max: peak || 1 }) +
        '"></polyline></g>');
    }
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

  // --- Frame viewer ----------------------------------------------------------
  // The image is the plain thumbnail (the server draws no second box layer);
  // the SVG overlay draws the active tab's boxes. Every name, count and
  // sentence printed here is a server string from the match view.

  function fmtZoom() {
    return Math.round(zoom.scale * 100) + "%";
  }

  function frameSize() {
    const frame = document.getElementById("preview-frame");
    return frame ? { width: frame.offsetWidth, height: frame.offsetHeight } : null;
  }

  function clampView() {
    const viewport = document.getElementById("preview-viewport");
    const size = frameSize();
    if (!viewport || !size || !size.width || !size.height) return;
    const scaledW = size.width * zoom.scale;
    const scaledH = size.height * zoom.scale;
    const vw = viewport.clientWidth;
    const vh = viewport.clientHeight;
    // When the frame is smaller than the viewport it stays centered; when it
    // is larger it cannot be dragged out of view.
    zoom.x = scaledW <= vw ? (vw - scaledW) / 2
      : Math.min(0, Math.max(vw - scaledW, zoom.x));
    zoom.y = scaledH <= vh ? (vh - scaledH) / 2
      : Math.min(0, Math.max(vh - scaledH, zoom.y));
  }

  function applyView() {
    clampView();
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

  function actualSize() {
    zoom.scale = 1;
    zoom.x = 0;
    zoom.y = 0;
    applyView();
  }

  function fitView() {
    const viewport = document.getElementById("preview-viewport");
    const size = frameSize();
    if (!viewport || !size || !size.width || !size.height) return;
    zoom.scale = Math.max(ZOOM_MIN, Math.min(1,
      viewport.clientWidth / size.width, viewport.clientHeight / size.height));
    applyView();
  }

  function zoomBy(factor) {
    const viewport = document.getElementById("preview-viewport");
    if (!viewport) return;
    const px = viewport.clientWidth / 2;
    const py = viewport.clientHeight / 2;
    const next = Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, zoom.scale * factor));
    const ratio = next / zoom.scale;
    zoom.x = px - (px - zoom.x) * ratio;
    zoom.y = py - (py - zoom.y) * ratio;
    zoom.scale = next;
    applyView();
  }

  function whenImageReady(callback) {
    const image = document.getElementById("preview-image");
    if (!image) return;
    if (image.complete) callback();
    else image.addEventListener("load", callback, { once: true });
  }

  // --- Full detail mode ------------------------------------------------------
  // The viewer can ask the preview endpoint for the recorded frame itself
  // (native resolution, original encoding) instead of the 1600 px thumbnail.
  // The URL is the same endpoint with the `full=1` flag; the gallery never
  // uses it, so its tiles stay small. The overlay is SVG in the frame's own
  // coordinate space, so it aligns at either resolution.

  function detailUrl(url) {
    return url && fullDetail ? url + "&full=1" : url;
  }

  function previewUrl(frame) {
    return base + "/preview/" + encodeURIComponent(frame) + "?plain=1";
  }

  function setDetailState(text, tone) {
    const el = document.getElementById("preview-detail-state");
    if (!el) return;
    el.textContent = text || "";
    el.hidden = !text;
    if (tone) el.dataset.tone = tone;
    else delete el.dataset.tone;
  }

  function setFullDetail(on) {
    fullDetail = on;
    const toggle = document.getElementById("preview-full");
    if (toggle && toggle.checked !== on) toggle.checked = on;
    const image = document.getElementById("preview-image");
    if (!image || image.hidden || !selectedFrame) {
      setDetailState("");
      return;
    }
    detailPending = on;
    setDetailState(on ? "Loading full detail…" : "");
    image.src = detailUrl(previewUrl(selectedFrame));
  }

  function wireDetailMode() {
    const toggle = document.getElementById("preview-full");
    if (toggle) {
      toggle.addEventListener("change", () => setFullDetail(toggle.checked));
    }
    const image = document.getElementById("preview-image");
    if (!image) return;
    // Loading/too-large honesty: say the original is being decoded, and fall
    // back to the thumbnail (with a sentence) if it cannot be shown.
    image.addEventListener("load", () => {
      if (!detailPending) return;
      detailPending = false;
      setDetailState("");
    });
    image.addEventListener("error", () => {
      if (!detailPending) return;
      detailPending = false;
      fullDetail = false;
      if (toggle) toggle.checked = false;
      setDetailState("Full detail could not be loaded; showing the thumbnail.",
        "error");
      image.src = previewUrl(selectedFrame);
    });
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
    // A drag inside the image pans - at every scale, so it can never fall
    // through to the page and scroll or select it instead.
    viewport.addEventListener("pointerdown", (event) => {
      if (event.button !== 0) return;
      event.preventDefault();
      drag = { x: event.clientX, y: event.clientY, ox: zoom.x, oy: zoom.y };
      try { viewport.setPointerCapture(event.pointerId); } catch (e) { /* synthetic */ }
      viewport.classList.add("is-panning");
    });
    viewport.addEventListener("pointermove", (event) => {
      if (!drag) return;
      event.preventDefault();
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
    viewport.addEventListener("dragstart", (event) => event.preventDefault());
  }

  function previewHtml(frame) {
    return '<div class="stage-strip" id="stage-strip" role="tablist" ' +
      'aria-label="Stage output"></div>' +
      '<p class="stage-purpose-line" id="stage-purpose-line"></p>' +
      '<div class="stage-output" id="stage-output" aria-live="polite"></div>' +
      '<figure class="exp-preview"><div class="exp-preview-viewport" ' +
      'id="preview-viewport"><div class="exp-preview-frame" id="preview-frame">' +
      '<img id="preview-image" draggable="false" alt="' +
      esc("Preview of " + frame) + '" src="' + base + "/preview/" +
      encodeURIComponent(frame) + '?plain=1">' +
      '<svg class="exp-overlay" id="sidecar-overlay" aria-hidden="true"></svg>' +
      "</div></div>" +
      '<div class="exp-preview-controls">' +
      '<button type="button" id="preview-zoom-out">Zoom out</button>' +
      '<button type="button" id="preview-zoom-in">Zoom in</button>' +
      '<button type="button" id="preview-fit">Fit to window</button>' +
      '<button type="button" id="preview-actual">100%</button>' +
      '<span class="num" id="preview-zoom">100%</span>' +
      '<label class="exp-check exp-detail-toggle"><input type="checkbox" ' +
      'id="preview-full"> Full detail <span class="muted num" ' +
      'id="preview-full-size"></span></label>' +
      '<span class="exp-detail-state" id="preview-detail-state" ' +
      'role="status" aria-live="polite" hidden></span>' +
      '<span class="muted">scroll to zoom · drag to pan</span></div>' +
      '<p class="sidecar-note" id="frame-image-note" hidden></p>' +
      '<div class="exp-tabs" id="preview-tabs" role="tablist" ' +
      'aria-label="Overlay source"></div>' +
      '<div class="exp-overlay-toggles" id="overlay-toggles"></div>' +
      '<div class="exp-frame-stats" id="frame-stats"></div>' +
      '<p class="exp-frame-summary" id="frame-summary"></p>' +
      '<div id="match-legend-host"></div>' +
      '<figcaption class="muted">' + esc(frame) + "</figcaption></figure>" +
      '<details class="exp-recorded" id="recorded-details">' +
      '<summary id="recorded-summary">Recorded boxes and stats</summary>' +
      '<div class="exp-sidecar" id="sidecar-panel" aria-live="polite">' +
      "Loading the frame overlay…</div></details>";
  }

  // The run's result images, one tile per manifest frame. The gallery model
  // (labels, selected frame, servability, note) is built in Python; this only
  // creates buttons and images and makes a click select the frame.
  function galleryHtml(gallery) {
    if (!gallery) return "";
    if (!gallery.count) {
      return '<p class="exp-gallery-note" id="frame-gallery-note">' +
        esc(gallery.note || "No frames were recorded for this run.") + "</p>";
    }
    return '<div class="exp-gallery" id="frame-gallery" role="group" ' +
      'aria-label="Result images of this run">' +
      gallery.items.map((item) =>
        '<button type="button" class="exp-gallery-item' +
        (item.selected ? " is-selected" : "") + '" data-frame="' +
        esc(item.frame) + '" aria-pressed="' +
        (item.selected ? "true" : "false") + '" title="' + esc(item.frame) + '">' +
        (item.servable
          ? '<img loading="lazy" alt="' + esc(item.label + ": " + item.frame) +
            '" src="' + base + "/preview/" + encodeURIComponent(item.frame) +
            '?plain=1&max=320">'
          : '<span class="exp-gallery-missing">image not servable</span>') +
        '<span class="exp-gallery-label">' + esc(item.label) + "</span>" +
        "</button>").join("") + "</div>" +
      (gallery.note
        ? '<p class="exp-gallery-note" id="frame-gallery-note">' +
          esc(gallery.note) + "</p>" : "");
  }

  function markGallerySelected(frame) {
    document.querySelectorAll("#frame-gallery .exp-gallery-item").forEach((item) => {
      const selected = item.dataset.frame === frame;
      item.classList.toggle("is-selected", selected);
      item.setAttribute("aria-pressed", selected ? "true" : "false");
    });
  }

  // One frame selection drives the selector, the gallery, the image, the
  // overlay and the sidecar panel.
  function selectFrame(frame) {
    if (!frame) return;
    selectedFrame = frame;
    const select = document.getElementById("frame-select");
    if (select && select.value !== frame) select.value = frame;
    markGallerySelected(frame);
    const image = document.getElementById("preview-image");
    if (image) {
      detailPending = fullDetail;
      if (fullDetail) setDetailState("Loading full detail…");
      image.src = detailUrl(previewUrl(frame));
      image.alt = "Preview of " + frame;
      whenImageReady(fitView);
    }
    actualSize();
    loadFrameDetails(frame);
  }

  function renderFrameInspector() {
    const host = document.getElementById("frame-inspector-body");
    if (!host) return;
    const frames = detail.run && Array.isArray(detail.run.frames)
      ? detail.run.frames : [];
    // The live detail refreshes every second while a run is writing; keep the
    // user's frame selection and the view instead of snapping back.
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
      galleryHtml(detail.gallery) +
      previewHtml(selected);
    selectedFrame = selected;
    // The server gallery model always marks the first frame; a rebuild during
    // a live refresh must not steal the selection the owner made.
    markGallerySelected(selected);
    actualSize();
    wireViewport();
    whenImageReady(fitView);
    document.getElementById("preview-zoom-out").addEventListener(
      "click", () => zoomBy(1 / 1.25));
    document.getElementById("preview-zoom-in").addEventListener(
      "click", () => zoomBy(1.25));
    document.getElementById("preview-fit").addEventListener("click", fitView);
    document.getElementById("preview-actual").addEventListener(
      "click", actualSize);
    wireDetailMode();
    const select = document.getElementById("frame-select");
    if (select) {
      select.addEventListener("change", () => selectFrame(select.value));
    }
    const gallery = document.getElementById("frame-gallery");
    if (gallery) {
      gallery.addEventListener("click", (event) => {
        const item = event.target.closest(".exp-gallery-item");
        if (item) selectFrame(item.dataset.frame);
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
      (outcome ? outcome.summary.text + "|" + outcome.shown +
        "|" + (outcome.match ? outcome.match.tabs[1].summary : "") :
        "no-outcomes");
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
        matchView = outcome && outcome.match ? outcome.match : null;
        stageTabs = outcome && outcome.stage_tabs ? outcome.stage_tabs : null;
        if (!stageTabs || !(stageTabs.stages || []).some(
          (stage) => stage.name === activeStage)) {
          activeStage = stageTabs ? stageTabs.default : "";
        }
        panelRenderKey = panelKey(frame, sidecar, outcome);
        renderOverlay(sidecar);
        renderSidecarPanel(sidecar, outcome);
      });
  }

  function rectAttrs(rect) {
    return ' x="' + rect.x + '" y="' + rect.y + '" width="' + rect.width +
      '" height="' + rect.height + '"';
  }

  // --- Recorded view: tabs, toggles, summary and boxes -----------------------
  // No formatting happens here: every name, count and sentence is a server
  // string built by dashboard/outcomes.py; this maps them to SVG rectangles
  // and DOM controls.

  function activeTab() {
    if (!matchView) return null;
    return (matchView.tabs || []).find((tab) => tab.value === viewerTab) ||
      (matchView.tabs || [])[0] || null;
  }

  function renderTabs() {
    const host = document.getElementById("preview-tabs");
    if (!host || !matchView) return;
    host.innerHTML = (matchView.tabs || []).map((tab) =>
      '<button type="button" role="tab" data-tab="' + esc(tab.value) +
      '" aria-selected="' + (tab.value === viewerTab ? "true" : "false") +
      '">' + esc(tab.label) + "</button>").join("");
    host.querySelectorAll("button").forEach((button) => {
      button.addEventListener("click", () => {
        viewerTab = button.dataset.tab;
        renderMatch();
      });
    });
  }

  function masterKey(value) {
    return viewerTab + ":master:" + value;
  }

  function masterOn(value) {
    return masterState[masterKey(value)] !== false;
  }

  function renderToggles() {
    const host = document.getElementById("overlay-toggles");
    const tab = activeTab();
    if (!host || !tab) return;
    // A layer's server default (tiling: off) is applied once; after that the
    // owner's choice survives tab switches and live refreshes.
    (tab.toggles || []).forEach((toggle) => {
      const key = toggle.attr + ":" + toggle.value;
      if (!(key in seenLayers)) {
        seenLayers[key] = true;
        if (!toggle.checked) hiddenLayers[key] = true;
      }
    });
    // The master layers are per tab: the tab's own layer starts on, the other
    // off (viewed separately); checking the other compares both on one image.
    (tab.masters || []).forEach((master) => {
      const key = masterKey(master.value);
      if (!(key in masterState)) masterState[key] = master.checked;
    });
    const masters = (tab.masters || []).map((master) =>
      '<label class="overlay-toggle master-toggle" data-master="' +
      esc(master.value) + '"><input type="checkbox"' +
      (masterState[masterKey(master.value)] ? " checked" : "") + "> " +
      esc(master.label) + ' <span class="num">' + esc(String(master.count)) +
      "</span></label>").join("");
    host.innerHTML = masters + (tab.toggles || []).map((toggle) => {
      const checked = !hiddenLayers[toggle.attr + ":" + toggle.value];
      const disabled = Boolean(toggle.disabled);
      return '<label class="overlay-toggle' + (disabled ? " is-empty" : "") +
        '" data-attr="' + esc(toggle.attr) + '" data-value="' +
        esc(toggle.value) + '"><input type="checkbox"' +
        (checked ? " checked" : "") + (disabled ? " disabled" : "") + "> " +
        esc(toggle.label) +
        ' <span class="num">' + esc(String(toggle.count)) + "</span></label>";
    }).join("");
    host.querySelectorAll("input").forEach((input) => {
      const label = input.closest(".overlay-toggle");
      input.addEventListener("change", () => {
        if (label.dataset.master) {
          masterState[masterKey(label.dataset.master)] = input.checked;
        } else {
          const key = label.dataset.attr + ":" + label.dataset.value;
          if (input.checked) delete hiddenLayers[key];
          else hiddenLayers[key] = true;
        }
        drawOverlay();
      });
    });
  }

  function layerHidden(rect) {
    const category = rect.getAttribute("data-category");
    const decision = rect.getAttribute("data-decision");
    return Boolean((category && hiddenLayers["category:" + category]) ||
      (decision && hiddenLayers["decision:" + decision]));
  }

  function matchRect(entry, category, style, decision) {
    if (!entry.rect) return "";
    return '<rect class="match-box" data-style="' + esc(style) +
      '" data-category="' + esc(category) + '" data-class="' + esc(entry.class) +
      '" data-decision="' + esc(decision || "") + '"' + rectAttrs(entry.rect) +
      "><title>" + esc(entry.title || entry.box_text) + "</title></rect>";
  }

  function drawOverlay() {
    const overlay = document.getElementById("sidecar-overlay");
    if (!overlay || !matchView) return;
    const tiles = (matchView.tiling || []).map((entry) =>
      '<rect class="match-tile" data-category="tiling"' + rectAttrs(entry) +
      "><title>" + esc(entry.title) + "</title></rect>").join("");
    const truth = masterOn("ground_truth")
      ? matchView.ground_truth.map((entry) =>
        matchRect(entry, "ground_truth", "gold", "")).join("")
      : "";
    const output = masterOn("output")
      ? matchView.result.map((entry) =>
        matchRect(entry, entry.category || entry.style, entry.style,
                  entry.decision)).join("") +
        matchView.missed.map((entry) =>
          matchRect(entry, "missed", "missed", "")).join("")
      : "";
    overlay.innerHTML = tiles + truth + output;
    overlay.querySelectorAll(".match-box, .match-tile").forEach((rect) => {
      if (layerHidden(rect)) rect.classList.add("is-hidden");
    });
  }

  function renderStats() {
    const host = document.getElementById("frame-stats");
    if (!host || !matchView) return;
    const stats = matchView.stats || { scored: false, chips: [], text: "" };
    host.innerHTML = stats.scored
      ? stats.chips.map((chip) =>
        '<span class="frame-stat" data-key="' + esc(chip.key) +
        '" data-tone="' + esc(chip.tone) + '"><b class="num">' +
        esc(chip.count) + "</b> " + esc(chip.label) + "</span>").join("")
      : '<span class="frame-stat-note">' + esc(stats.text) + "</span>";
    host.setAttribute("aria-label", stats.text);
  }

  function renderMatch() {
    const tab = activeTab();
    renderTabs();
    renderToggles();
    const summary = document.getElementById("frame-summary");
    if (summary && tab) summary.textContent = tab.summary;
    const legend = document.getElementById("match-legend-host");
    if (legend && matchView) legend.innerHTML = Ex.matchLegendHtml(matchView.legend);
    renderStats();
    drawOverlay();
  }

  // --- Stage strip -----------------------------------------------------------
  // Above the image, in pipeline order: the purpose of each stage and the
  // output it really recorded for the selected frame. Every string comes from
  // dashboard/experiment_view.py; a stage with no record says so.

  function activeStageEntry() {
    if (!stageTabs) return null;
    return (stageTabs.stages || []).find((stage) => stage.name === activeStage) ||
      (stageTabs.stages || [])[0] || null;
  }

  function renderStageStrip() {
    const host = document.getElementById("stage-strip");
    if (!host) return;
    const stages = stageTabs ? stageTabs.stages || [] : [];
    if (!stages.length) {
      host.innerHTML = "";
      renderStageOutput();
      return;
    }
    host.innerHTML = stages.map((stage) =>
      '<button type="button" role="tab" data-stage="' + esc(stage.name) +
      '" data-state="' + esc(stage.state) + '" aria-selected="' +
      (stage.name === activeStage ? "true" : "false") + '">' +
      esc(stage.title) +
      '<span class="stage-strip-state">' + esc(stage.state_label) +
      "</span></button>").join("");
    host.querySelectorAll("button").forEach((button) => {
      button.addEventListener("click", () => selectStage(button.dataset.stage));
    });
    renderStageOutput();
  }

  function renderStageOutput() {
    const stage = activeStageEntry();
    const purpose = document.getElementById("stage-purpose-line");
    if (purpose) {
      purpose.textContent = stage ? stage.title + ": " + stage.what : "";
    }
    const host = document.getElementById("stage-output");
    if (!host) return;
    if (!stage) {
      host.innerHTML = '<p class="stage-output-none">No stage output was ' +
        "recorded for this run.</p>";
      return;
    }
    host.dataset.state = stage.state;
    host.innerHTML =
      '<h4>Recorded output <span class="stage-output-state" data-state="' +
      esc(stage.state) + '">' + esc(stage.state_label) + "</span></h4>" +
      ((stage.lines || []).length
        ? '<ul class="stage-output-lines">' + stage.lines.map((line) =>
          "<li>" + esc(line) + "</li>").join("") + "</ul>"
        : '<p class="stage-output-none">No output was recorded for this ' +
          "stage.</p>") +
      '<p class="stage-output-note">' + esc(stage.note) + "</p>";
  }

  function selectStage(name) {
    activeStage = name;
    document.querySelectorAll("#stage-strip button").forEach((button) => {
      button.setAttribute("aria-selected",
        button.dataset.stage === name ? "true" : "false");
    });
    const stage = activeStageEntry();
    renderStageOutput();
    if (!stage || !(stage.layers || []).length) return;
    if (stage.tab) viewerTab = stage.tab;
    (stage.layers || []).forEach((layer) => {
      if (layer === "tiling") delete hiddenLayers["category:tiling"];
      else if (layer === "kept" || layer === "dropped") {
        delete hiddenLayers["decision:" + layer];
      }
    });
    // A stage that draws output means "show the output layer", so its master
    // is on; the owner's per-category choices are left alone.
    if (stage.tab === "result") masterState[masterKey("output")] = true;
    renderMatch();
  }

  function renderOverlay(view) {
    const overlay = document.getElementById("sidecar-overlay");
    const frame = document.getElementById("preview-frame");
    const image = document.getElementById("preview-image");
    const note = document.getElementById("frame-image-note");
    if (note) {
      // Outside the collapsed panel: an unservable image must be explained
      // where it is seen.
      note.textContent = view.image.note || "";
      note.hidden = !view.image.note;
    }
    if (overlay) {
      if (matchView && matchView.canvas) {
        overlay.setAttribute("viewBox", "0 0 " + matchView.canvas.width +
          " " + matchView.canvas.height);
        overlay.setAttribute("preserveAspectRatio", "none");
      } else {
        overlay.removeAttribute("viewBox");
      }
    }
    if (frame) {
      frame.classList.toggle("is-unserved", !view.image.servable);
      frame.style.aspectRatio = view.canvas && !view.image.servable
        ? view.canvas.width + " / " + view.canvas.height : "";
    }
    if (image) {
      if (view.image.servable) {
        image.hidden = false;
        image.alt = "Preview of " + view.frame;
        const url = detailUrl(view.image.url || previewUrl(view.frame));
        if (url && image.getAttribute("src") !== url) {
          image.src = url;
        }
      } else {
        // No servable image: say so (the note below does) instead of showing
        // a broken image, and keep the overlay on the recorded frame size.
        image.hidden = true;
        image.removeAttribute("src");
        detailPending = false;
        setDetailState("");
      }
    }
    // Full detail is only offered for a servable frame; its size hint is the
    // recorded frame size (never an estimate).
    const detailToggle = document.getElementById("preview-full");
    if (detailToggle) {
      detailToggle.disabled = !view.image.servable;
      detailToggle.checked = fullDetail;
    }
    const detailSize = document.getElementById("preview-full-size");
    if (detailSize) {
      detailSize.textContent = matchView && matchView.canvas
        ? "(" + matchView.canvas.width + "×" + matchView.canvas.height + " px)"
        : "";
    }
    renderMatch();
    renderStageStrip();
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
    const summary = document.getElementById("recorded-summary");
    if (summary) {
      summary.textContent = "Recorded boxes and stats" +
        (view.verify.counts ? " · " + view.verify.counts : "");
    }
    host.innerHTML =
      notesHtml(view.notes) + filtersHtml(view.filters) +
      tilingHtml(view.tiling) + verifyHtml(view.verify) +
      outcomesHtml(outcome);
    wireFilters(view.frame);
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
      renderStages();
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
    renderStages();
    renderMetricsTables();
    renderRawDetails();
  }

  function setDetail(next) {
    detail = next;
    renderDetail();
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
