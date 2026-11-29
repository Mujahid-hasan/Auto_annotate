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

  function prSection(entries, width) {
    const w = width;
    const tiles = [];
    for (const entry of Array.isArray(entries) ? entries : []) {
      // Deviation from the plan: guard malformed payloads so one bad chart field
      // cannot blank the whole analysis panel (the backend passes shapes through).
      const points = (entry && entry.payload && entry.payload.points) || [];
      if (!Array.isArray(points) || !points.length) continue;
      const pts = points.map((p) => {
        const r = Array.isArray(p) ? p[0] : p.recall;
        const q = Array.isArray(p) ? p[1] : p.precision;
        return `${(Math.max(0, Math.min(1, r)) * w).toFixed(1)},` +
               `${(60 - Math.max(0, Math.min(1, q)) * 60).toFixed(1)}`;
      }).join(" ");
      tiles.push(`<div class="spec-tile"><h5>${esc(entry.key)}</h5>` +
        `<svg viewBox="0 0 ${w} 60" class="pr-chart" role="img" aria-label="PR curve ${esc(entry.key)}">` +
        `<line class="chart-grid" x1="0" y1="0" x2="${w}" y2="0"></line>` +
        `<line class="chart-grid" x1="0" y1="30" x2="${w}" y2="30"></line>` +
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

  function vram(entries) {
    const tiles = [];
    const allocAliases = ["peak_allocated_MiB", "peak_alloc_MiB", "peak_VRAM_alloc_MiB", "alloc_MiB"];
    const reservedAliases = ["peak_reserved_MiB", "peak_VRAM_reserved_MiB", "reserved_MiB"];
    for (const entry of Array.isArray(entries) ? entries : []) {
      const alloc = value(entry && entry.payload, allocAliases);
      const reserved = value(entry && entry.payload, reservedAliases);
      if (alloc == null && reserved == null) continue;
      const max = Math.max(alloc || 0, reserved || 0, 1);
      const allocWidth = ((alloc || 0) / max * 100).toFixed(1);
      const reservedWidth = ((reserved || 0) / max * 100).toFixed(1);
      tiles.push(`<div class="spec-tile"><h5>${esc(entry.key)}</h5>` +
        `<div class="vram-track" role="img" aria-label="alloc ${numOrNull(alloc)} MiB, ` +
        `reserved ${numOrNull(reserved)} MiB">` +
        `<div class="vram-reserved" style="width:${reservedWidth}%"></div>` +
        `<div class="vram-alloc" style="width:${allocWidth}%"></div></div>` +
        `<p class="muted">alloc ${numOrNull(alloc)} MiB · reserved ${numOrNull(reserved)} MiB</p></div>`);
    }
    return `<h3>PEAK VRAM — ALLOC vs RESERVED</h3>` + (tiles.length
      ? `<div class="spec-tiles">${tiles.join("")}</div>`
      : `<p class="muted">no chart data recorded · allocator footprint, not the fit criterion</p>`);
  }

  let lastPayloads = null;
  let view = "few";         // important few | detailed | all
  let modelFilter = "all";

  function modelOf(entry) {
    return String((entry && entry.key) || "").split("|")[0] || "unknown";
  }

  function visible(entries, baseline) {
    let rows = Array.isArray(entries) ? entries.slice() : [];
    if (modelFilter !== "all") rows = rows.filter((e) => modelOf(e) === modelFilter);
    // The baseline is always the first read; nothing is reordered or invented.
    rows.sort((a, b) => (modelOf(b) === baseline) - (modelOf(a) === baseline));
    const limit = view === "few" ? 3 : (view === "detailed" ? 8 : rows.length);
    return rows.slice(0, limit);
  }

  function controls(c) {
    const sources = [c && c.pr_curves, c && c.confusion_matrices,
                     c && c.latency, c && c.vram];
    const models = [...new Set(sources.reduce((all, rows) =>
      all.concat((Array.isArray(rows) ? rows : []).map(modelOf)), []))].sort();
    const options = models.map((name) =>
      `<option value="${esc(name)}"${name === modelFilter ? " selected" : ""}>` +
      `${esc(name)}</option>`).join("");
    return `<div class="view-select"><label>Model <select id="analysis-model">` +
      `<option value="all"${modelFilter === "all" ? " selected" : ""}>all models</option>` +
      `${options}</select></label>` +
      `<label>View <select id="analysis-view">` +
      `<option value="few"${view === "few" ? " selected" : ""}>important few</option>` +
      `<option value="detailed"${view === "detailed" ? " selected" : ""}>detailed</option>` +
      `<option value="all"${view === "all" ? " selected" : ""}>show all</option>` +
      `</select></label></div>`;
  }

  function renderAnalysis() {
    if (!lastPayloads) return;
    const [c, metrics, charts, curve] = lastPayloads;
    const host = document.getElementById("analysis-panel");
    const width = Math.max(120, Math.round((host.clientWidth || 320) - 32));
    const baseline = modelOf(c && c.baseline);
    const shown = {
      pr: visible(c && c.pr_curves, baseline),
      cm: visible(c && c.confusion_matrices, baseline),
      latency: visible(c && c.latency, baseline),
      vram: visible(c && c.vram, baseline),
    };
    host.innerHTML = controls(c) +
      `<p class="muted">Graph views are optional: showing a filtered read of stored ` +
      `results, never invented values.</p>` +
      prSection(shown.pr, width) + confusion(shown.cm) +
      bars("LATENCY", shown.latency, [
        ["p50", "p50_ms", "latency_p50_ms"],
        ["p90", "p90_ms", "latency_p90_ms"],
        ["p99", "p99_ms", "latency_p99_ms"],
      ], "ms", "p50 p90 p99") +
      vram(shown.vram) +
      `<p class="muted">fit criterion and pooled/per-site counts come from the results file; ` +
      `unmeasured values are null (status: not_measured). ` +
      `${curve ? "Dial curve available." : "Dial curve unavailable."} ` +
      `${charts ? "Chart payload loaded." : "Chart payload unavailable."}</p>`;
    const modelSelect = document.getElementById("analysis-model");
    const viewSelect = document.getElementById("analysis-view");
    if (modelSelect) modelSelect.addEventListener("change", () => {
      modelFilter = modelSelect.value;
      renderAnalysis();
    });
    if (viewSelect) viewSelect.addEventListener("change", () => {
      view = viewSelect.value;
      renderAnalysis();
    });
  }
  Promise.all([getJson("/api/classifier"), getJson("/api/metrics"),
               getJson("/api/charts"),
               getJson("/api/curve?key=crop-verification%2Ftelehandler")]).then((payloads) => {
    lastPayloads = payloads;
    renderAnalysis();
  });
  window.addEventListener("resize", renderAnalysis);
})();
