// dashboard/static/js/pages/experiment_run_header.js - the run page's header,
// its live machine section and its Run totals. Registered on
// window.ExperimentRun by experiment_run.js; every display string is built by
// the API (dashboard/experiment_api.py) and printed unchanged here.
(function () {
  "use strict";
  const ER = window.ExperimentRun;
  const S = ER.state;
  const { num, setText, setWidth } = ER.util;
  const { escapeHtml: esc } = window.Dash;
  const Ex = window.Experiment;
  const DASH = Ex.DASH;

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

  // --- Mounts ----------------------------------------------------------------

  function mountHeader() {
    return '<div class="exp-header" id="run-header"><div class="exp-title">' +
      '<h2 id="run-title">' + esc(ER.runId) + "</h2>" +
      '<div class="exp-tags" id="run-tags"></div></div>' +
      '<div class="exp-header-stats" id="run-header-stats"></div>' +
      '<div class="exp-progress"><div class="bar-track">' +
      '<div class="bar-fill" id="run-progress-fill"></div></div>' +
      '<span class="muted num" id="run-progress-text"></span></div>' +
      '<div class="exp-last-sample muted num" id="last-sample"></div></div>';
  }

  function mountTotals() {
    return '<section class="exp-section" id="metrics"><h3>Metrics and charts</h3>' +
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
      "</div><div id=\"metrics-tables\"></div></section>";
  }

  // --- Header ----------------------------------------------------------------

  function currentStage() {
    const last = S.stats.length ? S.stats[S.stats.length - 1] : null;
    return (last && last.stage) || (S.detail.display && S.detail.display.stage) || DASH;
  }

  function renderHeader() {
    const display = S.detail.display || {};
    const counts = display.score_counts || {};
    document.getElementById("run-tags").innerHTML =
      Ex.chip("arm " + (S.detail.arm || DASH), "verdict") +
      Ex.chip(S.detail.split || DASH, "verdict") +
      Ex.chip(S.detail.status, Ex.statusState(S.detail.status));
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
    if (rawGpu !== undefined) S.liveGpu = rawGpu;
    S.liveGpuDisplay = hardware.gpu;
    // The probe only draws the GPU card while it owns it (polling mode); a
    // streamed stats display is the better source and keeps ownership.
    if (S.gpuOwner === "probe") renderGpuCard(hardware.gpu);
    setText("ram-value", hardware.ram ? hardware.ram.text : DASH);
    setWidth("ram-fill", hardware.ram ? hardware.ram.fill : "0.0%");
    setText("cpu-value", hardware.cpu ? hardware.cpu.text : DASH);
    setWidth("cpu-fill", hardware.cpu ? hardware.cpu.fill : "0.0%");
    renderCardRanges();
  }

  function renderLastSample(display) {
    setText("last-sample", "sample " + ER.util.clock(display.ts) +
      " · stage " + display.stage + " · frame " + display.frame +
      " · CPU " + display.cpu + " · RAM " + display.ram +
      " · elapsed " + display.elapsed + " · ETA " + display.eta);
  }

  function seriesFor(field, windowSeconds) {
    // The cards' min/avg/max cover the whole run; the sparkline only the last
    // 60 s, so the window filters rows before mapping.
    const lastTime = S.stats.length
      ? secondsSinceStart(S.stats[S.stats.length - 1]) : 0;
    return S.stats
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
    const last = S.stats.length ? S.stats[S.stats.length - 1] : null;
    const lastTotal = last && last.gpu ? num(last.gpu.mem_total_mb) : null;
    if (lastTotal != null && S.lastStatsDisplay && S.lastStatsDisplay.gpu) {
      return { total: lastTotal, label: S.lastStatsDisplay.gpu.vram_total };
    }
    if (S.liveGpu && num(S.liveGpu.mem_total_mb) != null && S.liveGpuDisplay) {
      return { total: num(S.liveGpu.mem_total_mb), label: S.liveGpuDisplay.vram_total };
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
    const util = S.stats.map((row) => num(row.gpu && row.gpu.util_pct));
    const vram = S.stats.map((row) => num(row.gpu && row.gpu.mem_used_mb));
    const temp = S.stats.map((row) => num(row.gpu && row.gpu.temp_c));
    const throughput = throughputSeries();
    const hasGpu = util.some((value) => value != null) ||
      vram.some((value) => value != null);
    showChart("chart-gpu", hasGpu);
    showChart("chart-temp", temp.some((value) => value != null));
    showChart("chart-throughput", throughput.length >= 2);
    if (!S.stats.length) return;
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
    for (let index = 1; index < S.stats.length; index += 1) {
      const dt = secondsSinceStart(S.stats[index]) - secondsSinceStart(S.stats[index - 1]);
      const frames = (S.stats[index].frame_idx || 0) - (S.stats[index - 1].frame_idx || 0);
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
    const summary = S.detail.display && S.detail.display.summary;
    const totals = summary
      ? '<p class="exp-totals muted">GPU time ' + esc(summary.gpu_time) +
        " · wall " + esc(summary.wall_time) + " · peak VRAM " +
        esc(summary.peak_vram) + "</p>"
      : "";
    host.innerHTML = totals + classCountsTable(summary);
  }

  ER.header = {
    mountHeader, mountTotals, currentStage, renderHeader, renderGpuCard,
    renderProbe, renderLastSample, renderCardRanges, renderSparks,
    renderCharts, renderMetricsTables, hwCard, chartFigure,
  };
})();
