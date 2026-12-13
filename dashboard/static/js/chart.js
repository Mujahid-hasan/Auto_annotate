// dashboard/static/js/chart.js - the one SVG chart renderer for the dashboard.
// It draws the server-built chart payloads (dashboard/progress.py,
// dashboard/results.py): axes, Wilson bands, reference lines, series and
// tooltips. It formats nothing - every label, tick and tooltip string is
// already text in the payload - so Progress and Results draw the same shapes
// from the same code instead of keeping two copies.
(function () {
  "use strict";
  const { escapeHtml: esc } = window.Dash;

  const SVG_W = 720;
  const SVG_H = 260;
  const PAD = { left: 58, right: 18, top: 14, bottom: 44 };

  function scale(value, min, max, start, end) {
    if (!(max > min)) return start;
    return start + ((value - min) / (max - min)) * (end - start);
  }

  function legend(chart) {
    if (!chart.legend || chart.legend.length < 1) return "";
    return `<div class="chart-legend">` + chart.legend.map((item) =>
      `<span data-tone="${esc(item.tone || "accent")}"><i aria-hidden="true"></i>${esc(item.label)}</span>`
    ).join("") + `</div>`;
  }

  function lineChart(chart) {
    const innerW = SVG_W - PAD.left - PAD.right;
    const innerH = SVG_H - PAD.top - PAD.bottom;
    const x0 = PAD.left;
    const y0 = PAD.top + innerH;
    const sx = (v) => scale(v, chart.x.min, chart.x.max, x0, x0 + innerW);
    const sy = (v) => scale(v, chart.y.min, chart.y.max, y0, PAD.top);
    let svg = `<svg class="progress-svg" viewBox="0 0 ${SVG_W} ${SVG_H}" role="img" ` +
      `aria-label="${esc(chart.question)}">`;
    chart.y.ticks.forEach((tick) => {
      const y = sy(tick.value);
      svg += `<line class="chart-grid" x1="${x0}" y1="${y}" x2="${x0 + innerW}" y2="${y}"></line>` +
        `<text class="chart-axis" x="${x0 - 8}" y="${y + 4}" text-anchor="end">${esc(tick.label)}</text>`;
    });
    chart.x.ticks.forEach((tick) => {
      svg += `<text class="chart-axis" x="${sx(tick.value)}" y="${y0 + 16}" text-anchor="middle">` +
        `${esc(tick.label)}</text>`;
    });
    svg += `<text class="chart-axis axis-name" x="${x0 + innerW / 2}" y="${SVG_H - 8}" ` +
      `text-anchor="middle">${esc(chart.x.label)}</text>`;
    svg += `<text class="chart-axis axis-name" transform="translate(14 ${PAD.top + innerH / 2}) rotate(-90)" ` +
      `text-anchor="middle">${esc(chart.y.label)}</text>`;
    chart.series.forEach((series) => {
      if (!series.band || series.band.length < 2) return;
      const upper = series.band.map((b) => `${sx(b.x)},${sy(b.hi)}`);
      const lower = series.band.slice().reverse().map((b) => `${sx(b.x)},${sy(b.lo)}`);
      svg += `<polygon class="chart-band" data-tone="${esc(series.tone)}" ` +
        `points="${upper.concat(lower).join(" ")}"></polygon>`;
    });
    (chart.refs || []).forEach((ref) => {
      const y = sy(ref.value);
      svg += `<line class="chart-ref" x1="${x0}" y1="${y}" x2="${x0 + innerW}" y2="${y}"></line>` +
        `<text class="chart-ref-label" x="${x0 + innerW}" y="${y - 4}" text-anchor="end">${esc(ref.label)}</text>`;
    });
    chart.series.forEach((series) => {
      const points = series.points.map((p) => `${sx(p.x)},${sy(p.y)}`).join(" ");
      svg += `<polyline class="chart-line" data-tone="${esc(series.tone)}" points="${points}"></polyline>`;
      series.points.forEach((p) => {
        svg += `<circle class="chart-point" data-tone="${esc(series.tone)}" ` +
          `cx="${sx(p.x)}" cy="${sy(p.y)}" r="4" data-tip="${esc(p.tip)}">` +
          `<title>${esc(p.tip)}</title></circle>`;
      });
    });
    return svg + `</svg>`;
  }

  function barChart(chart) {
    const segments = chart.segments.map((segment) =>
      `<span class="progress-bar-seg" data-tone="${esc(segment.tone)}" ` +
      `style="width:${esc(segment.percent)}%" data-tip="${esc(segment.tip)}" ` +
      `title="${esc(segment.tip)}"></span>`).join("");
    const labels = chart.segments.map((segment) =>
      `<span class="progress-bar-label"><b class="num">${esc(segment.percent)}%</b> ` +
      `${esc(segment.label)}</span>`).join("");
    return `<div class="progress-bar" role="img" aria-label="${esc(chart.caption)}">` +
      `${segments}</div><div class="progress-bar-labels">${labels}</div>`;
  }

  // A reference chart states where it came from and how old it is; without
  // this line an old curve reads as live next to live content.
  function referenceScope(chart) {
    if (!chart.reference) return "";
    return `<p class="chart-scope" data-stale="${chart.reference.stale ? "true" : "false"}">` +
      `<span class="scope-badge">${esc(chart.reference.badge)}</span> ` +
      `${esc(chart.reference.text)}</p>`;
  }

  function renderChart(chart) {
    if (!chart) return "";
    const id = esc(chart.id);
    if (chart.placeholder) {
      return `<article class="progress-chart" data-chart-id="${id}">` +
        `<h3 class="chart-question">${esc(chart.question)}</h3>` +
        (chart.caption ? `<p class="chart-caption">${esc(chart.caption)}</p>` : "") +
        referenceScope(chart) +
        `<p class="chart-empty">${esc(chart.placeholder)}</p>` +
        (chart.note ? `<p class="chart-note">${esc(chart.note)}</p>` : "") +
        `</article>`;
    }
    const body = chart.kind === "bar" ? barChart(chart) : lineChart(chart);
    return `<article class="progress-chart" data-chart-id="${id}">` +
      `<h3 class="chart-question">${esc(chart.question)}</h3>` +
      (chart.caption ? `<p class="chart-caption">${esc(chart.caption)}</p>` : "") +
      referenceScope(chart) + body + legend(chart) +
      (chart.note ? `<p class="chart-note">${esc(chart.note)}</p>` : "") +
      `<div class="chart-tip" hidden></div></article>`;
  }

  function bindTips(root) {
    root.querySelectorAll("[data-tip]").forEach((el) => {
      el.addEventListener("mouseenter", () => {
        const tip = el.closest(".progress-chart").querySelector(".chart-tip");
        if (!tip) return;
        tip.textContent = el.getAttribute("data-tip");
        tip.hidden = false;
      });
      el.addEventListener("mouseleave", () => {
        const tip = el.closest(".progress-chart").querySelector(".chart-tip");
        if (tip) tip.hidden = true;
      });
    });
  }

  window.DashCharts = { renderChart, lineChart, barChart, legend, bindTips };
})();
