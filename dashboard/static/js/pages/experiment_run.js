// dashboard/static/js/pages/experiment_run.js — P2: one run, live.
// Data: GET /api/experiment/runs/{id} for the header/summary/predictions,
// /api/system/live for the hardware cards, and the run's SSE stream for stats
// and events. The stream ends with {"type": "done"}; EventSource would
// reconnect and replay, so the page closes on done and dedupes by seq.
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
    panel.innerHTML = '<p class="empty-state">No run selected. ' +
      'Open one from the <a href="/experiment">run overview</a>.</p>';
    return;
  }

  const base = "/api/experiment/runs/" + encodeURIComponent(runId);
  const SSE_RETRY_MS = 10_000;
  const LIVE_MS = 2_000;
  const POLL_MS = 1_000;
  // Charts and tables only ever need a window, and a long run must not grow
  // the browser's memory without bound.
  const MAX_ROWS = 600;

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
  // The sidecar overlay: one frame selection shared with the preview, and
  // filters that survive frame switches (the server validates the values).
  let selectedFrame = null;
  let lastSidecarView = null;
  let sidecarFilters = { class: "", reason: "" };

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
      '<div class="exp-hw-grid" id="hardware-cards">' +
      hwCard("gpu", "GPU") + hwCard("ram", "RAM") +
      hwCard("cpu", "CPU") + hwCard("disk", "Disk") + "</div>" +
      '<section class="exp-section"><h3>Stage pipeline</h3>' +
      '<div class="stage-pipeline" id="stage-pipeline"></div></section>' +
      '<section class="exp-section"><h3>Charts</h3><div class="exp-charts">' +
      chartFigure("chart-gpu", "GPU utilisation and VRAM",
        "util % (left, solid) · VRAM (right, dashed)") +
      chartFigure("chart-temp", "GPU temperature", "°C") +
      chartFigure("chart-throughput", "Throughput", "frames/min") +
      chartFigure("chart-recall", "Per-class recall", "scored results") +
      "</div></section>" +
      '<section class="exp-section" id="stage-output"><h3>Stage output</h3>' +
      '<div id="stage-output-body"></div></section>' +
      '<section class="exp-section"><h3>Log</h3>' +
      '<div class="exp-filters"><label>Level <select id="log-level">' +
      '<option value="">All</option><option value="info">info</option>' +
      '<option value="warning">warning</option><option value="error">error</option>' +
      '</select></label><label class="exp-check"><input type="checkbox" ' +
      'id="log-follow" checked> Follow</label></div>' +
      '<div class="exp-log-wrap" id="log-wrap">' +
      '<table class="data" id="log-table"><thead><tr><th>Time</th><th>Level</th>' +
      '<th>Stage</th><th>Message</th></tr></thead><tbody id="log-body"></tbody>' +
      "</table></div></section>";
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
    document.getElementById("run-tags").innerHTML =
      Ex.chip("arm " + (detail.arm || DASH), "verdict") +
      Ex.chip(detail.split || DASH, "verdict") +
      Ex.chip(detail.status, Ex.statusState(detail.status));
    document.getElementById("run-header-stats").innerHTML = [
      ["started", display.started_at],
      ["elapsed", display.elapsed],
      ["ETA", display.eta],
      ["frames", display.frames],
      ["stage", currentStage()],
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
    // 60 s (plan 7.2), so the window filters rows before mapping.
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

  // --- Stage pipeline --------------------------------------------------------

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

  // --- Stage output panel ----------------------------------------------------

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

  function stageTotalsTable(summary) {
    if (!summary || !summary.stages.length) return "";
    return '<table class="data" id="stage-totals"><thead><tr><th>Stage</th>' +
      "<th>Total</th><th>Per frame</th></tr></thead><tbody>" +
      summary.stages.map((row) =>
        "<tr><td>" + esc(row.stage) + '</td><td class="num">' + esc(row.total) +
        '</td><td class="num">' + esc(row.per_frame) + "</td></tr>").join("") +
      "</tbody></table>";
  }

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

  function renderStageOutput() {
    const host = document.getElementById("stage-output-body");
    if (!host) return;
    const frames = detail.run && Array.isArray(detail.run.frames)
      ? detail.run.frames : [];
    // The live detail refreshes every second while a run is writing; keep the
    // user's frame selection instead of snapping back to the first frame.
    const selected = selectedFrame && frames.indexOf(selectedFrame) >= 0
      ? selectedFrame : frames[0];
    const picker = frames.length
      ? '<label class="exp-frame-pick">Frame <select id="frame-select">' +
        frames.map((frame, index) =>
          '<option value="' + esc(frame) + '"' +
          (frame === selected ? " selected" : "") + ">" + esc(frame) + "</option>").join("") +
        "</select></label>"
      : "";
    const preview = selected
      ? '<figure class="exp-preview"><div class="exp-preview-frame" id="preview-frame">' +
        '<img id="preview-image" alt="' + esc("Preview of " + selected) +
        '" src="' + base + "/preview/" + encodeURIComponent(selected) + '">' +
        '<svg class="exp-overlay" id="sidecar-overlay" aria-hidden="true"></svg>' +
        '</div><figcaption class="muted">' + esc(selected) +
        " · solid = predicted, dashed = gold · overlay: tile windows, verify boxes" +
        "</figcaption></figure>" +
        '<div class="exp-sidecar" id="sidecar-panel" aria-live="polite">' +
        "Loading sidecar overlay…</div>"
      : '<p class="muted">this run has no manifest frames</p>';
    const summary = detail.display && detail.display.summary;
    const totals = summary
      ? '<p class="exp-totals muted">GPU time ' + esc(summary.gpu_time) +
        " · wall " + esc(summary.wall_time) + " · peak VRAM " +
        esc(summary.peak_vram) + "</p>"
      : "";
    host.innerHTML = picker + preview + totals +
      '<div class="exp-tables">' + classCountsTable(summary) +
      stageCountsTable(lastPrediction()) + stageTotalsTable(summary) + "</div>";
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
        loadSidecars(select.value);
      });
    }
    if (selected) {
      selectedFrame = selected;
      showSidecars(selected);
    }
  }

  // --- Sidecar overlay (tiles + verify boxes) --------------------------------
  // Every string printed below is built by dashboard/sidecars.py and served by
  // GET /api/experiment/runs/{id}/sidecars/{frame}; this section only maps the
  // view to SVG rectangles and DOM rows. Filters are server-side: changing one
  // re-reads the endpoint, so the rows and the counts always agree.

  function sidecarUrl(frame) {
    const params = new URLSearchParams();
    if (sidecarFilters.class) params.set("class", sidecarFilters.class);
    if (sidecarFilters.reason) params.set("reason", sidecarFilters.reason);
    const query = params.toString();
    return base + "/sidecars/" + encodeURIComponent(frame) + (query ? "?" + query : "");
  }

  function loadSidecars(frame) {
    const panel = document.getElementById("sidecar-panel");
    if (!panel) return;
    panel.textContent = "Loading sidecar overlay…";
    getJson(sidecarUrl(frame)).then((view) => {
      if (!view) {
        panel.textContent = "The sidecar overlay could not be loaded for " +
          frame + ".";
        return;
      }
      lastSidecarView = view;
      renderSidecars(view);
    });
  }

  // The page re-renders on every live detail refresh; reuse the loaded view
  // for the same frame instead of re-fetching and flashing "Loading…".
  function showSidecars(frame) {
    if (lastSidecarView && lastSidecarView.frame === frame) {
      renderSidecars(lastSidecarView);
    } else {
      loadSidecars(frame);
    }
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
      return sidecarSection("sidecar-tiling", "Tiling",
        '<p class="sidecar-note">' + esc(tiling.note) + "</p>");
    }
    return sidecarSection("sidecar-tiling", "Tiling",
      '<p class="sidecar-meta num">' + esc(tiling.meta) + "</p>" +
      (tiling.note
        ? '<p class="sidecar-note">' + esc(tiling.note) + "</p>" : ""));
  }

  function verifyHtml(verify) {
    if (!verify.recorded) {
      return sidecarSection("sidecar-verify", "Verify boxes",
        '<p class="sidecar-note">' + esc(verify.note) + "</p>");
    }
    const rows = verify.rows.map((row) =>
      '<details class="sidecar-row" data-decision="' + esc(row.decision) + '">' +
      '<summary><span class="sidecar-swatch" data-decision="' +
      esc(row.decision) + '"></span>' + esc(row.summary) + "</summary>" +
      '<div class="sidecar-detail"><p class="num">box ' + esc(row.box_text) +
      (row.clipped ? " · clipped to the frame" : "") + "</p>" +
      '<p class="sidecar-reply">' + esc(row.reply_display) + "</p></div></details>"
    ).join("");
    return sidecarSection("sidecar-verify", "Verify boxes",
      (verify.counts
        ? '<p class="sidecar-meta num">' + esc(verify.counts) + "</p>" : "") +
      (verify.note
        ? '<p class="sidecar-note">' + esc(verify.note) + "</p>" : "") +
      rows);
  }

  function wireFilters(frame) {
    const classSelect = document.getElementById("sidecar-class");
    const reasonSelect = document.getElementById("sidecar-reason");
    const clear = document.getElementById("sidecar-clear");
    if (classSelect) {
      classSelect.addEventListener("change", () => {
        sidecarFilters.class = classSelect.value;
        loadSidecars(frame);
      });
    }
    if (reasonSelect) {
      reasonSelect.addEventListener("change", () => {
        sidecarFilters.reason = reasonSelect.value;
        loadSidecars(frame);
      });
    }
    if (clear) {
      clear.addEventListener("click", () => {
        sidecarFilters = { class: "", reason: "" };
        loadSidecars(frame);
      });
    }
  }

  function renderSidecars(view) {
    const panel = document.getElementById("sidecar-panel");
    if (!panel) return;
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
    panel.innerHTML =
      (view.image.note
        ? '<p class="sidecar-note" id="sidecar-image-note">' +
          esc(view.image.note) + "</p>" : "") +
      notesHtml(view.notes) + filtersHtml(view.filters) +
      tilingHtml(view.tiling) + verifyHtml(view.verify);
    wireFilters(view.frame);
  }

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
      renderPipeline();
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
    renderPipeline();
    renderStageOutput();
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
