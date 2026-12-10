// dashboard/static/js/pages/export.js - Export (slice 7).
// The options, defaults, filter allowlists and recent exports come from
// /api/export/options; the preview and write views come from the server's
// preview/write responses (dashboard/results.py). The page previews the
// defaults on load, so the first thing shown is real, and it refuses to write
// a preview whose settings have since changed. This module formats nothing.
(function () {
  "use strict";
  const { escapeHtml: esc, getJson } = window.Dash;
  const OPTIONS_PATH = "/api/export/options"; // page-owned endpoint literals
  const PREVIEW_PATH = "/api/export/preview";
  const WRITE_PATH = "/api/export";
  const panel = document.getElementById("export-panel");

  let page = null;
  let preview = null;      // the last successful preview response
  let previewedKey = null;  // the options that preview was built from
  let busy = false;

  function postJson(path, body) {
    return fetch(path, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }).then((response) => response.json().then(
      (value) => ({ ok: response.ok, body: value })
    )).catch(() => ({ ok: false, body: null }));
  }

  function optionHtml(item, selected) {
    return `<option value="${esc(item.value)}"${selected ? " selected" : ""}>` +
      `${esc(item.label)}</option>`;
  }

  function current() {
    const value = (id) => {
      const element = document.getElementById(id);
      return element ? element.value : "";
    };
    const filterField = value("export-field");
    return {
      source: value("export-source"),
      filter_field: filterField === "" ? null : filterField,
      filter_value: filterField === "" ? null : value("export-value"),
      format: value("export-format"),
    };
  }

  function keyOf(options) {
    return JSON.stringify(options);
  }

  // --- form -----------------------------------------------------------------

  function sourceEntry(source) {
    return (page.sources || []).find((item) => item.value === source) || {};
  }

  function filterFields(source) {
    return (page.filters || {})[source] || [];
  }

  function fillFields() {
    const source = document.getElementById("export-source").value;
    const fields = filterFields(source);
    const fieldSelect = document.getElementById("export-field");
    fieldSelect.innerHTML = optionHtml({ value: "", label: page.no_filter_label }, true) +
      fields.map((field) => optionHtml(field)).join("");
    fillValues();
  }

  function fillValues() {
    const source = document.getElementById("export-source").value;
    const name = document.getElementById("export-field").value;
    const field = filterFields(source).find((item) => item.value === name);
    document.getElementById("export-value").innerHTML =
      (field ? field.values : []).map((item) => optionHtml(item)).join("");
  }

  function formHtml() {
    const defaults = page.defaults || {};
    const source = defaults.source || "";
    const format = defaults.format || "";
    return '<div class="settings-results export-layout"><div class="settings">' +
      `<h2>${esc(page.title || "Export settings")}</h2>` +
      `<label class="field-label">Source<select id="export-source">` +
      (page.sources || []).map((item) =>
        optionHtml(item, item.value === source)).join("") + "</select></label>" +
      `<p class="field-help" id="export-source-help">${esc(sourceEntry(source).description || "")}</p>` +
      `<label class="field-label">${esc(page.filter_label)}<select id="export-field"></select></label>` +
      `<label class="field-label">${esc(page.filter_value_label)}<select id="export-value"></select></label>` +
      `<label class="field-label">Format<select id="export-format">` +
      (page.formats || []).map((item) =>
        optionHtml(item, item.value === format)).join("") + "</select></label>" +
      '<div class="form-actions"><button id="export-preview" type="button">' +
      `${esc(page.preview_label)}</button>` +
      `<button id="export-run" type="button" disabled>${esc(page.write_label)}</button></div>` +
      (page.notes || []).map((note) =>
        `<p class="field-help">${esc(note)}</p>`).join("") +
      "</div><div class=\"results\"><h2>" + esc(page.preview_title || "Preview") + "</h2>" +
      '<div id="export-preview-host" class="preview-host"></div></div></div>';
  }

  // --- preview --------------------------------------------------------------

  function columnsHtml(columns) {
    if (!columns || !columns.items || !columns.items.length) return "";
    return `<div class="export-columns"><h3>${esc(page.columns_title || "Columns")} ` +
      `<span class="muted num">${esc(columns.label)}</span></h3><ul class="column-chips">` +
      columns.items.map((item) => `<li class="column-chip">${esc(item)}</li>`).join("") +
      "</ul></div>";
  }

  function factsHtml(facts) {
    if (!facts || !facts.length) return "";
    return '<dl class="export-facts">' + facts.map((fact) =>
      `<div><dt>${esc(fact.key)}</dt><dd>${esc(fact.value)}</dd></div>`).join("") + "</dl>";
  }

  function destinationHtml(view) {
    if (!view.destination) return "";
    return `<p class="export-destination"><span class="muted">` +
      `${esc(view.destination_label || "Destination")}</span> ` +
      `<code>${esc(view.destination)}</code></p>`;
  }

  function previewHtml() {
    if (!preview) return "";
    const view = preview.view || {};
    if (view.state === "error") {
      return '<div class="page-state" data-state="error" role="alert">' +
        `<p class="state-word">${esc(view.title || "The preview failed")}</p>` +
        `<p class="state-why">${esc(view.message || "")}</p>` +
        '<button id="export-preview-retry" type="button">Retry</button></div>';
    }
    const stale = previewedKey !== keyOf(current());
    return `<div class="export-preview" data-state="${esc(view.state || "ready")}">` +
      (view.headline ? `<p class="export-headline num">${esc(view.headline)}</p>` : "") +
      factsHtml(view.facts) +
      destinationHtml(view) +
      columnsHtml(view.columns) +
      (view.empty_note ? `<p class="field-help">${esc(view.empty_note)}</p>` : "") +
      (view.hash ? `<p class="export-hash"><span class="muted">${esc(view.hash_label || "SHA-256")}</span> ` +
        `<code>${esc(view.hash)}</code></p>` : "") +
      (stale ? `<p class="stale-note" data-tone="warning">${esc(page.stale_note)}</p>` : "") +
      '<div class="form-actions">' +
      `<button id="export-write" type="button"${stale ? " disabled" : ""}>` +
      `${esc(view.write_label || page.write_label)}</button></div></div>`;
  }

  function writtenHtml(result) {
    const view = (result && result.view) || {};
    if (view.state === "error") {
      return '<div class="page-state" data-state="error" role="alert">' +
        `<p class="state-word">${esc(view.title || "The export was not written")}</p>` +
        `<p class="state-why">${esc(view.message || "")}</p></div>`;
    }
    return '<div class="export-preview" data-state="written">' +
      `<p class="export-headline">${esc(view.headline || "Export written")}</p>` +
      destinationHtml(view) + "</div>";
  }

  function busyHtml(label) {
    return `<div class="page-state" data-state="loading" role="status">` +
      `<p class="state-word">${esc(label)}</p></div>`;
  }

  // --- recent exports -------------------------------------------------------

  function recentHtml() {
    const rows = page.recent || [];
    if (!rows.length) {
      const empty = page.recent_empty || {};
      return `<div class="page-state" data-state="empty"><h3>${esc(page.recent_title)}</h3>` +
        `<p>${esc(empty.what || "")}</p><p class="state-why">${esc(empty.why || "")}</p></div>`;
    }
    const body = rows.map((row) => {
      const cells = [row.when, row.source, row.format, row.rows]
        .map((cell) => `<td>${esc(cell || "")}</td>`).join("");
      return `<tr>${cells}<td class="recent-destination"><code>${esc(row.destination || "")}</code></td>` +
        `<td><span class="run-status" data-tone="${esc(row.tone)}">${esc(row.outcome)}</span></td></tr>`;
    }).join("");
    return `<section class="recent-exports"><h3>${esc(page.recent_title)}</h3>` +
      '<div class="table-wrap"><table class="data"><thead><tr>' +
      (page.recent_columns || []).map((name) => `<th>${esc(name)}</th>`).join("") +
      `</tr></thead><tbody>${body}</tbody></table></div></section>`;
  }

  function rootHtml() {
    return `<p class="export-root"><span class="muted">Exports folder</span> ` +
      `<code>${esc(page.destination_root)}</code></p>`;
  }

  // --- paint ----------------------------------------------------------------

  function paint() {
    panel.classList.remove("pending");
    panel.innerHTML = formHtml() + rootHtml() +
      '<div id="export-recent-host">' + recentHtml() + "</div>";
    fillFields();
    document.getElementById("export-preview").addEventListener("click", previewExport);
    document.getElementById("export-source").addEventListener("change", () => {
      fillFields();
      sync();
    });
    document.getElementById("export-field").addEventListener("change", () => {
      fillValues();
      sync();
    });
    for (const id of ["export-value", "export-format"]) {
      document.getElementById(id).addEventListener("change", sync);
    }
    const help = document.getElementById("export-source-help");
    document.getElementById("export-source").addEventListener("change", () => {
      help.textContent = sourceEntry(document.getElementById("export-source").value).description || "";
    });
    paintPreview();
  }

  function paintPreview() {
    const host = document.getElementById("export-preview-host");
    if (!host) return;
    host.innerHTML = previewHtml();
    const retry = document.getElementById("export-preview-retry");
    if (retry) retry.addEventListener("click", previewExport);
    const write = document.getElementById("export-write");
    if (write) write.addEventListener("click", run);
  }

  function sync() {
    if (!preview) { paintPreview(); return; }
    paintPreview();
  }

  function previewExport() {
    if (busy) return;
    busy = true;
    const options = current();
    const host = document.getElementById("export-preview-host");
    if (host) host.innerHTML = busyHtml(page.previewing_label);
    postJson(PREVIEW_PATH, options).then((result) => {
      busy = false;
      if (!result.ok || !result.body) {
        preview = { view: { state: "error",
                            title: "The preview failed",
                            message: "No response from the server." } };
        previewedKey = null;
      } else {
        preview = result.body;
        previewedKey = result.body.status === "ok" ? keyOf(options) : null;
      }
      paintPreview();
    });
  }

  function run() {
    if (busy || !preview || previewedKey !== keyOf(current())) return;
    busy = true;
    const options = Object.assign(current(), {
      sha256: preview.sha256, confirm: true,
    });
    const host = document.getElementById("export-preview-host");
    if (host) host.innerHTML = busyHtml(page.writing_label);
    postJson(WRITE_PATH, options).then((result) => {
      busy = false;
      if (host) host.innerHTML = writtenHtml(result);
      preview = null;
      previewedKey = null;
    });
  }

  // --- load -----------------------------------------------------------------

  function errorState() {
    panel.classList.remove("pending");
    panel.innerHTML = '<div class="page-state" data-state="error" role="alert">' +
      `<p class="state-word">${esc((page && page.error_view && page.error_view.title) || "The export page could not load.")}</p>` +
      `<p class="state-why">${esc((page && page.error_view && page.error_view.why) || "The dashboard server may still be starting.")}</p>` +
      '<button id="export-retry" type="button">Retry</button></div>';
  }

  function load() {
    panel.classList.remove("pending");
    panel.innerHTML = busyHtml("Loading the export options…");
    getJson(OPTIONS_PATH).then((payload) => {
      if (!payload) { errorState(); return; }
      page = payload;
      paint();
      previewExport();
    });
  }

  panel.addEventListener("click", (event) => {
    if (event.target.id === "export-retry") load();
  });

  load();
})();
