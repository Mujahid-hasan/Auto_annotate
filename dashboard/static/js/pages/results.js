// dashboard/static/js/pages/results.js - Classifier Results (slice 7).
// Renders the server view from /api/classifier/ranking (dashboard/results.py):
// the ranked comparison, the dot/bar chart with the baseline pinned, the
// labelled settings checkboxes and every state string. This module formats
// nothing: it re-orders rows on request and toggles columns, no numbers.
(function () {
  "use strict";
  const { escapeHtml: esc, getJson } = window.Dash;
  const { renderChart, bindTips } = window.DashCharts;
  const RANKING_PATH = "/api/classifier/ranking"; // page-owned endpoint literal
  // The verification threshold curves are model quality, so they live here
  // (not on Progress). The endpoint keeps its historical path.
  const CURVES_PATH = "/api/progress/curves";
  const ANALYSIS_HREF = "/classifier/analysis";
  const panel = document.getElementById("results-panel");

  let view = null;
  let curves = null;
  let curveFilters = { metric: "all", arm: "all", column: "all" };
  let curveShown = 12;
  let sort = { key: "ap", dir: "desc" };
  let query = "";
  let chartAll = false;
  let columns = {};

  // --- states ---------------------------------------------------------------

  function loadingState() {
    panel.classList.remove("pending");
    panel.innerHTML = '<div class="page-state" data-state="loading" role="status">' +
      '<p class="state-word">Loading the model ranking…</p>' +
      '<div class="state-skeleton" aria-hidden="true"><span></span><span></span>' +
      "<span></span></div></div>";
  }

  function errorState() {
    panel.classList.remove("pending");
    panel.innerHTML = '<div class="page-state" data-state="error" role="alert">' +
      '<p class="state-word">The ranking could not load.</p>' +
      '<p class="state-why">The dashboard server may still be starting, or the ' +
      "results file is unreadable.</p>" +
      '<button id="results-retry" type="button">Retry</button></div>';
  }

  function emptyHtml(empty) {
    const actions = (empty.actions || []).map((action) =>
      `<a href="${esc(action.href)}">${esc(action.label)}</a>`).join("");
    return `<div class="page-state" data-state="empty"><h2>${esc(empty.title)}</h2>` +
      `<p>${esc(empty.what)}</p><p class="state-why">${esc(empty.why)}</p>` +
      (actions ? `<p class="empty-actions">${actions}</p>` : "") + "</div>";
  }

  // Every model name is the entry point to its analysis page; the rail no
  // longer lists Analysis, so this link is how the detail page is reached.
  function modelHref(model) {
    return ANALYSIS_HREF + "?model=" + encodeURIComponent(model);
  }

  function modelLink(model) {
    return `<a href="${esc(modelHref(model))}">${esc(model)}</a>`;
  }

  // --- chart ----------------------------------------------------------------

  function chartRows() {
    return chartAll ? (view.ranking || []) : ((view.chart || {}).rows || []);
  }

  function chartRow(row) {
    const dots = (row.seed_dots || []).map((dot) =>
      `<span class="rank-dot" style="left:${esc(dot.left_pct)}%" ` +
      `title="seed AP ${esc(dot.label)}"></span>`).join("");
    const badge = row.is_baseline
      ? '<span class="rank-badge">Baseline</span>' : "";
    const rank = row.is_baseline ? "★" : esc(row.rank_label || "");
    return `<li class="rank-row"${row.is_baseline ? ' data-baseline="true"' : ""}>` +
      `<span class="rank-pos num" aria-hidden="true">${rank}</span>` +
      `<span class="rank-name">${modelLink(row.model)}${badge}</span>` +
      `<span class="rank-track" role="img" aria-label="${esc(row.model)} AP ${esc(row.ap_text)}">` +
      `<span class="rank-bar" style="width:${esc(row.bar_pct)}%"></span>${dots}</span>` +
      `<span class="rank-value num">${esc(row.ap_text)}</span></li>`;
  }

  function chartHtml() {
    const chart = view.chart || {};
    const rows = chartRows();
    if (!rows.length) return "";
    const ticks = ((view.scale || {}).ticks || []).map((tick) =>
      `<span class="rank-tick" style="left:${esc(tick.left_pct)}%">${esc(tick.label)}</span>`).join("");
    const more = (!chartAll && chart.hidden > 0)
      ? `<button id="rank-show-all" type="button">${esc(chart.show_more_label)}</button>` : "";
    return '<section class="rank-chart">' +
      `<h3 class="chart-question">${esc(chart.question)}</h3>` +
      `<div class="rank-axis" aria-hidden="true">${ticks}</div>` +
      `<ol class="rank-rows">${rows.map(chartRow).join("")}</ol>` +
      more + "</section>";
  }

  // --- table ----------------------------------------------------------------

  const SORT_KEY = { AP_PR_AUC: "ap", AP_delta_vs_baseline: "delta" };

  function sortRows(rows) {
    const baseline = rows.filter((row) => row.is_baseline);
    const rest = rows.filter((row) => !row.is_baseline);
    const key = sort.key;
    rest.sort((a, b) => {
      const av = (a.sort || {})[key];
      const bv = (b.sort || {})[key];
      if (av == null && bv == null) return 0;
      if (av == null) return 1;
      if (bv == null) return -1;
      const cmp = av < bv ? -1 : av > bv ? 1 : 0;
      return sort.dir === "asc" ? cmp : -cmp;
    });
    return baseline.concat(rest);
  }

  function headerCell(label, key, extra) {
    const active = sort.key === key;
    const arrow = active ? (sort.dir === "asc" ? " ▲" : " ▼") : "";
    return `<th${extra || ""}><button type="button" class="sort-button" ` +
      `data-sort="${esc(key)}" aria-pressed="${active}">${esc(label)}${arrow}</button></th>`;
  }

  function visibleColumns() {
    return (view.columns || []).filter((column) => columns[column.id] !== false);
  }

  function rowHtml(row) {
    const cells = visibleColumns().map((column) => {
      const key = SORT_KEY[column.id];
      if (key === "ap") {
        return `<td class="num rank-ap" title="${esc(row.seed_rows_text || "")}">` +
          `${esc(row.ap_text || "")}</td>`;
      }
      if (key === "delta") {
        if (row.is_baseline) {
          return '<td class="rank-delta" data-tone="neutral">reference</td>';
        }
        const word = row.delta_word ? ` ${esc(row.delta_word)}` : "";
        return `<td class="rank-delta" data-tone="${esc(row.delta_tone)}">` +
          `<span class="num">${esc(row.delta_text || "")}</span>${word}</td>`;
      }
      return "<td></td>";
    }).join("");
    const badge = row.is_baseline ? ' <span class="rank-badge">Baseline</span>' : "";
    const seeds = row.seeds_text
      ? `<details class="seed-detail"><summary>${esc(row.seeds_text)}</summary>` +
        `<span class="num">${esc(row.seed_rows_text || "")}</span></details>` : "";
    return `<tr${row.is_baseline ? ' data-baseline="true"' : ""} ` +
      `data-sort-model="${esc(row.sort.model)}" data-sort-ap="${esc(row.sort.ap)}" ` +
      `data-sort-delta="${esc(row.sort.delta)}">` +
      `<td class="rank-model">${modelLink(row.model)}${badge}${seeds}</td>${cells}</tr>`;
  }

  function tableHtml(rows, title) {
    if (!rows.length) return "";
    const cols = visibleColumns();
    const head = cols.map((column) => {
      const key = SORT_KEY[column.id];
      if (key === "ap") return headerCell("AP", "ap", ' class="num"');
      if (key === "delta") return headerCell("Δ vs baseline", "delta");
      return `<th>${esc(column.short)}</th>`;
    }).join("");
    return `<section class="rank-table-block"><h3>${esc(title)}</h3>` +
      '<div class="rank-table-wrap"><table class="rank-table"><thead><tr>' +
      `${headerCell("Model", "model")}${head}` +
      `</tr></thead><tbody>${sortRows(rows).map(rowHtml).join("")}</tbody>` +
      "</table></div></section>";
  }

  // --- extra metrics (server-built table) ------------------------------------

  function metricsTableHtml() {
    const table = view.metrics_table || {};
    const columns = table.columns || [];
    const rows = table.rows || [];
    if (!columns.length || !rows.length) return "";
    const head = columns.map((column) =>
      `<th scope="col" title="${esc(column.help || "")}">${esc(column.label)}</th>`).join("");
    const body = rows.map((row) =>
      `<tr${row.is_baseline ? ' data-baseline="true"' : ""}>` +
      `<td class="rank-model">${modelLink(row.model)}</td>` +
      columns.map((column) =>
        `<td class="num">${esc((row.values || {})[column.id] || "")}</td>`).join("") +
      "</tr>").join("");
    return `<details class="metric-block" id="metric-table"><summary>` +
      `${esc(table.title)} (${columns.length} metrics, ${rows.length} models)</summary>` +
      `<div class="rank-table-wrap"><table class="metric-table"><thead><tr>` +
      `<th scope="col">Model</th>${head}</tr></thead><tbody>${body}</tbody>` +
      `</table></div><p class="chart-note">${esc(table.note)}</p></details>`;
  }

  // --- gate-failed models stay visible --------------------------------------

  function failedHtml() {
    const failed = view.failed || [];
    if (!failed.length) return "";
    const rows = failed.map((entry) =>
      `<li class="failed-model" data-model="${esc(entry.model)}">` +
      `<span class="failed-tag" data-tone="error">${esc(entry.tag)}</span> ` +
      `<b>${esc(entry.model)}</b>` +
      (entry.seeds_text ? ` <span class="muted">${esc(entry.seeds_text)}</span>` : "") +
      `<ul class="failed-reasons">${entry.reasons.map((reason) =>
        `<li>${esc(reason)}</li>`).join("")}</ul></li>`).join("");
    return `<section class="failed-models"><h3>${esc(view.failed_title)}</h3>` +
      `<ul>${rows}</ul></section>`;
  }

  // --- verification threshold curves (moved from Progress) ------------------
  //
  // These are model-quality charts: the score threshold under a false-accept
  // budget is a model decision, and Progress keeps progress only. The payload
  // is server-built (dashboard/progress.py build_curve_view) and each chart
  // states the runs it came from and their age - never presented as live.

  function curveFilterSelect(name, label) {
    const options = (curves.drilldown.filters || {})[name] || [];
    const choices = [`<option value="all"${curveFilters[name] === "all" ? " selected" : ""}>All ${esc(label.toLowerCase())}s</option>`]
      .concat(options.map((option) =>
        `<option value="${esc(option.value)}"` +
        `${curveFilters[name] === option.value ? " selected" : ""}>` +
        `${esc(option.label)}</option>`));
    return `<label>${esc(label)} <select id="curve-filter-${esc(name)}">` +
      choices.join("") + `</select></label>`;
  }

  function curvesHtml() {
    if (!curves) return "";
    const ref = curves.reference;
    const charts = curves.charts || [];
    // The summary states the subject, the chart count and the data's age; the
    // section itself is collapsed, so the ranking above stays the first screen.
    const head = `${esc(ref ? ref.title : "Verification threshold curves")} (${charts.length})`;
    const picked = curveFilters.metric !== "all" || curveFilters.arm !== "all" ||
      curveFilters.column !== "all";
    return `<details class="results-curves" id="results-curves">` +
      `<summary class="block-title">` +
      (ref ? `<span class="scope-badge">${esc(ref.badge)}</span> ` : "") +
      `${head} <span class="block-age">· ${esc((ref && ref.age_text) || "age not recorded")}</span>` +
      `</summary>` +
      (ref && ref.text ? `<p class="block-caption">${esc(ref.text)}</p>` : "") +
      `<div class="progress-charts">${charts.map(renderChart).join("")}</div>` +
      `<details class="progress-all" id="curve-all"><summary>All curve metrics</summary>` +
      `<div class="progress-filters">` +
      curveFilterSelect("metric", "Metric") +
      curveFilterSelect("arm", "Arm") +
      curveFilterSelect("column", "Column") + `</div>` +
      `<p class="progress-all-hint"${picked ? " hidden" : ""}>` +
      `Pick a metric, arm or column to draw its chart.</p>` +
      `<div id="curve-all-charts" class="progress-all-charts"></div>` +
      `<button id="curve-show-more" type="button" hidden>Show more</button>` +
      `</details></details>`;
  }

  function paintCurveDrilldown() {
    const host = document.getElementById("curve-all-charts");
    const hint = document.querySelector("#curve-all .progress-all-hint");
    const more = document.getElementById("curve-show-more");
    if (!host || !curves) return;
    const picked = curveFilters.metric !== "all" || curveFilters.arm !== "all" ||
      curveFilters.column !== "all";
    if (!picked) {
      host.innerHTML = "";
      if (hint) hint.hidden = false;
      if (more) more.hidden = true;
      return;
    }
    if (hint) hint.hidden = true;
    const matching = (curves.drilldown.entries || []).filter((entry) =>
      (curveFilters.metric === "all" || entry.metric === curveFilters.metric) &&
      (curveFilters.arm === "all" || entry.arm === curveFilters.arm) &&
      (curveFilters.column === "all" || entry.column === curveFilters.column));
    host.innerHTML = matching.slice(0, curveShown)
      .map((entry) => renderChart(entry.chart)).join("");
    bindTips(host);
    if (more) {
      more.hidden = matching.length <= curveShown;
      more.textContent = `Show more (${matching.length - curveShown} left)`;
    }
  }

  // --- settings -------------------------------------------------------------

  function settingsHtml() {
    const boxes = (view.columns || []).map((column) =>
      `<label class="metric-column"><input type="checkbox" data-metric="${esc(column.id)}"` +
      `${columns[column.id] === false ? "" : " checked"}> ` +
      `<span>${esc(column.short)}</span></label>` +
      `<p class="field-help">${esc(column.help)}</p>`).join("");
    const sources = view.sources || {};
    const provenance = view.provenance || {};
    const facts = [
      provenance.results_file ? `Results file: ${esc(provenance.results_file)}` : "",
      provenance.generated ? `Generated: ${esc(provenance.generated)}` : "",
      provenance.split ? `Split: ${esc(provenance.split)}` : "",
      provenance.estimator ? `AP estimator: ${esc(provenance.estimator)}` : "",
      sources.score_files && sources.score_files.length
        ? `Score files: ${esc(sources.score_files.join(", "))}` : "",
      sources.curve_files && sources.curve_files.length
        ? `Curve files: ${esc(sources.curve_files.join(", "))}` : "",
      sources.baseline_label ? `Baseline label: ${esc(sources.baseline_label)}` : "",
    ].filter(Boolean).map((line) => `<p class="provenance-line">${line}</p>`).join("");
    return '<details id="settings-drawer" class="settings-results">' +
      `<summary>${esc(view.settings_title || "Comparison settings")}</summary>` +
      `<fieldset class="metric-columns"><legend>${esc(view.columns_title || "Metric columns")}</legend>` +
      `${boxes || '<p class="muted">No metric columns recorded.</p>'}</fieldset>` +
      `<div class="provenance">${facts}</div></details>`;
  }

  // --- help and notes -------------------------------------------------------
  //
  // The AP definition is read once, so it is one click away instead of a
  // paragraph under the header; the notes keep their text but collapse behind
  // their count. Nothing is deleted.

  function helpHtml() {
    if (!view.metric_sentence) return "";
    return `<details class="ap-help"><summary>${esc(view.help_summary || "AP definition")}</summary>` +
      `<p class="metric-sentence">${esc(view.metric_sentence)}</p></details>`;
  }

  function notesHtml() {
    const notes = [
      (view.chart || {}).baseline_note,
      view.secondary_note,
      view.failed_note,
      view.note,
    ].filter(Boolean);
    if (!notes.length) return "";
    return `<details class="page-notes"><summary>Notes (${notes.length})</summary><ul>` +
      notes.map((note) => `<li>${esc(note)}</li>`).join("") + "</ul></details>";
  }

  // --- paint ----------------------------------------------------------------

  function paint() {
    if (!view) return;
    panel.classList.remove("pending");
    if (view.state === "empty") {
      panel.innerHTML = emptyHtml(view.empty || {});
      return;
    }
    // Re-rendering (sort, filter, toggle) must not slam the settings shut.
    const settingsWasOpen = (document.getElementById("settings-drawer") || {}).open === true;
    const baseline = view.baseline
      ? `<p class="baseline-line">Baseline pinned: <b>${esc(view.baseline.model)}</b> ` +
        `<span class="num">AP ${esc(view.baseline.ap_text)}</span></p>` : "";
    const running = view.running_note
      ? `<p class="page-note" data-tone="warning">${esc(view.running_note)}</p>` : "";
    const inflight = (view.in_flight || []).length
      ? `<section class="inflight"><h3>${esc(view.in_flight_label)}</h3>` +
        `<ul>${view.in_flight.map((row) =>
          `<li><b>${esc(row.model)}</b> · ${esc(row.state)}</li>`).join("")}</ul></section>`
      : "";
    const secondary = tableHtml(view.secondary || [], view.secondary_title);
    panel.innerHTML =
      `<header class="page-heading"><h2>${esc(view.headline)}</h2>` +
      `<p class="page-sub">${esc(view.subline)}</p>${baseline}${running}</header>` +
      helpHtml() +
      chartHtml() +
      '<div class="rank-toolbar">' +
      `<label class="filter-field">${esc(view.filter.label)}` +
      `<input id="rank-filter" type="search" placeholder="${esc(view.filter.placeholder)}">` +
      "</label>" +
      `<p id="rank-count" class="muted"></p>` +
      `<a class="analysis-link" href="${esc(ANALYSIS_HREF)}">Open the analysis view →</a>` +
      "</div>" +
      tableHtml(view.ranking || [], view.primary_title || "Primary ranking") +
      metricsTableHtml() +
      failedHtml() +
      '<div id="rank-secondary">' + secondary + "</div>" +
      inflight + settingsHtml() + curvesHtml() + notesHtml();
    bind();
    paintCurveDrilldown();
    applyFilter();
    const drawer = document.getElementById("settings-drawer");
    if (drawer && settingsWasOpen) drawer.open = true;
  }

  function applyFilter() {
    const needle = query.trim().toLowerCase();
    let shown = 0;
    panel.querySelectorAll(".rank-table-block").forEach((block) => {
      block.querySelectorAll("tbody tr").forEach((row) => {
        const model = row.getAttribute("data-sort-model") || "";
        const keep = !needle || model.includes(needle);
        row.hidden = !keep;
        if (keep) shown += 1;
      });
    });
    const count = document.getElementById("rank-count");
    if (count && view.filter) {
      count.textContent = view.filter.count_template
        .replace("{shown}", String(shown))
        .replace("{total}", String((view.ranking || []).length +
                                  (view.secondary || []).length));
    }
  }

  function bind() {
    const filter = document.getElementById("rank-filter");
    if (filter) {
      filter.value = query;
      filter.addEventListener("input", () => { query = filter.value; applyFilter(); });
    }
    const showAll = document.getElementById("rank-show-all");
    if (showAll) {
      showAll.addEventListener("click", () => { chartAll = true; paint(); });
    }
    panel.querySelectorAll(".sort-button").forEach((button) => {
      button.addEventListener("click", () => {
        const key = button.dataset.sort;
        // Re-clicking a column flips it; a new column starts in its natural
        // direction (names ascending, scores best-first).
        const dir = sort.key === key
          ? (sort.dir === "desc" ? "asc" : "desc")
          : (key === "model" ? "asc" : "desc");
        sort = { key, dir };
        paint();
      });
    });
    panel.querySelectorAll(".metric-column input").forEach((box) => {
      box.addEventListener("change", () => {
        columns[box.dataset.metric] = box.checked;
        paint();
      });
    });
    for (const name of ["metric", "arm", "column"]) {
      const select = document.getElementById(`curve-filter-${name}`);
      if (select) {
        select.addEventListener("change", () => {
          curveFilters[name] = select.value;
          curveShown = 12;
          paintCurveDrilldown();
        });
      }
    }
    const more = document.getElementById("curve-show-more");
    if (more) {
      more.addEventListener("click", () => {
        curveShown += 12;
        paintCurveDrilldown();
      });
    }
  }

  panel.addEventListener("click", (event) => {
    if (event.target.id === "results-retry") load();
  });

  function load() {
    loadingState();
    Promise.all([getJson(RANKING_PATH), getJson(CURVES_PATH)]).then(([payload, curveView]) => {
      curves = curveView && curveView.drilldown ? curveView : curves;
      if (!payload) { errorState(); return; }
      view = payload;
      for (const column of view.columns || []) {
        if (columns[column.id] === undefined) columns[column.id] = true;
      }
      paint();
    });
  }

  load();
})();
