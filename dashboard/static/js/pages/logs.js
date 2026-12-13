// dashboard/static/js/pages/logs.js - Logs (slice S5).
// A live tail of /api/logs (dashboard/logs.py + the view in
// dashboard/results_logs.py) with a Pause that really pauses: the refresh path
// reads the flag, so no request is made while paused, and Resume refreshes once
// immediately. Rows are one line each - time, level, source, message - and only
// a message with more than one line is a <details> (summary: first line, then
// the count of hidden lines). Level words, counts, sources and ranges arrive
// formatted; this module filters the tail, pages it with Show older and
// copies/downloads the shown text.
(function () {
  "use strict";
  const { escapeHtml: esc, getJson } = window.Dash;
  const LOGS_PATH = "/api/logs"; // page-owned endpoint literals
  const SOURCES_PATH = "/api/logs/sources";
  const REFRESH_MS = 5000;
  const TAIL = 200; // rows the endpoint returns per request
  const PAGE = 100; // rows painted before "Show older"
  const panel = document.getElementById("logs-panel");

  let view = null;
  let paused = false;
  let timer = null;
  let busy = false;
  let refreshFailed = false;
  let range = "all";
  let sourcesLoaded = false;
  let shown = PAGE;

  // --- requests -------------------------------------------------------------

  function query() {
    return `${LOGS_PATH}?tail=${TAIL}&range=${encodeURIComponent(range)}&history=0`;
  }

  function schedule() {
    if (timer) { clearTimeout(timer); timer = null; }
    if (!paused) timer = setTimeout(refresh, REFRESH_MS);
  }

  function refresh() {
    timer = null;
    if (paused) return;      // the flag is read here: Pause really stops the tail
    if (busy) { schedule(); return; }
    busy = true;
    getJson(query()).then((payload) => {
      busy = false;
      // A response that lands after Pause must not change the frozen tail.
      if (paused) return;
      if (!payload || !payload.view) {
        refreshFailed = true;
        paintNote();
        schedule();
        return;
      }
      refreshFailed = false;
      view = payload.view;
      paintRows();
      paintCounts();
      paintNote();
      syncSourceOptions();
      schedule();
    });
  }

  function loadSources() {
    getJson(SOURCES_PATH).then((sources) => {
      if (!sources) return;
      sourcesLoaded = true;
      paintSources(sources);
    });
  }

  // --- state ----------------------------------------------------------------

  function loadingState() {
    panel.classList.remove("pending");
    panel.innerHTML = '<div class="page-state" data-state="loading" role="status">' +
      '<p class="state-word">Loading the log tail…</p>' +
      '<div class="state-skeleton" aria-hidden="true"><span></span><span></span>' +
      "<span></span></div></div>";
  }

  function errorState() {
    panel.classList.remove("pending");
    panel.innerHTML = '<div class="page-state" data-state="error" role="alert">' +
      `<p class="state-word">${esc((view && view.error_view && view.error_view.title) ||
                                  "The logs could not load.")}</p>` +
      `<p class="state-why">${esc((view && view.error_view && view.error_view.why) ||
                                 "The dashboard server may still be starting.")}</p>` +
      '<button id="logs-retry" type="button">Retry</button></div>';
  }

  function emptyHtml(empty) {
    const actions = (empty.actions || []).map((action) =>
      `<a href="${esc(action.href)}">${esc(action.label)}</a>`).join("");
    return `<div class="page-state" data-state="empty"><h2>${esc(empty.title)}</h2>` +
      `<p>${esc(empty.what)}</p><p class="state-why">${esc(empty.why)}</p>` +
      (actions ? `<p class="empty-actions">${actions}</p>` : "") + "</div>";
  }

  // --- rows -----------------------------------------------------------------

  function rowHtml(row) {
    // The shared row line (design 4.3): time · level badge · stage/source · message.
    const when = `<span class="log-when num">${esc(row.clock || "")}</span>`;
    const badge = `<span class="log-level" data-tone="${esc(row.tone || "neutral")}">` +
      `${esc(row.level || "")}</span>`;
    const source = `<span class="log-source">${esc(row.source || "")}</span>`;
    const attrs = `data-level="${esc(row.level || "")}" ` +
      `data-source="${esc(row.source || "")}"`;
    if (row.multiline) {
      // The only row that is a disclosure: summary = first line + line count.
      return `<details class="log-entry log-multiline" ${attrs}>` +
        `<summary>${when}${badge}${source}` +
        `<span class="log-what">${esc(row.first_line || "")}` +
        `<span class="log-more-lines"> + ${esc(String(row.continuation_lines || 0))} lines</span>` +
        `</span></summary>` +
        `<pre class="log-detail">${esc(row.detail || "")}</pre></details>`;
    }
    const title = row.short ? ` title="${esc(row.detail || "")}"` : "";
    return `<div class="log-entry" ${attrs}>${when}${badge}${source}` +
      `<span class="log-what"${title}>${esc(row.short || row.detail || "")}</span></div>`;
  }

  function headerHtml() {
    return '<div class="log-row-head" aria-hidden="true"><span>Time</span>' +
      "<span>Level</span><span>Source</span><span>Event</span></div>";
  }

  function matches(row) {
    const search = (document.getElementById("log-search") || {}).value || "";
    const level = (document.getElementById("log-level-filter") || {}).value || "";
    const source = (document.getElementById("log-source-filter") || {}).value || "";
    if (level && row.level !== level) return false;
    if (source && row.source !== source) return false;
    const needle = search.trim().toLowerCase();
    if (!needle) return true;
    const haystack = [row.level, row.clock, row.source, row.crop, row.arm,
                      row.verdict, row.detail].filter(Boolean).join(" ").toLowerCase();
    return haystack.includes(needle);
  }

  function shownRows() {
    return ((view && view.rows) || []).filter(matches);
  }

  function paintRows() {
    const host = document.getElementById("log-rows");
    if (!host) return;
    const rows = shownRows();
    const visible = rows.slice(0, shown);
    const more = rows.length - visible.length;
    host.innerHTML = headerHtml() + (visible.length
      ? visible.map(rowHtml).join("")
      : '<p class="page-state" data-state="empty">No entry matches these filters.</p>');
    if (more > 0) {
      host.insertAdjacentHTML("beforeend",
        `<button id="log-more" type="button" class="log-more-btn">` +
        `Show older (${more})</button>`);
    }
  }

  function paintCounts() {
    const host = document.getElementById("log-count");
    if (!host || !view) return;
    const rows = shownRows();
    const shownNow = Math.min(shown, rows.length);
    host.textContent = (view.counts_text || view.count_text || "") +
      (rows.length ? ` · ${shownNow} shown` : "");
  }

  function paintLive() {
    const badge = document.getElementById("log-live");
    if (badge && view) {
      badge.textContent = paused ? view.paused_label : view.live_label;
      badge.dataset.tone = paused ? "neutral" : "live";
    }
    const button = document.getElementById("log-pause");
    if (button && view) {
      button.textContent = paused ? view.resume_label : view.pause_label;
      button.setAttribute("aria-pressed", paused ? "true" : "false");
    }
  }

  function paintNote() {
    const host = document.getElementById("log-note");
    if (!host || !view) return;
    const notes = (view.notes || []).slice();
    if (refreshFailed && view.stale_note) notes.push(view.stale_note);
    host.innerHTML = notes.map((note) => `<span class="log-note-line">${esc(note)}</span>`).join("");
  }

  function syncSourceOptions() {
    const select = document.getElementById("log-source-filter");
    if (!select || !view) return;
    const current = select.value;
    const options = view.source_filter.options || [];
    select.innerHTML = options.map((option) =>
      `<option value="${esc(option.value)}">${esc(option.label)}</option>`).join("");
    select.value = options.some((option) => option.value === current) ? current : "";
  }

  // --- sources --------------------------------------------------------------

  function paintSources(sources) {
    const host = document.getElementById("log-sources");
    if (!host) return;
    if (sources.state === "empty") {
      host.innerHTML = emptyHtml(sources.empty || {});
      return;
    }
    // Four columns: the SHA-256 hash is not operator information (design 4.6).
    const body = sources.rows.map((row) =>
      `<tr><td><span class="source-file">${esc(row.file || "")}</span>` +
      `<span class="source-path">${esc(row.path || "")}</span></td>` +
      `<td class="num">${esc(row.rows || "")}</td><td class="num">${esc(row.size || "")}</td>` +
      `<td class="num">${esc(row.last || "")}</td></tr>`
    ).join("");
    host.innerHTML = `<details class="log-sources-details"><summary>` +
      `${esc(sources.summary)}</summary>` +
      '<div class="table-wrap"><table class="data"><thead><tr>' +
      (sources.columns || []).map((name) => `<th>${esc(name)}</th>`).join("") +
      `</tr></thead><tbody>${body}</tbody></table></div>` +
      `<p class="chart-note">${esc(sources.note || "")}</p></details>`;
  }

  // --- copy / download ------------------------------------------------------

  function shownText() {
    return shownRows().map((row) => [row.level, row.clock, row.source, row.detail]
      .map((value) => (value == null ? "" : String(value).replace(/\r?\n/g, "\\n")))
      .join("\t")).join("\n");
  }

  function copyShown() {
    const text = shownText();
    const feedback = document.getElementById("log-copy-state");
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(() => {
        if (feedback && view) feedback.textContent = `${view.copy_label} ✓`;
      }).catch(() => {});
    }
  }

  function downloadShown() {
    const blob = new Blob([shownText()], { type: "text/tab-separated-values" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "logs-tail.tsv";
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  }

  // --- paint ----------------------------------------------------------------

  function toolbarHtml() {
    return '<div class="logs-toolbar">' +
      `<span id="log-live" class="run-status" data-tone="live">${esc(view.live_label)}</span>` +
      `<button id="log-pause" type="button" aria-pressed="false">${esc(view.pause_label)}</button>` +
      `<label class="filter-field">${esc(view.search.label)}` +
      `<input id="log-search" type="search" placeholder="${esc(view.search.placeholder)}"></label>` +
      `<label class="filter-field">${esc(view.level_filter.label)}` +
      `<select id="log-level-filter">` + view.level_filter.options.map((option) =>
        `<option value="${esc(option.value)}">${esc(option.label)}</option>`).join("") +
      "</select></label>" +
      `<label class="filter-field">${esc(view.source_filter.label)}` +
      `<select id="log-source-filter"></select></label>` +
      `<label class="filter-field">Time range` +
      `<select id="log-range">` + view.range.options.map((option) =>
        `<option value="${esc(option.value)}"${option.selected ? " selected" : ""}>` +
        `${esc(option.label)}</option>`).join("") + "</select></label>" +
      '<div class="logs-actions">' +
      `<button id="log-copy" type="button">${esc(view.copy_label)}</button>` +
      `<button id="log-download" type="button">${esc(view.download_label)}</button>` +
      '<span id="log-copy-state" class="muted"></span></div></div>';
  }

  function paint() {
    if (!view) return;
    panel.classList.remove("pending");
    if (view.empty) {
      panel.innerHTML = emptyHtml(view.empty);
      return;
    }
    panel.innerHTML = toolbarHtml() +
      '<div class="logs-meta"><p id="log-count" class="muted"></p>' +
      '<p id="log-note" class="logs-notes"></p></div>' +
      '<div id="log-rows" class="log-rows"></div>' +
      '<div id="log-sources"></div>';
    syncSourceOptions();
    paintRows();
    paintCounts();
    paintNote();
    paintLive();
    bind();
    if (!sourcesLoaded) loadSources();
  }

  function resetFilters() {
    shown = PAGE;
    paintRows();
    paintCounts();
  }

  function bind() {
    document.getElementById("log-pause").addEventListener("click", () => {
      paused = !paused;
      if (paused) {
        if (timer) { clearTimeout(timer); timer = null; }
      } else {
        refresh();   // Resume refreshes once immediately
      }
      paintLive();
    });
    document.getElementById("log-search").addEventListener("input", resetFilters);
    document.getElementById("log-level-filter").addEventListener("change", resetFilters);
    document.getElementById("log-source-filter").addEventListener("change", resetFilters);
    document.getElementById("log-range").addEventListener("change", (event) => {
      range = event.target.value;
      shown = PAGE;
      refresh();
    });
    document.getElementById("log-rows").addEventListener("click", (event) => {
      if (event.target && event.target.id === "log-more") {
        shown += PAGE;
        paintRows();
        paintCounts();
      }
    });
    document.getElementById("log-copy").addEventListener("click", copyShown);
    document.getElementById("log-download").addEventListener("click", downloadShown);
  }

  function load() {
    loadingState();
    getJson(query()).then((payload) => {
      if (!payload || !payload.view) { errorState(); return; }
      view = payload.view;
      paint();
      schedule();
    });
  }

  panel.addEventListener("click", (event) => {
    if (event.target.id === "logs-retry") load();
  });

  load();
})();
