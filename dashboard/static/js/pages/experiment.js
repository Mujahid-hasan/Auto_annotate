// dashboard/static/js/pages/experiment.js - P1: the experiment list.
// The list shows EXPERIMENTS (one row per arm · split, the identity the API
// derives from real run fields), with each experiment's runs nested under it,
// every run labelled with its name and local start time. Opening an
// experiment fetches its staged narrative. Every printed value is an API
// display string (row.display / group.latest_time); the page only groups,
// filters and lays out.
(function () {
  "use strict";
  const { escapeHtml: esc, getJson } = window.Dash;
  const Ex = window.Experiment;
  const panel = document.getElementById("experiment-panel");

  const EXPERIMENTS_PATH = "/api/experiment/experiments";
  const COMPARE_PATH = "/api/experiment/compare";
  const REFRESH_MS = 5000;

  let groups = [];
  let compare = [];
  let selectedKey = new URLSearchParams(location.search).get("experiment") || "";
  let hostRendered = false;
  // The staged narrative per experiment key: an API payload, or false when
  // it could not be loaded. Fetched when the experiment is opened, kept.
  const narratives = {};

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

  function allRuns() {
    return groups.reduce((runs, group) => runs.concat(group.runs), []);
  }

  function cardsHtml() {
    const runs = allRuns();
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

  function runRowHtml(run) {
    const d = run.display || {};
    const facts = [
      ["frames", d.frames],
      ["wall", d.elapsed],
      ["GPU", d.gpu_time],
    ];
    if (run.status === "running") facts.push(["ETA", d.eta]);
    if (d.stage && d.stage !== Ex.DASH) facts.push(["stage", d.stage]);
    facts.push(["exit", d.exit_code]);
    return '<li class="experiment-run" data-run="' + esc(run.run_id) + '">' +
      '<a class="run-link" href="/experiment/run?run=' +
      encodeURIComponent(run.run_id) + '">' + esc(Ex.shortRunId(run.run_id)) +
      "</a>" +
      '<span class="run-time num">' + esc(d.started_at) + "</span>" +
      statusChip(run.status) +
      facts.map(([label, value]) =>
        '<span class="run-fact"><span class="muted">' + esc(label) + "</span> " +
        '<span class="num">' + esc(value) + "</span></span>").join("") +
      "</li>";
  }

  function resultHtml(result) {
    if (!result) return "";
    return '<section class="experiment-result" id="narrative-result" ' +
      'data-recorded="' + (result.recorded ? "true" : "false") + '">' +
      '<h4>Scored result of the newest run</h4>' +
      (result.recorded
        ? '<ul class="experiment-result-lines">' + result.lines.map((line) =>
          "<li>" + esc(line) + "</li>").join("") + "</ul>"
        : '<p class="exp-purpose">' + esc(result.note) + "</p>") +
      "</section>";
  }

  function narrativeHtml(key) {
    const payload = narratives[key];
    if (payload === undefined) {
      return '<p class="muted">Open to see the stages this experiment has been through.</p>';
    }
    if (!payload) {
      return '<p class="empty-state">The staged view could not be loaded for ' +
        "this experiment.</p>";
    }
    return '<p class="exp-purpose" id="narrative-purpose">' + esc(payload.purpose) +
      ' <span class="muted">Stage data from its newest run (' +
      esc(payload.narrative_run.time) + ").</span></p>" +
      resultHtml(payload.result) +
      Ex.stageCardsHtml(payload.stages, payload.missing_text, payload.missing);
  }

  function groupHtml(group) {
    return '<details class="experiment-group" data-key="' + esc(group.key) + '"' +
      (group.key === selectedKey ? " open" : "") + ">" +
      '<summary class="experiment-summary">' +
      '<span class="experiment-name">' + esc(group.label) + "</span>" +
      (group.current ? '<span class="experiment-current">current</span>' : "") +
      '<span class="experiment-stages muted">' + esc(group.stage_summary) + "</span>" +
      '<span class="experiment-meta num">' + esc(String(group.run_count)) + " run" +
      (group.run_count === 1 ? "" : "s") + " · " + esc(group.latest_time) + "</span>" +
      statusChip(group.latest_status) +
      "</summary>" +
      '<div class="experiment-body">' +
      '<div class="experiment-narrative" id="narrative-' + esc(group.key) + '">' +
      (group.key === selectedKey
        ? narrativeHtml(group.key)
        : '<p class="muted">Open to see the stages this experiment has been through.</p>') +
      "</div>" +
      '<h4 class="experiment-runs-title">Runs <span class="muted">(' +
      group.runs.length + ")</span></h4>" +
      '<ul class="experiment-runs">' + group.runs.map(runRowHtml).join("") +
      "</ul></div></details>";
  }

  function paint() {
    panel.classList.remove("pending");
    if (!document.getElementById("experiments-host")) {
      panel.innerHTML =
        '<p class="lede">One row per experiment (an arm on a dataset split), ' +
        "newest first, with its runs nested under it and each run's start time. " +
        "Open an experiment to see the stages it has been through; open a run to " +
        "inspect its frames and boxes.</p>" +
        '<div class="kpi-band exp-cards" id="experiment-cards"></div>' +
        '<div class="exp-actions"><a class="exp-link" id="compare-link" ' +
        'href="/experiment/compare">Compare arms →</a></div>' +
        '<div id="experiments-host"></div>';
      document.getElementById("experiments-host").addEventListener(
        "toggle", onToggle, true);
    }
    document.getElementById("experiment-cards").innerHTML = cardsHtml();
    const host = document.getElementById("experiments-host");
    // While an experiment is open the page is being read: keep its DOM (and
    // every open row or definition) stable instead of repainting every 5 s.
    // The DOM, not the toggle event, decides: the event is queued after the
    // state change, so a refresh could otherwise win the race and close it.
    const openGroup = host.querySelector("details.experiment-group[open]");
    if (openGroup) selectedKey = openGroup.dataset.key;
    if (hostRendered && openGroup) return;
    const html = groups.length
      ? groups.map(groupHtml).join("")
      : '<p class="empty-state" id="experiments-empty">No experiment runs are ' +
        "recorded yet. Run an arm with <code>scripts/annotation/run_arm.py</code> " +
        "and it appears here.</p>";
    if (host.innerHTML !== html) host.innerHTML = html;
    hostRendered = true;
  }

  // `toggle` does not bubble, so the listener is capturing. Only the group's
  // own toggle counts: a definition row opening inside it must not repaint
  // the narrative (that would close the row again). Opening one experiment
  // closes the others: the URL holds exactly one selection.
  function onToggle(event) {
    const details = event.target.closest
      ? event.target.closest("details.experiment-group") : null;
    if (!details || event.target !== details) return;
    const key = details.dataset.key || "";
    if (details.open) {
      selectedKey = key;
      document.querySelectorAll("details.experiment-group").forEach((other) => {
        if (other !== details) other.open = false;
      });
      loadNarrative(key);
    } else if (selectedKey === key) {
      selectedKey = "";
    }
    const url = new URL(location.href);
    if (selectedKey) url.searchParams.set("experiment", selectedKey);
    else url.searchParams.delete("experiment");
    history.replaceState(null, "", url);
  }

  function loadNarrative(key) {
    if (narratives[key] !== undefined) {
      paintNarrative(key);
      return;
    }
    narratives[key] = null;
    getJson(EXPERIMENTS_PATH + "/" + encodeURIComponent(key)).then((payload) => {
      narratives[key] = payload || false;
      if (selectedKey === key) paintNarrative(key);
    });
  }

  function paintNarrative(key) {
    const host = document.getElementById("narrative-" + key);
    if (host) host.innerHTML = narrativeHtml(key);
  }

  function errorState(error) {
    return '<p class="empty-state" id="experiments-error">Experiments could ' +
      "not be loaded: " + esc(error && error.message ? error.message : error) +
      "</p>";
  }

  function refresh() {
    return Promise.all([getJson(EXPERIMENTS_PATH), getJson(COMPARE_PATH)])
      .then(([groupRows, compareRows]) => {
        groups = Array.isArray(groupRows) ? groupRows : [];
        compare = Array.isArray(compareRows) ? compareRows : [];
        paint();
      })
      .catch((error) => {
        // A rendering bug must not leave the page stuck on "Loading runs…".
        panel.classList.remove("pending");
        const host = document.getElementById("experiments-host");
        if (host) host.innerHTML = errorState(error);
        else panel.innerHTML = errorState(error);
      });
  }

  refresh();
  window.setInterval(refresh, REFRESH_MS);
})();
