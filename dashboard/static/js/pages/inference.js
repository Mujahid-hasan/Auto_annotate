// dashboard/static/js/pages/inference.js - single-image inference: form, preview, result.
// Every label, help line, unit, default, summary and state string is built by
// dashboard/forms.py (served on /api/forms/inference); this module only renders
// it. The preview validates the same allowlisted options as the request and
// never calls the model, so the send step stays the only side effect.
(function () {
  "use strict";
  const { getJson } = window.Dash;
  const { renderForm, renderAdvanced, collect, renderPreview, renderLast,
          renderHistory, state } = window.FormUI;
  const FORMS = "/api/forms/inference";
  const TARGETS = { crop: "/api/infer/crop", full: "/api/infer/full" };
  const panel = document.getElementById("inference-panel");

  panel.innerHTML =
    '<div class="form-page">' +
    '<div class="form-column"><div class="annot-tabs" role="tablist">' +
    '<button type="button" role="tab" id="tab-crop" class="annot-tab" ' +
    'aria-selected="true" aria-controls="panel-crop">Crop</button>' +
    '<button type="button" role="tab" id="tab-full" class="annot-tab" ' +
    'aria-selected="false" aria-controls="panel-full">Full image</button></div>' +
    ["crop", "full"].map((target) =>
      '<div id="panel-' + target + '" role="tabpanel"' +
      (target === "full" ? " hidden" : "") + '>' +
      '<div id="' + target + '-form-host" class="form-host"></div>' +
      '<div id="' + target + '-preview-host" class="preview-host"></div>' +
      '<div id="' + target + '-fresh-host" class="result-host"></div></div>').join("") +
    "</div>" +
    '<div class="result-column"><h2 class="form-page-title">Result</h2>' +
    '<div id="infer-result-host"></div>' +
    '<details class="form-history" id="infer-history-host" hidden>' +
    '<summary id="infer-history-summary">History</summary>' +
    '<div id="infer-history-list"></div></details></div></div>';

  // One Model disclosure for both tabs: it moves into the active form just
  // before its actions, so server + model are asked once and sent with either
  // request.
  const modelHost = document.createElement("div");
  modelHost.id = "infer-model-host";
  modelHost.className = "form-model";

  const forms = {};
  const previews = {};
  const confirms = {};
  const $ = (id) => document.getElementById(id);

  function postJson(path, body) {
    return fetch(path, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    }).then((r) => r.json().then((value) => ({ ok: r.ok, body: value })))
      .catch(() => ({ ok: false, body: null }));
  }

  function invalidate(target) {
    previews[target] = null;
    if (confirms[target]) confirms[target].disabled = true;
  }

  function mountForm(form) {
    const target = form.target;
    const formHost = $(target + "-form-host");
    forms[target] = form;
    renderForm(formHost, form);
    confirms[target] = formHost.querySelector("[data-confirm]");
    formHost.querySelector("[data-preview]")
      .addEventListener("click", () => doPreview(target));
    confirms[target].addEventListener("click", () => doSend(target));
    formHost.addEventListener("input", () => invalidate(target));
    formHost.addEventListener("change", () => invalidate(target));
  }

  function mount(view) {
    (view.forms || []).forEach(mountForm);
    const model = view.forms && view.forms[0] && view.forms[0].model;
    if (model) {
      renderAdvanced(modelHost, model);
      // Model changes invalidate both tabs' previews, whichever tab is open.
      modelHost.addEventListener("input", () =>
        ["crop", "full"].forEach(invalidate));
      modelHost.addEventListener("change", () =>
        ["crop", "full"].forEach(invalidate));
    }
    activate("crop");
    renderLast($("infer-result-host"), view.last);
    const history = $("infer-history-host");
    history.hidden = false;
    $("infer-history-summary").textContent =
      (view.history && (view.history.summary || view.history.legend)) || "History";
    renderHistory($("infer-history-list"), view.history, true);
  }

  function load() {
    ["crop", "full"].forEach((target) =>
      state($(target + "-form-host"), "loading", "Loading settings…"));
    getJson(FORMS).then((view) => {
      if (!view) {
        ["crop", "full"].forEach((target) => {
          state($(target + "-form-host"), "error", "Could not load the form.", true);
          $(target + "-form-host").querySelector("[data-retry]")
            .addEventListener("click", load);
        });
        return;
      }
      mount(view);
    });
  }

  function doPreview(target) {
    const previewHost = $(target + "-preview-host");
    state(previewHost, "loading", "Building the summary…");
    postJson(TARGETS[target] + "/preview",
             { options: collect(forms[target], $(target + "-form-host"),
                                $("infer-model-host")) })
      .then((result) => {
        if (!result.ok || !result.body || result.body.refused
            || !result.body.headline) {
          invalidate(target);
          state(previewHost, "error", "Preview refused: " +
            ((result.body && (result.body.detail || result.body.refused))
              || "the server did not answer") + ".", true);
          previewHost.querySelector("[data-retry]")
            .addEventListener("click", () => doPreview(target));
          return;
        }
        previews[target] = result.body;
        renderPreview(previewHost, result.body);
        confirms[target].disabled = false;
      });
  }

  function doSend(target) {
    if (!previews[target]) return;
    const fresh = $(target + "-fresh-host");
    state(fresh, "loading", "Waiting for the model…");
    postJson(TARGETS[target],
             { options: collect(forms[target], $(target + "-form-host"),
                                $("infer-model-host")),
               confirm: true })
      .then((result) => {
        if (!result.ok || !result.body || !result.body.view) {
          state(fresh, "error", "Request failed: " +
            ((result.body && result.body.detail) || "the server did not answer") +
            ".", true);
          fresh.querySelector("[data-retry]").addEventListener("click",
            () => doSend(target));
          return;
        }
        window.FormUI.renderResult(fresh, result.body.view);
        refreshPanels();
      });
  }

  function refreshPanels() {
    getJson(FORMS).then((view) => {
      if (!view) return;
      renderLast($("infer-result-host"), view.last);
      const history = $("infer-history-host");
      history.hidden = false;
      $("infer-history-summary").textContent =
        (view.history && (view.history.summary || view.history.legend)) || "History";
      renderHistory($("infer-history-list"), view.history, true);
    });
  }

  function activate(next) {
    ["crop", "full"].forEach((name) => {
      $("tab-" + name).setAttribute("aria-selected", String(name === next));
      $("panel-" + name).hidden = name !== next;
    });
    const actions = $(next + "-form-host").querySelector(".form-actions");
    if (actions) actions.parentNode.insertBefore(modelHost, actions);
  }

  $("tab-crop").addEventListener("click", () => activate("crop"));
  $("tab-full").addEventListener("click", () => activate("full"));
  load();
})();
