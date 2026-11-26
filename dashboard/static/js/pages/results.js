// dashboard/static/js/pages/results.js — score tables, pinned baseline, in-flight rows.
(function () {
  "use strict";
  const { escapeHtml: esc, numOrNull, chip, getJson } = window.Dash;
  const EVENTS_PATH = "/api/events"; // page-owned endpoint literal asserted by the contract test
  const SETTINGS_PATH = "/api/settings/classifier";

  let last = null;

  function rows(list, columns) {
    return (list || []).map((r) => {
      const metrics = r.metrics || {};
      const base = typeof r.label === "string" && r.label === "current baseline";
      let cells = `<td>${esc(r.model || "unknown")} · ${esc(r.label || "unlabelled")}` +
        `${base ? " " + chip("BASELINE · PINNED", "baseline", "▮") : ""}</td>` +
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
      `<p class="muted">Baseline label: ${esc(settings.baseline_label || "current baseline")}` +
      ` · source selection writes belong to the settings endpoint in a later plan.</p></details>`;
  }

  function paint(c, events, settings) {
    // Deviation from the plan: /api/classifier returns a truthy payload with
    // status "unavailable" and empty tables; guard on that as well so honest
    // placeholder text is shown instead of a contradictory baseline legend.
    const panel = document.getElementById("results-panel");
    if (!c || c.status === "unavailable") {
      panel.innerHTML =
        `<p class="muted">${esc((c && c.message) || "classifier backend unavailable")}</p>` +
        drawer(settings);
      return;
    }
    const columns = (settings && settings.metric_columns) || ["AP_PR_AUC", "AP_delta_vs_baseline"];
    const primary = c.primary || [];
    const secondary = c.secondary || [];
    const inflight = c.in_flight || [];
    const candidates = [...new Set([...primary, ...secondary]
      .filter((r) => r && r.label !== "current baseline" && r.model)
      .map((r) => r.model))];
    const base = c.baseline || {};
    const inFlightHtml = inflight.length
      ? `<h3>In flight - not yet scored</h3><table class="data"><tbody>` +
        inflight.map((r) => `<tr><td>${esc(r.model || "run")}</td>` +
          `<td>in flight - not yet scored</td></tr>`).join("") +
        `</tbody></table>`
      : '<p class="muted">In flight - not yet scored</p>';
    panel.innerHTML =
      `<p class="muted">${esc(base.model || "baseline not recorded")} = ` +
      `${esc(base.label || "current baseline")}` +
      `${candidates.length ? " · candidates: " + esc(candidates.join(", ")) : ""}</p>` +
      table("PRIMARY — frozen production recipe", primary, columns) +
      table("SECONDARY — labelled ablations", secondary, columns) +
      inFlightHtml +
      `<p class="muted">Δ AP is AP_delta_vs_baseline · for this grouped split · ` +
      `per-seed values (not averaged) · current baseline is pinned, not re-derived.</p>` +
      `<h3>Audit tail</h3><table class="data"><tbody>` +
      (events || []).slice(-8).map((e) => `<tr><td>${esc(e.ts)}</td>` +
        `<td>${esc(e.action)} ${esc(e.target || "")}</td>` +
        `<td>${esc(e.result || "")}</td></tr>`).join("") + `</tbody></table>` +
      drawer(settings);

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
