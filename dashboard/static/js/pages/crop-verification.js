// dashboard/static/js/pages/crop-verification.js - verify crops: form, preview, result.
// Every label, help line, unit, default, summary and state string is built by
// dashboard/forms.py (served on /api/forms/crop-verification); this module only
// renders it and posts the same preview -> confirm payloads as before.
(function () {
  "use strict";
  const { getJson } = window.Dash;
  const { renderForm, collect, renderPreview, renderResult, renderLast,
          renderHistory, state } = window.FormUI;
  const FORMS = "/api/forms/crop-verification";
  const PREVIEW = "/api/workflows/crop-verification/preview";
  const EXECUTE = "/api/workflows/crop-verification/execute";
  const panel = document.getElementById("crop-verification-panel");

  panel.innerHTML =
    '<div class="form-page">' +
    '<div class="form-column"><h2 class="form-page-title" id="cv-title"></h2>' +
    '<p class="form-job" id="cv-job"></p>' +
    '<div id="cv-form-host" class="form-host"></div></div>' +
    '<div class="result-column"><h2 class="form-page-title">Result</h2>' +
    '<div id="cv-preview-host" class="preview-host"></div>' +
    '<div id="cv-fresh-host" class="result-host"></div>' +
    '<div id="cv-result-host" class="result-host"></div>' +
    '<details class="form-history" id="cv-history-host" hidden>' +
    '<summary id="cv-history-summary">History</summary>' +
    '<div id="cv-history-list"></div></details></div></div>';

  let form = null;
  let previewRecord = null;
  let confirmButton = null;

  const host = (id) => document.getElementById(id);

  function postJson(path, body) {
    return fetch(path, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    }).then((r) => r.json().then((value) => ({ ok: r.ok, body: value })))
      .catch(() => ({ ok: false, body: null }));
  }

  function invalidate() {
    previewRecord = null;
    if (confirmButton) confirmButton.disabled = true;
  }

  function mount(view) {
    form = view.forms[0];
    document.getElementById("cv-title").textContent = view.title;
    document.getElementById("cv-job").textContent = view.job;
    const formHost = host("cv-form-host");
    renderForm(formHost, form);
    confirmButton = formHost.querySelector("[data-confirm]");
    formHost.querySelector("[data-preview]").addEventListener("click", doPreview);
    confirmButton.addEventListener("click", doExecute);
    formHost.addEventListener("input", invalidate);
    formHost.addEventListener("change", invalidate);
    renderLast(host("cv-result-host"), view.last);
    host("cv-history-host").hidden = false;
    renderHistory(host("cv-history-list"), view.history, false);
    document.getElementById("cv-history-summary").textContent =
      (view.history && (view.history.summary || view.history.legend)) || "History";
  }

  function load() {
    state(host("cv-form-host"), "loading", "Loading settings…");
    getJson(FORMS).then((view) => {
      if (!view) {
        state(host("cv-form-host"), "error", "Could not load the form.", true);
        host("cv-form-host").querySelector("[data-retry]")
          .addEventListener("click", load);
        return;
      }
      mount(view);
    });
  }

  function doPreview() {
    const previewHost = host("cv-preview-host");
    state(previewHost, "loading", "Building the summary…");
    postJson(PREVIEW, { action: "verify_crops",
                        options: collect(form, host("cv-form-host")) })
      .then((result) => {
        if (!result.ok || !result.body || !result.body.preview_sha256
            || !result.body.summary) {
          invalidate();
          state(previewHost, "error", "Preview failed: " +
            ((result.body && result.body.detail) || "the server did not answer") + ".",
            true);
          previewHost.querySelector("[data-retry]").addEventListener("click", doPreview);
          return;
        }
        previewRecord = result.body;
        renderPreview(previewHost, previewRecord.summary);
        confirmButton.disabled = false;
      });
  }

  function doExecute() {
    if (!previewRecord) return;
    const fresh = host("cv-fresh-host");
    state(fresh, "loading", "Running the verification…");
    postJson(EXECUTE, { preview: previewRecord, confirm: true }).then((result) => {
      if (!result.ok || !result.body || !result.body.view) {
        state(fresh, "error", "Run failed: " +
          ((result.body && result.body.detail) || "the server did not answer") + ".",
          true);
        fresh.querySelector("[data-retry]").addEventListener("click", doExecute);
        return;
      }
      renderResult(fresh, result.body.view);
      refreshPanels();
    });
  }

  // After a run the audit log has a new run: refresh the last-result panel
  // (which carries the artifact links) without touching the form inputs.
  function refreshPanels() {
    getJson(FORMS).then((view) => {
      if (!view) return;
      renderLast(host("cv-result-host"), view.last);
      host("cv-history-host").hidden = false;
      renderHistory(host("cv-history-list"), view.history, false);
      document.getElementById("cv-history-summary").textContent =
        (view.history && (view.history.summary || view.history.legend)) || "History";
    });
  }

  load();
})();
