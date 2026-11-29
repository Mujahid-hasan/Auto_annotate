// dashboard/static/js/pages/overview.js — attention line, one job block, three runs.
// Nothing else: the page answers "is a job running, where, on which GPU, last result?"
(function () {
  "use strict";
  const { escapeHtml: esc, getJson, onSnapshot } = window.Dash;
  const panel = document.getElementById("overview-panel");
  panel.innerHTML = '<div id="attention-host"></div>' +
    '<div id="job-host"></div><div id="runs-host"></div>';

  let pendingStop = null;
  let lastJobFetch = 0;

  function attentionHtml(a) {
    if (!a) return "";
    return `<p class="attention-line" data-tone="warning">${esc(a.text)} ` +
      `<a href="${esc(a.action)}">${esc(a.label)}</a></p>`;
  }

  function field(label, value) {
    return `<div class="job-stat"><span class="k">${esc(label)}</span>` +
      `<span class="v num">${esc(value == null ? "null" : value)}</span></div>`;
  }

  function jobHtml(job) {
    if (!job || job.state !== "running") {
      return '<h2>Current job</h2>' +
        '<p class="empty-state">Idle — no job running</p>' +
        '<p><a href="/controls">Open Controls to start a job</a></p>';
    }
    const s = job.stats || {};
    return '<h2>Current job</h2>' +
      '<span class="state-token" data-state="running"><span class="shape" ' +
      'aria-hidden="true">▲</span>RUNNING</span>' +
      '<div class="job-stats">' +
      field("frames", `${s.frames_done == null ? "null" : s.frames_done}/${s.frames_planned == null ? "null" : s.frames_planned}`) +
      field("tok/s", s.tokens_per_s) +
      field("ETA", s.eta_s == null ? null : `${s.eta_s}s`) +
      field("latency p50", s.latency_p50) +
      field("latency p95", s.latency_p95) +
      field("tiles", `${s.tiles_ok == null ? "null" : s.tiles_ok}/${s.tiles_expected == null ? "null" : s.tiles_expected}`) +
      field("errors", s.errors) +
      field("last update", s.last_update) +
      '</div>' +
      '<button id="job-stop" type="button" data-danger="true">Stop job</button>' +
      '<div id="job-confirm"></div>';
  }

  function runsHtml(runs) {
    const rows = (runs || []).slice(0, 3).map((r) =>
      `<li><a href="${esc(r.href)}?ts=${encodeURIComponent(r.ts || "")}">` +
      `${esc(r.ts)} · ${esc(r.action)}</a> ` +
      `<span class="muted">${esc(r.result || "")}</span></li>`).join("");
    return '<h2>Recent runs</h2>' + (rows
      ? `<ul class="run-list">${rows}</ul>`
      : '<p class="muted">No runs recorded.</p>');
  }

  function paint(summary) {
    document.getElementById("attention-host").innerHTML = attentionHtml(summary.attention);
    document.getElementById("job-host").innerHTML = jobHtml(summary.job);
    document.getElementById("runs-host").innerHTML = runsHtml(summary.recent_runs);
  }

  function stopJob() {
    const host = document.getElementById("job-confirm");
    window.Operator.postJson("/api/actions/preview", { action: "stop_annotate" })
      .then((result) => {
        if (!result.ok || !result.body || !result.body.preview_sha256) {
          host.innerHTML = '<p class="attention-line">Stop preview refused: ' +
            esc((result.body && result.body.detail) || "preview failed") + '</p>';
          return;
        }
        pendingStop = result.body;
        host.innerHTML = '<button id="job-stop-confirm" type="button" data-danger="true">' +
          'Confirm stop</button>';
      });
  }

  panel.addEventListener("click", (event) => {
    if (event.target.id === "job-stop") stopJob();
    if (event.target.id === "job-stop-confirm" && pendingStop) {
      window.Operator.postJson("/api/actions/execute",
        { preview: pendingStop, confirm: true }).then((result) => {
        pendingStop = null;
        getJson("/api/operator/summary").then((s) => { if (s) paint(s); });
      });
    }
  });

  getJson("/api/operator/summary").then((s) => { if (s) paint(s); });
  onSnapshot(() => {
    const now = Date.now();
    if (now - lastJobFetch < 10000) return;
    lastJobFetch = now;
    getJson("/api/operator/job").then((job) => {
      if (job) document.getElementById("job-host").innerHTML = jobHtml(job);
    });
  });
})();
