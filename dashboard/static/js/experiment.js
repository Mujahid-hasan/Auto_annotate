// dashboard/static/js/experiment.js — shared helpers for the experiment pages.
// dashboard/format.py is the one source of truth for display strings: the API
// preformats every value it sends and the pages print those strings unchanged.
// The helpers below exist only for aggregates the browser derives itself
// (min/avg/max, throughput, GPU-hours) and mirror the same rules exactly.
(function () {
  "use strict";
  const { escapeHtml: esc } = window.Dash;
  const DASH = "—";

  // Mirrors format.fmt_pct100: the 0-100 scale with one decimal.
  function fmtPct100(percent) {
    return percent == null || !isFinite(percent) ? DASH : percent.toFixed(1) + "%";
  }

  // Mirrors format.fmt_temp: nearest integer, halves away from zero.
  function fmtTemp(celsius) {
    if (celsius == null || !isFinite(celsius)) return DASH;
    const rounded = celsius < 0
      ? -Math.floor(-celsius + 0.5) : Math.floor(celsius + 0.5);
    return rounded + " °C";
  }

  // Mirrors format.fmt_bytes for a MiB input (the store's unit): 1024-based.
  function fmtMemory(mb) {
    if (mb == null || !isFinite(mb)) return DASH;
    const units = [[1, "B"], [1024, "KB"], [1024 ** 2, "MB"],
      [1024 ** 3, "GB"], [1024 ** 4, "TB"], [1024 ** 5, "PB"]];
    const size = mb * 1024 ** 2;
    let exponent = 0;
    while (exponent < units.length - 1 && size >= units[exponent + 1][0]) exponent += 1;
    while (exponent < units.length - 1 &&
           parseFloat((size / units[exponent][0]).toFixed(1)) >= 1024) exponent += 1;
    return (size / units[exponent][0]).toFixed(1) + " " + units[exponent][1];
  }

  // GPU-hours for the overview card: no API aggregate exists, so this is the
  // one place the pages round a sum themselves.
  // Mirrors format.fmt_duration: HH:MM:SS, seconds truncated, hours widen.
  function fmtDuration(seconds) {
    const total = Math.max(0, Math.floor(seconds));
    const hours = Math.floor(total / 3600);
    const minutes = Math.floor((total % 3600) / 60);
    const secs = total % 60;
    const pad = (v) => String(v).padStart(2, "0");
    return pad(hours) + ":" + pad(minutes) + ":" + pad(secs);
  }

  function fmtHours(seconds) {
    return (seconds / 3600).toFixed(1) + " h";
  }

  // One status vocabulary for every experiment page: the run store's status
  // decides the chip tone (running is in flight, failed is down, never green).
  function statusState(status) {
    return { running: "flight", done: "up", failed: "down" }[status] || "verdict";
  }

  function chip(word, state) {
    return '<span class="chip" data-state="' + esc(state) + '">' +
      '<span class="shape" aria-hidden="true">' + esc(chipShape(state)) + "</span>" +
      esc(word) + "</span>";
  }

  function chipShape(state) {
    if (state === "down" || state === "error") return "✕";
    if (state === "flight" || state === "running" || state === "warning") return "▲";
    if (state === "verdict") return "□";
    return "●";
  }

  // Map a series onto an SVG plot box; values keep their own units.
  function plot(values, options) {
    const opts = options || {};
    const width = opts.width || 300;
    const height = opts.height || 80;
    const clean = values.filter((value) => value != null && isFinite(value));
    if (!clean.length) return "";
    const min = opts.min == null ? Math.min.apply(null, clean) : opts.min;
    const max = opts.max == null ? Math.max.apply(null, clean) : opts.max;
    const span = (max - min) || 1;
    return values.map((value, index) => {
      if (value == null || !isFinite(value)) return null;
      const x = values.length < 2 ? width / 2 : (index / (values.length - 1)) * width;
      const y = height - ((value - min) / span) * height;
      return x.toFixed(1) + "," + y.toFixed(1);
    }).filter(Boolean).join(" ");
  }

  function mean(values) {
    const clean = values.filter((value) => value != null && isFinite(value));
    return clean.length ? clean.reduce((sum, value) => sum + value, 0) / clean.length : null;
  }

  // The last segment of a run id ("20261211T120835Z__A5__pilot__f49a5a" ->
  // "f49a5a"): the part that distinguishes two runs of one experiment.
  function shortRunId(runId) {
    const parts = String(runId || "").split("__");
    return parts.length > 1 ? parts[parts.length - 1] : String(runId || "");
  }

  function escAll(value) {
    return value == null ? "" : esc(value);
  }

  // One stage card, shared by the experiment list's expanded row and the run
  // page. Every string is server-built (dashboard/experiment_view.py); this
  // maps it to elements and draws the tile preview from the recorded windows.
  // The description and the recorded numbers are labelled separately so a
  // documented sentence is never mistaken for this stage's result.
  function stageCardHtml(stage) {
    const preview = stage.preview || {};
    let previewHtml = "";
    if (preview.kind === "tiles" && preview.windows && preview.windows.length) {
      const size = preview.image_size || [1, 1];
      previewHtml = '<svg class="stage-tile-preview" viewBox="0 0 ' +
        escAll(size[0]) + " " + escAll(size[1]) +
        '" preserveAspectRatio="xMidYMid meet" role="img" aria-label="' +
        escAll("Recorded tile plan: " + preview.windows.length + " windows") + '">' +
        preview.windows.map((window) =>
          '<rect x="' + window[0] + '" y="' + window[1] + '" width="' +
          window[2] + '" height="' + window[3] + '"></rect>').join("") + "</svg>";
    } else if (preview.kind === "counts" && (preview.items || []).length) {
      previewHtml = '<div class="stage-counts">' + preview.items.map((item) =>
        '<span class="stage-count"><b class="num">' + escAll(item.value) +
        "</b> " + escAll(item.label) + "</span>").join("") + "</div>";
    }
    const definition = stage.definition;
    let definitionHtml = "";
    if (definition) {
      definitionHtml = '<details class="stage-definition"' +
        (definition.classes ? ' id="checker-definitions"' : "") + ">" +
        "<summary>" + escAll(definition.title || "Definition") +
        (definition.source ? ' <span class="muted">(' +
          escAll(definition.source) + ")</span>" : "") + "</summary>" +
        (definition.text ? "<p>" + escAll(definition.text) + "</p>" : "") +
        (definition.classes || []).map((entry) =>
          '<section class="stage-definition-class" id="definition-' +
          escAll(entry.class) + '"><h5>' + escAll(entry.label) +
          ' <span class="muted">(' + escAll(entry.class) + ")</span></h5>" +
          '<p class="muted">' + escAll(entry.file) + "</p>" +
          (entry.lines || []).map((line) =>
            "<p>" + escAll(line) + "</p>").join("") +
          (entry.sharpened
            ? "<details><summary>Full discriminator text</summary><pre>" +
              escAll(entry.sharpened) + "</pre></details>" : "") +
          (entry.note ? '<p class="muted">' + escAll(entry.note) + "</p>" : "") +
          "</section>").join("") + "</details>";
    }
    const settings = stage.settings || [];
    return '<article class="stage-card" data-stage="' + escAll(stage.name) +
      '" data-state="' + escAll(stage.state) + '">' +
      '<header class="stage-head"><h4>' + escAll(stage.title) + "</h4>" +
      '<span class="stage-state" data-state="' + escAll(stage.state) + '">' +
      escAll(stage.state) + "</span></header>" +
      '<h5 class="stage-block-title">What it does</h5>' +
      '<p class="stage-what">' + escAll(stage.what) + "</p>" +
      '<div class="stage-result" data-recorded="' +
      (settings.length ? "true" : "false") + '">' +
      '<h5 class="stage-block-title">Recorded result</h5>' +
      (settings.length
        ? '<ul class="stage-settings">' + settings.map((setting) =>
          "<li>" + escAll(setting) + "</li>").join("") + "</ul>"
        : '<p class="muted stage-none">No output was recorded for this stage.</p>') +
      previewHtml + "</div>" + definitionHtml + "</article>";
  }

  function stageCardsHtml(stages, missingText, missing) {
    if (!stages || !stages.length) {
      return '<p class="empty-state" id="stage-empty">No stage was recorded ' +
        "for this run.</p>";
    }
    return '<div class="stage-cards">' + stages.map(stageCardHtml).join("") +
      "</div>" + ((missing || []).length
        ? '<ul class="stage-missing-list" id="stage-missing">' + missing.map((row) =>
          '<li class="stage-missing-chip" data-state="not recorded">' +
          escAll(row.title) + " · not recorded</li>").join("") + "</ul>"
        : "") + (missingText
        ? '<p class="muted stage-missing" id="stage-missing-text">' +
          esc(missingText) + "</p>" : "");
  }

  // The one frame-viewer legend: colour is the outcome, line style is the
  // source/decision. Counts live on the toggles, not here.
  function matchLegendHtml(legend) {
    if (!legend) return "";
    return '<ul class="exp-legend match-legend" id="match-legend">' +
      (legend.items || []).map((item) =>
        '<li><span class="legend-style" data-style="' + escAll(item.style) +
        '"></span>' + escAll(item.label) + "</li>").join("") + "</ul>";
  }

  window.Experiment = {
    DASH, fmtPct100, fmtTemp, fmtMemory, fmtDuration, fmtHours, statusState,
    chip, plot, mean, shortRunId, stageCardsHtml, matchLegendHtml,
  };
})();
