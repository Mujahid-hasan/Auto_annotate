// dashboard/static/js/pages/analysis.js — PR, confusion, latency, VRAM in own tiles.
(function () {
  "use strict";
  const { escapeHtml: esc, numOrNull, getJson } = window.Dash;

  // Same alias discipline as the incumbent renderers: the source file decides
  // the field name, and an unmeasured field renders null, never 0.
  function value(obj, names) {
    if (!obj || typeof obj !== "object") return null;
    for (const name of names) {
      const v = obj[name];
      if (typeof v === "number" && Number.isFinite(v)) return v;
    }
    return null;
  }

  function prSection(entries) {
    const tiles = [];
    for (const entry of Array.isArray(entries) ? entries : []) {
      // Deviation from the plan: guard malformed payloads so one bad chart field
      // cannot blank the whole analysis panel (the backend passes shapes through).
      const points = (entry && entry.payload && entry.payload.points) || [];
      if (!Array.isArray(points) || !points.length) continue;
      const pts = points.map((p) => {
        const r = Array.isArray(p) ? p[0] : p.recall;
        const q = Array.isArray(p) ? p[1] : p.precision;
        return `${(Math.max(0, Math.min(1, r)) * 300).toFixed(1)},` +
               `${(60 - Math.max(0, Math.min(1, q)) * 60).toFixed(1)}`;
      }).join(" ");
      tiles.push(`<div class="spec-tile"><h5>${esc(entry.key)}</h5>` +
        `<svg viewBox="0 0 300 60" role="img" aria-label="PR curve ${esc(entry.key)}">` +
        `<line class="chart-grid" x1="0" y1="0" x2="300" y2="0"></line>` +
        `<line class="chart-grid" x1="0" y1="30" x2="300" y2="30"></line>` +
        `<text class="chart-axis" x="2" y="8">precision 1.0</text>` +
        `<text class="chart-axis" x="2" y="38">0.5</text>` +
        `<polyline class="chart-line" points="${esc(pts)}"></polyline></svg>` +
        `<p class="muted">recall 0 → 1 · ${points.length} points</p></div>`);
    }
    return `<h3>PR CURVES</h3>` + (tiles.length
      ? `<div class="spec-tiles">${tiles.join("")}</div>`
      : '<p class="muted">no chart data recorded</p>');
  }

  function confusion(entries) {
    const tiles = [];
    for (const entry of Array.isArray(entries) ? entries : []) {
      const payload = (entry && entry.payload) || {};
      const groups = [["pooled", payload.pooled]];
      if (payload.per_site && typeof payload.per_site === "object") {
        for (const [site, counts] of Object.entries(payload.per_site)) {
          groups.push([`per-site · ${site}`, counts]);
        }
      }
      for (const [name, counts] of groups) {
        if (!counts) continue;
        const cells = ["TP", "FP", "FN", "TN"].map((k) =>
          `<div class="cm-cell"><b>${esc(numOrNull(counts[k]))}</b><span>${k}</span></div>`).join("");
        tiles.push(`<div class="spec-tile"><h5>${esc(entry.key)} · ${esc(name)}</h5>` +
          `<div class="cm-grid">${cells}</div></div>`);
      }
    }
    return `<h3>CONFUSION MATRICES</h3>` + (tiles.length
      ? `<div class="spec-tiles">${tiles.join("")}</div>`
      : '<p class="muted">no chart data recorded</p>');
  }

  function bars(title, entries, aliasSets, unit, note) {
    const rows = [];
    for (const entry of Array.isArray(entries) ? entries : []) {
      for (const aliases of aliasSets) {
        const v = value(entry && entry.payload, aliases);
        rows.push(`<div class="bar-row"><span class="muted">${esc(entry.key)} · ${esc(aliases[0])}</span>` +
          `<span class="bar-value num">${numOrNull(v)} ${esc(unit)}</span></div>`);
      }
    }
    return `<h3>${esc(title)}</h3>` + (rows.length ? rows.join("")
      : `<p class="muted">no chart data recorded${note ? " · " + esc(note) : ""}</p>`);
  }

  Promise.all([getJson("/api/classifier"), getJson("/api/metrics"),
               getJson("/api/charts"),
               getJson("/api/curve?key=crop-verification%2Ftelehandler")]).then(([c, metrics, charts, curve]) => {
    document.getElementById("analysis-panel").innerHTML =
      prSection(c && c.pr_curves) + confusion(c && c.confusion_matrices) +
      bars("LATENCY", c && c.latency, [
        ["p50", "p50_ms", "latency_p50_ms"],
        ["p90", "p90_ms", "latency_p90_ms"],
        ["p99", "p99_ms", "latency_p99_ms"],
      ], "ms", "p50 p90 p99") +
      bars("PEAK VRAM — ALLOC vs RESERVED", c && c.vram, [
        ["alloc", "peak_allocated_MiB", "peak_alloc_MiB", "peak_VRAM_alloc_MiB", "alloc_MiB"],
        ["reserved", "peak_reserved_MiB", "peak_VRAM_reserved_MiB", "reserved_MiB"],
      ], "MiB", "allocator footprint, not the fit criterion") +
      `<p class="muted">fit criterion and pooled/per-site counts come from the results file; ` +
      `unmeasured values are null (status: not_measured). ` +
      `${curve ? "Dial curve available." : "Dial curve unavailable."} ` +
      `${charts ? "Chart payload loaded." : "Chart payload unavailable."}</p>`;
  });
})();
