// dashboard/static/js/pages/experiment.js — P1: the run table and top cards.
// Every value printed here is an API display string (row.display); the page
// only filters and lays out. Links open P2 for one run.
(function () {
  "use strict";
  const { escapeHtml: esc, getJson } = window.Dash;
  const Ex = window.Experiment;
  const panel = document.getElementById("experiment-panel");

  const RUNS_PATH = "/api/experiment/runs";
  const COMPARE_PATH = "/api/experiment/compare";
  const REFRESH_MS = 5000;

  let runs = [];
  let compare = [];
  let arm = "";
  let split = "";

  function statusChip(status) {
    return Ex.chip(status, Ex.statusState(status));
  }

  function card(label, value) {
    return '<div class="kpi"><div class="k">' + esc(label) + '</div>' +
      '<div class="val num">' + esc(value) + "</div></div>";
  }

  function weekStart() {
    const now = new Date();
    const day = (now.getDay() + 6) % 7; // Monday = 0
    return new Date(now.getFullYear(), now.getMonth(), now.getDate() - day).getTime();
  }

  function cardsHtml() {
    const active = runs.filter((run) => run.status === "running").length;
    // GPU time, not wall time: gpu_s_total is the summary's GPU seconds (a
    // still-running run has none yet, so it contributes 0 until it finishes).
    const since = weekStart();
    const weekSeconds = runs.reduce((sum, run) => {
      const started = Date.parse(run.started_at || "");
      return started >= since ? sum + (run.gpu_s_total || 0) : sum;
    }, 0);
    const sealed = compare.filter((row) => row.split === "sealed" && row.micro_f1 != null)
      .sort((a, b) => b.micro_f1 - a.micro_f1);
    const best = sealed.length ? sealed[0].display.micro_f1 : Ex.DASH;
    return card("Active runs", String(active)) +
      card("GPU-hours this week", Ex.fmtHours(weekSeconds)) +
      card("Best sealed micro-F1", best);
  }

  function distinct(field) {
    return Array.from(new Set(runs.map((run) => run[field]).filter(Boolean))).sort();
  }

  function options(values, selected) {
    return ["<option value=\"\">All</option>"].concat(values.map((value) =>
      '<option value="' + esc(value) + '"' +
      (value === selected ? " selected" : "") + ">" + esc(value) + "</option>"
    )).join("");
  }

  function filtersHtml() {
    return '<div class="exp-filters">' +
      '<label>Arm <select id="arm-filter"></select></label>' +
      '<label>Split <select id="split-filter"></select></label>' +
      '<a class="exp-link" id="compare-link" href="/experiment/compare">Compare arms →</a>' +
      "</div>";
  }

  function rowHtml(run) {
    const d = run.display || {};
    return '<tr data-run="' + esc(run.run_id) + '" data-arm="' + esc(run.arm) +
      '" data-split="' + esc(run.split) + '">' +
      '<td><a href="/experiment/run?run=' + encodeURIComponent(run.run_id) + '">' +
      esc(run.run_id) + "</a></td>" +
      "<td>" + esc(run.arm) + "</td><td>" + esc(run.split) + "</td>" +
      "<td>" + statusChip(run.status) + "</td>" +
      '<td class="num">' + esc(d.frames) + "</td>" +
      '<td class="exp-progress"><div class="bar-track"><div class="bar-fill" ' +
      'style="width:' + esc(d.progress_pct) + '"></div></div>' +
      '<span class="muted num">' + esc(d.progress_pct) + "</span></td>" +
      '<td class="num">' + esc(d.elapsed) + "</td>" +
      '<td class="num">' + esc(d.gpu_time) + "</td>" +
      '<td class="num">' + esc(d.eta) + "</td>" +
      "<td>" + esc(d.stage) + "</td>" +
      '<td class="num">' + esc(d.exit_code) + "</td></tr>";
  }

  function visibleRuns() {
    return runs.filter((run) =>
      (!arm || run.arm === arm) && (!split || run.split === split));
  }

  function tableHtml() {
    const rows = visibleRuns().map(rowHtml).join("");
    return '<table class="data" id="runs-table"><thead><tr>' +
      "<th>Run</th><th>Arm</th><th>Split</th><th>Status</th><th>Frames</th>" +
      "<th>Progress</th><th>Wall</th><th>GPU</th><th>ETA</th><th>Stage</th>" +
      "<th>Exit</th></tr></thead><tbody>" +
      (rows || '<tr><td colspan="11" class="muted">No runs recorded yet.</td></tr>') +
      "</tbody></table>";
  }

  function paintTable() {
    const host = document.getElementById("runs-host");
    if (host) host.innerHTML = tableHtml();
  }

  function paint() {
    panel.classList.remove("pending");
    if (!document.getElementById("runs-host")) {
      panel.innerHTML =
        '<p class="lede">Every experiment run recorded on this machine, ' +
        "newest first. Open a run to inspect its frames and boxes, or compare " +
        "arms side by side.</p>" +
        '<div class="kpi-band exp-cards" id="experiment-cards"></div>' +
        filtersHtml() + '<div id="runs-host"></div>';
      document.getElementById("arm-filter").addEventListener("change", (event) => {
        arm = event.target.value;
        paintTable();
      });
      document.getElementById("split-filter").addEventListener("change", (event) => {
        split = event.target.value;
        paintTable();
      });
    }
    document.getElementById("experiment-cards").innerHTML = cardsHtml();
    // Update the option lists in place: the live <select> elements (and the
    // user's focus) survive the 5 s repaint.
    const armFilter = document.getElementById("arm-filter");
    const splitFilter = document.getElementById("split-filter");
    const armOptions = options(distinct("arm"), arm);
    const splitOptions = options(distinct("split"), split);
    if (armFilter.innerHTML !== armOptions) armFilter.innerHTML = armOptions;
    if (splitFilter.innerHTML !== splitOptions) splitFilter.innerHTML = splitOptions;
    paintTable();
  }

  function errorState(error) {
    return '<p class="empty-state" id="runs-error">Runs could not be loaded: ' +
      esc(error && error.message ? error.message : error) + "</p>";
  }

  function refresh() {
    return Promise.all([getJson(RUNS_PATH), getJson(COMPARE_PATH)])
      .then(([runRows, compareRows]) => {
        runs = Array.isArray(runRows) ? runRows : [];
        compare = Array.isArray(compareRows) ? compareRows : [];
        paint();
      })
      .catch((error) => {
        // A rendering bug must not leave the page stuck on "Loading runs…".
        panel.classList.remove("pending");
        const host = document.getElementById("runs-host");
        if (host) host.innerHTML = errorState(error);
        else panel.innerHTML = errorState(error);
      });
  }

  refresh();
  window.setInterval(refresh, REFRESH_MS);
})();
