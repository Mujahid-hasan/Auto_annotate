// dashboard/static/js/pages/results.js — the smallest view that answers
// "which model wins against baseline?", with every other view behind a control.
(function () {
  "use strict";
  const { escapeHtml: esc, numOrNull, getJson } = window.Dash;
  const EVENTS_PATH = "/api/events"; // page-owned endpoint literal asserted by the contract
  const SETTINGS_PATH = "/api/settings/classifier";

  let last = null;
  let selectedModel = null;

  function rows(list, columns) {
    return (list || []).map((r) => {
      const metrics = r.metrics || {};
      const base = typeof r.label === "string" && r.label === "current baseline";
      let cells = `<td>${esc(r.model || "unknown")} · ${esc(r.label || "unlabelled")}` +
        `${base ? " BASELINE · PINNED" : ""}</td>` +
        `<td>${esc(r.seed == null ? "seed ?" : r.seed)}</td>`;
      if (columns.indexOf("AP_PR_AUC") >= 0) {
        cells += `<td class="num">${numOrNull(metrics.AP_PR_AUC)}</td>`;
      }
      if (columns.indexOf("AP_delta_vs_baseline") >= 0) {
        cells += `<td class="num">${numOrNull(metrics.AP_delta_vs_baseline)}</td>`;
      }
      return `<tr${base ? ' data-baseline="true"' : ""}>${cells}</tr>`;
    }).join("");
  }

  function table(title, list, columns) {
    let head = "<th>model</th><th>seed</th>";
    if (columns.indexOf("AP_PR_AUC") >= 0) head += "<th>AP PR-AUC</th>";
    if (columns.indexOf("AP_delta_vs_baseline") >= 0) head += "<th>Δ AP</th>";
    return `<h3>${esc(title)}</h3><table class="data">` +
      `<thead><tr>${head}</tr></thead>` +
      `<tbody>${rows(list || [], columns)}</tbody></table>`;
  }

  function drawer(settings) {
    if (!settings) return "";
    const columns = (settings.metric_columns || []).map((m) =>
      `<label class="metric-column"><input type="checkbox" data-metric="${esc(m)}" checked>` +
      ` ${esc(m)}</label>`).join(" ");
    const files = (settings.score_files || []).concat(settings.curve_files || []);
    return `<details id="settings-drawer" class="settings-results"><summary>Comparison settings</summary>` +
      `<p class="muted">Metric columns shown: ${columns || "none available"}</p>` +
      `<p class="muted">Allowlisted sources: ${esc(files.join(", ") || "none")}</p>` +
      `<p class="muted">Baseline label: ${esc(settings.baseline_label || "current baseline")}</p></details>`;
  }

  function allRows(c) {
    return [...(c && c.primary ? c.primary : []), ...(c && c.secondary ? c.secondary : [])];
  }

  function candidates(c) {
    return [...new Set(allRows(c)
      .filter((r) => r && r.label !== "current baseline" && r.model)
      .map((r) => r.model))].sort();
  }

  function baselineAp(c) {
    const base = (c && c.baseline) || {};
    if (typeof base.AP_PR_AUC === "number") return base.AP_PR_AUC;
    const row = allRows(c).find((r) => r && r.label === "current baseline");
    return row && row.metrics ? row.metrics.AP_PR_AUC : null;
  }

  function decisionRow(c, model, columns) {
    const base = (c && c.baseline) || {};
    const baseAp = baselineAp(c);
    const row = allRows(c).find((r) => r && r.model === model &&
                                r.label !== "current baseline");
    const metrics = (row && row.metrics) || {};
    const ap = metrics.AP_PR_AUC;
    const delta = (typeof ap === "number" && typeof baseAp === "number")
      ? Math.round((ap - baseAp) * 10000) / 10000 : null;
    let cells = `<td>${esc(base.model || "baseline not recorded")} = ` +
      `${esc(base.label || "current baseline")}</td><td class="num">${numOrNull(baseAp)}</td>` +
      `<td>${esc(model)}</td><td class="num">${numOrNull(ap)}</td>` +
      `<td class="num">${numOrNull(delta)}</td>`;
    if (columns && columns.length > 2) {
      cells += columns.slice(2).map((key) =>
        `<td class="num">${numOrNull(metrics[key])}</td>`).join("");
    }
    return `<tr data-baseline="true">${cells}</tr>`;
  }

  function decisionTable(c, model, columns) {
    return `<table class="data"><thead><tr><th>baseline</th><th>baseline AP</th>` +
      `<th>selected model</th><th>AP PR-AUC</th><th>Δ AP</th>` +
      (columns || []).slice(2).map((key) => `<th>${esc(key)}</th>`).join("") +
      `</tr></thead><tbody>${decisionRow(c, model, columns)}</tbody></table>`;
  }

  function paint(c, events, settings) {
    const panel = document.getElementById("results-panel");
    if (!c || c.status === "unavailable") {
      panel.innerHTML =
        `<p class="muted">${esc((c && c.message) || "classifier backend unavailable")}</p>` +
        drawer(settings);
      return;
    }
    const columns = (settings && settings.metric_columns) || ["AP_PR_AUC", "AP_delta_vs_baseline"];
    const names = candidates(c);
    if (!selectedModel || names.indexOf(selectedModel) < 0) selectedModel = names[0] || null;
    const options = names.map((name) =>
      `<option value="${esc(name)}"${name === selectedModel ? " selected" : ""}>` +
      `${esc(name)}</option>`).join("");
    const selector = names.length
      ? `<label>Model <select id="model-select">${options}</select></label>`
      : `<p class="muted">no candidate model recorded</p>`;
    const inflight = c.in_flight || [];
    const eager = selectedModel ? decisionTable(c, selectedModel, columns)
      : '<p class="empty-state">no scored candidate to compare yet</p>';

    panel.innerHTML =
      '<h2>Model decision</h2>' +
      `<div class="settings-results"><div class="settings">${selector}` +
      `<p class="muted">Baseline: ${esc((c.baseline || {}).label || "current baseline")}</p>` +
      `<a href="/classifier/analysis">Open graph views →</a></div>` +
      `<div class="results">${eager}` +
      `<p class="muted">Δ AP is AP_delta_vs_baseline · for this grouped split · ` +
      `per-seed values (not averaged) · current baseline is pinned, not re-derived.</p>` +
      (inflight.length
        ? '<h3>In flight - not yet scored</h3><table class="data"><tbody>' +
          inflight.map((r) => `<tr><td>${esc(r.model || "run")}</td>` +
            `<td>in flight - not yet scored</td></tr>`).join("") + '</tbody></table>'
        : '<p class="muted">In flight - not yet scored</p>') +
      '</div></div>' +
      `<details class="decision-extra"><summary>Show all models and tables</summary>` +
      table("PRIMARY — frozen production recipe", c.primary, columns) +
      table("SECONDARY — labelled ablations", c.secondary, columns) +
      `<details><summary>Audit trail</summary><table class="data"><tbody>` +
      (events || []).slice(-8).map((e) => `<tr><td>${esc(e.ts)}</td>` +
        `<td>${esc(e.action)} ${esc(e.target || "")}</td>` +
        `<td>${esc(e.result || "")}</td></tr>`).join("") +
      `</tbody></table></details></details>` +
      drawer(settings);

    const modelSelect = document.getElementById("model-select");
    if (modelSelect) {
      modelSelect.addEventListener("change", () => {
        selectedModel = modelSelect.value;
        paint(c, events, settings);
      });
    }
    panel.querySelectorAll(".metric-column input").forEach((box) => {
      box.addEventListener("change", () => {
        const next = [];
        panel.querySelectorAll(".metric-column input").forEach((b) => {
          if (b.checked) next.push(b.dataset.metric);
        });
        paint(c, events, Object.assign({}, settings, { metric_columns: next }));
      });
    });
  }

  Promise.all([getJson("/api/classifier"), getJson(EVENTS_PATH + "?tail=20"),
               getJson(SETTINGS_PATH)]).then(([c, e, s]) => {
    last = [c, Array.isArray(e) ? e : [], s];
    paint(last[0], last[1], last[2]);
  });
})();
