// dashboard/static/js/pages/results.js — score tables, pinned baseline, in-flight rows.
(function () {
  "use strict";
  const { escapeHtml: esc, numOrNull, chip, getJson } = window.Dash;
  const EVENTS_PATH = "/api/events"; // page-owned endpoint literal asserted by the contract test

  function rows(list) {
    return (list || []).map((r) => {
      const metrics = r.metrics || {};
      const base = typeof r.label === "string" && r.label === "current baseline";
      return `<tr${base ? ' data-baseline="true"' : ""}>` +
        `<td>${esc(r.model || "unknown")} · ${esc(r.label || "unlabelled")}` +
        `${base ? " " + chip("BASELINE · PINNED", "baseline", "▮") : ""}</td>` +
        `<td>${esc(r.seed == null ? "seed ?" : r.seed)}</td>` +
        `<td class="num">${numOrNull(metrics.AP_PR_AUC)}</td>` +
        `<td class="num">${numOrNull(metrics.AP_delta_vs_baseline)}</td></tr>`;
    }).join("");
  }

  function table(title, list) {
    return `<h3>${esc(title)}</h3><table class="data">` +
      `<thead><tr><th>model</th><th>seed</th><th>AP PR-AUC</th><th>Δ AP</th></tr></thead>` +
      `<tbody>${rows(list || [])}</tbody></table>`;
  }

  function render(c, events) {
    // Deviation from the plan: /api/classifier returns a truthy payload with
    // status "unavailable" and empty tables; guard on that as well so honest
    // placeholder text is shown instead of a contradictory baseline legend.
    if (!c || c.status === "unavailable") {
      document.getElementById("results-panel").innerHTML =
        `<p class="muted">${esc((c && c.message) || "classifier backend unavailable")}</p>`;
      return;
    }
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
    document.getElementById("results-panel").innerHTML =
      `<p class="muted">${esc(base.model || "baseline not recorded")} = ` +
      `${esc(base.label || "current baseline")}` +
      `${candidates.length ? " · candidates: " + esc(candidates.join(", ")) : ""}</p>` +
      table("PRIMARY — frozen production recipe", primary) +
      table("SECONDARY — labelled ablations", secondary) +
      inFlightHtml +
      `<p class="muted">Δ AP is AP_delta_vs_baseline · for this grouped split · ` +
      `per-seed values (not averaged) · current baseline is pinned, not re-derived.</p>` +
      `<h3>Audit tail</h3><table class="data"><tbody>` +
      (events || []).slice(-8).map((e) => `<tr><td>${esc(e.ts)}</td>` +
        `<td>${esc(e.action)} ${esc(e.target || "")}</td>` +
        `<td>${esc(e.result || "")}</td></tr>`).join("") + `</tbody></table>`;
  }

  Promise.all([getJson("/api/classifier"), getJson(EVENTS_PATH + "?tail=20")]).then(([c, e]) => {
    render(c, Array.isArray(e) ? e : []);
  });
})();
