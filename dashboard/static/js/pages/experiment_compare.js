// dashboard/static/js/pages/experiment_compare.js - Compare arms (S8).
// Every metric printed here is an API display string (row.display); the page
// only lays them out, renders the columns that have a real value and decides
// dominance for the Pareto point colours.
(function () {
  "use strict";
  const { escapeHtml: esc, getJson } = window.Dash;
  const panel = document.getElementById("experiment-compare-panel");
  const COMPARE_PATH = "/api/experiment/compare";

  let rows = [];

  function label(row) {
    // The API numbers repeated runs of one arm (A4 v2); a single run keeps
    // the bare arm name. Same label in the table, the bars and the chart.
    return row.label || row.arm;
  }

  function barBadge(bar) {
    return '<span class="bar-badge" data-pass="' + (bar.pass ? "true" : "false") +
      '" title="' + esc(bar.explainer || "") + '">' +
      esc(bar.label || bar.id || bar.name) + ": " + esc(bar.text) + "</span>";
  }

  function badgeCell(row) {
    // "2/4 pass" keeps the row short; the individual checks stay one click away
    // (design 3.3.3 allows the summary, the budget needs it).
    const bars = row.display.bars || [];
    if (!bars.length) return '<span class="muted">no checks</span>';
    const passed = bars.filter((bar) => bar.pass).length;
    return '<details class="exp-badges-details"><summary>' + passed + "/" +
      bars.length + ' pass</summary><div class="exp-badges">' +
      bars.map(barBadge).join("") + "</div></details>";
  }

  function qualityLegend() {
    // One entry per bar id, taken from the first scored row that carries it.
    const seen = {};
    rows.forEach((row) => {
      (row.display.bars || []).forEach((bar) => {
        if (!seen[bar.id]) seen[bar.id] = bar;
      });
    });
    return Object.keys(seen).sort().map((id) => seen[id]).map((bar) =>
      "<li><b>" + esc(bar.label) + "</b> - " + esc(bar.explainer) + "</li>"
    ).join("");
  }

  function paretoFigure() {
    // The Pareto front is sealed runs only (design 7.2: y = sealed micro-F1);
    // pilot rows stay in the tables below. A 0.0 GPU-s/frame was never
    // measured, so it is not a point (design 3.4: no unmeasured value printed).
    const sealed = rows.filter((row) => row.split === "sealed");
    const points = sealed.filter((row) => row.micro_f1 != null && row.cost &&
      typeof row.cost.gpu_s_per_frame === "number" &&
      row.cost.gpu_s_per_frame > 0)
      .map((row) => ({ arm: label(row), cost: row.cost.gpu_s_per_frame,
        f1: row.micro_f1, costText: row.display.gpu_s_per_frame,
        f1Text: row.display.micro_f1 }));
    if (!points.length) return "";
    const width = 440;
    const height = 240;
    const pad = { l: 50, r: 26, t: 16, b: 30 };
    const plotW = width - pad.l - pad.r;
    const plotH = height - pad.t - pad.b;
    const maxCost = Math.max.apply(null, points.map((point) => point.cost)) || 1;
    const x = (cost) => (cost / (maxCost * 1.1)) * plotW;
    const y = (f1) => plotH - Math.max(0, Math.min(1, f1)) * plotH;
    const dominated = (point) => points.some((other) =>
      other !== point && other.cost <= point.cost && other.f1 >= point.f1 &&
      (other.cost < point.cost || other.f1 > point.f1));
    const rightLabel = points.slice().sort((a, b) => b.cost - a.cost)[0].costText;
    return '<figure class="exp-chart" id="pareto-chart"><figcaption>' +
      '<b>Cost vs quality (Pareto)</b> <span class="muted">sealed runs · ' +
      "x GPU-s/frame · y micro-F1</span></figcaption>" +
      '<svg viewBox="0 0 ' + width + " " + height + '" role="img" ' +
      'aria-label="Pareto: GPU seconds per frame against micro F1">' +
      [0, 0.5, 1].map((fraction) =>
        '<line class="chart-grid" x1="' + pad.l + '" y1="' + (pad.t + plotH * fraction) +
        '" x2="' + (pad.l + plotW) + '" y2="' + (pad.t + plotH * fraction) + '"></line>'
      ).join("") +
      '<text class="chart-axis" x="2" y="' + (pad.t + 4) + '">100%</text>' +
      '<text class="chart-axis" x="2" y="' + (pad.t + plotH / 2 + 4) + '">50%</text>' +
      '<text class="chart-axis" x="2" y="' + (pad.t + plotH) + '">0%</text>' +
      '<text class="chart-axis" x="' + (pad.l + plotW - 40) + '" y="' + (height - 6) +
      '">' + esc(rightLabel) + "</text>" +
      '<text class="chart-axis" x="' + pad.l + '" y="' + (height - 6) + '">0</text>' +
      '<text class="chart-axis" x="2" y="' + (pad.t - 4) + '">F1</text>' +
      '<text class="chart-axis" x="' + (pad.l + plotW - 66) + '" y="' +
      (pad.t - 4) + '">GPU-s/frame</text>' +
      points.map((point) => {
        const px = pad.l + x(point.cost);
        const py = pad.t + y(point.f1);
        return '<g class="pareto-point" data-arm="' + esc(point.arm) + '" ' +
          'data-dominated="' + (dominated(point) ? "true" : "false") + '">' +
          '<circle cx="' + px.toFixed(1) + '" cy="' + py.toFixed(1) + '" r="5"></circle>' +
          '<text class="pareto-label" x="' + (px + 8).toFixed(1) + '" y="' +
          (py - 6).toFixed(1) + '">' + esc(point.arm) + "</text>" +
          '<text class="chart-axis" x="' + (px + 8).toFixed(1) + '" y="' +
          (py + 6).toFixed(1) + '">' + esc(point.f1Text) + " · " +
          esc(point.costText) + "</text></g>";
      }).join("") + "</svg></figure>";
  }

  function paretoNote() {
    // One sentence instead of an empty chart frame.
    const sealed = rows.filter((row) => row.split === "sealed");
    if (sealed.length) {
      const noCost = sealed.every((row) => !row.cost ||
        !(row.cost.gpu_s_per_frame > 0));
      return noCost ? "No sealed run has a recorded cost yet."
        : "No sealed run has a micro-F1 yet.";
    }
    if (!rows.length) return "No scored run yet.";
    return "No sealed run is scored yet; " + rows.length + " run" +
      (rows.length === 1 ? " is" : "s are") + " in the tables below.";
  }

  function recallChart() {
    const bars = [];
    rows.forEach((row) => {
      Object.keys(row.display.per_class || {}).forEach((name) => {
        const cell = row.display.per_class[name];
        bars.push('<div class="bar-row recall-row" data-arm="' + esc(row.arm) +
          '" data-class="' + esc(name) + '"><span class="recall-label">' +
          esc(label(row)) + " · " + esc(name) + "</span>" +
          '<div class="bar-track"><div class="bar-fill" style="width:' +
          esc(cell.recall_fill) + '"></div></div>' +
          '<span class="bar-value num">' + esc(cell.recall) + "</span></div>");
      });
    });
    return bars.join("");
  }

  // The arm table's optional columns, in display.columns order; Arm and the
  // quality-check badges are always there.
  const COLUMNS = [
    { id: "split", head: "Split", cell: (row) => esc(row.split) },
    { id: "micro_f1", head: "Micro F1 (95% CI)", num: true,
      cell: (row) => esc(row.display.micro_f1) + ' <span class="muted">' +
        esc(row.display.micro_f1_ci) + "</span>" },
    { id: "mean_iou", head: "mIoU", num: true,
      cell: (row) => esc(row.display.mean_iou) },
    { id: "tightness", head: "Tightness", num: true,
      cell: (row) => esc(row.display.tightness_in_range) + ' <span class="muted">' +
        esc(row.display.tightness_median) + "</span>" },
    { id: "gpu_s_per_frame", head: "GPU-s/frame", num: true,
      cell: (row) => esc(row.display.gpu_s_per_frame) },
    { id: "wall_s_per_frame", head: "Wall s/frame", num: true,
      cell: (row) => esc(row.display.wall_s_per_frame) },
    { id: "peak_vram", head: "Peak VRAM", num: true,
      cell: (row) => esc(row.display.peak_vram) },
    { id: "usd_per_1k_frames", head: "$/1k frames", num: true,
      cell: (row) => esc(row.display.usd_per_1k_frames) },
  ];

  function compareTable() {
    const shown = COLUMNS.filter((column) =>
      (rows[0].display.columns || []).indexOf(column.id) !== -1);
    const head = "<th>Arm</th>" + shown.map((column) =>
      "<th>" + esc(column.head) + "</th>").join("") + "<th>Quality checks</th>";
    const body = rows.map((row) =>
      '<tr data-arm="' + esc(row.arm) + '" data-run="' + esc(row.run_id) + '">' +
      '<td><a class="exp-link" href="/experiment/run?run=' +
      encodeURIComponent(row.run_id) + '">' + esc(label(row)) + "</a></td>" +
      shown.map((column) => '<td' + (column.num ? ' class="num"' : "") + ">" +
        column.cell(row) + "</td>").join("") +
      "<td>" + badgeCell(row) + "</td></tr>").join("");
    return '<div class="compare-table-wrap"><table class="data" id="compare-table"><thead><tr>' +
      head + "</tr></thead><tbody>" + body + "</tbody></table></div>";
  }

  function perClassSection() {
    // Detail behind the bars: folded, because the arm table is the comparison
    // and the row count in the summary is the fact that it is all still here.
    const body = [];
    rows.forEach((row) => {
      Object.keys(row.display.per_class || {}).forEach((name) => {
        const cell = row.display.per_class[name];
        body.push('<tr data-arm="' + esc(row.arm) + '" data-class="' + esc(name) + '">' +
          "<td>" + esc(label(row)) + "</td><td>" + esc(name) + "</td>" +
          '<td class="num">' + esc(cell.precision) + "</td>" +
          '<td class="num">' + esc(cell.recall) + "</td>" +
          '<td class="num">' + esc(cell.f1) + "</td></tr>");
      });
    });
    if (!body.length) return "";
    return '<section class="exp-section" id="per-class"><details>' +
      '<summary class="exp-section-head">Per class (' + body.length +
      ' rows)</summary><div class="compare-table-wrap">' +
      '<table class="data" id="per-class-table"><thead><tr><th>Arm</th>' +
      "<th>Class</th><th>Precision</th><th>Recall</th><th>F1</th></tr></thead><tbody>" +
      body.join("") + "</tbody></table></div></details></section>";
  }

  function paint() {
    panel.classList.remove("pending");
    const lede = '<p class="lede">One row per scored run. Up and to the left ' +
      "is better: lower cost, higher F1.</p>";
    if (!rows.length) {
      panel.innerHTML = lede + '<p class="muted" id="compare-empty">' +
        "No scored run yet.</p>";
      return;
    }
    const pareto = paretoFigure();
    const recall = recallChart();
    const legend = qualityLegend();
    const classes = perClassSection();
    panel.innerHTML = lede +
      (pareto ? "" : '<p class="muted" id="pareto-empty">' + esc(paretoNote()) + "</p>") +
      ((pareto || recall)
        ? '<div class="exp-charts exp-charts-wide">' + pareto +
          (recall ? '<figure class="exp-chart" id="recall-chart"><figcaption>' +
            "<b>Per-class recall</b></figcaption><div>" + recall + "</div></figure>" : "") +
          "</div>"
        : "") +
      (legend ? '<section class="exp-section" id="quality-checks"><h3>What the ' +
        "quality checks mean</h3><ul class=\"exp-quality-list\">" + legend +
        "</ul></section>" : "") +
      '<section class="exp-section"><h3>Arm metrics</h3>' + compareTable() +
      "</section>" + classes;
  }

  getJson(COMPARE_PATH).then((payload) => {
    rows = Array.isArray(payload) ? payload : [];
    paint();
  }).catch((error) => {
    // Never leave "Loading comparison…" behind a rendering exception.
    panel.classList.remove("pending");
    panel.innerHTML = '<p class="empty-state" id="compare-error">' +
      "Comparison could not be rendered: " +
      esc(error && error.message ? error.message : error) + "</p>";
  });
})();
