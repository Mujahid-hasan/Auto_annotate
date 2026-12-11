// dashboard/static/js/pages/experiment_compare.js — P3: arms side by side.
// Every metric printed here is an API display string (row.display); the page
// only lays them out and decides dominance for the Pareto point colours.
(function () {
  "use strict";
  const { escapeHtml: esc, getJson } = window.Dash;
  const Ex = window.Experiment;
  const panel = document.getElementById("experiment-compare-panel");
  const DASH = Ex.DASH;
  const COMPARE_PATH = "/api/experiment/compare";

  let rows = [];

  function barBadge(bar) {
    return '<span class="bar-badge" data-pass="' + (bar.pass ? "true" : "false") +
      '" title="' + esc(bar.explainer || "") + '">' +
      esc(bar.label || bar.id || bar.name) + ": " + esc(bar.text) + "</span>";
  }

  function qualityLegend() {
    // One entry per bar id, taken from the first scored row that carries it.
    const seen = {};
    rows.forEach((row) => {
      (row.display.bars || []).forEach((bar) => {
        if (!seen[bar.id]) seen[bar.id] = bar;
      });
    });
    const entries = Object.keys(seen).sort().map((id) => seen[id]);
    if (!entries.length) {
      return '<p class="muted">No scored runs yet, so no quality checks are ' +
        "shown.</p>";
    }
    return '<ul class="exp-quality-list">' + entries.map((bar) =>
      "<li><b>" + esc(bar.label) + "</b> - " + esc(bar.explainer) + "</li>"
    ).join("") + "</ul>";
  }

  function armLabel(row, pool) {
    // Two runs of one arm must be distinguishable, or dominance between them
    // would look like an arm being dominated by itself.
    const sameArm = pool.filter((entry) => entry.arm === row.arm).length;
    return sameArm > 1 ? row.arm + " · " + row.run_id.slice(-6) : row.arm;
  }

  function paretoSvg() {
    // The Pareto front is sealed runs only (plan 7.2: y = sealed micro-F1);
    // pilot rows stay in the tables below and are named in the note.
    const sealed = rows.filter((row) => row.split === "sealed");
    const excluded = rows.length - sealed.length;
    const points = sealed.filter((row) => row.micro_f1 != null &&
      row.cost && typeof row.cost.gpu_s_per_frame === "number")
      .map((row) => ({ arm: armLabel(row, sealed), run: row.run_id,
        cost: row.cost.gpu_s_per_frame, f1: row.micro_f1,
        costText: row.display.gpu_s_per_frame,
        f1Text: row.display.micro_f1 }));
    if (!points.length) {
      return '<p class="muted">no sealed runs scored yet</p>' +
        (excluded ? '<p class="muted chart-note">' + excluded +
          " pilot run(s) are in the tables below.</p>" : "");
    }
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
    return '<svg viewBox="0 0 ' + width + " " + height + '" role="img" ' +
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
      }).join("") + "</svg>" +
      (excluded ? '<p class="muted chart-note">' + excluded +
        " pilot run(s) excluded: the Pareto front is sealed runs only.</p>" : "");
  }

  function recallChart() {
    const bars = [];
    rows.forEach((row) => {
      Object.keys(row.display.per_class || {}).forEach((name) => {
        const cell = row.display.per_class[name];
        bars.push('<div class="bar-row recall-row" data-arm="' + esc(row.arm) +
          '" data-class="' + esc(name) + '"><span class="recall-label">' +
          esc(row.arm) + " · " + esc(name) + "</span>" +
          '<div class="bar-track"><div class="bar-fill" style="width:' +
          esc(cell.recall_fill) + '"></div></div>' +
          '<span class="bar-value num">' + esc(cell.recall) + "</span></div>");
      });
    });
    return bars.length ? bars.join("")
      : '<p class="muted">no per-class results yet</p>';
  }

  function compareTable() {
    const body = rows.map((row) => {
      const d = row.display;
      return '<tr data-arm="' + esc(row.arm) + '" data-run="' + esc(row.run_id) + '">' +
        "<td><b>" + esc(row.arm) + '</b> <a class="exp-link" href="/experiment/run?run=' +
        encodeURIComponent(row.run_id) + '">run</a></td>' +
        "<td>" + esc(row.split) + "</td>" +
        '<td class="num">' + esc(d.micro_f1) + ' <span class="muted">' +
        esc(d.micro_f1_ci) + "</span></td>" +
        '<td class="num">' + esc(d.mean_iou) + "</td>" +
        '<td class="num">' + esc(d.tightness_in_range) + ' <span class="muted">' +
        esc(d.tightness_median) + "</span></td>" +
        '<td class="num">' + esc(d.gpu_s_per_frame) + "</td>" +
        '<td class="num">' + esc(d.wall_s_per_frame) + "</td>" +
        '<td class="num">' + esc(d.peak_vram) + "</td>" +
        '<td class="num">' + esc(d.usd_per_1k_frames) + "</td>" +
        '<td class="exp-badges">' + d.bars.map(barBadge).join("") + "</td></tr>";
    }).join("");
    return '<table class="data" id="compare-table"><thead><tr><th>Arm</th>' +
      "<th>Split</th><th>Micro F1 (95% CI)</th><th>mIoU</th><th>Tightness</th>" +
      "<th>GPU-s/frame</th><th>Wall s/frame</th><th>Peak VRAM</th>" +
      "<th>$/1k frames</th><th>Quality checks</th></tr></thead><tbody>" +
      (body || '<tr><td colspan="10" class="muted">No scored runs yet.</td></tr>') +
      "</tbody></table>";
  }

  function perClassTable() {
    const body = [];
    rows.forEach((row) => {
      Object.keys(row.display.per_class || {}).forEach((name) => {
        const cell = row.display.per_class[name];
        body.push('<tr data-arm="' + esc(row.arm) + '" data-class="' + esc(name) + '">' +
          "<td>" + esc(row.arm) + "</td><td>" + esc(name) + "</td>" +
          '<td class="num">' + esc(cell.precision) + "</td>" +
          '<td class="num">' + esc(cell.recall) + "</td>" +
          '<td class="num">' + esc(cell.f1) + "</td></tr>");
      });
    });
    return '<table class="data" id="per-class-table"><thead><tr><th>Arm</th>' +
      "<th>Class</th><th>Precision</th><th>Recall</th><th>F1</th></tr></thead><tbody>" +
      (body.join("") || '<tr><td colspan="5" class="muted">No per-class results yet.</td></tr>') +
      "</tbody></table>";
  }

  function paint() {
    panel.classList.remove("pending");
    panel.innerHTML =
      '<p class="lede">One row per scored run, so two arms can be read side by ' +
      "side. The cost-vs-quality chart (Pareto) puts cheap and good up and to " +
      "the left; a grey point is beaten by a cheaper, better arm.</p>" +
      '<div class="exp-charts exp-charts-wide">' +
      '<figure class="exp-chart" id="pareto-chart"><figcaption><b>Cost vs quality ' +
      '(Pareto)</b> <span class="muted">sealed runs · x = GPU-s/frame · ' +
      "y = micro-F1</span></figcaption>" +
      '<div id="pareto-body">' + paretoSvg() + "</div></figure>" +
      '<figure class="exp-chart" id="recall-chart"><figcaption><b>Per-class recall</b>' +
      "</figcaption><div>" + recallChart() + "</div></figure></div>" +
      '<section class="exp-section" id="quality-checks"><h3>What the quality ' +
      "checks mean</h3>" + qualityLegend() + "</section>" +
      '<section class="exp-section"><h3>Arm metrics</h3>' +
      '<p class="exp-purpose">One row per scored run: quality, cost and the ' +
      "gating checks, so two arms can be read side by side.</p>" + compareTable() +
      "</section>" +
      '<section class="exp-section"><h3>Per class</h3>' +
      '<p class="exp-purpose">Precision, recall and F1 for each class, per arm ' +
      "- the detail behind the pooled numbers above.</p>" + perClassTable() +
      "</section>";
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
