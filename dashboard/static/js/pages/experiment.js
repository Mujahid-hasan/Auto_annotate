// dashboard/static/js/pages/experiment.js - P1: the experiment tree.
// Experiments (one dated batch each) -> arm tabs -> version sub-tabs (only
// when an arm ran more than once) -> the run row that opens the frame viewer.
// Every printed value is an API display string; the page only groups, orders
// and lays out.
(function () {
  "use strict";
  const { escapeHtml: esc, getJson } = window.Dash;
  const Ex = window.Experiment;
  const panel = document.getElementById("experiment-panel");

  const EXPERIMENTS_PATH = "/api/experiment/experiments";
  const REFRESH_MS = 5000;

  const params = new URLSearchParams(location.search);
  let tree = { experiments: [], unassigned: { run_count: 0, runs: [] } };
  let selectedId = params.get("experiment") || "";
  let selectedArm = params.get("arm") || "";
  let selectedVersion = Number(params.get("v")) || 0;
  let hostRendered = false;

  function statusChip(status) {
    return status ? Ex.chip(status, Ex.statusState(status)) : "";
  }

  function plural(count, one, many) {
    return count + " " + (count === 1 ? one : many);
  }

  function experimentById(id) {
    return tree.experiments.find((entry) => entry.experiment_id === id) || null;
  }

  function activeArm(experiment) {
    return experiment.arms.find((arm) => arm.arm === selectedArm) ||
      experiment.arms[0] || null;
  }

  function activeVersion(arm) {
    if (!arm) return null;
    return arm.versions.find((version) => version.version === selectedVersion) ||
      arm.versions[arm.versions.length - 1] || null;
  }

  function runHref(runId) {
    return "/experiment/run?run=" + encodeURIComponent(runId);
  }

  // One version row: the arm/version name, local start time, status and the
  // run's recorded outcome facts. Every value comes preformatted from the API.
  function versionRow(version, showOpen) {
    const facts = [];
    if (version.frames) facts.push(version.frames + " frames");
    if (version.wall) facts.push(version.wall);
    if (version.exit_code && version.exit_code !== Ex.DASH) {
      facts.push("exit " + version.exit_code);
    }
    if (version.scored) facts.push("scored");
    const href = runHref(version.run_id);
    return '<div class="experiment-run" data-run="' + esc(version.run_id) + '">' +
      '<a class="run-link" href="' + href + '">' + esc(version.label) + "</a>" +
      '<span class="run-time num">' + esc(version.started_label) + "</span>" +
      statusChip(version.status) +
      facts.map((fact) => '<span class="run-fact num">' + esc(fact) +
        "</span>").join("") +
      (showOpen ? '<a class="exp-link version-open" href="' + href +
        '">Open frame viewer →</a>' : "") + "</div>";
  }

  function armTabsHtml(experiment, arm) {
    if (experiment.arms.length < 2) return "";
    return '<div class="arm-tabs" role="tablist" aria-label="Arms">' +
      experiment.arms.map((entry) =>
        '<button type="button" class="arm-tab" role="tab" data-arm="' +
        esc(entry.arm) + '" aria-selected="' +
        (arm && entry.arm === arm.arm ? "true" : "false") + '">' +
        esc(entry.arm) + (entry.run_count > 1
          ? ' <span class="tab-count">' + entry.run_count + "</span>" : "") +
        "</button>").join("") + "</div>";
  }

  function versionTabsHtml(arm, version) {
    if (!arm || !arm.show_versions) return "";
    return '<div class="version-tabs" role="tablist" aria-label="Versions">' +
      arm.versions.map((entry) =>
        '<button type="button" class="version-tab" role="tab" data-version="' +
        entry.version + '" aria-selected="' +
        (version && entry.version === version.version ? "true" : "false") +
        '">v' + entry.version + "</button>").join("") + "</div>";
  }

  function bodyHtml(experiment) {
    const arm = activeArm(experiment);
    const version = activeVersion(arm);
    return '<div class="experiment-body">' +
      armTabsHtml(experiment, arm) +
      versionTabsHtml(arm, version) +
      (version ? versionRow(version, arm.show_versions)
        : '<p class="muted">No run is recorded in this experiment.</p>') +
      "</div>";
  }

  function summaryHtml(experiment) {
    const counts = plural(experiment.arm_count, "arm", "arms") + " · " +
      plural(experiment.run_count, "run", "runs");
    return '<summary class="experiment-summary">' +
      '<span class="experiment-name">' + esc(experiment.label) + "</span>" +
      '<span class="experiment-date muted">' + esc(experiment.date_label) +
      "</span>" +
      (experiment.record_missing
        ? '<span class="experiment-warning">record missing</span>' : "") +
      '<span class="experiment-meta num">' + esc(counts) + "</span>" +
      statusChip(experiment.latest_status) +
      (experiment.latest_time
        ? '<span class="experiment-latest muted">latest ' +
          esc(experiment.latest_time) + "</span>" : "") +
      "</summary>";
  }

  function experimentHtml(experiment) {
    return '<details class="experiment-group" data-id="' +
      esc(experiment.experiment_id) + '"' +
      (experiment.experiment_id === selectedId ? " open" : "") + ">" +
      summaryHtml(experiment) + bodyHtml(experiment) + "</details>";
  }

  // Unassigned runs have no experiment: one factual line plus the runs, each
  // linking to its own page. Nothing is merged into a group it does not name.
  function unassignedRow(run) {
    const d = run.display || {};
    return '<li class="experiment-run"><a class="run-link" href="' +
      runHref(run.run_id) + '">' + esc(Ex.shortRunId(run.run_id)) + "</a>" +
      '<span class="run-time num">' + esc(d.started_at || "") + "</span>" +
      statusChip(run.status) +
      '<span class="run-fact">' + esc((run.arm || "unknown") + " · " +
        (run.split || "unknown")) + "</span></li>";
  }

  function unassignedHtml() {
    const bucket = tree.unassigned || { run_count: 0, runs: [] };
    if (!bucket.run_count) return "";
    return '<section class="unassigned" id="unassigned">' +
      "<p><b class=\"num\">" + bucket.run_count + "</b> " +
      (bucket.run_count === 1 ? "run is" : "runs are") +
      " not assigned to an experiment. Assign one with " +
      "<code>scripts/annotation/experiment/experiments.py assign " +
      "&lt;experiment_id&gt; &lt;run_id&gt;</code>.</p>" +
      '<ul class="unassigned-runs">' +
      bucket.runs.map(unassignedRow).join("") + "</ul></section>";
  }

  function statusLine(experiments) {
    const runs = experiments.reduce((all, entry) => all.concat(
      entry.arms.reduce((armRuns, arm) => armRuns.concat(arm.versions), [])),
      []);
    const running = runs.filter((run) => run.status === "running").length;
    return plural(runs.length, "run", "runs") + " in " +
      plural(experiments.length, "experiment", "experiments") + " · " +
      (running ? plural(running, "run", "runs") + " running" : "none running");
  }

  function paint() {
    panel.classList.remove("pending");
    if (!document.getElementById("experiments-host")) {
      panel.innerHTML =
        '<p class="experiment-status-line" id="experiment-status"></p>' +
        '<div id="experiments-host"></div>' +
        '<div id="unassigned-host"></div>';
      document.getElementById("experiments-host").addEventListener(
        "toggle", onToggle, true);
      document.getElementById("experiments-host").addEventListener(
        "click", onTabClick);
    }
    const experiments = tree.experiments || [];
    if (selectedId && !experimentById(selectedId)) selectedId = "";
    // The newest experiment is open on arrival; once the reader closes it,
    // the next refresh does not reopen it.
    if (!hostRendered && !selectedId && experiments.length) {
      selectedId = experiments[0].experiment_id;
    }
    const status = document.getElementById("experiment-status");
    status.textContent = experiments.length ? statusLine(experiments) : "";
    status.hidden = !experiments.length;

    const host = document.getElementById("experiments-host");
    // While an experiment is open the page is being read: keep its DOM (and
    // the open arm/version) stable instead of repainting every 5 s.
    const open = host.querySelector("details.experiment-group[open]");
    if (open) selectedId = open.dataset.id;
    if (hostRendered && open) return;
    host.innerHTML = experiments.length
      ? experiments.map(experimentHtml).join("")
      : '<p class="empty-state" id="experiments-empty">No experiment runs ' +
        "are recorded yet. Run an arm with " +
        "<code>scripts/annotation/run_arm.py</code>.</p>";
    document.getElementById("unassigned-host").innerHTML = unassignedHtml();
    hostRendered = true;
  }

  function syncUrl() {
    const url = new URL(location.href);
    if (selectedId) url.searchParams.set("experiment", selectedId);
    else url.searchParams.delete("experiment");
    if (selectedId && selectedArm) url.searchParams.set("arm", selectedArm);
    else url.searchParams.delete("arm");
    if (selectedId && selectedVersion) {
      url.searchParams.set("v", String(selectedVersion));
    } else {
      url.searchParams.delete("v");
    }
    history.replaceState(null, "", url);
  }

  function repaintBody(details) {
    const experiment = experimentById(details.dataset.id);
    const body = details.querySelector(".experiment-body");
    if (experiment && body) body.outerHTML = bodyHtml(experiment);
  }

  // `toggle` does not bubble, so the listener is capturing. Only the group's
  // own toggle counts. Opening one experiment closes the others: the URL
  // holds exactly one selection, and its arm/version reset to the defaults.
  function onToggle(event) {
    const details = event.target.closest
      ? event.target.closest("details.experiment-group") : null;
    if (!details || event.target !== details) return;
    const id = details.dataset.id || "";
    if (details.open) {
      selectedId = id;
      selectedArm = "";
      selectedVersion = 0;
      document.querySelectorAll("details.experiment-group").forEach((other) => {
        if (other !== details) other.open = false;
      });
      repaintBody(details);
    } else if (selectedId === id) {
      selectedId = "";
    }
    syncUrl();
  }

  // Arm tabs and version sub-tabs swap the row in place; the selection is
  // kept in the URL so a reload opens the same arm and version.
  function onTabClick(event) {
    const details = event.target.closest
      ? event.target.closest("details.experiment-group") : null;
    if (!details) return;
    const armButton = event.target.closest(".arm-tab");
    const versionButton = event.target.closest(".version-tab");
    if (!armButton && !versionButton) return;
    if (armButton) {
      selectedArm = armButton.dataset.arm || "";
      selectedVersion = 0;
    } else {
      selectedVersion = Number(versionButton.dataset.version) || 0;
    }
    repaintBody(details);
    syncUrl();
  }

  function errorState(error) {
    return '<p class="empty-state" id="experiments-error">Experiments could ' +
      "not be loaded: " + esc(error && error.message ? error.message : error) +
      "</p>";
  }

  function refresh() {
    return getJson(EXPERIMENTS_PATH)
      .then((payload) => {
        tree = payload && Array.isArray(payload.experiments)
          ? payload
          : { experiments: [], unassigned: { run_count: 0, runs: [] } };
        paint();
      })
      .catch((error) => {
        // A rendering bug must not leave the page stuck on "Loading ...".
        panel.classList.remove("pending");
        const host = document.getElementById("experiments-host");
        if (host) host.innerHTML = errorState(error);
        else panel.innerHTML = errorState(error);
      });
  }

  refresh();
  window.setInterval(refresh, REFRESH_MS);
})();
