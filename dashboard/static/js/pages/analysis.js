// dashboard/static/js/pages/analysis.js - Classifier Analysis (slice 7).
// Renders the server view from /api/classifier/analysis (dashboard/results.py):
// one consolidated view per model - PR curves as one line per seed, confusion
// counts summed over seeds, latency and memory as mean with spread - and the
// per-seed detail on demand. This module formats nothing; it maps data-space
// chart points to pixels and prints the server's strings.
(function () {
  "use strict";
  const { escapeHtml: esc, getJson, setBreadcrumb } = window.Dash;
  const ANALYSIS_PATH = "/api/classifier/analysis"; // page-owned endpoint literal
  const RESULTS_HREF = "/classifier/results";
  const SVG_W = 680;
  const SVG_H = 260;
  const PAD = { left: 52, right: 16, top: 16, bottom: 44 };
  const panel = document.getElementById("analysis-panel");

  let view = null;
  // Results links here as /classifier/analysis?model=<id>, so the selection is
  // read from the URL on load instead of always starting at the best model.
  let selected = new URLSearchParams(window.location.search).get("model") || "";

  function syncUrl(model) {
    try {
      const url = new URL(window.location.href);
      if (model) url.searchParams.set("model", model);
      else url.searchParams.delete("model");
      window.history.replaceState(null, "", url);
    } catch (error) { /* the in-memory selection still works */ }
  }

  // --- states ---------------------------------------------------------------

  function loadingState() {
    panel.classList.remove("pending");
    panel.innerHTML = '<div class="page-state" data-state="loading" role="status">' +
      '<p class="state-word">Loading the model analysis…</p>' +
      '<div class="state-skeleton" aria-hidden="true"><span></span><span></span>' +
      "<span></span></div></div>";
  }

  function errorState() {
    panel.classList.remove("pending");
    panel.innerHTML = '<div class="page-state" data-state="error" role="alert">' +
      '<p class="state-word">The analysis could not load.</p>' +
      '<p class="state-why">The dashboard server may still be starting, or the ' +
      "results file is unreadable.</p>" +
      '<button id="analysis-retry" type="button">Retry</button></div>';
  }

  function emptyHtml(empty) {
    const actions = (empty.actions || []).map((action) =>
      `<a href="${esc(action.href)}">${esc(action.label)}</a>`).join("");
    return `<div class="page-state" data-state="empty"><h2>${esc(empty.title)}</h2>` +
      `<p>${esc(empty.what)}</p><p class="state-why">${esc(empty.why)}</p>` +
      (actions ? `<p class="empty-actions">${actions}</p>` : "") + "</div>";
  }

  // --- chart ----------------------------------------------------------------

  function scale(value, min, max, start, end) {
    if (!(max > min)) return start;
    return start + ((value - min) / (max - min)) * (end - start);
  }

  function prChart(pr) {
    if (!pr || pr.placeholder) {
      return `<article class="analysis-chart" data-chart="pr"><h3>${esc((pr || {}).title || "Precision vs recall")}</h3>` +
        `<p class="chart-empty">${esc((pr || {}).placeholder || "No PR curve was recorded.")}</p></article>`;
    }
    const x = pr.x || { min: 0, max: 1, ticks: [] };
    const y = pr.y || { min: 0, max: 1, ticks: [] };
    const innerW = SVG_W - PAD.left - PAD.right;
    const innerH = SVG_H - PAD.top - PAD.bottom;
    const x0 = PAD.left;
    const y0 = PAD.top + innerH;
    const sx = (value) => scale(value, x.min, x.max, x0, x0 + innerW);
    const sy = (value) => scale(value, y.min, y.max, y0, PAD.top);
    let svg = `<svg class="analysis-svg" viewBox="0 0 ${SVG_W} ${SVG_H}" role="img" ` +
      `aria-label="${esc(pr.question || pr.title)}">`;
    (y.ticks || []).forEach((tick) => {
      const yPos = sy(tick.value);
      svg += `<line class="chart-grid" x1="${x0}" y1="${yPos}" x2="${x0 + innerW}" y2="${yPos}"></line>` +
        `<text class="chart-axis" x="${x0 - 6}" y="${yPos + 4}" text-anchor="end">` +
        `${esc(tick.label)}</text>`;
    });
    (x.ticks || []).forEach((tick) => {
      svg += `<text class="chart-axis" x="${sx(tick.value)}" y="${y0 + 16}" ` +
        `text-anchor="middle">${esc(tick.label)}</text>`;
    });
    svg += `<text class="chart-axis axis-name" x="${x0 + innerW / 2}" y="${SVG_H - 8}" ` +
      `text-anchor="middle">${esc(x.label)}</text>`;
    svg += `<text class="chart-axis axis-name" transform="translate(14 ${PAD.top + innerH / 2}) rotate(-90)" ` +
      `text-anchor="middle">${esc(y.label)}</text>`;
    (pr.series || []).forEach((series) => {
      const points = (series.points || []).map((point) => `${sx(point[0])},${sy(point[1])}`).join(" ");
      svg += `<polyline class="chart-line" data-tone="${esc(series.tone)}" points="${points}"></polyline>`;
    });
    svg += "</svg>";
    const legend = (pr.legend || []).map((item) =>
      `<span class="legend-item"><span class="legend-swatch" data-tone="${esc(item.tone)}"></span>` +
      `${esc(item.label)}</span>`).join("");
    return `<article class="analysis-chart" data-chart="pr"><h3>${esc(pr.title)}</h3>` +
      `<p class="chart-question">${esc(pr.question)}</p>${svg}` +
      `<div class="chart-legend">${legend}</div>` +
      `<p class="chart-note">${esc(pr.note)}</p></article>`;
  }

  // --- blocks ---------------------------------------------------------------

  function confusionBlock(block) {
    const cells = block.cells.map((cell) =>
      `<div class="cm-cell"><b class="num">${esc(cell.count)}</b><span>${esc(cell.key)}</span>` +
      (cell.share ? `<i class="cm-share num">${esc(cell.share)}</i>` : "") + "</div>").join("");
    return `<div class="cm-block"><h4>${esc(block.name)}</h4>` +
      `<div class="cm-grid">${cells}</div>` +
      (block.total ? `<p class="cm-total num">${esc(block.total)} ${esc(block.total_label || "")}</p>` : "") +
      "</div>";
  }

  function confusionSection(confusion) {
    const blocks = (confusion.blocks || []).map(confusionBlock).join("");
    return `<article class="analysis-block" data-block="confusion">` +
      `<h3>${esc(confusion.title)}</h3>` +
      `<p class="chart-question">${esc(confusion.question)}</p>` +
      (blocks ? `<div class="cm-blocks">${blocks}</div>`
        : `<p class="chart-empty">${esc(confusion.placeholder || "No confusion matrix was recorded.")}</p>`) +
      `<p class="chart-note">${esc(confusion.note)}</p></article>`;
  }

  function rowsSection(block, id, extra) {
    const rows = (block.rows || []).map((row) =>
      `<div class="bar-row"><span class="bar-label">${esc(row.label)}</span>` +
      `<span class="bar-value num">${esc(row.value_text)}</span></div>`).join("");
    return `<article class="analysis-block" data-block="${esc(id)}">` +
      `<h3>${esc(block.title)}</h3>` +
      `<p class="chart-question">${esc(block.question)}</p>` +
      (rows || `<p class="chart-empty">${esc(block.placeholder || "")}</p>`) +
      (extra || "") +
      `<p class="chart-note">${esc(block.note)}</p></article>`;
  }

  function vramBar(bar) {
    if (!bar) return "";
    return '<div class="vram-track" role="img" aria-label="peak memory">' +
      `<div class="vram-reserved" style="width:${esc(bar.reserved_pct)}%"></div>` +
      `<div class="vram-alloc" style="width:${esc(bar.alloc_pct)}%"></div></div>` +
      `<p class="chart-note num">${esc(bar.alloc_text || "")}` +
      `${bar.reserved_text ? " · " + esc(bar.reserved_text) : ""}` +
      `${bar.total_text ? " · " + esc(bar.total_text) : ""}</p>`;
  }

  function perSeedSection(perSeed) {
    if (!perSeed || !(perSeed.rows || []).length) return "";
    const rows = perSeed.rows.map((row) => {
      const cells = row.matrix ? row.matrix.cells.map((cell) =>
        `<span class="cm-inline"><b class="num">${esc(cell.count)}</b> ${esc(cell.key)}</span>`).join("")
        : "";
      return `<tr><td class="num">${esc(row.seed)}</td>` +
        `<td class="num">${esc(row.ap_text || "")}</td>` +
        `<td>${cells}</td>` +
        `<td class="num">${esc(row.latency_text || "")}</td>` +
        `<td class="num">${esc(row.vram_text || "")}</td></tr>`;
    }).join("");
    return '<details class="per-seed" id="per-seed-detail">' +
      `<summary>${esc(perSeed.summary)}</summary>` +
      '<div class="table-wrap"><table class="analysis-table"><thead><tr>' +
      "<th>Seed</th><th>AP</th><th>Pooled matrix</th><th>Latency</th><th>Peak VRAM</th>" +
      `</tr></thead><tbody>${rows}</tbody></table></div>` +
      `<p class="chart-note">${esc(perSeed.note)}</p></details>`;
  }

  // --- paint ----------------------------------------------------------------

  function modelSelect(select) {
    const options = (select.options || []).map((option) =>
      `<option value="${esc(option.value)}"${option.selected ? " selected" : ""}>` +
      `${esc(option.label)}${esc(option.suffix || "")}</option>`).join("");
    return `<label class="model-picker">${esc(select.label)}` +
      `<select id="analysis-model">${options}</select></label>`;
  }

  function paint() {
    if (!view) return;
    panel.classList.remove("pending");
    if (view.state === "empty") {
      panel.innerHTML = emptyHtml(view.empty || {});
      return;
    }
    const header = view.header || {};
    // The page is a model's detail, so it says where it sits in the tree.
    if (setBreadcrumb) {
      setBreadcrumb([
        { label: "Classifier results", href: RESULTS_HREF },
        { label: header.model || "" },
      ]);
    }
    panel.innerHTML =
      `<header class="page-heading analysis-head">` +
      `<div class="analysis-title"><h2>${esc(header.title)}</h2>` +
      `<span class="rank-badge">${esc(header.rank_text)}</span></div>` +
      `<p class="page-sub">${esc(header.seeds_text)}` +
      (header.generated ? ` · results generated ${esc(header.generated)}` : "") +
      "</p>" +
      `<p class="analysis-numbers"><span class="analysis-ap num">AP ${esc(header.ap_text)}</span>` +
      (header.spread_text ? `<span class="muted num">mean (range) ${esc(header.spread_text)}</span>` : "") +
      (header.baseline_text ? `<span class="muted">${esc(header.baseline_text)}</span>` : "") + "</p>" +
      (view.why ? `<p class="metric-sentence">${esc(view.why)}</p>` : "") +
      modelSelect(view.model_select || {}) + "</header>" +
      '<div class="analysis-grid">' +
      prChart(view.pr) +
      confusionSection(view.confusion) +
      rowsSection(view.latency, "latency") +
      rowsSection(view.vram, "vram", vramBar(view.vram.bar)) +
      "</div>" + perSeedSection(view.per_seed);
    const picker = document.getElementById("analysis-model");
    if (picker) {
      picker.addEventListener("change", () => {
        selected = picker.value;
        syncUrl(selected);
        load();
      });
    }
  }

  panel.addEventListener("click", (event) => {
    if (event.target.id === "analysis-retry") load();
  });

  function load() {
    loadingState();
    const path = ANALYSIS_PATH +
      (selected ? "?model=" + encodeURIComponent(selected) : "");
    getJson(path).then((payload) => {
      if (!payload) { errorState(); return; }
      view = payload;
      if (payload.model_select) {
        // A model that is not in the results falls back to the best one; the
        // URL follows what is really shown.
        if (selected && selected !== payload.model_select.value) {
          syncUrl(payload.model_select.value);
        }
        selected = payload.model_select.value;
      }
      paint();
    });
  }

  load();
})();
