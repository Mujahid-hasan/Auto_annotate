// dashboard/static/js/pages/crop-verification.js — settings, preview/confirm, verdicts.
(function () {
  "use strict";
  const { escapeHtml: esc, chip, getJson } = window.Dash;
  const SETTINGS_PATH = "/api/settings/crop-verification";
  const PREVIEW_PATH = "/api/workflows/crop-verification/preview";
  const EXECUTE_PATH = "/api/workflows/crop-verification/execute";
  const LABELS = {
    annotations: "annotations path", crops_dir: "crops directory",
    vllm_url: "vLLM URL", model: "model", classes: "classes",
    prompt_mode: "prompt mode", prompt_file: "prompt file (used only in file mode)",
    manifest: "manifest", limit: "limit", output: "output (allowlisted path)"
  };
  const NULLABLE_PATHS = ["prompt_file", "manifest"];
  const el = document.getElementById("crop-verification-panel");

  function cell(value) { return value == null ? "null" : esc(value); }

  function postJson(path, body) {
    return fetch(path, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    }).then((r) => r.json().then((value) => ({ ok: r.ok, body: value })))
      .catch(() => ({ ok: false, body: null }));
  }

  function renderState(word, state, shape) {
    document.getElementById("cv-state").innerHTML = chip(word, state, shape);
  }

  // Optional dataset tool: counts are derived only from rows the run actually
  // returned. Nothing is guessed and nothing appears unless opened.
  function renderDatasetDetail(summary) {
    const rows = Array.isArray(summary && summary.rows) ? summary.rows : [];
    const count = (field) => {
      const out = {};
      rows.forEach((r) => {
        const key = r && r[field] != null ? String(r[field]) : "null";
        out[key] = (out[key] || 0) + 1;
      });
      return out;
    };
    const list = (counts) => Object.keys(counts).sort().map((key) =>
      esc(key) + ": " + counts[key]).join(" · ") || "none recorded";
    document.getElementById("cv-dataset-detail").innerHTML =
      `<p>Verdicts: ${list(count("verdict"))}</p>` +
      `<p>Reference / baseline: ${list(count("baseline_status"))}</p>` +
      `<p>Predicted class: ${list(count("predicted_class"))}</p>` +
      `<p>Rows measured: ${rows.length}</p>`;
    const measured = summary && summary.status === "measured";
    document.getElementById("cv-last-decision").textContent = measured
      ? `Last decision: agreement rate ${summary.agreement_rate} over ${rows.length} crops`
      : "Last decision: not measured";
  }

  el.innerHTML =
    '<div class="settings-results">' +
    '<div class="settings"><h2>Settings</h2><div id="cv-fields"></div>' +
    '<button id="cv-preview" type="button">Preview command</button>' +
    '<div id="cv-preview-out"></div>' +
    '<button id="cv-confirm" type="button" disabled>Confirm and run</button></div>' +
    '<div class="results"><h2>Results</h2><div id="cv-state"></div>' +
    '<p>Agreement rate: <strong id="cv-agreement">null</strong> ' +
    '<span id="cv-agreement-status">status: not_measured</span></p>' +
    '<p>Prompt SHA-256: <code id="cv-prompt-hash">null</code></p>' +
    '<p>Provenance: <code id="cv-source">not_measured</code></p>' +
    '<p id="cv-last-decision" class="muted">Last decision: no measured run yet</p>' +
    '<details class="decision-extra"><summary>Dataset detail</summary>' +
    '<div id="cv-dataset-detail"><p class="muted">no measured run yet</p></div></details>' +
    '<table class="data"><thead><tr><th>crop</th><th>verdict</th><th>predicted</th>' +
    '<th>confidence</th><th>baseline</th></tr></thead><tbody id="cv-rows"></tbody></table>' +
    '</div></div>';

  let preview = null;
  let settings = {};

  function invalidatePreview() {
    preview = null;
    document.getElementById("cv-confirm").disabled = true;
  }
  // The confirmed hash covers the exact options, so any edit invalidates it.
  document.getElementById("cv-fields").addEventListener("input", invalidatePreview);
  document.getElementById("cv-fields").addEventListener("change", invalidatePreview);

  function renderFields(data) {
    settings = data || {};
    document.getElementById("cv-fields").innerHTML = Object.keys(LABELS).map((key) => {
      const id = "cv-" + key;
      let control;
      if (key === "classes") {
        control = '<select id="' + id + '" multiple>' + (settings.classes || []).map((choice) =>
          '<option value="' + esc(choice) + '" selected>' + esc(choice) + '</option>').join("") +
          '</select>';
      } else if (key === "prompt_mode") {
        control = '<select id="' + id + '">' +
          ["strict", "lenient", "file"].map((choice) =>
            '<option value="' + esc(choice) + '"' +
            (choice === settings.prompt_mode ? " selected" : "") + '>' +
            esc(choice) + '</option>').join("") + '</select>';
      } else if (key === "limit") {
        control = '<input id="' + id + '" type="number" min="0" value="' +
          esc(settings[key] == null ? "" : settings[key]) + '">';
      } else {
        control = '<input id="' + id + '" value="' +
          esc(settings[key] == null ? "" : settings[key]) + '">';
      }
      return '<label>' + esc(LABELS[key]) + control + '</label>';
    }).join("");
  }

  function collect() {
    const values = {};
    Object.keys(LABELS).forEach((key) => {
      const node = document.getElementById("cv-" + key);
      if (!node) return;
      if (key === "classes") {
        values[key] = Array.from(node.selectedOptions).map((option) => option.value);
      } else if (key === "limit") {
        values[key] = Number(node.value || 0);
      } else if (NULLABLE_PATHS.includes(key) && !node.value) {
        // settings.effective() rejects "" for nullable paths; null clears them.
        values[key] = null;
      } else {
        values[key] = node.value;
      }
    });
    return values;
  }

  document.getElementById("cv-preview").addEventListener("click", () => {
    postJson(PREVIEW_PATH, { action: "verify_crops", options: collect() }).then((result) => {
      const out = document.getElementById("cv-preview-out");
      if (!result.ok || !result.body || !result.body.preview_sha256) {
        preview = null;
        document.getElementById("cv-confirm").disabled = true;
        out.innerHTML = chip("PREVIEW REFUSED", "down", "⊘") + " " +
          esc((result.body && result.body.detail) || "preview failed");
        return;
      }
      preview = result.body;
      out.innerHTML = '<pre>' + esc(JSON.stringify(preview.argv, null, 2)) + '</pre>' +
        '<p>Allowlist checks:</p>' +
        '<pre>' + esc(JSON.stringify(preview.checks || {}, null, 2)) + '</pre>' +
        '<p>SHA-256: <code>' + esc(preview.preview_sha256) + '</code></p>';
      document.getElementById("cv-confirm").disabled = false;
      renderState("PREVIEW READY", "flight", "▲");
    });
  });

  document.getElementById("cv-confirm").addEventListener("click", () => {
    if (!preview) return;
    renderState("IN-FLIGHT", "flight", "▲");
    postJson(EXECUTE_PATH, { preview: preview, confirm: true }).then((result) => {
      if (!result.ok || !result.body) {
        renderState("RUN FAILED", "down", "⊘");
        document.getElementById("cv-preview-out").innerHTML =
          chip("RUN FAILED", "down", "⊘") + " " +
          esc((result.body && result.body.detail) || "run failed");
        return;
      }
      const record = result.body;
      const word = record.result == null ? "UNKNOWN" : String(record.result).toUpperCase();
      renderState(word, word === "OK" ? "up" : "down", word === "OK" ? "●" : "⊘");
      const summary = record.summary || {};
      const measured = summary.status === "measured";
      document.getElementById("cv-agreement").textContent =
        measured && Number.isFinite(Number(summary.agreement_rate))
          ? String(summary.agreement_rate) : "null";
      document.getElementById("cv-agreement-status").textContent =
        "status: " + (measured ? "measured" : "not_measured");
      document.getElementById("cv-prompt-hash").textContent =
        summary.prompt_sha256 == null ? "null" : summary.prompt_sha256;
      document.getElementById("cv-source").textContent =
        summary.source == null ? "not_measured" : summary.source;
      document.getElementById("cv-rows").innerHTML = (summary.rows || []).map((row) =>
        '<tr><td>' + cell(row.crop_key) + '</td><td>' + cell(row.verdict) +
        '</td><td>' + cell(row.predicted_class) + '</td><td>' + cell(row.confidence) +
        '</td><td>' + cell(row.baseline_status) + '</td></tr>').join("");
      renderDatasetDetail(summary);
    });
  });

  renderState("NO RUN", "verdict", "✕");
  getJson(SETTINGS_PATH).then((data) => { if (data) renderFields(data); });
})();
