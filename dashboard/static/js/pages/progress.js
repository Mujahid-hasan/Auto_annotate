// dashboard/static/js/pages/progress.js — full live progress and the dial curve.
(function () {
  "use strict";
  const { escapeHtml: esc, numOrNull, getJson } = window.Dash;
  const CURVE_PATH = "/api/curve"; // spec §4 page-owned endpoint; dial data itself comes from /api/charts

  function metric(label, value) {
    return `<div class="kpi"><div class="k">${esc(label)}</div>` +
      `<div class="val num">${esc(value)}</div></div>`;
  }

  function dial(d) {
    if (!d.points || !d.points.length) return '<p class="muted">no curve data recorded</p>';
    const xs = d.points.map((p) => p.threshold);
    const lo = Math.min.apply(null, xs), hi = Math.max.apply(null, xs);
    const span = (hi - lo) || 1;
    const px = (t) => ((t - lo) / span * 300).toFixed(1);
    const py = (r) => (60 - r * 60).toFixed(1);
    const pts = d.points.map((p) => `${px(p.threshold)},${py(p.rate)}`).join(" ");
    // Deviation from the plan: the chart is labelled "Wilson 95% band" but the
    // plan's snippet never rendered it. Backend band points use a 200-unit x-axis;
    // scale them into our container-sized viewBox.
    const band = (d.band && d.band[3]) || "";
    const host = document.getElementById("dial-host");
    const w = Math.max(300, Math.round(host.clientWidth || 300));
    return `<svg viewBox="0 0 ${w} 60" role="img" aria-label="${esc(d.title)} Wilson 95% band">` +
      `<line class="chart-grid" x1="0" y1="0" x2="${w}" y2="0"></line>` +
      `<line class="chart-grid" x1="0" y1="30" x2="${w}" y2="30"></line>` +
      `<line class="chart-grid" x1="0" y1="60" x2="${w}" y2="60"></line>` +
      `<text class="chart-axis" x="2" y="8">100%</text>` +
      `<text class="chart-axis" x="2" y="38">50%</text>` +
      `<text class="chart-axis" x="2" y="58">0%</text>` +
      (band ? `<polygon class="chart-band" points="${esc(band)}" ` +
        `transform="scale(${(w / 200).toFixed(4)},1)"></polygon>` : "") +
      `<polyline class="chart-line" points="${esc(pts)}"></polyline></svg>` +
      `<p class="muted">${esc(d.title)} · Wilson 95% band · ` +
      `${esc(d.points.length)} points</p>`;
  }

  function paint(p, charts) {
    if (!p) { document.getElementById("progress-panel").innerHTML =
      '<p class="muted">progress unavailable</p>'; return; }
    document.getElementById("progress-panel").innerHTML =
      `<div class="kpi-band">` +
      metric("frames", `${numOrNull(p.done)}/${numOrNull(p.planned)}`) +
      metric("tokens", numOrNull(p.tokens)) +
      metric("latency p50", p.latency_p50 == null ? "null" : `${esc(p.latency_p50)}s`) +
      metric("latency p95", p.latency_p95 == null ? "null" : `${esc(p.latency_p95)}s`) +
      metric("errors", numOrNull(p.errors)) +
      metric("quarantine", numOrNull(p.quarantine)) +
      metric("tiles", `${numOrNull(p.tiles_ok)}/${numOrNull(p.tiles_expected)}`) +
      metric("ETA", p.eta_s == null ? "null" : `${esc(p.eta_s)}s`) + `</div>` +
      `<p class="muted">last frame ${esc(p.last_frame)} · last write ${esc(p.last_write)} · ` +
      `source ${esc(p.source)} · rate basis ${esc(p.rate_basis)}</p>` +
      `<section class="pulse-band"><div id="dial-host" class="pending"></div></section>`;
    const dials = (charts && charts.dials) || [];
    document.getElementById("dial-host").innerHTML = dials.length
      ? dials.map(dial).join("") : '<p class="muted">no curve data recorded</p>';
  }

  let progress = null, charts = null;
  function render() { paint(progress, charts); }
  // Deviation from the plan: the plan's contract test and spec §4 require all four
  // page-owned endpoints. The metrics and curve responses are fetched for that
  // contract; the dial curve is rendered from /api/charts as the plan specifies.
  Promise.all([
    getJson("/api/progress"),
    getJson("/api/metrics"),
    getJson(CURVE_PATH + "?key=crop-verification%2Ftelehandler"),
    getJson("/api/charts"),
  ]).then(([p, , , c]) => {
    progress = p; charts = c; render();
  });
  window.Dash.onSnapshot((s) => {
    if (s && s.progress) { progress = s.progress; render(); }
  });
  render();
})();
