// dashboard/static/js/pages/experiment_run.js — P2: one run, live.
// Data: GET /api/experiment/runs/{id} for the header/summary/preview inputs,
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
  let detail = null;
  let stats = [];
  let events = [];
  let lastSeq = -1;
  let lastEventSeq = -1;
  let source = null;
  let pollTimer = null;
  let liveTimer = null;
  let level = "";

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
      '<div class="exp-header-stats" id="run-header-stats"></div></div>' +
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
      Ex.chip(detail.status, detail.status === "running" ? "flight" : "up");
    document.getElementById("run-header-stats").innerHTML = [
      ["started", display.started_at],
      ["elapsed", display.elapsed],
      ["ETA", display.eta],
      ["frames", display.frames],
      ["stage", currentStage()],
      ["config", display.config_sha],
      ["git", display.git_sha],
    ].map(([label, value]) =>
      '<div class="job-stat"><span class="k">' + esc(label) + "</span>" +
      '<span class="v num">' + esc(value == null ? DASH : value) + "</span></div>"
    ).join("") + '<a class="exp-link" href="/experiment">← All runs</a>';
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

  function renderProbe(hardware) {
    if (!hardware) return;
    if (!stats.length) renderGpuCard(hardware.gpu);
    setText("ram-value", hardware.ram ? hardware.ram.text : DASH);
    setWidth("ram-fill", hardware.ram ? hardware.ram.fill : "0.0%");
    setText("cpu-value", hardware.cpu ? hardware.cpu.text : DASH);
    setWidth("cpu-fill", hardware.cpu ? hardware.cpu.fill : "0.0%");
    setText("disk-value", hardware.disk ? hardware.disk.free + " free" : DASH);
    setText("disk-detail", hardware.disk ? hardware.disk.text + " used" : "");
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

  function renderPipeline() {
    const host = document.getElementById("stage-pipeline");
    if (!host) return;
    const finished = detail && detail.status !== "running";
    const stageMs = {};
    ((detail.display && detail.display.summary && detail.display.summary.stages) || [])
      .forEach((row) => { stageMs[row.stage] = row; });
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
      const timing = stageMs[name]
        ? '<span class="stage-ms num">' + esc(stageMs[name].per_frame) + "</span>"
        : "";
      return '<div class="stage-chip" data-stage="' + esc(name) +
        '" data-state="' + esc(state) + '"><span class="shape" aria-hidden="true">' +
        esc(state === "running" ? "▲" : state === "done" ? "●"
          : state === "skipped" ? "□" : "○") +
        '</span><span class="stage-name">' + esc(name) + "</span>" +
        '<span class="stage-state">' + esc(state) + "</span>" + timing + "</div>";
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

  function renderCharts() {
    if (!stats.length) return;
    const width = 420;
    const height = 150;
    const pad = { l: 52, r: 58, t: 14, b: 20 };
    const plotW = width - pad.l - pad.r;
    const plotH = height - pad.t - pad.b;
    const util = stats.map((row) => num(row.gpu && row.gpu.util_pct));
    const vram = stats.map((row) => num(row.gpu && row.gpu.mem_used_mb));
    const total = num(stats[stats.length - 1].gpu &&
      stats[stats.length - 1].gpu.mem_total_mb) ||
      num(detail.last_stats && detail.last_stats.gpu &&
        detail.last_stats.gpu.mem_total_mb) || 1;
    const temp = stats.map((row) => num(row.gpu && row.gpu.temp_c));
    const throughput = throughputSeries();
    const vramTotal = detail.display && detail.display.hardware.gpu
      ? detail.display.hardware.gpu.vram_total : DASH;

    chartFrame("chart-gpu", width, height, gridLines(pad, plotW, plotH) +
      '<text class="chart-axis" x="1" y="' + (pad.t + 4) + '">100%</text>' +
      '<text class="chart-axis" x="1" y="' + (pad.t + plotH / 2 + 4) + '">50%</text>' +
      '<text class="chart-axis" x="1" y="' + (pad.t + plotH) + '">0%</text>' +
      '<text class="chart-axis" x="' + (width - pad.r + 3) + '" y="' + (pad.t + 4) + '">' +
      esc(vramTotal) + "</text>" +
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

  // --- Stage output panel ----------------------------------------------------

  function renderStageOutput() {
    const host = document.getElementById("stage-output-body");
    if (!host) return;
    const frames = detail.run && Array.isArray(detail.run.frames)
      ? detail.run.frames : [];
    const selected = frames[0];
    const preview = selected
      ? '<figure class="exp-preview"><img id="preview-image" alt="' +
        esc("Preview of " + selected) + '" src="' + base + "/preview/" +
        encodeURIComponent(selected) + '"><figcaption class="muted">' +
        esc(selected) + " · solid = predicted, dashed = gold</figcaption></figure>"
      : '<p class="muted">this run has no manifest frames</p>';
    const summary = detail.display && detail.display.summary;
    const counts = summary && summary.per_class && summary.per_class.length
      ? '<table class="data" id="class-counts"><thead><tr><th>Class</th>' +
        "<th>Candidates</th><th>Accepted</th></tr></thead><tbody>" +
        summary.per_class.map((row) =>
          "<tr><td>" + esc(row.class) + "</td><td>" + esc(row.candidates) +
          "</td><td>" + esc(row.accepted) + "</td></tr>").join("") +
        "</tbody></table>"
      : '<p class="muted">no per-class counts in this run yet</p>';
    host.innerHTML = preview + counts;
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

  function applyStats(row, display) {
    const seq = typeof row.seq === "number" ? row.seq : null;
    if (seq != null) {
      if (seq <= lastSeq) return; // a reconnect replays: never double-count
      lastSeq = seq;
    }
    stats.push(row);
    if (display && display.gpu) renderGpuCard(display.gpu);
    renderPipeline();
    renderCharts();
    renderCardRanges();
    renderSparks();
  }

  function applyEvent(row) {
    const seq = typeof row.seq === "number" ? row.seq : null;
    if (seq != null) {
      if (seq <= lastEventSeq) return; // same replay rule as stats
      lastEventSeq = seq;
    }
    events.push(row);
    renderLog();
  }

  function connect() {
    if (source || pollTimer) return;
    source = new EventSource(base + "/stream");
    source.onmessage = (event) => {
      let payload;
      try { payload = JSON.parse(event.data); } catch (e) { return; }
      if (payload.type === "stats") applyStats(payload.row, payload.display);
      else if (payload.type === "event") applyEvent(payload.row);
      else if (payload.type === "done" && source) {
        source.close();
        source = null;
      }
    };
    source.onerror = () => {
      // The server ends the stream after done; EventSource would reconnect
      // and replay. Fall back to polling only while the run is unfinished.
      if (source) { source.close(); source = null; }
      startPolling();
    };
  }

  function startPolling() {
    if (pollTimer || (detail && detail.status !== "running")) return;
    pollTimer = window.setInterval(() => {
      getJson(base + "/stats?since=" + lastSeq).then((rows) => {
        (rows || []).forEach((row) => applyStats(row));
      });
      getJson(base + "/events?since=" + lastEventSeq).then((rows) => {
        (rows || []).forEach(applyEvent);
      });
      getJson(base).then((next) => {
        if (next) { detail = next; renderHeader(); }
      });
    }, 1000);
  }

  function refreshLive() {
    getJson("/api/system/live").then((payload) => {
      if (payload && payload.display) renderProbe(payload.display);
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
      detail = payload;
      renderHeader();
      renderProbe(payload.display && payload.display.hardware);
      renderPipeline();
      renderStageOutput();
      renderLog();
      connect();
    });
  }

  load();
  refreshLive();
  liveTimer = window.setInterval(refreshLive, 2000);
  window.addEventListener("beforeunload", () => {
    if (source) source.close();
    if (pollTimer) window.clearInterval(pollTimer);
    if (liveTimer) window.clearInterval(liveTimer);
  });
})();
