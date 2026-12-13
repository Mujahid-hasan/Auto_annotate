// dashboard/static/js/pages/annotation.js - annotation tab: form, preview, live progress.
// Every label, help line, unit, default, summary and state string is built by
// dashboard/forms.py (served on /api/forms/annotation); this module only renders
// it and posts the same preview -> confirm payloads as before.
(function () {
  "use strict";
  const { getJson, onSnapshot } = window.Dash;
  const { renderForm, collect, renderPreview, renderResult, renderLast,
          renderHistory, state } = window.FormUI;
  const FORMS = "/api/forms/annotation";
  const PREVIEW = "/api/workflows/annotation/preview";
  const EXECUTE = "/api/workflows/annotation/execute";
  const $ = (id) => document.getElementById(id);

  let form = null;
  let previewRecord = null;
  let confirmButton = null;

  function activate(which) {
    const run = which === "run";
    $("tab-run").setAttribute("aria-selected", String(run));
    $("tab-gold").setAttribute("aria-selected", String(!run));
    $("run-panel").hidden = !run;
    $("gold-panel").hidden = run;
  }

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
    const formHost = $("run-form");
    renderForm(formHost, form);
    confirmButton = formHost.querySelector("[data-confirm]");
    formHost.querySelector("[data-preview]").addEventListener("click", doPreview);
    confirmButton.addEventListener("click", doExecute);
    formHost.addEventListener("input", invalidate);
    formHost.addEventListener("change", invalidate);
    renderLast($("run-last"), view.last);
    const history = $("run-history");
    history.hidden = false;
    $("run-history-summary").textContent =
      (view.history && (view.history.summary || view.history.legend)) || "History";
    renderHistory($("run-history-list"), view.history, false);
  }

  function load() {
    state($("run-form"), "loading", "Loading settings…");
    getJson(FORMS).then((view) => {
      if (!view) {
        state($("run-form"), "error", "Could not load the form.", true);
        $("run-form").querySelector("[data-retry]").addEventListener("click", load);
        return;
      }
      mount(view);
    });
  }

  function doPreview() {
    const previewHost = $("run-preview");
    state(previewHost, "loading", "Building the summary…");
    postJson(PREVIEW, { action: "propose", options: collect(form, $("run-form")) })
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
    const fresh = $("run-fresh");
    state(fresh, "loading", "Running the annotation…");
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

  function refreshPanels() {
    getJson(FORMS).then((view) => {
      if (!view) return;
      renderLast($("run-last"), view.last);
      const history = $("run-history");
      history.hidden = false;
      $("run-history-summary").textContent =
        (view.history && (view.history.summary || view.history.legend)) || "History";
      renderHistory($("run-history-list"), view.history, false);
    });
  }

  // Live progress: one line + bar + link. The full live view is Progress; this
  // page only needs the state, how far and where to look.
  function paintLive(snapshot) {
    const host = $("run-progress");
    const progress = (snapshot && snapshot.progress) || {};
    const view = progress.view || {};
    const done = Number(progress.done) || 0;
    const planned = Number(progress.planned) || 0;
    let line;
    if (progress.stalled || done > 0) {
      const state = progress.stalled ? "Stalled"
        : (planned > 0 && done >= planned ? "Finished" : "Running");
      const parts = [state, planned ? done + " / " + planned + " frames"
                                    : done + " frames"];
      const eta = (view.summary || []).find((item) => item.key === "ETA");
      if (eta && !progress.stalled) parts.push("ETA " + eta.value);
      line = parts.map(window.Dash.escapeHtml).join(" · ");
    } else {
      line = "Nothing running";
    }
    const bar = planned > 0
      ? '<progress class="live-bar" value="' + done + '" max="' + planned + '"></progress>'
      : "";
    host.innerHTML = '<h3 class="panel-title">Live progress</h3>' +
      '<p class="live-line">' + line + '</p>' + bar +
      '<p class="live-link"><a href="/progress">Open Progress →</a></p>';
  }

  $("tab-run").textContent = "Run annotation";
  // The explainer is context for running annotation, not part of the gold tool.
  const about = document.querySelector("#gold-panel .gold-about");
  if (about) $("run-panel").appendChild(about);
  [["gold-fit", "F"], ["gold-native", "1"], ["gold-undo", "Ctrl+Z"],
   ["gold-delete", "Del"], ["gold-prev", "←"], ["gold-next", "→"]]
    .forEach(([id, key]) => { const el = $(id); if (el) el.title = key; });

  $("tab-run").addEventListener("click", () => activate("run"));
  $("tab-gold").addEventListener("click", () => activate("gold"));
  activate("run");
  window.DashAnnotationGold.mount();

  load();
  paintLive(null);
  onSnapshot(paintLive);
})();
