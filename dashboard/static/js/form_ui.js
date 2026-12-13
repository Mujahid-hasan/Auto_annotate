// dashboard/static/js/form_ui.js - shared renderer for the three workflow forms.
// Every label, help line, unit, default, summary, result and state string is
// built by dashboard/forms.py; this module only maps the payload to DOM and
// marshals form values back. It formats no number and invents no text.
(function () {
  "use strict";
  const { escapeHtml: esc } = window.Dash;

  const ATTR = (value) => esc(value == null ? "" : value);

  function each(list, fn) { return (list || []).map(fn).join(""); }

  function fieldHtml(field) {
    const id = ATTR(field.id);
    let control;
    if (field.kind === "choice" || field.kind === "one") {
      control = `<select id="${id}">` + each(field.choices, (choice) =>
        `<option value="${ATTR(choice.value)}"${choice.selected ? " selected" : ""}>` +
        `${esc(choice.label)}</option>`) + "</select>";
    } else if (field.kind === "list") {
      control = `<span class="field-choices">` + each(field.choices, (choice) =>
        `<label class="field-choice"><input type="checkbox" value="${ATTR(choice.value)}"` +
        `${choice.selected ? " checked" : ""}> ${esc(choice.label)}</label>`) + "</span>";
    } else if (field.kind === "bool") {
      control = `<input id="${id}" type="checkbox"${field.value ? " checked" : ""}>`;
    } else if (field.kind === "int" || field.kind === "float") {
      const bounds = (field.min != null ? ` min="${ATTR(field.min)}"` : "") +
        (field.max != null ? ` max="${ATTR(field.max)}"` : "") +
        (field.step != null ? ` step="${ATTR(field.step)}"` : "");
      control = `<input id="${id}" type="number"${bounds} value="${ATTR(field.value)}">`;
    } else {
      control = `<input id="${id}" type="text" value="${ATTR(field.value)}"` +
        (field.placeholder ? ` placeholder="${ATTR(field.placeholder)}"` : "") + ">";
    }
    const help = field.help ? `<span class="field-help">${esc(field.help)}</span>` : "";
    const unit = field.unit ? `<span class="field-unit">${esc(field.unit)}</span>` : "";
    const def = field.default_text
      ? `<span class="field-default"${field.is_default ? ' data-default="true"' : ""}>` +
        `${esc(field.default_text)}</span>` : "";
    return `<label class="form-field" data-field="${ATTR(field.key)}" data-kind="${ATTR(field.kind)}">` +
      `<span class="field-label">${esc(field.label)}` +
      `${field.is_default ? ' <span class="field-tag">default</span>' : ""}</span>` +
      `<span class="field-control">${control}${unit}</span>` +
      `${help}${def}</label>`;
  }

  function decisionHtml(decision, index) {
    return `<fieldset class="form-decision" data-decision="${index + 1}">` +
      `<legend>${esc(decision.legend)}</legend>` +
      `<p class="decision-help">${esc(decision.help)}</p>` +
      each(decision.fields, fieldHtml) + "</fieldset>";
  }

  function advancedHtml(advanced) {
    if (!advanced || !advanced.groups.length) return "";
    return `<details class="form-advanced"><summary>${esc(advanced.summary)}</summary>` +
      `<div class="advanced-body">` + each(advanced.groups, (group) =>
        `<fieldset class="form-group"><legend>${esc(group.legend)}</legend>` +
        each(group.fields, fieldHtml) + "</fieldset>") + "</div></details>";
  }

  // The one page-level disclosure a form can hoist out of its own column
  // (inference's Model block, shared by both tabs).
  function renderAdvanced(host, advanced) {
    host.innerHTML = advancedHtml(advanced);
  }

  function renderForm(host, form) {
    host.innerHTML =
      each(form.decisions, decisionHtml) +
      advancedHtml(form.advanced) +
      `<div class="form-actions">` +
      `<button type="button" data-preview>${esc(form.actions.preview)}</button>` +
      `<button type="button" data-confirm disabled>${esc(form.actions.confirm)}</button>` +
      `<span class="form-action-note" data-action-note>${esc(form.actions.confirm_hint || "")}</span>` +
      "</div>";
    host.dataset.target = form.target || "";
  }

  // Every field the server sent, in render order: decisions, the tab's own
  // Advanced groups, then the shared Model block when the page hoists one.
  function formFields(form) {
    const fields = [];
    (form.decisions || []).forEach((d) => fields.push(...d.fields));
    (form.advanced && form.advanced.groups || []).forEach((g) => fields.push(...g.fields));
    (form.model && form.model.groups || []).forEach((g) => fields.push(...g.fields));
    return fields;
  }

  // The values the form would send, typed exactly like the field kinds say.
  // Empty nullable fields become null (the server's "cleared"), an empty
  // number is omitted so the server keeps its own value. ``extraRoot`` holds a
  // shared block rendered outside the form column (inference's Model fields).
  function collect(form, root, extraRoot) {
    const values = {};
    formFields(form).forEach((field) => {
      const wrap = root.querySelector(`[data-field="${field.key}"]`) ||
        (extraRoot && extraRoot.querySelector(`[data-field="${field.key}"]`));
      if (!wrap) return;
      if (field.kind === "list") {
        values[field.key] = [...wrap.querySelectorAll("input[type=checkbox]")]
          .filter((input) => input.checked).map((input) => input.value);
      } else if (field.kind === "one") {
        const select = wrap.querySelector("select");
        values[field.key] = select && select.value ? [select.value] : [];
      } else if (field.kind === "choice") {
        const select = wrap.querySelector("select");
        values[field.key] = select ? select.value : "";
      } else if (field.kind === "bool") {
        const input = wrap.querySelector("input");
        values[field.key] = !!(input && input.checked);
      } else if (field.kind === "int" || field.kind === "float") {
        const input = wrap.querySelector("input");
        if (input && input.value !== "") values[field.key] = Number(input.value);
      } else {
        const input = wrap.querySelector("input");
        const value = input ? input.value : "";
        values[field.key] = (field.nullable && value === "") ? null : value;
      }
    });
    return values;
  }

  function factsHtml(facts) {
    if (!facts || !facts.length) return "";
    return `<dl class="summary-facts">` + each(facts, (fact) =>
      `<div class="summary-fact"><dt>${esc(fact.k)}</dt><dd>${esc(fact.v)}</dd></div>`) +
      "</dl>";
  }

  function checksHtml(rows) {
    if (!rows || !rows.length) return "";
    return `<table class="data summary-checks"><thead><tr><th>Allowlist</th>` +
      `<th>Value</th></tr></thead><tbody>` + each(rows, (row) =>
        `<tr><td>${esc(row.k)}</td><td>${esc(row.v)}</td></tr>`) + "</tbody></table>";
  }

  function imageHtml(image) {
    if (!image) return "";
    if (image.src) {
      return `<figure class="form-image"><img class="form-image-preview" ` +
        `src="${ATTR(image.src)}" alt="${ATTR(image.alt)}">` +
        `<figcaption>${esc(image.alt || "")}</figcaption></figure>`;
    }
    return `<p class="form-image-note">${esc(image.note || "")}</p>`;
  }

  function promptHtml(prompt) {
    if (!prompt) return "";
    return `<p class="summary-prompt-label">Prompt fingerprint ` +
      `<code title="${ATTR(prompt.full)}">${esc(prompt.short)}</code></p>` +
      `<details class="summary-prompt"><summary>Prompt text</summary>` +
      `<pre>${esc(prompt.text || "")}</pre></details>`;
  }

  function renderPreview(host, summary) {
    const details = summary.details || {};
    let detailHtml = "";
    if (details.argv) {
      detailHtml += `<p class="summary-detail-label">Exact command</p>` +
        `<pre class="summary-argv">${esc(details.argv)}</pre>`;
    }
    detailHtml += checksHtml(details.checks);
    if (details.fingerprint) {
      detailHtml += `<p class="summary-fingerprint">Preview fingerprint ` +
        `<code title="${ATTR(details.fingerprint.full)}">` +
        `${esc(details.fingerprint.short)}</code></p>`;
    }
    host.innerHTML = `<div class="preview-summary" data-preview-summary>` +
      `<p class="summary-headline">${esc(summary.headline)}</p>` +
      factsHtml(summary.facts) + imageHtml(summary.image) + promptHtml(summary.prompt) +
      (detailHtml ? `<details class="summary-details"><summary>Exact command and ` +
        `checks</summary>${detailHtml}</details>` : "") + "</div>";
  }

  function teachingHtml(empty) {
    if (!empty) return "";
    const action = empty.action
      ? `<a class="teach-action" href="${ATTR(empty.action.href)}">` +
        `${esc(empty.action.label)}</a>` : "";
    const what = empty.what ? `<p class="teach-what">${esc(empty.what)}</p>` : "";
    return `<div class="teaching-empty"><h4>${esc(empty.title)}</h4>` +
      what + `<p class="teach-why">${esc(empty.why)}</p>${action}</div>`;
  }

  function resultRowsHtml(rows) {
    if (!rows || !rows.length) return "";
    return `<div class="result-rows">` + each(rows, (row) =>
      `<div class="result-row">` + each(row.cells, (cell) =>
        `<span class="result-cell"${cell.tone ? ` data-tone="${ATTR(cell.tone)}"` : ""}>` +
        `<b>${esc(cell.k)}</b> ${esc(cell.v)}</span>`) + "</div>") + "</div>";
  }

  function resultViewHtml(view) {
    const tone = view.state && view.state !== "ok"
      ? ` data-tone="${view.state === "refused" ? "warning" : "error"}"` : "";
    const status = view.status
      ? `<span class="result-status" data-tone="${ATTR(view.status.tone)}">` +
        `${esc(view.status.label)}</span>` : "";
    let html = `<div class="result-view"${tone}>` +
      `<div class="result-head">${status}<h3 class="result-headline">` +
      `${esc(view.headline || view.title || "")}</h3></div>`;
    if (view.reason) html += `<p class="result-reason">${esc(view.reason)}</p>`;
    html += factsHtml(view.facts);
    if (view.agreement) {
      html += `<div class="result-agreement"><span class="agreement-value">` +
        `${esc(view.agreement.value)}</span><span class="agreement-detail">` +
        `${esc(view.agreement.detail)}</span></div>`;
    }
    // Fingerprints are provenance, read once: one disclosure, never a row of
    // hashes in the open panel.
    const hashes = [];
    if (view.prompt) {
      hashes.push(`<p class="result-prompt">Prompt fingerprint ` +
        `<code title="${ATTR(view.prompt.full)}">${esc(view.prompt.short)}</code></p>`);
    }
    if (view.fingerprints) {
      hashes.push(`<dl class="summary-facts">` + each(view.fingerprints, (row) =>
        `<div class="summary-fact"><dt>${esc(row.k)}</dt>` +
        `<dd><code title="${ATTR(row.sha.full)}">${esc(row.sha.short)}</code></dd></div>`) +
        `</dl>`);
    }
    if (hashes.length) {
      const count = (view.prompt ? 1 : 0) + (view.fingerprints || []).length;
      html += `<details class="result-hashes"><summary>Fingerprints ` +
        `(${count})</summary>` + hashes.join("") + `</details>`;
    }
    html += resultRowsHtml(view.rows);
    if (view.detail) {
      html += `<dl class="summary-facts result-detail">` + each(view.detail, (row) =>
        `<div class="summary-fact"><dt>${esc(row.k)}</dt>` +
        `<dd>${esc(row.v)}</dd></div>`) + `</dl>`;
    }
    html += teachingHtml(view.empty);
    if (view.output && view.output.path) {
      html += `<p class="result-output">Results file <code>${esc(view.output.path)}</code></p>`;
    }
    if (view.note) html += `<p class="result-note">${esc(view.note)}</p>`;
    if (view.links) {
      html += `<div class="result-links">` + each(view.links, (link) =>
        `<a href="${ATTR(link.href)}">${esc(link.label)}</a>`) + "</div>";
    }
    if (view.links_note) html += `<p class="result-note">${esc(view.links_note)}</p>`;
    return html + "</div>";
  }

  function renderResult(host, view) {
    host.innerHTML = resultViewHtml(view);
  }

  function renderLast(host, last) {
    if (!last) { host.innerHTML = ""; return; }
    if (last.empty) { host.innerHTML = teachingHtml(last.empty); return; }
    host.innerHTML = resultViewHtml({...last, headline: last.title});
  }

  function numberChips(numbers) {
    return each(numbers, (number) =>
      `<span class="history-number"><b>${esc(number.k)}</b> ${esc(number.v)}</span>`);
  }

  function renderHistory(host, history, expandable) {
    if (!history) { host.innerHTML = ""; return; }
    const rows = history.rows || [];
    if (!rows.length) {
      host.innerHTML = `<p class="history-empty">${esc(history.empty || "")}</p>`;
      return;
    }
    host.innerHTML = each(rows, (row, index) => {
      const detail = row.detail && row.detail.length
        ? `<div class="history-detail" id="history-detail-${index}" hidden>` +
          `<dl class="summary-facts">` + each(row.detail, (item) =>
            `<div class="summary-fact"><dt>${esc(item.k)}</dt>` +
            `<dd>${esc(item.v)}</dd></div>`) + "</dl>" +
          `<a href="${ATTR(row.href)}">Open run report</a></div>` : "";
      const toggle = expandable && row.detail && row.detail.length
        ? `<button type="button" class="history-toggle" data-history-toggle="${index}" ` +
          `aria-expanded="false" aria-controls="history-detail-${index}">` +
          `${esc(row.status_label || "Details")}</button>`
        : `<a class="history-link" href="${ATTR(row.href)}">` +
          `${esc(row.status_label || "Open")}</a>`;
      return `<div class="history-row" data-history-row="${index}">` +
        `<span class="history-when">${esc(row.when_label || "")}</span>` +
        `<span class="history-id">${esc(row.id)}</span>` +
        `<span class="history-action">${esc(row.action_label || "")}</span>` +
        `<span class="history-duration">${esc(row.duration_label || "")}</span>` +
        `<span class="history-numbers">${numberChips(row.numbers)}</span>` +
        toggle + detail + "</div>";
    });
    if (expandable) {
      host.querySelectorAll("[data-history-toggle]").forEach((button) => {
        button.addEventListener("click", () => {
          const detail = host.querySelector(
            `#history-detail-${button.dataset.historyToggle}`);
          const open = button.getAttribute("aria-expanded") === "true";
          button.setAttribute("aria-expanded", String(!open));
          if (detail) detail.hidden = open;
        });
      });
    }
  }

  function state(host, kind, text, retry) {
    if (kind === "loading") {
      host.innerHTML = `<div class="form-state" data-state="loading">${esc(text)}</div>`;
    } else if (kind === "error") {
      host.innerHTML = `<div class="form-state form-error" data-state="error">` +
        `<p>${esc(text)}</p>` +
        (retry ? `<button type="button" data-retry>Retry</button>` : "") + "</div>";
    } else {
      host.innerHTML = `<div class="form-state" data-state="${ATTR(kind)}">${esc(text)}</div>`;
    }
  }

  window.FormUI = { renderForm, renderAdvanced, collect, formFields, renderPreview,
                    renderResult, renderLast, renderHistory, state };
})();
