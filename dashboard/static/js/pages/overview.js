// dashboard/static/js/pages/overview.js — the arrival page.
// Four questions, in order: is anything on fire, what is running, what did the
// last runs do, which GPU can I take. The first three render the formatted
// view from /api/operator/summary (dashboard/overview.py); the GPU answer is
// the global strip in the shell, which this page never duplicates. The module
// formats nothing itself, so it cannot invent a null value.
(function () {
  "use strict";
  const { escapeHtml: esc, getJson, onSnapshot } = window.Dash;
  const panel = document.getElementById("overview-panel");
  panel.innerHTML = '<div id="attention-host"></div>' +
    '<div id="job-host"></div><div id="runs-host"></div>';

  let pendingStop = null;
  let lastFetch = 0;
  let loading = null;

  function attentionHtml(a) {
    if (!a) return "";
    const detail = a.detail
      ? ` <span class="attention-detail">${esc(a.detail)}</span>` : "";
    const action = a.action
      ? ` <a class="attention-action" href="${esc(a.action.href)}">` +
        `${esc(a.action.label)}</a>` : "";
    return `<p class="attention-line" data-tone="${esc(a.tone)}" role="status">` +
      `<span class="attention-word">${esc(a.text)}</span>${detail}${action}</p>`;
  }

  function progressHtml(p) {
    if (!p) return "";
    const pct = p.pct == null ? null : p.pct;
    const bar = pct == null ? "" :
      '<div class="job-bar" role="progressbar" aria-label="Frames annotated" ' +
      `aria-valuemin="0" aria-valuemax="100" aria-valuenow="${esc(pct)}">` +
      `<div class="job-bar-fill" style="width:${esc(pct)}%"></div></div>`;
    return '<div class="job-progress"><span class="job-frames num">' +
      `${esc(p.label)}</span>` +
      (pct == null ? "" : `<span class="job-pct num">${esc(pct)}%</span>`) +
      "</div>" + bar;
  }

  function statsHtml(stats) {
    return (stats || []).map((s) =>
      '<div class="job-stat"><span class="k">' + esc(s.key) + "</span>" +
      `<span class="v num"${s.tone ? ` data-tone="${esc(s.tone)}"` : ""}>` +
      `${esc(s.value)}</span></div>`).join("");
  }

  function jobHtml(job) {
    if (!job || job.state !== "running") {
      const headline = (job && job.headline) || "Idle — no job running";
      return "<h2>Current job</h2>" +
        `<p class="job-idle">${esc(headline)}</p>` +
        '<p class="empty-state">A job appears here while the annotation runner ' +
        "holds its lock or writes progress. Start annotation from Controls and " +
        "its progress, throughput and ETA show up here.</p>" +
        '<p><a class="overview-action" href="/controls">' +
        "Open Controls to start a job →</a></p>";
    }
    const stats = statsHtml(job.stats);
    return "<h2>Current job</h2>" +
      '<div class="job-head"><span class="state-token" data-state="' +
      `${job.stalled ? "stalled" : "running"}">` +
      `<span class="shape" aria-hidden="true">${job.stalled ? "⊘" : "▲"}</span>` +
      `${job.stalled ? "STALLED" : "RUNNING"}</span>` +
      `<span class="job-headline">${esc(job.headline)}</span></div>` +
      progressHtml(job.progress) +
      (stats ? `<div class="job-stats">${stats}</div>` : "") +
      '<div class="job-actions">' +
      '<a class="overview-action" href="/progress">Open Progress →</a>' +
      '<button id="job-stop" type="button" data-danger="true">Stop job</button>' +
      "</div><div id=\"job-confirm\"></div>";
  }

  function runsHtml(runs) {
    const rows = (runs || []).slice(0, 3).map((r) => {
      const when = r.when ? `<span class="run-when">${esc(r.when)}</span>` : "";
      const outcome = r.outcome
        ? `<span class="run-outcome" data-tone="${esc(r.outcome.tone)}">` +
          `${esc(r.outcome.label)}</span>` : "";
      return `<li>${when}<a class="run-link" href="${esc(r.href)}">` +
        `${esc(r.label)}</a>${outcome}</li>`;
    }).join("");
    if (!rows) {
      return "<h2>Recent runs</h2>" +
        '<p class="empty-state">No runs yet. A run is one workflow action — ' +
        "start, stop, cancel, launch or release a GPU. Each one you run from " +
        "Controls is listed here.</p>" +
        '<p><a class="overview-action" href="/controls">Open Controls →</a></p>';
    }
    return `<h2>Recent runs</h2><ul class="run-list">${rows}</ul>`;
  }

  function paint(summary) {
    const view = summary.overview || {};
    document.getElementById("attention-host").innerHTML =
      attentionHtml(view.attention);
    document.getElementById("job-host").innerHTML = jobHtml(view.job);
    document.getElementById("runs-host").innerHTML = runsHtml(view.runs);
  }

  function errorHtml() {
    document.getElementById("attention-host").innerHTML = "";
    document.getElementById("job-host").innerHTML =
      '<p class="attention-line" data-tone="warning" role="status">' +
      "The overview could not load. The dashboard server may still be " +
      "starting.</p>" +
      '<p><button id="overview-retry" type="button">Retry</button></p>';
    document.getElementById("runs-host").innerHTML = "";
  }

  function load() {
    if (loading) return loading;
    loading = getJson("/api/operator/summary").then((summary) => {
      if (summary && summary.overview) paint(summary);
      else errorHtml();
    }).finally(() => {
      loading = null;
      lastFetch = Date.now();
    });
    return loading;
  }

  function stopJob() {
    const host = document.getElementById("job-confirm");
    window.Operator.postJson("/api/actions/preview", { action: "stop_annotate" })
      .then((result) => {
        if (!result.ok || !result.body || !result.body.preview_sha256) {
          host.innerHTML = '<p class="attention-line" data-tone="warning">' +
            "Stop preview refused: " +
            esc((result.body && result.body.detail) || "preview failed") + "</p>";
          return;
        }
        pendingStop = result.body;
        host.innerHTML = '<button id="job-stop-confirm" type="button" ' +
          'data-danger="true">Confirm stop</button>';
      });
  }

  panel.addEventListener("click", (event) => {
    if (event.target.id === "overview-retry") load();
    if (event.target.id === "job-stop") stopJob();
    if (event.target.id === "job-stop-confirm" && pendingStop) {
      window.Operator.postJson("/api/actions/execute",
        { preview: pendingStop, confirm: true }).then(() => {
        pendingStop = null;
        load();
      });
    }
  });

  load();
  onSnapshot(() => {
    if (Date.now() - lastFetch < 10000) return;
    load();
  });
})();
