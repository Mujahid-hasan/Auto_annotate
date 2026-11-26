// dashboard/static/js/pages/overview.js — four KPIs, one pulse band, one details table.
(function () {
  "use strict";
  const { escapeHtml: esc, numOrNull, chip, getJson, onSnapshot, PAGES } = window.Dash;

  // Deviation from the plan: the contract test requires the kpi-band/pulse-band
  // markers, and paint() targets kpi-host/pulse-host/details-host, which the
  // Task 3 skeleton does not provide. Create them once inside the panel.
  const panel = document.getElementById("overview-panel");
  panel.innerHTML = '<div id="kpi-host" class="kpi-band"></div>' +
    '<div id="pulse-host" class="pulse-band"></div>' +
    '<div id="details-host"></div>';
  document.getElementById("details-host").innerHTML = detailsTable(); // static table: render once, not on every SSE tick

  function kpi(label, value, live) {
    return `<div class="kpi${live ? " is-live" : ""}">` +
      `<div class="k">${esc(label)}</div><div class="val num">${esc(value)}</div></div>`;
  }

  function sparkline(points) {
    if (!points || !points.length) return '<p class="muted">no throughput samples yet</p>';
    const values = points.slice(-60);
    const max = Math.max.apply(null, values);
    const min = Math.min.apply(null, values);
    const span = (max - min) || 1;
    const coords = values.map((v, i) =>
      `${(i / Math.max(1, values.length - 1) * 300).toFixed(1)},` +
      `${(58 - ((v - min) / span) * 50).toFixed(1)}`).join(" ");
    const host = document.getElementById("sparkline-host");
    const w = Math.max(300, Math.round(host.clientWidth || 300));
    return `<svg class="spark" viewBox="0 0 ${w} 60" role="img" ` +
      `aria-label="throughput sparkline, last ${values.length} samples">` +
      `<polyline points="${esc(coords)}"></polyline></svg>`;
  }

  function detailsTable() {
    const rows = PAGES.slice(1).map((p) => {
      const state = chip(p.state, "locked", "□"); // real page-map state, not a page-number guess
      return `<tr><td class="num">${esc(p.n)}</td>` +
        `<td><a href="${esc(p.href)}">${esc(p.label)}</a></td>` +
        `<td>${esc(p.holds)}</td><td>${state}</td></tr>`;
    }).join("");
    return `<table class="detail-table"><thead><tr><th>NO</th><th>DESTINATION</th>` +
      `<th>WHAT IT HOLDS</th><th>STATE</th></tr></thead><tbody>${rows}</tbody></table>` +
      `<p class="muted">Violet stripe marks the pinned baseline; see ` +
      `<a href="/classifier/results">Classifier Results</a>.</p>`;
  }

  function paint(p, s, samples) {
    const stage = (s && s.tasks && s.tasks.annotate_full)
      ? s.tasks.annotate_full.state : "unknown";
    const done = p ? numOrNull(p.done) : "null";
    const planned = p ? numOrNull(p.planned) : "null";
    const tps = p && p.tokens_per_s != null ? numOrNull(p.tokens_per_s) : "null";
    const eta = p && p.eta_s != null ? `${esc(p.eta_s)}s` : "null";
    const pct = p && p.planned ? Math.min(100, (p.done / p.planned) * 100) : 0;
    document.getElementById("kpi-host").innerHTML =
      kpi("stage", stage, true) + kpi("frames", `${done}/${planned}`, false) +
      kpi("tok/s", tps, false) + kpi("ETA", eta, false);
    document.getElementById("pulse-host").innerHTML =
      `<div><div class="muted">frame progress · ${esc(pct.toFixed(1))}%</div>` +
      `<div class="bar-track" role="progressbar" aria-label="frame progress" ` +
      `aria-valuenow="${esc(done)}" aria-valuemin="0" aria-valuemax="${esc(planned)}" ` +
      `aria-valuetext="${esc(done)} of ${esc(planned)} frames">` +
      `<div class="bar-fill" style="width:${esc(pct.toFixed(1))}%"></div></div>` +
      `<p class="muted">source: ${esc(p ? p.source : "pending")} · ` +
      `unmeasured values render null (status: not_measured)</p></div>` +
      `<div id="sparkline-host" class="pending"></div>`;
    document.getElementById("sparkline-host").innerHTML = sparkline(samples);
  }

  // /api/progress has no history array; sample tokens_per_s from the one SSE
  // stream so the sparkline is real live data, not an invented series.
  let latestProgress = null;
  const samples = [];
  function record(progress) {
    if (!progress || progress.tokens_per_s == null) return;
    samples.push(progress.tokens_per_s);
    if (samples.length > 60) samples.shift();
  }
  function render() { paint(latestProgress, window.Dash._last || null, samples); }
  onSnapshot((s) => {
    window.Dash._last = s;
    if (s && s.progress) { latestProgress = s.progress; record(s.progress); }
    render();
  });
  getJson("/api/progress").then((p) => { latestProgress = p; record(p); render(); });
  render();
})();
