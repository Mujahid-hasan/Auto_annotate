// dashboard/static/js/pages/experiment_run_log.js - the log table and the raw
// artifacts. Registered on window.ExperimentRun by experiment_run.js.
//
// The rows are the run's events stream (seq, ts, level, stage, message); the
// raw JSON artifacts stay collapsed beside them. The level filter is applied
// here because the rows arrive over SSE.
(function () {
  "use strict";
  const ER = window.ExperimentRun;
  const S = ER.state;
  const { escapeHtml: esc } = window.Dash;
  const { clock } = ER.util;
  const Ex = window.Experiment;
  const DASH = Ex.DASH;

  function mount() {
    return '<details class="exp-section exp-details" id="log-details">' +
      '<summary>Log and raw details</summary>' +
      '<div class="exp-filters"><label>Level <select id="log-level">' +
      '<option value="">All</option><option value="info">info</option>' +
      '<option value="warning">warning</option><option value="error">error</option>' +
      '</select></label><label class="exp-check"><input type="checkbox" ' +
      'id="log-follow" checked> Follow</label></div>' +
      '<div class="exp-log-wrap" id="log-wrap">' +
      '<table class="data" id="log-table"><thead><tr><th>Time</th><th>Level</th>' +
      '<th>Stage</th><th>Message</th></tr></thead><tbody id="log-body"></tbody>' +
      "</table></div><div id=\"raw-details\"></div></details>";
  }

  function wire() {
    const select = document.getElementById("log-level");
    if (select) {
      select.addEventListener("change", (event) => {
        S.level = event.target.value;
        renderLog();
      });
    }
  }

  function renderLog() {
    const body = document.getElementById("log-body");
    if (!body) return;
    const rows = S.events.filter((row) => !S.level || row.level === S.level);
    body.innerHTML = rows.length ? rows.map((row) =>
      '<tr><td class="num">' + esc(clock(row.ts)) + "</td><td>" +
      Ex.chip(row.level || "info", row.level === "error" ? "down"
        : row.level === "warning" ? "warning" : "up") +
      "</td><td>" + esc(row.stage || DASH) + "</td><td>" + esc(row.message || "") +
      "</td></tr>").join("")
      : '<tr><td colspan="4" class="muted">No events recorded.</td></tr>';
    const follow = document.getElementById("log-follow");
    if (follow && follow.checked) {
      const wrap = document.getElementById("log-wrap");
      wrap.scrollTop = wrap.scrollHeight;
    }
  }

  function renderRawDetails() {
    const host = document.getElementById("raw-details");
    if (!host) return;
    const blocks = [
      ["Run metadata (run.json)", S.detail.run],
      ["Last stats sample", S.detail.last_stats],
      ["Run summary (summary.json)", S.detail.summary],
      ["Scored results (results.json)", S.detail.results],
    ].filter(([, value]) => value != null);
    host.innerHTML = blocks.map(([title, value]) =>
      '<details class="exp-raw"><summary>' + esc(title) + "</summary>" +
      "<pre>" + esc(JSON.stringify(value, null, 2)) + "</pre></details>"
    ).join("") || '<p class="muted">No raw artifacts recorded.</p>';
  }

  ER.log = { mount, wire, renderLog, renderRawDetails };
})();
