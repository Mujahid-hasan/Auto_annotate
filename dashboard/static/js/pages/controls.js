// dashboard/static/js/pages/controls.js - Controls (slice 7).
// Renders the grouped, named actions from /api/controls (dashboard/results.py),
// keeps the two-step preview -> confirm safety pattern for every mutating
// action (the server re-validates the SHA-256 on execute), and shows the
// summarized history with links to the run reports. Read-only actions preview
// and run in one step because they change nothing. This module formats nothing.
(function () {
  "use strict";
  const { escapeHtml: esc, getJson } = window.Dash;
  const CONTROLS_PATH = "/api/controls"; // page-owned endpoint literals
  const PREVIEW_PATH = "/api/workflows/controls/preview";
  const EXECUTE_PATH = "/api/workflows/controls/execute";
  const panel = document.getElementById("controls-panel");

  let view = null;
  let selected = null;
  let preview = null;
  let busy = false;

  function postJson(path, body) {
    return fetch(path, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }).then((response) => response.json().then(
      (value) => ({ ok: response.ok, body: value })
    )).catch(() => ({ ok: false, body: null }));
  }

  // --- states ---------------------------------------------------------------

  function loadingState() {
    panel.classList.remove("pending");
    panel.innerHTML = '<div class="page-state" data-state="loading" role="status">' +
      '<p class="state-word">Loading the actions…</p></div>';
  }

  function errorState() {
    panel.classList.remove("pending");
    panel.innerHTML = '<div class="page-state" data-state="error" role="alert">' +
      '<p class="state-word">The actions could not load.</p>' +
      '<p class="state-why">The dashboard server may still be starting.</p>' +
      '<button id="controls-retry" type="button">Retry</button></div>';
  }

  function stateChip(word, tone) {
    const host = document.getElementById("ctl-state");
    if (!host) return;
    host.textContent = word || "";
    host.dataset.tone = tone || "neutral";
  }

  // --- actions --------------------------------------------------------------

  function actionButton(action) {
    const pressed = Boolean(selected && selected.id === action.id);
    return `<button type="button" class="action-button" data-action="${esc(action.id)}"` +
      ` aria-pressed="${pressed}">` +
      `${esc(action.name)}</button>`;
  }

  function groupsHtml() {
    return (view.groups || []).map((group) =>
      `<section class="action-group"${group.danger ? ' data-danger-zone="true"' : ""} ` +
      `data-group="${esc(group.id)}">` +
      `<h3>${esc(group.name)}</h3>` +
      (group.intro ? `<p class="group-intro">${esc(group.intro)}</p>` : "") +
      `<div class="action-buttons">${group.actions.map(actionButton).join("")}</div>` +
      `<div class="group-settings" data-settings-for="${esc(group.id)}"></div>` +
      "</section>").join("");
  }

  function optionHtml(field) {
    return `<label class="field-label">${esc(field.label)}` +
      `<select data-option="${esc(field.field)}">` +
      field.options.map((value) =>
        `<option value="${esc(value)}">${esc(value)}</option>`).join("") +
      "</select></label>";
  }

  function optionsFor() {
    const options = {};
    panel.querySelectorAll("[data-option]").forEach((select) => {
      options[select.dataset.option] = select.value;
    });
    return options;
  }

  function settingsHtml() {
    if (!selected) {
      return `<div class="action-settings" data-state="idle">` +
        `<p class="muted">${esc(view.state_idle)}</p></div>`;
    }
    const needs = (selected.needs || []).map(optionHtml).join("");
    const readOnly = selected.read_only;
    return `<div class="action-settings" data-state="selected" data-action="${esc(selected.id)}">` +
      `<h3>${esc(selected.name)}` +
      (readOnly ? ' <span class="run-status" data-tone="neutral">read-only</span>' : "") +
      (selected.display_only ? ' <span class="run-status" data-tone="neutral">display only</span>' : "") +
      "</h3>" +
      `<p class="action-consequence">${esc(selected.consequence)}</p>` +
      (needs ? `<div class="action-options">${needs}</div>` : "") +
      '<div class="form-actions">' +
      `<button id="ctl-preview" type="button">${esc(readOnly ? view.refresh_label : view.preview_label)}</button>` +
      `<span class="preview-rule">${esc(view.sha_rule || "")}</span>` +
      "</div>" +
      '<div id="ctl-preview-out" class="preview-out"></div></div>';
  }

  function previewHtml(payload) {
    const out = document.getElementById("ctl-preview-out");
    if (!out) return;
    const previewView = payload.view || {};
    if (payload.status && payload.status !== "ok" && !previewView.headline) {
      out.innerHTML = `<p class="page-state" data-state="error">` +
        `${esc(payload.detail || payload.warning || "The preview was refused.")}</p>`;
      return;
    }
    const checks = (previewView.checks || []).map((check) =>
      `<div class="check-row"><span class="k">${esc(check.key)}</span>` +
      `<span class="v">${esc(check.value)}</span></div>`).join("");
    out.innerHTML =
      `<p class="preview-headline">${esc(previewView.headline)}</p>` +
      `<p class="preview-command"><code>${esc(previewView.argv_text)}</code></p>` +
      (previewView.answer_file
        ? `<p class="preview-answer"><span class="muted">${esc(previewView.answer_file.label)}</span> ` +
          `<code>${esc(previewView.answer_file.path)}</code></p>` : "") +
      `<details class="preview-checks"><summary>${esc(view.checks_title)}</summary>` +
      checks + `</details>` +
      `<p class="preview-hash"><span class="muted">${esc(previewView.sha_label)}</span> ` +
      `<code>${esc(previewView.sha256)}</code></p>` +
      '<div class="form-actions">' +
      `<button id="ctl-confirm" type="button"${previewView.danger ? ' data-danger="true"' : ""}>` +
      `${esc(previewView.confirm_label)}</button></div>`;
    const confirm = document.getElementById("ctl-confirm");
    if (confirm) confirm.addEventListener("click", execute);
    stateChip(previewView.state_word || view.state_preview, "live");
    if (previewView.read_only) execute();   // read-only: no second click needed
  }

  function resultHtml(payload) {
    const out = document.getElementById("ctl-preview-out");
    if (!out) return;
    const result = payload.view || {};
    const output = result.output
      ? `<details class="preview-checks"><summary>Output</summary>` +
        `<pre class="action-output">${esc(result.output)}</pre></details>` : "";
    out.innerHTML =
      `<p class="action-result" data-tone="${esc(result.tone || "neutral")}">` +
      `${esc(result.line || "Done")}</p>` + output;
    stateChip(result.word || "Done", result.tone || "neutral");
  }

  // --- requests -------------------------------------------------------------

  function previewAction() {
    if (!selected || busy) return;
    busy = true;
    preview = null;
    stateChip(view.state_running, "live");
    postJson(PREVIEW_PATH, { action: selected.id, options: optionsFor() })
      .then((result) => {
        busy = false;
        if (!result.ok || !result.body) {
          const out = document.getElementById("ctl-preview-out");
          if (out) {
            out.innerHTML = `<p class="page-state" data-state="error">` +
              `${esc((result.body && (result.body.detail || result.body.warning)) ||
                    "The preview failed.")}</p>`;
          }
          stateChip("Preview refused", "error");
          return;
        }
        preview = result.body;
        if (result.body.action === "gpu_status") {
          // The refresh action updates the global strip once it has run.
          if (window.Operator) window.Operator.mountStrip(document.getElementById("gpu-strip"));
        }
        previewHtml(result.body);
      });
  }

  function execute() {
    if (!preview || busy) return;
    busy = true;
    stateChip(view.state_running, "live");
    // The display view is not part of the hashed preview: send the preview
    // exactly as the server issued it.
    const clean = Object.assign({}, preview);
    delete clean.view;
    postJson(EXECUTE_PATH, { preview: clean, confirm: true }).then((result) => {
      busy = false;
      if (!result.ok || !result.body) {
        stateChip("Run failed", "error");
        return;
      }
      resultHtml(result.body);
      reloadHistory();
    });
  }

  // --- history --------------------------------------------------------------

  function historyHtml() {
    const history = view.history || {};
    const rows = (history.rows || []).map((row) =>
      `<li class="history-row"><span class="run-status" data-tone="${esc(row.tone)}">` +
      `${esc(row.status)}</span>` +
      `<a class="run-link" href="${esc(row.href)}">${esc(row.action)}</a>` +
      `<span class="run-when">${esc(row.when || "")}</span>` +
      `<span class="muted num">${esc(row.id)}</span></li>`).join("");
    if (!rows) {
      const empty = history.empty || {};
      return '<p class="page-state" data-state="empty">' +
        `${esc(empty.title || "No actions recorded yet.")}</p>`;
    }
    return `<ul class="run-list history-list">${rows}</ul>`;
  }

  function paintHistory() {
    const host = document.getElementById("ctl-history");
    if (host) host.innerHTML = historyHtml();
  }

  function reloadHistory() {
    getJson(CONTROLS_PATH).then((payload) => {
      if (!payload) return;
      view = payload;
      paintHistory();
    });
  }

  // --- paint ----------------------------------------------------------------

  function paint() {
    panel.classList.remove("pending");
    panel.innerHTML =
      '<div class="controls-layout">' +
      `<div class="controls-actions">${groupsHtml()}</div>` +
      '<div class="controls-side"><div class="controls-state"><span class="muted">State</span> ' +
      '<span id="ctl-state" class="run-status" data-tone="neutral">' +
      `${esc(view.state_idle)}</span></div>` +
      `<section class="ctl-history-block"><h3>${esc(view.history.title)}</h3>` +
      '<div id="ctl-history"></div>' +
      `<p class="history-link"><a href="${esc(view.history.link.href)}">` +
      `${esc(view.history.link.label)} →</a></p>` +
      "</section></div></div>";
    paintHistory();
    bind();
  }

  function bind() {
    panel.querySelectorAll(".action-button").forEach((button) => {
      button.addEventListener("click", () => {
        const id = button.dataset.action;
        selected = (view.groups || []).flatMap((group) => group.actions)
          .find((action) => action.id === id) || null;
        preview = null;
        panel.querySelectorAll(".action-button").forEach((other) => {
          other.setAttribute("aria-pressed", String(other === button));
        });
        panel.querySelectorAll(".group-settings").forEach((host) => {
          host.innerHTML = "";
        });
        const group = (view.groups || []).find((candidate) =>
          candidate.actions.some((action) => selected && action.id === selected.id));
        const host = group
          ? panel.querySelector(`[data-settings-for="${group.id}"]`) : null;
        if (host) host.innerHTML = settingsHtml();
        stateChip(view.state_idle, "neutral");
        const previewButton = document.getElementById("ctl-preview");
        if (previewButton) previewButton.addEventListener("click", previewAction);
      });
    });
  }

  function load() {
    loadingState();
    getJson(CONTROLS_PATH).then((payload) => {
      if (!payload) { errorState(); return; }
      view = payload;
      paint();
    });
  }

  panel.addEventListener("click", (event) => {
    if (event.target.id === "controls-retry") load();
  });

  load();
})();
