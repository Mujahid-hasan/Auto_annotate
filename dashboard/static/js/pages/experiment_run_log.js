// dashboard/static/js/pages/experiment_run_log.js - the structured log and the
// raw artifacts. Registered on window.ExperimentRun by experiment_run.js.
//
// Rows are the run's events stream (seq, ts, level, stage, message): local
// time, a level badge, the stage as a column and the message. A multi-line
// message (a traceback) collapses to its first line. The header counts the
// events, the filters narrow them and follow-tail scrolls only while the run
// is still writing. The raw JSON artifacts stay in their own details, out of
// the log.
(function () {
  "use strict";
  const ER = window.ExperimentRun;
  const S = ER.state;
  const { escapeHtml: esc } = window.Dash;
  const { clock } = ER.util;
  const DASH = window.Experiment.DASH;

  function mount() {
    return '<details class="exp-section exp-details" id="log-details">' +
      '<summary>Log</summary>' +
      '<p class="log-header" id="log-header"></p>' +
      '<div class="exp-filters" id="log-filters">' +
      '<label>Level <select id="log-level">' +
      '<option value="">All</option><option value="info">info</option>' +
      '<option value="warning">warning</option><option value="error">error</option>' +
      "</select></label>" +
      '<label>Stage <select id="log-stage">' +
      '<option value="">All</option></select></label>' +
      '<label class="exp-check" id="log-follow-label" hidden>' +
      '<input type="checkbox" id="log-follow" checked> Follow tail</label>' +
      "</div>" +
      '<div class="exp-log-wrap" id="log-wrap">' +
      '<table class="data" id="log-table"><thead><tr><th>Time</th><th>Level</th>' +
      '<th>Stage</th><th>Message</th></tr></thead><tbody id="log-body"></tbody>' +
      "</table></div></details>" +
      '<details class="exp-section exp-details" id="raw-details">' +
      '<summary>Raw artifacts</summary><div id="raw-artifacts"></div></details>';
  }

  function wire() {
    const level = document.getElementById("log-level");
    if (level) {
      level.addEventListener("change", (event) => {
        S.level = event.target.value;
        renderLog();
      });
    }
    const stage = document.getElementById("log-stage");
    if (stage) {
      stage.addEventListener("change", (event) => {
        S.stage = event.target.value;
        renderLog();
      });
    }
  }

  function isRunning() {
    return Boolean(S.detail) && S.detail.status === "running";
  }

  // Follow tail exists only while the run is writing: a finished run never
  // chases its own log.
  function syncFollow() {
    const label = document.getElementById("log-follow-label");
    if (label) label.hidden = !isRunning();
  }

  function stageNames() {
    const seen = [];
    S.events.forEach((row) => {
      if (row.stage && seen.indexOf(row.stage) < 0) seen.push(row.stage);
    });
    return seen;
  }

  function syncStageOptions() {
    const select = document.getElementById("log-stage");
    if (!select) return;
    const names = stageNames();
    if (S.stage && names.indexOf(S.stage) < 0) S.stage = "";
    const html = '<option value="">All</option>' + names.map((name) =>
      '<option value="' + esc(name) + '"' +
      (name === S.stage ? " selected" : "") + ">" + esc(name) +
      "</option>").join("");
    if (select.innerHTML !== html) select.innerHTML = html;
  }

  function plural(count, one, many) {
    return count + " " + (count === 1 ? one : many);
  }

  // The header counts every event, never the filtered rows: the filters
  // narrow the table, they do not change what the run recorded.
  function renderLogHeader() {
    const host = document.getElementById("log-header");
    if (!host) return;
    const total = S.events.length;
    const warnings = S.events.filter((row) => row.level === "warning").length;
    const errors = S.events.filter((row) => row.level === "error").length;
    const last = total ? clock(S.events[total - 1].ts) : "";
    host.textContent = plural(total, "event", "events") + " · " +
      plural(warnings, "warning", "warnings") + " · " +
      plural(errors, "error", "errors") +
      (last && last !== DASH ? " · last " + last : "");
  }

  function levelBadge(level) {
    const value = level || "info";
    return '<span class="log-level" data-level="' + esc(value) + '">' +
      esc(value) + "</span>";
  }

  // A traceback is one event: its first line is the summary, the rest opens
  // on demand. Single-line messages stay plain text.
  function messageHtml(message) {
    const text = String(message == null ? "" : message).replace(/\r\n/g, "\n");
    const lines = text.split("\n");
    if (lines.length < 2) return esc(lines[0]);
    return '<details class="log-message"><summary>' + esc(lines[0]) +
      "</summary><pre>" + esc(lines.slice(1).join("\n")) + "</pre></details>";
  }

  function rowHtml(row) {
    return '<tr data-seq="' + esc(String(row.seq == null ? "" : row.seq)) +
      '"><td class="num">' + esc(clock(row.ts)) + "</td><td>" +
      levelBadge(row.level) + '</td><td class="log-stage">' +
      esc(row.stage || DASH) + "</td><td>" + messageHtml(row.message) +
      "</td></tr>";
  }

  function renderLog() {
    const body = document.getElementById("log-body");
    if (!body) return;
    syncFollow();
    syncStageOptions();
    renderLogHeader();
    const rows = S.events.filter((row) =>
      (!S.level || row.level === S.level) &&
      (!S.stage || (row.stage || "") === S.stage));
    // The stream appends rows: keep an opened traceback open across repaints.
    const open = Array.from(body.querySelectorAll("details[open]"))
      .map((el) => el.closest("tr").dataset.seq);
    let empty = "No events recorded.";
    if (S.events.length && !rows.length) empty = "No event matches the filters.";
    body.innerHTML = rows.length ? rows.map(rowHtml).join("")
      : '<tr><td colspan="4" class="muted">' + empty + "</td></tr>";
    if (open.length) {
      body.querySelectorAll("tr").forEach((tr) => {
        if (open.indexOf(tr.dataset.seq) < 0) return;
        const details = tr.querySelector("details");
        if (details) details.open = true;
      });
    }
    const follow = document.getElementById("log-follow");
    if (follow && follow.checked && isRunning()) {
      const wrap = document.getElementById("log-wrap");
      if (wrap) wrap.scrollTop = wrap.scrollHeight;
    }
  }

  function renderRawDetails() {
    const host = document.getElementById("raw-artifacts");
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
