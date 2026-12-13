// dashboard/static/js/pages/progress.js — renders the server-built Progress view.
// The live block answers "what is running now"; the grouped run list is one
// dropdown per experiment with its attempts nested; the annotation block and
// the reference curves are explicitly old data, never mixed into live content.
// The stale banner, the groups, the facts and every tooltip string are built in
// dashboard/progress.py: this renderer maps payload to DOM and prints strings,
// it formats nothing.
(function () {
  "use strict";
  const { escapeHtml: esc, getJson, onSnapshot } = window.Dash;
  const PROGRESS = "/api/progress";
  const CURVES = "/api/progress/curves";
  const RUNS = "/api/progress/runs";

  const SVG_W = 720;
  const SVG_H = 260;
  const PAD = { left: 58, right: 18, top: 14, bottom: 44 };
  let live = null;
  let curves = null;
  let detail = null;
  let shown = 12;

  function scale(value, min, max, start, end) {
    if (!(max > min)) return start;
    return start + ((value - min) / (max - min)) * (end - start);
  }

  function legend(chart) {
    if (!chart.legend || chart.legend.length < 1) return "";
    return `<div class="chart-legend">` + chart.legend.map((item) =>
      `<span data-tone="${esc(item.tone || "accent")}"><i aria-hidden="true"></i>${esc(item.label)}</span>`
    ).join("") + `</div>`;
  }

  function lineChart(chart) {
    const innerW = SVG_W - PAD.left - PAD.right;
    const innerH = SVG_H - PAD.top - PAD.bottom;
    const x0 = PAD.left;
    const y0 = PAD.top + innerH;
    const sx = (v) => scale(v, chart.x.min, chart.x.max, x0, x0 + innerW);
    const sy = (v) => scale(v, chart.y.min, chart.y.max, y0, PAD.top);
    let svg = `<svg class="progress-svg" viewBox="0 0 ${SVG_W} ${SVG_H}" role="img" ` +
      `aria-label="${esc(chart.question)}">`;
    chart.y.ticks.forEach((tick) => {
      const y = sy(tick.value);
      svg += `<line class="chart-grid" x1="${x0}" y1="${y}" x2="${x0 + innerW}" y2="${y}"></line>` +
        `<text class="chart-axis" x="${x0 - 8}" y="${y + 4}" text-anchor="end">${esc(tick.label)}</text>`;
    });
    chart.x.ticks.forEach((tick) => {
      svg += `<text class="chart-axis" x="${sx(tick.value)}" y="${y0 + 16}" text-anchor="middle">` +
        `${esc(tick.label)}</text>`;
    });
    svg += `<text class="chart-axis axis-name" x="${x0 + innerW / 2}" y="${SVG_H - 8}" ` +
      `text-anchor="middle">${esc(chart.x.label)}</text>`;
    svg += `<text class="chart-axis axis-name" transform="translate(14 ${PAD.top + innerH / 2}) rotate(-90)" ` +
      `text-anchor="middle">${esc(chart.y.label)}</text>`;
    chart.series.forEach((series) => {
      if (!series.band || series.band.length < 2) return;
      const upper = series.band.map((b) => `${sx(b.x)},${sy(b.hi)}`);
      const lower = series.band.slice().reverse().map((b) => `${sx(b.x)},${sy(b.lo)}`);
      svg += `<polygon class="chart-band" data-tone="${esc(series.tone)}" ` +
        `points="${upper.concat(lower).join(" ")}"></polygon>`;
    });
    (chart.refs || []).forEach((ref) => {
      const y = sy(ref.value);
      svg += `<line class="chart-ref" x1="${x0}" y1="${y}" x2="${x0 + innerW}" y2="${y}"></line>` +
        `<text class="chart-ref-label" x="${x0 + innerW}" y="${y - 4}" text-anchor="end">${esc(ref.label)}</text>`;
    });
    chart.series.forEach((series) => {
      const points = series.points.map((p) => `${sx(p.x)},${sy(p.y)}`).join(" ");
      svg += `<polyline class="chart-line" data-tone="${esc(series.tone)}" points="${points}"></polyline>`;
      series.points.forEach((p) => {
        svg += `<circle class="chart-point" data-tone="${esc(series.tone)}" ` +
          `cx="${sx(p.x)}" cy="${sy(p.y)}" r="4" data-tip="${esc(p.tip)}">` +
          `<title>${esc(p.tip)}</title></circle>`;
      });
    });
    return svg + `</svg>`;
  }

  function barChart(chart) {
    const segments = chart.segments.map((segment) =>
      `<span class="progress-bar-seg" data-tone="${esc(segment.tone)}" ` +
      `style="width:${esc(segment.percent)}%" data-tip="${esc(segment.tip)}" ` +
      `title="${esc(segment.tip)}"></span>`).join("");
    const labels = chart.segments.map((segment) =>
      `<span class="progress-bar-label"><b class="num">${esc(segment.percent)}%</b> ` +
      `${esc(segment.label)}</span>`).join("");
    return `<div class="progress-bar" role="img" aria-label="${esc(chart.caption)}">` +
      `${segments}</div><div class="progress-bar-labels">${labels}</div>`;
  }

  // A reference chart states where it came from and how old it is; without
  // this line an old curve reads as live next to live progress.
  function referenceScope(chart) {
    if (!chart.reference) return "";
    return `<p class="chart-scope" data-stale="${chart.reference.stale ? "true" : "false"}">` +
      `<span class="scope-badge">${esc(chart.reference.badge)}</span> ` +
      `${esc(chart.reference.text)}</p>`;
  }

  function renderChart(chart) {
    if (!chart) return "";
    const id = esc(chart.id);
    if (chart.placeholder) {
      return `<article class="progress-chart" data-chart-id="${id}">` +
        `<h3 class="chart-question">${esc(chart.question)}</h3>` +
        (chart.caption ? `<p class="chart-caption">${esc(chart.caption)}</p>` : "") +
        referenceScope(chart) +
        `<p class="chart-empty">${esc(chart.placeholder)}</p>` +
        (chart.note ? `<p class="chart-note">${esc(chart.note)}</p>` : "") +
        `</article>`;
    }
    const body = chart.kind === "bar" ? barChart(chart) : lineChart(chart);
    return `<article class="progress-chart" data-chart-id="${id}">` +
      `<h3 class="chart-question">${esc(chart.question)}</h3>` +
      (chart.caption ? `<p class="chart-caption">${esc(chart.caption)}</p>` : "") +
      referenceScope(chart) + body + legend(chart) +
      (chart.note ? `<p class="chart-note">${esc(chart.note)}</p>` : "") +
      `<div class="chart-tip" hidden></div></article>`;
  }

  function bindTips(root) {
    root.querySelectorAll("[data-tip]").forEach((el) => {
      el.addEventListener("mouseenter", () => {
        const tip = el.closest(".progress-chart").querySelector(".chart-tip");
        if (!tip) return;
        tip.textContent = el.getAttribute("data-tip");
        tip.hidden = false;
      });
      el.addEventListener("mouseleave", () => {
        const tip = el.closest(".progress-chart").querySelector(".chart-tip");
        if (tip) tip.hidden = true;
      });
    });
  }

  // --- progress bars: server-built payload, printed unchanged ---------------

  function barHtml(bar, mini) {
    if (!bar) return "";
    const tag = mini ? "span" : "div";
    const tone = esc(bar.tone || "accent");
    if (bar.indeterminate) {
      return `<${tag} class="live-bar${mini ? " mini" : ""}" data-indeterminate="true" ` +
        `data-tone="${tone}" role="progressbar" aria-label="${esc(bar.text || "Progress")}">` +
        `<span class="live-bar-fill"></span></${tag}>` +
        (mini || !bar.text ? "" : `<p class="live-bar-text">${esc(bar.text)}</p>`);
    }
    const barEl = `<${tag} class="live-bar${mini ? " mini" : ""}" data-indeterminate="false" ` +
      `data-tone="${tone}" role="progressbar" aria-valuemin="0" aria-valuemax="100" ` +
      `aria-valuenow="${esc(bar.percent)}" aria-label="${esc(bar.text || "Progress")}">` +
      `<span class="live-bar-fill" style="width:${esc(bar.percent)}%"></span></${tag}>`;
    if (mini) return barEl;
    return barEl +
      `<p class="live-bar-text"><b class="num">${esc(bar.percent)}%</b>` +
      (bar.text ? ` · ${esc(bar.text)}` : "") +
      (bar.detail ? ` <span class="muted">· ${esc(bar.detail)}</span>` : "") + `</p>`;
  }

  function metaHtml(entry) {
    return [entry.model_text, entry.elapsed_text, entry.eta_text]
      .filter(Boolean).map((text) => `<span>${esc(text)}</span>`).join("");
  }

  // --- now running: the first thing the page answers ------------------------

  function nowCard(card) {
    const status = card.status || {};
    return `<article class="now-card" data-active="${card.active ? "true" : "false"}" ` +
      `data-state="${esc(card.data_state || "unknown")}">` +
      `<div class="now-head">` +
      `<span class="run-status" data-tone="${esc(status.tone || "neutral")}">${esc(status.word || "")}</span>` +
      `<h2 class="now-title">${esc(card.task_text || "Run")}</h2>` +
      (card.age_text ? `<span class="now-age num">${esc(card.age_text)}</span>` : "") +
      `</div>` + barHtml(card.bar) +
      `<div class="now-meta">${metaHtml(card)}</div>` +
      (card.state_detail ? `<p class="now-detail">${esc(card.state_detail)}</p>` : "") +
      (card.source ? `<p class="now-name">${esc(card.source)}</p>` : "") +
      `</article>`;
  }

  function paintNow() {
    const host = document.getElementById("progress-now");
    if (!host || !detail || !detail.now) return;
    const now = detail.now;
    host.innerHTML =
      `<div class="now-headline"><h2 class="now-question">${esc(now.question || "")}</h2>` +
      `<p class="now-state" data-state="${esc(now.state || "empty")}">${esc(now.headline || "")}</p></div>` +
      (now.cards || []).map(nowCard).join("");
  }

  // --- annotation block: named, stale, below the live content --------------

  function paintFreshness() {
    const host = document.getElementById("progress-freshness");
    const fresh = live && live.freshness;
    if (!host || !fresh) return;
    host.innerHTML =
      `<div class="progress-banner" data-state="${esc(fresh.state)}" role="status">` +
      `<span class="progress-badge">${esc(fresh.badge)}</span>` +
      `<div class="progress-banner-body">` +
      `<p class="progress-banner-headline">${esc(fresh.headline)}</p>` +
      (fresh.when ? `<p class="progress-banner-when num">${esc(fresh.when)}</p>` : "") +
      `<p class="progress-banner-detail">${esc(fresh.detail)}</p>` +
      `</div></div>`;
  }

  function paintAnnotation() {
    if (!live) return;
    paintFreshness();
    const summary = document.getElementById("progress-summary");
    if (summary) {
      summary.innerHTML = (live.summary || []).map((item) =>
        `<div class="progress-kpi"><div class="k">${esc(item.key)}</div>` +
        `<div class="v num">${esc(item.value)}</div></div>`).join("");
    }
    const provenance = document.getElementById("progress-provenance");
    if (provenance) provenance.textContent = live.provenance || "";
    const host = document.getElementById("progress-charts");
    if (host) {
      host.innerHTML = (live.charts || []).map(renderChart).join("");
      bindTips(host);
    }
    const note = document.getElementById("progress-latency-note");
    if (note) {
      note.textContent = live.latency_note || "";
      note.hidden = !live.latency_note;
    }
  }

  // --- reference curves: tied to their runs and age, never live ------------

  function paintReference() {
    const host = document.getElementById("progress-reference-charts");
    const title = document.getElementById("progress-reference-title");
    if (!host || !curves) return;
    const ref = curves.reference;
    if (title) {
      title.innerHTML = ref
        ? `<span class="scope-badge">${esc(ref.badge)}</span> ` +
          `${esc(ref.title)} <span class="block-age">· ${esc(ref.age_text || "age not recorded")}</span>` +
          `<span class="block-caption">${esc(ref.text)}</span>`
        : "Crop verification curves";
    }
    host.innerHTML = (curves.charts || []).map(renderChart).join("");
    bindTips(host);
  }

  // --- run selector + facts -------------------------------------------------

  function selectedEntry() {
    if (!detail) return null;
    const entries = detail.entries || [];
    return entries.find((entry) => entry.selected) || entries[0] || null;
  }

  function metricsHtml(entry) {
    return (entry.metrics || []).map((metric) =>
      `<span class="run-metric-chip"><b>${esc(metric.key)}</b> ` +
      `<span class="num">${esc(metric.value)}</span></span>`).join("");
  }

  function factsHtml(entry) {
    return (entry.facts || []).map((fact) =>
      `<div class="progress-fact"><span class="k">${esc(fact.key)}</span>` +
      (fact.value
        ? `<span class="v num">${esc(fact.value)}</span>`
        : `<span class="v progress-missing">${esc(fact.reason)}</span>`) + `</div>`).join("");
  }

  function paintFacts() {
    const host = document.getElementById("progress-facts");
    const entry = selectedEntry();
    if (!host || !entry) return;
    const progress = entry.progress
      ? `<p class="run-progress"><b class="num">${esc(entry.progress.text)}</b>` +
        (entry.progress.pct != null ? ` · ${esc(entry.progress.pct)}%` : "") +
        (entry.seeds_text ? ` · ${esc(entry.seeds_text)}` : "") + `</p>`
      : "";
    host.innerHTML =
      `<h3 class="facts-title">Run facts · ${esc(entry.name)}</h3>` +
      `<p class="chart-caption">${esc(entry.source)} · ` +
      `${esc((entry.status || {}).word || "")}` +
      (entry.age_text ? ` · last data ${esc(entry.age_text)}` : "") +
      (entry.window_text ? ` · ${esc(entry.window_text)}` : "") + `</p>` +
      barHtml(entry.bar) + progress +
      `<div class="now-meta">${metaHtml(entry)}</div>` +
      (entry.state_detail ? `<p class="now-detail">${esc(entry.state_detail)}</p>` : "") +
      `<div class="progress-facts-grid">${factsHtml(entry)}</div>` +
      `<div class="run-metric-chips">${metricsHtml(entry)}</div>` +
      // Charts carried by one attempt are diagnosis of that attempt only.
      ((entry.charts || []).length
        ? `<div class="run-detail-charts">${entry.charts.map(renderChart).join("")}</div>`
        : "");
    bindTips(host);
  }

  function attemptHtml(attempt) {
    const state = attempt.state || {};
    return `<button type="button" class="run-choice run-attempt" ` +
      `data-run="${esc(attempt.id)}" aria-pressed="${attempt.selected ? "true" : "false"}">` +
      `<span class="run-attempt-head">` +
      `<span class="run-attempt-id">${esc(attempt.short)}</span>` +
      `<span class="run-status" data-tone="${esc(state.tone || "neutral")}">` +
      `${esc(state.word || "")}</span>` +
      `<span class="run-attempt-times">${esc(attempt.started_text)} · ` +
      `${esc(attempt.duration_text)}</span>` +
      (attempt.age_text
        ? `<span class="run-attempt-age num">last data ${esc(attempt.age_text)}</span>` : "") +
      `</span>` +
      (attempt.evidence_text
        ? `<span class="run-attempt-evidence">${esc(attempt.evidence_text)}</span>` : "") +
      (attempt.bar
        ? `<span class="run-choice-bar">${barHtml(attempt.bar, true)}` +
          (attempt.bar.indeterminate
            ? "" : `<span class="num">${esc(attempt.bar.percent)}%</span>`) + `</span>`
        : "") +
      `</button>`;
  }

  function groupHtml(group) {
    return `<details class="run-group" data-group="${esc(group.id)}"` +
      `${group.open ? " open" : ""}>` +
      `<summary><span class="run-group-title">${esc(group.title)}</span>` +
      `<span class="run-group-state">${esc(group.summary_text)}</span></summary>` +
      `<div class="run-group-attempts">${(group.attempts || []).map(attemptHtml).join("")}</div>` +
      `</details>`;
  }

  function paintRuns() {
    const host = document.getElementById("progress-runs");
    if (!host || !detail) return;
    // A user's open/closed choice survives the periodic refresh.
    const previous = new Map([...host.querySelectorAll("details.run-group")]
      .map((el) => [el.getAttribute("data-group"), el.open]));
    const summary = detail.summary || {};
    host.innerHTML =
      `<div class="runs-head"><h2 class="runs-title">${esc(detail.title || "")}</h2>` +
      `<p class="runs-summary">${esc(summary.text || "")}</p></div>` +
      `<p class="chart-caption">${esc(summary.note || "")}</p>` +
      `<div class="run-groups">${(detail.groups || []).map(groupHtml).join("") ||
        `<p class="muted">${esc((detail.empty || {}).title || "")}</p>`}</div>` +
      (detail.hidden_note ? `<p class="chart-note">${esc(detail.hidden_note)}</p>` : "") +
      `<p class="chart-note">${esc(detail.legend || "")}</p>`;
    host.querySelectorAll("details.run-group").forEach((el) => {
      const id = el.getAttribute("data-group");
      if (previous.has(id)) el.open = previous.get(id);
    });
  }

  function openRun(id, push) {
    if (!id) return;
    if (push) {
      const url = new URL(location.href);
      url.searchParams.set("run", id);
      history.pushState(null, "", url);
    }
    loadDetail(id);
  }

  function loadDetail(requested) {
    const query = requested ? "?run=" + encodeURIComponent(requested) : "";
    return getJson(RUNS + query).then((payload) => {
      if (!payload) return;
      detail = payload;
      paintNow();
      paintRuns();
      paintFacts();
      const entry = selectedEntry();
      if (entry && !requested) {
        const url = new URL(location.href);
        url.searchParams.set("run", entry.id);
        history.replaceState(null, "", url);
      }
    });
  }

  // --- drill-down -----------------------------------------------------------

  const ALL_LABELS = { metric: "All metrics", arm: "All arms", column: "All columns" };

  function fillFilters(filters) {
    for (const name of ["metric", "arm", "column"]) {
      const select = document.getElementById(`filter-${name}`);
      if (!select) continue;
      const options = [`<option value="all">${ALL_LABELS[name]}</option>`].concat(
        ((filters || {})[name] || []).map((option) =>
          `<option value="${esc(option.value)}">${esc(option.label)}</option>`));
      select.innerHTML = options.join("");
    }
  }

  function renderDrilldown() {
    const host = document.getElementById("progress-all-charts");
    const hint = document.querySelector(".progress-all-hint");
    const more = document.getElementById("progress-show-more");
    if (!host || !curves) return;
    const metric = document.getElementById("filter-metric").value;
    const arm = document.getElementById("filter-arm").value;
    const column = document.getElementById("filter-column").value;
    const picked = metric !== "all" || arm !== "all" || column !== "all";
    if (!picked) {
      host.innerHTML = "";
      hint.hidden = false;
      more.hidden = true;
      return;
    }
    hint.hidden = true;
    const matching = curves.drilldown.entries.filter((entry) =>
      (metric === "all" || entry.metric === metric) &&
      (arm === "all" || entry.arm === arm) &&
      (column === "all" || entry.column === column));
    host.innerHTML = matching.slice(0, shown).map((entry) => renderChart(entry.chart)).join("");
    bindTips(host);
    more.hidden = matching.length <= shown;
    more.textContent = `Show more (${matching.length - shown} left)`;
  }

  function mount() {
    document.getElementById("progress-panel").innerHTML =
      `<section id="progress-now" class="progress-now"></section>` +
      `<section id="progress-runs" class="progress-runs"></section>` +
      `<section id="progress-facts" class="progress-facts"></section>` +
      `<section id="progress-annotation" class="progress-annotation">` +
      `<div id="progress-freshness" class="progress-freshness"></div>` +
      `<div id="progress-summary" class="progress-summary"></div>` +
      `<p id="progress-provenance" class="progress-provenance"></p>` +
      `<section id="progress-charts" class="progress-charts"></section>` +
      `<p id="progress-latency-note" class="latency-note" hidden></p>` +
      `</section>` +
      `<section id="progress-reference" class="progress-reference">` +
      `<h2 id="progress-reference-title" class="block-title"></h2>` +
      `<div id="progress-reference-charts" class="progress-charts"></div>` +
      `</section>` +
      `<details id="progress-all" class="progress-all"><summary>All metrics</summary>` +
      `<div class="progress-filters">` +
      `<label>Metric <select id="filter-metric"></select></label>` +
      `<label>Arm <select id="filter-arm"></select></label>` +
      `<label>Column <select id="filter-column"></select></label></div>` +
      `<p class="progress-all-hint">Pick a metric, arm or column to draw its chart.</p>` +
      `<div id="progress-all-charts" class="progress-all-charts"></div>` +
      `<button id="progress-show-more" type="button" hidden>Show more</button></details>`;
    for (const name of ["metric", "arm", "column"]) {
      document.getElementById(`filter-${name}`).addEventListener("change", () => {
        shown = 12;
        renderDrilldown();
      });
    }
    document.getElementById("progress-show-more").addEventListener("click", () => {
      shown += 12;
      renderDrilldown();
    });
    document.getElementById("progress-runs").addEventListener("click", (event) => {
      const button = event.target.closest("[data-run]");
      if (button) openRun(button.getAttribute("data-run"), true);
    });
  }

  function showError() {
    document.getElementById("progress-panel").innerHTML =
      `<div class="empty-state progress-error"><p>Could not load progress.</p>` +
      `<button id="progress-retry" type="button">Retry</button></div>`;
    document.getElementById("progress-retry").addEventListener("click", load);
  }

  function load() {
    Promise.all([getJson(PROGRESS), getJson(CURVES)]).then(([progress, curveView]) => {
      live = progress && progress.view ? progress.view : live;
      curves = curveView && curveView.drilldown ? curveView : curves;
      if (!live) { showError(); return; }
      if (!document.getElementById("progress-summary")) mount();
      paintAnnotation();
      paintReference();
      fillFilters(curves ? curves.drilldown.filters : null);
      renderDrilldown();
      loadDetail(new URLSearchParams(location.search).get("run"));
    });
  }

  onSnapshot((snapshot) => {
    if (!snapshot || !snapshot.progress || !snapshot.progress.view) return;
    live = snapshot.progress.view;
    if (!document.getElementById("progress-summary")) mount();
    paintAnnotation();
  });

  window.addEventListener("popstate", () =>
    loadDetail(new URLSearchParams(location.search).get("run")));

  // The classifier run's progress is a file read, not part of the SSE snapshot:
  // refresh it while the page is visible so the Now-running block stays current.
  setInterval(() => {
    if (!document.hidden && document.getElementById("progress-now")) {
      loadDetail(new URLSearchParams(location.search).get("run"));
    }
  }, 15000);

  document.getElementById("progress-panel").classList.remove("pending");
  mount();
  load();
})();
