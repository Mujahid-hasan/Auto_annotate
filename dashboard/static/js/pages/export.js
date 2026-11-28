// dashboard/static/js/pages/export.js — C2 repo-rooted export page.
(function () {
  "use strict";
  const { escapeHtml: esc, chip, getJson } = window.Dash;
  const el = document.getElementById("export-panel");
  const PREVIEW_PATH = "/api/export/preview";
  const WRITE_PATH = "/api/export";
  const EVENTS_PATH = "/api/events?tail=20";
  const SOURCES = ["classifier", "annotation", "infer", "logs"];
  const FORMATS = ["json", "csv", "md"];
  const FILTERS = {
    classifier: { label: ["current baseline", "candidate"], table: ["primary", "secondary"] },
    annotation: { stalled: ["true", "false"] },
    infer: { target: ["crop", "full"], status: ["ok", "backend_error", "refused"] },
    logs: { severity: ["info", "warning", "error"] }
  };
  let sha256 = null;

  el.innerHTML =
    '<div class="settings-results"><div class="settings"><h2>Export settings</h2>' +
    '<label>source<select id="export-source"></select></label>' +
    '<label>filter field<select id="export-field"></select></label>' +
    '<label>filter value<select id="export-value"></select></label>' +
    '<label>format<select id="export-format"></select></label>' +
    '<button id="export-preview" type="button">Preview export</button>' +
    '<button id="export-run" type="button">Run export</button></div>' +
    '<div class="results"><h2>Export preview</h2><div id="export-state"></div>' +
    '<p id="export-summary" class="muted">No preview yet</p>' +
    '<div id="export-columns" class="empty-state">No columns yet</div>' +
    '<p>SHA-256: <code id="export-hash">null</code></p>' +
    '<p>destination: <code id="export-destination">null</code></p></div></div>' +
    '<h2>History</h2><div id="export-history"></div>';

  function fillSelect(id, values) {
    document.getElementById(id).innerHTML = values.map((v) =>
      '<option value="' + esc(v) + '">' + esc(v) + '</option>').join("");
  }

  function state(word, kind, shape) {
    document.getElementById("export-state").innerHTML = chip(word, kind, shape);
  }

  function postJson(path, body) {
    return fetch(path, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    }).then((r) => r.json().then((value) => ({ ok: r.ok, body: value })))
      .catch(() => ({ ok: false, body: null }));
  }

  function options() {
    const field = document.getElementById("export-field").value;
    const value = document.getElementById("export-value").value;
    return {
      "source": document.getElementById("export-source").value,
      "filter_field": field === "" ? null : field,
      "filter_value": field === "" ? null : value,
      "format": document.getElementById("export-format").value
    };
  }

  function syncFields() {
    const source = document.getElementById("export-source").value;
    fillSelect("export-field", ["", ...Object.keys(FILTERS[source])]);
    const field = document.getElementById("export-field").value;
    fillSelect("export-value", field === "" ? [] : FILTERS[source][field]);
  }

  function preview() {
    state("PREVIEWING", "flight", "▲");
    sha256 = null;
    postJson(PREVIEW_PATH, options()).then((result) => {
      if (!result.ok || !result.body || result.body.status !== "ok") {
        state("EXPORT FAILED", "down", "⊘");
        document.getElementById("export-summary").textContent =
          (result.body && result.body.warning) || "preview failed";
        return;
      }
      sha256 = result.body.sha256;
      document.getElementById("export-hash").textContent = sha256 || "null";
      document.getElementById("export-destination").textContent = result.body.destination || "null";
      document.getElementById("export-columns").textContent =
        (result.body.columns || []).join(", ") || "no columns";
      document.getElementById("export-summary").textContent = "row count: " + result.body.row_count;
      state("PREVIEW OK", "verdict", "✓");
    });
  }

  function run() {
    if (!sha256) {
      state("EXPORT FAILED", "down", "⊘");
      return;
    }
    state("IN-FLIGHT", "flight", "▲");
    const body = Object.assign(options(), { sha256: sha256, confirm: true });
    postJson(WRITE_PATH, body).then((result) => {
      const ok = result.ok && result.body && result.body.status === "ok";
      document.getElementById("export-state").innerHTML = ok
        ? chip("EXPORTED", "verdict", "✓")
        : chip("EXPORT FAILED", "down", "⊘");
      if (ok) {
        document.getElementById("export-destination").textContent = result.body.destination;
        loadHistory();
      } else {
        document.getElementById("export-summary").textContent =
          (result.body && result.body.warning) || "export failed";
      }
    });
  }

  function loadHistory() {
    getJson(EVENTS_PATH).then((rows) => {
      const mine = (rows || []).filter((row) => row.action === "export");
      document.getElementById("export-history").innerHTML =
        '<table class="data"><thead><tr><th>ts</th><th>source</th><th>status</th></tr></thead><tbody>' +
        mine.map((row) => '<tr><td>' + esc(row.ts) + '</td><td>' + esc(row.source || "export") +
          '</td><td>' + esc(row.status || row.result || "unknown") + '</td></tr>').join("") +
        '</tbody></table>';
    });
  }

  fillSelect("export-source", SOURCES);
  fillSelect("export-format", FORMATS);
  syncFields();
  document.getElementById("export-source").addEventListener("change", syncFields);
  document.getElementById("export-field").addEventListener("change", syncFields);
  document.getElementById("export-preview").addEventListener("click", preview);
  document.getElementById("export-run").addEventListener("click", run);
  state("NO PREVIEW", "verdict", "✕");
  loadHistory();
})();
