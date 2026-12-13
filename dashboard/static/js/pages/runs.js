// dashboard/static/js/pages/runs.js — the Runs list and the run report.
// It renders the server-built views (dashboard/runs.py) and formats nothing:
// every id, status word, number, duration, filter option and empty-state
// sentence arrives formatted. The list and the report share one URL-addressable
// page: /runs?range=…&workflow=…&status=…&q=… for the list, plus &run=<id> for
// the report, so a view can be shared and Back works.
(function () {
  "use strict";
  const { escapeHtml: esc, getJson, setBreadcrumb } = window.Dash;
  const RUNS_PATH = "/api/runs";
  const SVG_W = 720;
  const SVG_H = 240;
  const PAD = { left: 64, right: 18, top: 14, bottom: 46 };
  const panel = document.getElementById("runs-panel");
  let report = null;
  let exportSha = null;
  let refreshTimer = null;

  function postJson(path, body) {
    return window.Operator.postJson(path, body);
  }

  function scale(value, min, max, start, end) {
    if (!(max > min)) return start;
    return start + ((value - min) / (max - min)) * (end - start);
  }

  // --- URL state ------------------------------------------------------------

  function readUrl() {
    const params = new URLSearchParams(location.search);
    const state = {};
    for (const key of ["range", "workflow", "status", "q", "run"]) {
      const value = params.get(key);
      if (value) state[key] = value;
    }
    return state;
  }

  function urlFor(state) {
    const params = new URLSearchParams();
    for (const key of ["range", "workflow", "status", "q", "run"]) {
      if (state[key]) params.set(key, state[key]);
    }
    const query = params.toString();
    return location.pathname + (query ? "?" + query : "");
  }

  function go(state, push) {
    const url = urlFor(state);
    if (push) history.pushState(null, "", url);
    else history.replaceState(null, "", url);
    route();
  }

  function route() {
    const state = readUrl();
    if (state.run) loadReport(state.run);
    else loadList(state);
  }

  // --- list -----------------------------------------------------------------

  function queryString(state) {
    const params = new URLSearchParams();
    params.set("range", state.range || "24h");
    for (const key of ["workflow", "status", "q"]) {
      if (state[key]) params.set(key, state[key]);
    }
    return params.toString();
  }

  function loadList(state) {
    if (refreshTimer) { clearTimeout(refreshTimer); refreshTimer = null; }
    report = null;
    exportSha = null;
    return getJson(RUNS_PATH + "?" + queryString(state)).then((payload) => {
      if (!payload) { renderError(); return; }
      renderList(payload);
    });
  }

  const FILTER_TITLES = { range: "Date range", workflow: "Workflow", status: "Status" };

  function selectHtml(name, group) {
    const options = group.options.map((option) =>
      `<option value="${esc(option.value)}"${option.selected ? " selected" : ""}>` +
      `${esc(option.label)}</option>`).join("");
    return `<label>${esc(FILTER_TITLES[name] || name)}` +
      `<select data-filter="${esc(name)}">${options}</select></label>`;
  }

  function filtersHtml(filters) {
    return `<form class="runs-filters" data-filters>` +
      selectHtml("range", filters.range) +
      selectHtml("workflow", filters.workflow) +
      selectHtml("status", filters.status) +
      `<label>Search ID or path<input type="search" data-search ` +
      `value="${esc(filters.q || "")}" placeholder="AN-… or a file path"></label>` +
      `<button type="submit">Apply</button></form>`;
  }

  function numbersHtml(run) {
    return (run.numbers || []).map((number) =>
      `<span class="run-number"><span class="k">${esc(number.label)}</span> ` +
      `<span class="v num">${esc(number.value)}</span></span>`).join("");
  }

  function artifactsHtml(run) {
    if (!run.artifacts) return `<span class="muted">None</span>`;
    return `<span class="artifact-count num">${esc(run.artifacts.label)}</span>` +
      `<span class="artifact-kinds">${run.artifacts.kinds.map(esc).join(" · ")}</span>`;
  }

  function tableHtml(rows) {
    const body = rows.map((run) =>
      `<tr class="runs-row">` +
      `<td><a class="run-id" href="${esc(run.href)}" ` +
      `data-run-link="${esc(run.id)}">${esc(run.id)}</a></td>` +
      `<td class="run-workflow"><span class="workflow-word">` +
      `${esc(run.name || run.workflow_label)}</span><span class="run-action">` +
      `${esc(run.action_label)}</span></td>` +
      `<td class="run-time"><span class="run-when">${esc(run.when_label || "")}</span>` +
      `<span class="run-started num">${esc(run.started_label || "")}</span>` +
      `<span class="run-duration">${esc(run.duration_label || "")}</span></td>` +
      `<td><span class="run-status" data-tone="${esc(run.status_tone)}">` +
      `${esc(run.status_label)}</span></td>` +
      `<td class="run-numbers">${numbersHtml(run)}</td>` +
      `<td class="run-artifacts">${artifactsHtml(run)}</td></tr>`).join("");
    return `<div class="runs-table-wrap"><table class="runs-table"><thead><tr>` +
      `<th>Run ID</th><th>Workflow</th><th>Started / duration</th>` +
      `<th>Status</th><th>Key numbers</th><th>Artifacts</th></tr></thead>` +
      `<tbody>${body}</tbody></table></div>`;
  }

  function emptyHtml(empty) {
    const actions = (empty.actions || []).map((action) =>
      `<a href="${esc(action.href)}">${esc(action.label)}</a>`).join("");
    return `<div class="runs-empty empty-state"><h2>${esc(empty.title)}</h2>` +
      (empty.what ? `<p>${esc(empty.what)}</p>` : "") +
      `<p>${esc(empty.why)}</p>` +
      (actions ? `<p class="empty-actions">${actions}</p>` : "") + `</div>`;
  }

  // The status vocabulary is read once; the legend stays behind its summary.
  function legendHtml(view) {
    return `<details class="runs-legend-details">` +
      `<summary>${esc(view.legend_title || "Status meanings")}</summary>` +
      `<p class="runs-legend">${esc(view.status_legend)}</p></details>`;
  }

  function renderList(view) {
    panel.classList.remove("pending");
    if (setBreadcrumb) setBreadcrumb([]);
    panel.innerHTML = filtersHtml(view.filters) +
      `<p class="runs-range">${esc(view.range_label)} · ${esc(view.count_label)}</p>` +
      (view.empty ? emptyHtml(view.empty) : tableHtml(view.runs || [])) +
      legendHtml(view);
  }

  function renderError() {
    panel.classList.remove("pending");
    if (setBreadcrumb) setBreadcrumb([]);
    panel.innerHTML =
      `<div class="runs-error empty-state"><p>Runs could not load. The ` +
      `dashboard server may still be starting.</p>` +
      `<button type="button" data-retry>Retry</button></div>`;
  }

  // --- report ---------------------------------------------------------------

  function backHref() {
    const state = readUrl();
    delete state.run;
    const params = new URLSearchParams();
    for (const key of ["range", "workflow", "status", "q"]) {
      if (state[key]) params.set(key, state[key]);
    }
    const query = params.toString();
    return "/runs" + (query ? "?" + query : "");
  }

  function loadReport(runId) {
    if (refreshTimer) { clearTimeout(refreshTimer); refreshTimer = null; }
    return getJson(RUNS_PATH + "/" + encodeURIComponent(runId)).then((payload) => {
      if (!payload) { renderError(); return; }
      report = payload;
      exportSha = null;
      renderReport();
      if (payload.run.status === "running") {
        refreshTimer = setTimeout(() => loadReport(runId), 30000);
      }
    });
  }

  function headerHtml(run) {
    const facts = run.facts.map((fact) =>
      `<div class="run-fact"><span class="k">${esc(fact.key)}</span>` +
      `<span class="v">${esc(fact.value)}</span></div>`).join("");
    return `<header class="run-head"><div class="run-title">` +
      `<h2 class="run-id">${esc(run.id)}</h2>` +
      `<span class="run-status" data-tone="${esc(run.status_tone)}">` +
      `${esc(run.status_label)}</span>` +
      `<span class="run-name">${esc(run.name || "")}</span>` +
      `<span class="run-workflow">${esc(run.workflow_label)}</span>` +
      `<span class="run-action">${esc(run.action_label)}</span>` +
      `</div><div class="run-header">${facts}</div></header>`;
  }

  function inputsHtml(rows) {
    if (!rows.length) {
      return `<p class="muted">No inputs were recorded for this run.</p>`;
    }
    return `<div class="run-inputs">` + rows.map((row) =>
      `<div class="run-input"><span class="k">${esc(row.key)}</span>` +
      `<span class="v">${esc(row.value)}</span></div>`).join("") + `</div>`;
  }

  function metricsHtml(metrics) {
    const rows = metrics.rows.map((metric) => {
      let delta = "";
      if (metric.delta) {
        const word = metric.delta.direction === "same"
          ? "" : ` <span class="delta-word">${esc(metric.delta.direction)}</span>`;
        delta = `<span class="run-delta" data-direction="${esc(metric.delta.direction)}">` +
          `${esc(metric.delta.text)}${word}</span>`;
      }
      return `<div class="run-metric"><span class="k">${esc(metric.label)}</span>` +
        `<span class="v num">${esc(metric.value)}</span>${delta}</div>`;
    }).join("");
    return `<div class="run-metrics">${rows || `<p class="muted">No metrics recorded.</p>`}</div>` +
      (metrics.note ? `<p class="chart-note">${esc(metrics.note)}</p>` : "") +
      (metrics.previous ? `<p class="chart-note">Compared with the previous run of ` +
        `this workflow: <span class="num">${esc(metrics.previous)}</span>.</p>` : "");
  }

  function timelineHtml(chart) {
    const marks = chart.marks.map((mark, index) => {
      const left = Number(mark.left_pct) || 0;
      const align = left >= 85 ? "end" : (left <= 15 ? "start" : "middle");
      return `<span class="run-mark" data-tone="${esc(mark.tone)}" ` +
        `data-lane="${index % 2}" data-align="${align}" style="left:${left}%" ` +
        `title="${esc(mark.tip)}">` +
        `<span class="run-mark-dot" aria-hidden="true"></span>` +
        `<span class="run-mark-label">${esc(mark.label)}</span>` +
        `<span class="run-mark-time num">${esc(mark.time_label)}</span></span>`;
    }).join("");
    return `<div class="run-timeline" role="img" aria-label="${esc(chart.title)}">` +
      `<span class="run-timeline-track"></span>${marks}</div>` +
      `<div class="run-timeline-ends"><span class="num">${esc(chart.start_label)}</span>` +
      `<span class="num">${esc(chart.end_label)}</span></div>`;
  }

  function lineHtml(chart) {
    const innerW = SVG_W - PAD.left - PAD.right;
    const innerH = SVG_H - PAD.top - PAD.bottom;
    const x0 = PAD.left;
    const y0 = PAD.top + innerH;
    const sx = (value) => scale(value, chart.x.min, chart.x.max, x0, x0 + innerW);
    const sy = (value) => scale(value, chart.y.min, chart.y.max, y0, PAD.top);
    let svg = `<svg class="run-svg" viewBox="0 0 ${SVG_W} ${SVG_H}" role="img" ` +
      `aria-label="${esc(chart.title)}">`;
    chart.y.ticks.forEach((tick) => {
      const y = sy(tick.value);
      svg += `<line class="chart-grid" x1="${x0}" y1="${y}" x2="${x0 + innerW}" y2="${y}"></line>` +
        `<text class="chart-axis" x="${x0 - 8}" y="${y + 4}" text-anchor="end">` +
        `${esc(tick.label)}</text>`;
    });
    chart.x.ticks.forEach((tick) => {
      svg += `<text class="chart-axis" x="${sx(tick.value)}" y="${y0 + 16}" ` +
        `text-anchor="middle">${esc(tick.label)}</text>`;
    });
    svg += `<text class="chart-axis axis-name" x="${x0 + innerW / 2}" ` +
      `y="${SVG_H - 8}" text-anchor="middle">${esc(chart.x.label)}</text>`;
    svg += `<text class="chart-axis axis-name" ` +
      `transform="translate(16 ${PAD.top + innerH / 2}) rotate(-90)" ` +
      `text-anchor="middle">${esc(chart.y.label)}</text>`;
    chart.series.forEach((series) => {
      svg += `<polyline class="chart-line" data-tone="${esc(series.tone)}" ` +
        `points="${series.points.map((p) => `${sx(p.x)},${sy(p.y)}`).join(" ")}">` +
        `</polyline>`;
      series.points.forEach((point) => {
        svg += `<circle class="chart-point" data-tone="${esc(series.tone)}" ` +
          `cx="${sx(point.x)}" cy="${sy(point.y)}" r="3">` +
          `<title>${esc(point.tip)}</title></circle>`;
      });
    });
    return svg + `</svg>`;
  }

  function chartHtml(chart) {
    const body = chart.kind === "timeline" ? timelineHtml(chart) : lineHtml(chart);
    return `<article class="run-chart" data-chart="${esc(chart.id)}">` +
      `<h4 class="chart-question">${esc(chart.title)}</h4>` +
      (chart.caption ? `<p class="chart-caption">${esc(chart.caption)}</p>` : "") +
      body + `</article>`;
  }

  function artifactsTable(artifacts) {
    const rows = artifacts.map((artifact) =>
      `<tr class="artifact-row"><td>${esc(artifact.kind)}</td>` +
      `<td><a href="${esc(artifact.download)}" download="${esc(artifact.filename)}">` +
      `${esc(artifact.label)}</a></td>` +
      `<td class="num">${esc(artifact.size_label || "")}</td>` +
      `<td><a class="download-link" href="${esc(artifact.download)}" ` +
      `download="${esc(artifact.filename)}">Download</a></td></tr>`).join("");
    return `<table class="data run-artifact-table"><thead><tr><th>Kind</th>` +
      `<th>File</th><th>Size</th><th></th></tr></thead><tbody>${rows}</tbody></table>`;
  }

  // The shared row component (design 4.3): one line per event; only a message
  // with more than one line is a disclosure, summarised by its first line and
  // the count of the rest. The raw JSONL stays the downloadable artifact.
  function logRowHtml(row) {
    const when = `<span class="log-when num">${esc(row.clock || "")}</span>`;
    const badge = `<span class="log-level" data-tone="${esc(row.tone || "neutral")}">` +
      `${esc(row.level || "")}</span>`;
    const source = `<span class="log-source">${esc(row.source || "")}</span>`;
    if (row.multiline) {
      return `<details class="log-entry log-multiline"${row.open ? " open" : ""}>` +
        `<summary>${when}${badge}${source}<span class="log-what">` +
        `${esc(row.first_line || "")} ` +
        `<span class="log-more-lines">+ ${esc(String(row.continuation_lines || 0))} lines` +
        `</span></span></summary>` +
        `<pre class="log-detail">${esc(row.detail || "")}</pre></details>`;
    }
    return `<div class="log-entry">${when}${badge}${source}` +
      `<span class="log-what">${esc(row.detail || "")}</span></div>`;
  }

  function logHtml(log) {
    return `<p class="run-log-note">${esc(log.note)} · ` +
      `<a href="${esc(log.download.href)}" download="${esc(log.download.filename)}">` +
      `${esc(log.download.label)}</a></p>` +
      `<div class="run-log">${log.rows.map(logRowHtml).join("")}</div>`;
  }

  function exportHtml(block) {
    return `<p class="run-export-note">${esc(block.note)}</p>` +
      `<button type="button" data-export-preview>Preview export</button>` +
      `<div class="run-export-state" role="status" data-export-state></div>`;
  }

  function renderReport() {
    panel.classList.remove("pending");
    const view = report;
    if (setBreadcrumb) {
      setBreadcrumb([{ label: "Runs", href: backHref() },
                     { label: view.run.id }]);
    }
    const failure = view.log.failure
      ? `<p class="run-log-failure" role="alert">Last error at ` +
        `${esc(view.log.failure.clock)} · ${esc(view.log.failure.source)} · ` +
        `${esc(view.log.failure.message)}</p>`
      : "";
    panel.innerHTML =
      `<div class="run-toolbar"><button type="button" class="widget-btn" ` +
      `data-refresh>Refresh</button></div>` +
      `<div class="run-report" data-run="${esc(view.run.id)}">` +
      headerHtml(view.run) + failure +
      `<section class="run-block run-inputs-block"><h3>Inputs</h3>` +
      inputsHtml(view.inputs) + `</section>` +
      `<section class="run-block"><h3>Summary</h3>` + metricsHtml(view.metrics) +
      `</section>` +
      (view.charts.length
        ? `<section class="run-block"><h3>Charts</h3><div class="run-charts">` +
          view.charts.map(chartHtml).join("") + `</div></section>`
        : "") +
      `<section class="run-block"><h3>Artifacts</h3>` +
      artifactsTable(view.artifacts) + `</section>` +
      `<section class="run-block"><h3>Log</h3>` + logHtml(view.log) + `</section>` +
      `<section class="run-block"><h3>${esc(view.export.title)}</h3>` +
      exportHtml(view.export) + `</section>` +
      legendHtml(view) + `</div>`;
  }

  // --- export this run ------------------------------------------------------

  function exportPreview() {
    if (!report) return;
    const host = document.querySelector("[data-export-state]");
    if (!host) return;
    host.textContent = "Previewing…";
    postJson(report.export.preview_path, report.export.options).then((result) => {
      if (!result.ok || !result.body || result.body.status !== "ok") {
        host.textContent = "Export preview failed: " +
          ((result.body && (result.body.detail || result.body.warning)) ||
           "no response from the server");
        return;
      }
      const body = result.body;
      exportSha = body.sha256;
      host.innerHTML = `<p class="export-preview num">${esc(body.row_count)} rows × ` +
        `${esc((body.columns || []).length)} columns → ` +
        `<code>${esc(body.destination)}</code></p>` +
        `<p class="export-hash">SHA-256 <code>${esc(body.sha256)}</code></p>` +
        `<button type="button" data-export-write>Write export</button>`;
    });
  }

  function exportWrite() {
    if (!report || !exportSha) return;
    const host = document.querySelector("[data-export-state]");
    const options = Object.assign({}, report.export.options,
      { sha256: exportSha, confirm: true });
    postJson(report.export.write_path, options).then((result) => {
      if (result.ok && result.body && result.body.status === "ok") {
        host.innerHTML = `<p class="export-ok num">Exported ${esc(result.body.row_count)} ` +
          `rows to <code>${esc(result.body.destination)}</code></p>`;
      } else {
        host.textContent = "Export failed: " +
          ((result.body && (result.body.detail || result.body.warning)) ||
           "no response from the server");
      }
    });
  }

  // --- interaction ----------------------------------------------------------

  function currentFilters() {
    const current = readUrl();
    const next = { range: current.range || "24h" };
    document.querySelectorAll("[data-filter]").forEach((element) => {
      const value = element.value;
      if (value) next[element.dataset.filter] = value;
      else delete next[element.dataset.filter];
    });
    const search = document.querySelector("[data-search]");
    if (search && search.value.trim()) next.q = search.value.trim();
    return next;
  }

  panel.addEventListener("change", (event) => {
    if (event.target.matches("[data-filter]")) go(currentFilters(), true);
  });

  panel.addEventListener("submit", (event) => {
    if (!event.target.matches("[data-filters]")) return;
    event.preventDefault();
    go(currentFilters(), true);
  });

  panel.addEventListener("click", (event) => {
    const runLink = event.target.closest("[data-run-link]");
    if (runLink) {
      event.preventDefault();
      const next = readUrl();
      next.run = runLink.dataset.runLink;
      go(next, true);
      return;
    }
    if (event.target.closest("[data-retry]")) { route(); return; }
    if (event.target.closest("[data-refresh]")) {
      const state = readUrl();
      if (state.run) loadReport(state.run);
      return;
    }
    if (event.target.closest("[data-export-preview]")) { exportPreview(); return; }
    if (event.target.closest("[data-export-write]")) { exportWrite(); }
  });

  window.addEventListener("popstate", route);

  route();
})();
