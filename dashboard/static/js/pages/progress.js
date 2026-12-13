// dashboard/static/js/pages/progress.js - renders the server-built Progress view.
// The live block answers "what is running now"; the grouped run list is one
// dropdown per experiment with its attempts as rows; the selected run's facts
// sit directly under it; the annotation block is explicitly old data, named,
// one line, and collapsed. Progress keeps progress: the threshold / quality
// curves are model quality and live on the Classifier Results surface. Every
// string is built in dashboard/progress.py: this renderer maps payload to DOM
// and prints strings, it formats nothing.
(function () {
  "use strict";
  const { escapeHtml: esc, getJson, onSnapshot } = window.Dash;
  const { renderChart, bindTips } = window.DashCharts;
  const PROGRESS = "/api/progress";
  const RUNS = "/api/progress/runs";

  let live = null;
  let detail = null;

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

  // --- running now: the first thing the page answers ------------------------

  function nowCard(card) {
    const status = card.status || {};
    return `<article class="now-card" data-active="${card.active ? "true" : "false"}" ` +
      `data-state="${esc(card.data_state || "unknown")}">` +
      `<div class="now-head">` +
      `<span class="run-status" data-tone="${esc(status.tone || "neutral")}">${esc(status.word || "")}</span>` +
      `<h3 class="now-title">${esc(card.task_text || "Run")}</h3>` +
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
    const cards = now.cards || [];
    host.innerHTML =
      `<h2 class="now-heading">${esc(now.title || "Running now")}</h2>` +
      (cards.length
        ? cards.map(nowCard).join("")
        : `<p class="now-empty">${esc(now.headline || "Nothing is running.")}</p>`);
  }

  // --- annotation block: named, stale, one line, history collapsed ---------

  function paintFreshness() {
    const host = document.getElementById("progress-freshness");
    const fresh = live && live.freshness;
    if (!host || !fresh) return;
    host.innerHTML =
      `<div class="progress-banner" data-state="${esc(fresh.state)}" role="status">` +
      `<span class="progress-badge">${esc(fresh.badge)}</span>` +
      `<p class="progress-banner-headline">${esc(fresh.headline)}</p>` +
      `<details class="progress-banner-more"><summary>Details</summary>` +
      (fresh.when ? `<p class="progress-banner-when num">${esc(fresh.when)}</p>` : "") +
      `<p class="progress-banner-detail">${esc(fresh.detail)}</p>` +
      `</details></div>`;
  }

  function paintAnnotation() {
    if (!live) return;
    paintFreshness();
    const summary = document.getElementById("progress-summary");
    if (summary) {
      // The files behind the numbers are provenance: available on hover, not
      // another sentence on the page.
      summary.title = live.provenance || "";
      summary.innerHTML = (live.summary || []).map((item) =>
        `<div class="progress-kpi"><div class="k">${esc(item.key)}</div>` +
        `<div class="v num">${esc(item.value)}</div></div>`).join("");
    }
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

  // --- run list + the selected run's facts ----------------------------------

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
      `<h3 class="facts-title">${esc(entry.name)}</h3>` +
      `<p class="chart-caption">${esc(entry.source)} · ` +
      `${esc((entry.status || {}).word || "")}` +
      (entry.age_text ? ` · last data ${esc(entry.age_text)}` : "") +
      (entry.window_text ? ` · ${esc(entry.window_text)}` : "") + `</p>` +
      barHtml(entry.bar) + progress +
      `<div class="now-meta">${metaHtml(entry)}</div>` +
      (entry.state_detail ? `<p class="now-detail">${esc(entry.state_detail)}</p>` : "") +
      `<div class="progress-facts-grid">${factsHtml(entry)}</div>` +
      `<div class="run-metric-chips">${metricsHtml(entry)}</div>` +
      // Charts carried by one attempt are diagnosis of a live attempt only.
      (entry.active && (entry.charts || []).length
        ? `<div class="run-detail-charts">${entry.charts.map(renderChart).join("")}</div>`
        : "");
    bindTips(host);
  }

  function attemptHtml(attempt) {
    const state = attempt.state || {};
    return `<a class="run-row" href="${esc(attempt.href || "#")}" ` +
      `data-run="${esc(attempt.id)}" ` +
      `aria-current="${attempt.selected ? "true" : "false"}"` +
      (attempt.evidence_text ? ` title="${esc(attempt.evidence_text)}"` : "") + `>` +
      `<span class="run-row-id">${esc(attempt.short)}</span>` +
      `<span class="run-status" data-tone="${esc(state.tone || "neutral")}">` +
      `${esc(state.word || "")}</span>` +
      (attempt.counters_text
        ? `<span class="run-row-counters num">${esc(attempt.counters_text)}</span>` : "") +
      `<span class="run-row-times">${esc(attempt.started_text)} · ` +
      `${esc(attempt.duration_text)}</span>` +
      (attempt.age_text
        ? `<span class="run-row-age num">last data ${esc(attempt.age_text)}</span>` : "") +
      (attempt.bar
        ? `<span class="run-row-bar">${barHtml(attempt.bar, true)}` +
          (attempt.bar.indeterminate
            ? "" : `<span class="num">${esc(attempt.bar.percent)}%</span>`) + `</span>`
        : "") +
      `</a>`;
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
    const hover = [summary.note, detail.hidden_note].filter(Boolean).join(" ");
    host.innerHTML =
      `<div class="runs-head"><h2 class="runs-title">${esc(detail.title || "All runs")}</h2>` +
      `<p class="runs-summary"${hover ? ` title="${esc(hover)}"` : ""}>` +
      `${esc(summary.text || "")}</p></div>` +
      `<div class="run-groups">${(detail.groups || []).map(groupHtml).join("") ||
        `<p class="muted">${esc((detail.empty || {}).title || "")}</p>`}</div>`;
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

  function mount() {
    document.getElementById("progress-panel").innerHTML =
      `<section id="progress-now" class="progress-now"></section>` +
      `<section id="progress-runs" class="progress-runs"></section>` +
      `<section id="progress-facts" class="progress-facts"></section>` +
      `<section id="progress-annotation" class="progress-annotation">` +
      `<div id="progress-freshness" class="progress-freshness"></div>` +
      `<div id="progress-summary" class="progress-summary"></div>` +
      `<details class="annotation-history"><summary>Annotation history</summary>` +
      `<section id="progress-charts" class="progress-charts"></section>` +
      `</details>` +
      `<p id="progress-latency-note" class="latency-note" hidden></p>` +
      `</section>`;
    document.getElementById("progress-runs").addEventListener("click", (event) => {
      const row = event.target.closest("[data-run]");
      if (!row) return;
      // Rows are real links (?run=<id>); the handler only avoids the reload.
      event.preventDefault();
      openRun(row.getAttribute("data-run"), true);
    });
  }

  function showError() {
    document.getElementById("progress-panel").innerHTML =
      `<div class="empty-state progress-error"><p>Could not load progress.</p>` +
      `<button id="progress-retry" type="button">Retry</button></div>`;
    document.getElementById("progress-retry").addEventListener("click", load);
  }

  function load() {
    getJson(PROGRESS).then((progress) => {
      live = progress && progress.view ? progress.view : live;
      if (!live) { showError(); return; }
      if (!document.getElementById("progress-summary")) mount();
      paintAnnotation();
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
  // refresh it while the page is visible so the Running now block stays current.
  setInterval(() => {
    if (!document.hidden && document.getElementById("progress-now")) {
      loadDetail(new URLSearchParams(location.search).get("run"));
    }
  }, 15000);

  document.getElementById("progress-panel").classList.remove("pending");
  mount();
  load();
})();
