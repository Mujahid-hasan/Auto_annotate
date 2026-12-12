// dashboard/static/js/pages/single.js - one image through the whole pipeline.
// Two modes: view an existing run under reports/single and start a new one.
// Every label, count and number printed here is a server string from
// dashboard/single_runs.py; this module only maps payloads to DOM, owns the
// client-side view state (mode, selected run, viewer source, zoom/pan) and
// polls the job endpoint while a run is in flight.
(function () {
  "use strict";
  const { escapeHtml: esc, getJson } = window.Dash;
  const Ex = window.Experiment;
  const DASH = Ex.DASH;
  const panel = document.getElementById("single-panel");

  const RUNS_PATH = "/api/single/runs";
  const RUN_PATH = "/api/single/runs/";
  const UPLOAD_PATH = "/api/single/upload";
  const START_PATH = "/api/single/start";
  const JOB_PATH = "/api/single/job";
  const CANCEL_PATH = "/api/single/job/cancel";
  const SERVICES_PATH = "/api/single/services";
  // The managed-mode toggle is remembered like the theme: a page setting
  // survives a reload through localStorage.
  const MANAGED_KEY = "ls-single-managed";
  const POLL_MS = 2000;
  // The preflight is cheap (three LAN GETs) but not free: refresh it while
  // the page is visible, stop when the tab is hidden or the page is gone.
  const SERVICES_POLL_MS = 10000;
  const ZOOM_MIN = 0.1;
  const ZOOM_MAX = 8;

  let options = { runs: [], arms: [], upload: null, job: null };
  // The one runs+arms payload is fetched once on boot (and on Retry). Until it
  // arrives the Start tab must say "loading", and when it fails it must say so
  // - never render an empty arm select as if there were no arm configs.
  let runsState = "loading";   // "loading" | "ready" | "error"
  let runsError = null;
  let mode = "view";
  let selectedRun = new URLSearchParams(location.search).get("run") || "";
  let detail = null;
  let detailKey = null;
  let uploadResult = null;
  let pollTimer = null;
  let servicesTimer = null;
  let serviceStatus = null;
  let jobSettled = false;
  // A start (upload included) is in flight: keep Start disabled until the
  // job settles or the start fails, so a double click cannot start two runs.
  let starting = false;
  let viewerSource = "overlay";
  const zoom = { scale: 1, x: 0, y: 0 };

  const $ = (id) => document.getElementById(id);

  function loadManaged() {
    try { return localStorage.getItem(MANAGED_KEY) === "1"; } catch (e) { return false; }
  }
  function saveManaged(on) {
    try { localStorage.setItem(MANAGED_KEY, on ? "1" : "0"); } catch (e) { /* private mode */ }
  }

  function statusChip(status) {
    const state = status === "ok" ? "up" : status === "failed" ? "down" : "verdict";
    return Ex.chip(status || "unknown", state);
  }

  function jobChip(state) {
    const tone = state === "running" ? "flight"
      : state === "done" ? "up" : state === "failed" ? "down" : "verdict";
    return Ex.chip(state, tone);
  }

  // --- Skeleton and modes ----------------------------------------------------

  function skeleton() {
    panel.classList.remove("pending");
    panel.innerHTML =
      '<p class="lede">Run the whole stage pipeline on one image and read every ' +
      "stage's trace - or open a finished run under <code>reports/single/</code>.</p>" +
      '<div class="exp-tabs single-tabs" role="tablist" aria-label="Mode">' +
      '<button type="button" role="tab" data-mode="view" aria-selected="true">' +
      "View a run</button>" +
      '<button type="button" role="tab" data-mode="start" aria-selected="false">' +
      "Start a run</button></div>" +
      '<div class="single-mode" id="single-view"></div>' +
      '<div class="single-mode" id="single-start" hidden></div>';
    document.querySelectorAll("[data-mode]").forEach((button) => {
      button.addEventListener("click", () => setMode(button.dataset.mode));
    });
  }

  function setMode(next) {
    mode = next;
    document.querySelectorAll("[data-mode]").forEach((button) => {
      button.setAttribute("aria-selected", String(button.dataset.mode === next));
    });
    $("single-view").hidden = next !== "view";
    $("single-start").hidden = next !== "start";
    if (next === "start") renderStart();
  }

  // --- Runs payload ----------------------------------------------------------
  // The arm select is rendered from this payload; it is re-synced whenever the
  // answer arrives, because the Start tab can be opened while the request is
  // still in flight. A failed request is a visible error with a Retry, not an
  // empty list.

  function applyRunsPayload(payload) {
    if (!payload || typeof payload !== "object") {
      runsState = "error";
      runsError = "The runs and arms could not be loaded from " + RUNS_PATH + ".";
      return false;
    }
    options = payload;
    options.runs = Array.isArray(payload.runs) ? payload.runs : [];
    options.arms = Array.isArray(payload.arms) ? payload.arms : [];
    runsState = "ready";
    runsError = null;
    return true;
  }

  function runsErrorHtml() {
    return '<p class="empty-state" id="single-runs-error">' + esc(runsError) +
      ' <button type="button" class="single-small" data-runs-retry>' +
      "Retry</button></p>";
  }

  // --- Run list --------------------------------------------------------------

  function runListHtml() {
    if (runsState === "error") {
      return runsErrorHtml();
    }
    if (!options.runs.length) {
      return '<p class="empty-state">No single-image run is recorded yet. ' +
        "Start one from the <b>Start a run</b> tab, or run " +
        "<code>scripts/annotation/run_single.py</code> on the GPU box.</p>";
    }
    return '<ul class="single-run-list">' + options.runs.map((run) => {
      const d = run.display || {};
      return '<li><button type="button" class="single-run' +
        (run.run_id === selectedRun ? " is-selected" : "") +
        '" data-run="' + esc(run.run_id) + '">' +
        '<span class="single-run-id">' + esc(run.run_id) + "</span>" +
        '<span class="single-run-meta">' + statusChip(run.status) +
        ' <span class="num">' + esc(d.wall) + "</span>" +
        ' <span class="num">' + esc(d.boxes) + " boxes</span>" +
        ' <span class="muted">' + esc(d.arm) + "</span></span>" +
        (run.image ? '<span class="single-run-image muted">' + esc(run.image) +
          "</span>" : "") +
        "</button></li>";
    }).join("") + "</ul>";
  }

  function viewHtml() {
    return '<div class="single-layout">' +
      '<aside class="single-runs"><div class="single-runs-head">' +
      "<h3>Runs</h3>" +
      '<button type="button" id="single-refresh" class="single-small">' +
      "Refresh</button></div>" +
      '<div id="single-run-list">' + runListHtml() + "</div></aside>" +
      '<div class="single-detail" id="single-detail">' + detailHtml() + "</div>" +
      "</div>";
  }

  // --- Detail ----------------------------------------------------------------

  function artifact(id) {
    if (!detail) return null;
    return (detail.artifacts || []).find((entry) => entry.id === id) || null;
  }

  function factsHtml(facts) {
    if (!facts || !facts.length) return "";
    return '<dl class="single-facts">' + facts.map((fact) =>
      '<div class="single-fact"><dt>' + esc(fact.k) + "</dt><dd>" +
      esc(fact.v) + "</dd></div>").join("") + "</dl>";
  }

  function errorHtml(error) {
    if (!error) return "";
    return '<div class="single-error">' +
      "<p><b>" + esc(error.kind) + "</b>" +
      (error.stage ? " at stage <code>" + esc(error.stage) + "</code>" : "") +
      ": " + esc(error.message) + "</p>" +
      (error.service ? "<p>Service: <code>" + esc(error.service) +
        "</code></p>" : "") +
      (error.hint ? '<p class="single-hint">' + esc(error.hint) + "</p>" : "") +
      (error.traceback ? "<details><summary>Traceback</summary><pre>" +
        esc(error.traceback) + "</pre></details>" : "") +
      "</div>";
  }

  function viewerHtml() {
    const overlay = artifact("overlay");
    const panels = artifact("panels");
    if (!overlay || !overlay.exists) {
      return '<p class="single-note">The overlay image was not written, so ' +
        "there is nothing to zoom.</p>";
    }
    const active = viewerSource === "panels" && panels && panels.exists
      ? panels : overlay;
    return '<figure class="single-figure">' +
      '<div class="single-viewer-tabs" role="tablist" aria-label="Image">' +
      '<button type="button" role="tab" data-viewer="overlay" aria-selected="' +
      (active === overlay) + '">Final overlay</button>' +
      '<button type="button" role="tab" data-viewer="panels" aria-selected="' +
      (active === panels) + '"' +
      (panels && panels.exists ? "" : " disabled") +
      ">Stage panels</button></div>" +
      '<div class="single-viewport" id="single-viewport">' +
      '<div class="single-frame" id="single-frame">' +
      '<img id="single-image" draggable="false" alt="' + esc(active.label) +
      '" src="' + esc(active.url) + '"></div></div>' +
      '<div class="exp-preview-controls">' +
      '<button type="button" id="single-zoom-out">Zoom out</button>' +
      '<button type="button" id="single-zoom-in">Zoom in</button>' +
      '<button type="button" id="single-fit">Fit to window</button>' +
      '<button type="button" id="single-actual">100%</button>' +
      '<span class="num" id="single-zoom">100%</span>' +
      '<span class="muted">scroll to zoom · drag to pan</span></div>' +
      '<figcaption class="muted">' + esc(active.label) + " · " +
      esc(active.filename) + "</figcaption></figure>";
  }

  function stageTableHtml() {
    if (!detail.stages.length) {
      return '<p class="empty-state">This run recorded no stage.</p>';
    }
    return '<div class="single-table-wrap"><table class="data single-stages" ' +
      'id="single-stage-table"><thead><tr><th>Stage</th><th>Service</th>' +
      "<th>In</th><th>Out</th><th>Detail</th><th>Time</th><th></th></tr></thead><tbody>" +
      detail.stages.map((stage, index) =>
        '<tr data-state="' + esc(stage.state) + '"><td><b>' +
        esc(stage.stage) + "</b></td><td>" + esc(stage.service) +
        '</td><td class="num">' + esc(stage.in) + '</td><td class="num">' +
        esc(stage.out) + "</td><td>" + esc(stage.detail) +
        '</td><td class="num">' + esc(stage.elapsed) +
        '</td><td><button type="button" class="single-small single-open" ' +
        'data-stage="' + index + '">Details</button></td></tr>').join("") +
      "</tbody></table></div>";
  }

  function tableHtml(table) {
    return '<section class="single-table" id="single-table-' + esc(table.id) +
      '"><h5>' + esc(table.title) +
      (table.total ? ' <span class="muted">(' + esc(String(table.total)) +
        ")</span>" : "") + "</h5>" +
      (table.truncated ? '<p class="muted">Showing the first ' +
        table.rows.length + " of " + esc(String(table.total)) +
        " rows.</p>" : "") +
      (table.empty ? '<p class="muted">' + esc(table.empty) + "</p>" :
        '<div class="single-table-wrap"><table class="data"><thead><tr>' +
        table.columns.map((column) => "<th>" + esc(column) + "</th>").join("") +
        "</tr></thead><tbody>" + table.rows.map((row) =>
          "<tr>" + row.map((cell) => "<td>" + esc(cell) + "</td>").join("") +
          "</tr>").join("") + "</tbody></table></div>") +
      "</section>";
  }

  function drillHtml(drill, index) {
    return '<details class="single-drill" id="single-drill-' + index + '">' +
      "<summary><b>" + esc(drill.stage) + "</b> · " + esc(drill.state) +
      "</summary>" +
      factsHtml(drill.facts) +
      (drill.counts.length
        ? '<div class="stage-counts">' + drill.counts.map((count) =>
          '<span class="stage-count"><b class="num">' + esc(count.v) +
          "</b> " + esc(count.k) + "</span>").join("") + "</div>" : "") +
      (drill.params.length
        ? '<section class="single-table"><h5>Parameters</h5>' +
          '<div class="single-table-wrap"><table class="data"><thead><tr>' +
          "<th>Setting</th><th>Value</th></tr></thead><tbody>" +
          drill.params.map((row) => "<tr><td>" + esc(row[0]) + "</td><td>" +
            esc(row[1]) + "</td></tr>").join("") + "</tbody></table></div></section>"
        : "") +
      drill.tables.map(tableHtml).join("") +
      errorHtml(drill.error) + "</details>";
  }

  function boxesTableHtml() {
    if (!detail.final_boxes.length) {
      return '<p class="empty-state">No box survived the pipeline.</p>';
    }
    return '<div class="single-table-wrap"><table class="data" ' +
      'id="single-final-boxes"><thead><tr><th>#</th><th>Class</th>' +
      "<th>Score</th><th>Box (x1, y1, x2, y2)</th><th>Sources</th></tr></thead><tbody>" +
      detail.final_boxes.map((box) => "<tr><td>" + esc(String(box.index)) +
        "</td><td>" + esc(box.class) + '</td><td class="num">' +
        esc(box.score) + '</td><td class="num">' + esc(box.box) +
        "</td><td>" + esc(box.sources) + "</td></tr>").join("") +
      "</tbody></table></div>";
  }

  function detailHtml() {
    if (!detail) {
      return '<p class="empty-state" id="single-detail-empty">Pick a run on ' +
        "the left to see its summary, images and per-stage drill-down.</p>";
    }
    const d = detail;
    const summary = artifact("summary");
    return '<div class="single-header" id="single-header">' +
      '<div class="single-title"><h2 id="single-run-title">' + esc(d.run_id) +
      "</h2>" + statusChip(d.status) + "</div>" +
      factsHtml([
        { k: "Image", v: d.image.name || DASH },
        { k: "Image size", v: d.image.size },
        { k: "Arm", v: (d.arm.arm || DASH) +
          (d.arm.name ? " · " + d.arm.name : "") },
        { k: "Wall time", v: d.wall },
        { k: "Generated", v: d.generated_at_display },
        { k: "Config", v: d.arm.config_path || DASH },
      ]) +
      (d.services.length ? '<div class="single-services">' +
        d.services.map((service) => '<span class="chip">' + esc(service.name) +
          " " + esc(service.endpoint) + "</span>").join("") + "</div>" : "") +
      "</div>" + errorHtml(d.error) +
      (d.retry ? '<div class="single-actions"><button type="button" ' +
        'id="single-retry-run">Retry with the same image and arm</button>' +
        "</div>" : "") +
      (d.notes.length ? '<ul class="single-notes">' + d.notes.map((note) =>
        "<li>" + esc(note) + "</li>").join("") + "</ul>" : "") +
      '<section class="exp-section" id="single-images"><h3>Images</h3>' +
      viewerHtml() + "</section>" +
      '<section class="exp-section" id="single-stages"><h3>Stages</h3>' +
      '<p class="exp-purpose">One row per stage in config order. Open a row ' +
      "for its parameters, counts, raw boxes and decisions.</p>" +
      stageTableHtml() +
      '<div class="single-drills" id="single-drills">' +
      d.drills.map(drillHtml).join("") + "</div></section>" +
      '<section class="exp-section" id="single-final"><h3>Final boxes ' +
      '<span class="muted">(' + d.final_boxes.length + ")</span></h3>" +
      boxesTableHtml() + "</section>" +
      (summary && summary.exists
        ? '<details class="exp-raw single-summary"><summary>summary.md</summary>' +
          "<pre>" + esc(d.summary_md) + "</pre></details>" : "");
  }

  // --- Zoom and pan (the experiment viewer's interaction, shared shape) ------

  function frameSize() {
    const frame = $("single-frame");
    return frame ? { width: frame.offsetWidth, height: frame.offsetHeight } : null;
  }

  function clampView() {
    const viewport = $("single-viewport");
    const size = frameSize();
    if (!viewport || !size || !size.width || !size.height) return;
    const scaledW = size.width * zoom.scale;
    const scaledH = size.height * zoom.scale;
    const vw = viewport.clientWidth;
    const vh = viewport.clientHeight;
    zoom.x = scaledW <= vw ? (vw - scaledW) / 2
      : Math.min(0, Math.max(vw - scaledW, zoom.x));
    zoom.y = scaledH <= vh ? (vh - scaledH) / 2
      : Math.min(0, Math.max(vh - scaledH, zoom.y));
  }

  function applyView() {
    clampView();
    const frame = $("single-frame");
    if (frame) {
      frame.style.transformOrigin = "0 0";
      frame.style.transform = "translate(" + zoom.x + "px," + zoom.y +
        "px) scale(" + zoom.scale + ")";
    }
    const label = $("single-zoom");
    if (label) label.textContent = Math.round(zoom.scale * 100) + "%";
    const viewport = $("single-viewport");
    if (viewport) viewport.classList.toggle("is-zoomed", zoom.scale > 1);
  }

  function actualSize() {
    zoom.scale = 1;
    zoom.x = 0;
    zoom.y = 0;
    applyView();
  }

  function fitView() {
    const viewport = $("single-viewport");
    const size = frameSize();
    if (!viewport || !size || !size.width || !size.height) return;
    zoom.scale = Math.max(ZOOM_MIN, Math.min(1,
      viewport.clientWidth / size.width, viewport.clientHeight / size.height));
    applyView();
  }

  function zoomBy(factor) {
    const viewport = $("single-viewport");
    if (!viewport) return;
    const px = viewport.clientWidth / 2;
    const py = viewport.clientHeight / 2;
    const next = Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, zoom.scale * factor));
    const ratio = next / zoom.scale;
    zoom.x = px - (px - zoom.x) * ratio;
    zoom.y = py - (py - zoom.y) * ratio;
    zoom.scale = next;
    applyView();
  }

  function whenImageReady(callback) {
    const image = $("single-image");
    if (!image) return;
    if (image.complete) callback();
    else image.addEventListener("load", callback, { once: true });
  }

  function wireViewer() {
    const viewport = $("single-viewport");
    if (!viewport || viewport.dataset.wired === "1") return;
    viewport.dataset.wired = "1";
    viewport.addEventListener("wheel", (event) => {
      event.preventDefault();
      const rect = viewport.getBoundingClientRect();
      const px = event.clientX - rect.left;
      const py = event.clientY - rect.top;
      const factor = event.deltaY < 0 ? 1.15 : 1 / 1.15;
      const next = Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, zoom.scale * factor));
      const ratio = next / zoom.scale;
      zoom.x = px - (px - zoom.x) * ratio;
      zoom.y = py - (py - zoom.y) * ratio;
      zoom.scale = next;
      applyView();
    }, { passive: false });
    let drag = null;
    viewport.addEventListener("pointerdown", (event) => {
      if (event.button !== 0) return;
      event.preventDefault();
      drag = { x: event.clientX, y: event.clientY, ox: zoom.x, oy: zoom.y };
      try { viewport.setPointerCapture(event.pointerId); } catch (e) { /* synthetic */ }
      viewport.classList.add("is-panning");
    });
    viewport.addEventListener("pointermove", (event) => {
      if (!drag) return;
      event.preventDefault();
      zoom.x = drag.ox + event.clientX - drag.x;
      zoom.y = drag.oy + event.clientY - drag.y;
      applyView();
    });
    const end = () => {
      drag = null;
      viewport.classList.remove("is-panning");
    };
    viewport.addEventListener("pointerup", end);
    viewport.addEventListener("pointercancel", end);
    viewport.addEventListener("dragstart", (event) => event.preventDefault());
    $("single-zoom-out").addEventListener("click", () => zoomBy(1 / 1.25));
    $("single-zoom-in").addEventListener("click", () => zoomBy(1.25));
    $("single-fit").addEventListener("click", fitView);
    $("single-actual").addEventListener("click", actualSize);
    document.querySelectorAll("[data-viewer]").forEach((button) => {
      button.addEventListener("click", () => {
        viewerSource = button.dataset.viewer;
        const host = $("single-images");
        if (host) {
          host.innerHTML = '<h3>Images</h3>' + viewerHtml();
          wireViewer();
          actualSize();
          whenImageReady(fitView);
        }
      });
    });
  }

  // --- Data flow -------------------------------------------------------------

  function refreshRuns() {
    return getJson(RUNS_PATH).then((payload) => {
      applyRunsPayload(payload);
      const host = $("single-run-list");
      if (host) host.innerHTML = runListHtml();
      syncArms();
      return payload;
    });
  }

  function selectRun(runId) {
    selectedRun = runId || "";
    const url = new URL(location.href);
    if (selectedRun) url.searchParams.set("run", selectedRun);
    else url.searchParams.delete("run");
    history.replaceState(null, "", url);
    document.querySelectorAll(".single-run").forEach((button) => {
      button.classList.toggle("is-selected", button.dataset.run === selectedRun);
    });
    loadDetail();
  }

  function loadDetail() {
    if (!selectedRun) {
      detail = null;
      detailKey = null;
      const host = $("single-detail");
      if (host) host.innerHTML = detailHtml();
      return;
    }
    if (detailKey === selectedRun) {
      const host = $("single-detail");
      if (host) host.innerHTML = detailHtml();
      wireDetail();
      return;
    }
    getJson(RUN_PATH + encodeURIComponent(selectedRun)).then((payload) => {
      const host = $("single-detail");
      if (!payload) {
        if (host) {
          host.innerHTML = '<p class="empty-state">The run could not be ' +
            "loaded: " + esc(selectedRun) + ".</p>";
        }
        return;
      }
      detail = payload;
      detailKey = selectedRun;
      viewerSource = "overlay";
      if (host) host.innerHTML = detailHtml();
      wireDetail();
    });
  }

  function wireDetail() {
    const host = $("single-detail");
    if (!host) return;
    const retry = $("single-retry-run");
    if (retry && detail && detail.retry) {
      retry.addEventListener("click", () => {
        const run = detail.retry;
        setMode("start");
        startRun(run.upload, run.arm);
      });
    }
    host.querySelectorAll(".single-open").forEach((button) => {
      button.addEventListener("click", () => {
        const drill = $("single-drill-" + button.dataset.stage);
        if (!drill) return;
        drill.open = true;
        drill.scrollIntoView({ behavior: "smooth", block: "nearest" });
      });
    });
    if ($("single-viewport")) {
      actualSize();
      wireViewer();
      whenImageReady(fitView);
    }
  }

  // --- Service preflight -----------------------------------------------------
  // The strip is the server's probe (/api/single/services): each GPU
  // service up with its latency or down with the error, a manual re-check
  // and a 10 s refresh while the tab is visible. Start stays disabled
  // while a required service is down; "start anyway" is the explicit
  // override. The dashboard never starts the GPU box's services.

  function serviceHtml(entry) {
    const up = entry.state === "up";
    return '<div class="single-service" data-state="' + esc(entry.state) +
      '" data-service="' + esc(entry.name || "") + '">' +
      '<span class="single-service-dot" aria-hidden="true"></span>' +
      '<span class="single-service-name">' + esc(entry.label || "") + "</span>" +
      '<span class="single-service-state">' +
      (up ? "up · " + esc(entry.latency || "") : "down") + "</span>" +
      '<span class="single-service-detail">' +
      esc(up ? entry.probe_url : (entry.error || "no answer")) +
      "</span></div>";
  }

  function renderServices() {
    const host = $("single-services");
    if (!host) return;
    if (!serviceStatus) {
      host.innerHTML = '<p class="muted">Checking the GPU services…</p>';
      return;
    }
    host.innerHTML = '<div class="single-service-strip">' +
      serviceStatus.services.map(serviceHtml).join("") + "</div>" +
      '<div class="single-services-actions">' +
      '<button type="button" id="single-services-check" class="single-small">' +
      "Check again</button>" +
      '<span class="muted" id="single-services-when">checked ' +
      esc(serviceStatus.checked_display || "") + "</span>" +
      (serviceStatus.can_start ? "" :
        '<span class="single-services-reason">' +
        esc(serviceStatus.reason || "") + "</span>") + "</div>";
    const check = $("single-services-check");
    if (check) {
      check.addEventListener("click", () => {
        check.disabled = true;
        fetchServices().then(() => {
          // The strip was re-rendered on success; re-enable the one that
          // is still there when the request failed.
          const again = $("single-services-check");
          if (again) again.disabled = false;
        });
      });
    }
  }

  function fetchServices() {
    return getJson(SERVICES_PATH).then((payload) => {
      if (!payload) return null;
      serviceStatus = payload;
      renderServices();
      updateStartButton();
      return payload;
    });
  }

  function startServicesPolling() {
    if (servicesTimer) return;
    servicesTimer = window.setInterval(fetchServices, SERVICES_POLL_MS);
  }

  function stopServicesPolling() {
    if (servicesTimer) {
      window.clearInterval(servicesTimer);
      servicesTimer = null;
    }
  }

  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      stopServicesPolling();
    } else {
      fetchServices();
      startServicesPolling();
    }
  });
  window.addEventListener("pagehide", stopServicesPolling);

  // --- Start mode ------------------------------------------------------------

  function armOptionsHtml() {
    if (runsState === "loading") {
      return '<option value="">Loading arms…</option>';
    }
    if (runsState === "error") {
      return '<option value="">Arms unavailable</option>';
    }
    if (!options.arms.length) {
      return '<option value="">No arm configs found</option>';
    }
    return options.arms.map((arm) => '<option value="' + esc(arm.file) + '">' +
      esc(arm.label + " (" + arm.stages + " stages)") + "</option>").join("");
  }

  function armNoteHtml() {
    if (runsState === "error") {
      return '<p class="single-arm-error" id="single-arms-error">' +
        esc(runsError) + ' <button type="button" class="single-small" ' +
        'id="single-arms-retry">Retry</button></p>';
    }
    if (runsState === "ready" && !options.arms.length) {
      return '<p class="single-arm-error" id="single-arms-error">No arm config ' +
        'was found under <code>configs/experiments/</code>. Add one, then ' +
        '<button type="button" class="single-small" id="single-arms-retry">' +
        "Retry</button>.</p>";
    }
    return '<p class="muted">Only <code>configs/experiments/*.json</code> ' +
      "files that are real arm configs are listed.</p>";
  }

  // Update the arm select in place (the form around it keeps the chosen file
  // and its preview) when the runs payload lands after the tab was opened.
  function syncArms() {
    const select = $("single-arm");
    if (select) {
      const previous = select.value;
      select.innerHTML = armOptionsHtml();
      const kept = Array.from(select.options).some((o) => o.value === previous);
      if (previous && kept) select.value = previous;
    }
    const note = $("single-arm-note");
    if (note) note.innerHTML = armNoteHtml();
    updateStartButton();
  }

  function startHtml() {
    const upload = options.upload || {};
    return '<div class="single-start">' +
      '<section class="single-card"><h3>1 · Choose an image</h3>' +
      '<p class="muted">JPEG, PNG, WebP, BMP or TIFF, up to <b>' +
      esc(upload.max_label || DASH) + "</b>. It is validated with PIL and stored " +
      "under <code>dashboard/uploads/single</code>; the browser's own path is " +
      "never used.</p>" +
      '<input type="file" id="single-file" accept="image/*">' +
      '<div id="single-upload-preview" class="single-upload-preview" hidden>' +
      "</div>" +
      '<div class="single-actions"><button type="button" id="single-upload" ' +
      "disabled>Upload image</button>" +
      '<span id="single-upload-state" class="muted"></span></div></section>' +
      '<section class="single-card"><h3>2 · Choose an arm</h3>' +
      '<label class="single-arm">Arm <select id="single-arm">' +
      armOptionsHtml() +
      "</select></label>" +
      '<div id="single-arm-note">' + armNoteHtml() + "</div></section>" +
      '<section class="single-card"><h3>3 · Start</h3>' +
      '<div id="single-services" class="single-services-host"></div>' +
      '<p class="muted">A new run needs the remote GPU services (detector ' +
      ":8092, SAM3 :8091, VLM :9013 on 192.168.55.23). The page probes them " +
      "first and keeps Start disabled while one is down - no run is spent to " +
      "learn that. It never waits forever; managed mode is the one way it " +
      "starts them for you.</p>" +
      '<label class="single-managed"><input type="checkbox" id="single-managed"' +
      (loadManaged() ? " checked" : "") +
      "> Start and stop the GPU services for me</label>" +
      '<div class="single-actions"><button type="button" ' +
      'id="single-start-button" disabled>Start the run</button>' +
      '<button type="button" id="single-cancel-button" class="single-small" ' +
      "hidden>Stop the run</button></div>" +
      '<p class="single-start-reason" id="single-start-reason" hidden></p>' +
      '<label class="single-override"><input type="checkbox" ' +
      'id="single-override"> Start anyway - I know a service is down</label>' +
      '<div id="single-job" class="single-job-host"></div></section></div>';
  }

  function renderStart() {
    const host = $("single-start");
    if (!host) return;
    if (!host.querySelector(".single-start")) {
      host.innerHTML = startHtml();
      wireStart();
      wireStartRetry();
    }
    syncArms();
    renderServices();
    renderJob(options.job || { state: "idle" });
    updateStartButton();
    if ((options.job || {}).state === "running") startPolling();
  }

  // The Retry in the arm card is re-rendered by syncArms, so the click is
  // delegated from the stable host.
  function wireStartRetry() {
    const host = $("single-start");
    if (!host || host.dataset.retryWired === "1") return;
    host.dataset.retryWired = "1";
    host.addEventListener("click", (event) => {
      if (event.target.closest("#single-arms-retry")) refreshRuns();
    });
  }

  function wireStart() {
    const file = $("single-file");
    if (!file || file.dataset.wired === "1") return;
    file.dataset.wired = "1";
    file.addEventListener("change", () => {
      uploadResult = null;
      const chosen = file.files && file.files[0];
      const preview = $("single-upload-preview");
      const upload = $("single-upload");
      const state = $("single-upload-state");
      if (!chosen) {
        if (preview) preview.hidden = true;
        if (upload) upload.disabled = true;
        return;
      }
      if (preview) {
        preview.hidden = false;
        // The server reports the stored size and dimensions after upload;
        // this preview only confirms which local file was chosen.
        preview.innerHTML = '<img class="single-upload-image" alt="' +
          esc("Selected image " + chosen.name) + '" src="' +
          esc(URL.createObjectURL(chosen)) + '">' +
          '<p>' + esc(chosen.name) + " · not uploaded yet - Start uploads it" +
          " first</p>";
      }
      if (upload) upload.disabled = false;
      if (state) state.textContent = "";
      updateStartButton();
    });
    const uploadButton = $("single-upload");
    if (uploadButton) uploadButton.addEventListener("click", uploadFile);
    const arm = $("single-arm");
    if (arm) arm.addEventListener("change", updateStartButton);
    const override = $("single-override");
    if (override) override.addEventListener("change", updateStartButton);
    const managed = $("single-managed");
    if (managed) {
      managed.addEventListener("change", () => {
        saveManaged(managed.checked);
        updateStartButton();
      });
    }
    const start = $("single-start-button");
    if (start) start.addEventListener("click", () => startRun());
    const cancel = $("single-cancel-button");
    if (cancel) cancel.addEventListener("click", cancelRun);
  }

  function updateStartButton() {
    const start = $("single-start-button");
    const arm = $("single-arm");
    const override = $("single-override");
    const managed = $("single-managed");
    const file = $("single-file");
    const chosen = !!(file && file.files && file.files[0]);
    // A chosen file is enough: Start uploads it first when it is not stored
    // yet (uploadResult is only set once the server accepted it).
    const ready = !!((uploadResult || chosen) && arm && arm.value);
    const forced = !!(override && override.checked);
    const managedOn = !!(managed && managed.checked);
    const servicesDown = !!(serviceStatus && !serviceStatus.can_start);
    // Managed mode is allowed while the services are down: the run starts
    // them first and stops them afterwards. Otherwise the existing gating.
    const blocked = !!(servicesDown && !forced && !managedOn);
    if (start) start.disabled = starting || !ready || blocked;
    const reason = $("single-start-reason");
    if (reason) {
      reason.hidden = !servicesDown;
      reason.textContent = !servicesDown ? "" : (managedOn
        ? "The GPU services are down; this run will start them and stop them afterwards."
        : (serviceStatus.reason || "A GPU service is down."));
    }
  }

  function postJson(path, body) {
    return fetch(path, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }).then((response) => response.json().then(
      (payload) => ({ ok: response.ok, body: payload })))
      .catch(() => ({ ok: false, body: null }));
  }

  // Validates and stores the chosen file. Resolves the stored upload (or null
  // on refusal) so Start can upload a chosen-but-not-stored file first.
  function uploadFile() {
    const file = $("single-file");
    const chosen = file && file.files && file.files[0];
    if (!chosen) return Promise.resolve(null);
    const state = $("single-upload-state");
    const button = $("single-upload");
    if (button) button.disabled = true;
    if (state) state.textContent = "Validating and storing the image…";
    const form = new FormData();
    form.append("file", chosen);
    return fetch(UPLOAD_PATH, { method: "POST", body: form })
      .then((response) => response.json().then(
        (payload) => ({ ok: response.ok, body: payload })))
      .catch(() => ({ ok: false, body: null }))
      .then((result) => {
        if (!result.ok || !result.body || !result.body.token) {
          uploadResult = null;
          if (state) {
            state.textContent = "Upload refused: " +
              ((result.body && result.body.detail) || "the server did not answer") +
              ".";
          }
          if (button) button.disabled = false;
          updateStartButton();
          return null;
        }
        uploadResult = result.body;
        if (state) {
          state.textContent = "Stored " + uploadResult.name + " · " +
            uploadResult.dimensions + " · " + uploadResult.size_label + ".";
        }
        const preview = $("single-upload-preview");
        if (preview) {
          preview.hidden = false;
          preview.innerHTML = '<img class="single-upload-image" alt="' +
            esc("Uploaded image " + uploadResult.name) + '" src="' +
            esc(URL.createObjectURL(chosen)) + '">' +
            '<p class="num">' + esc(uploadResult.name) + " · " +
            esc(uploadResult.dimensions) + " · " +
            esc(uploadResult.size_label) + "</p>";
        }
        updateStartButton();
        return uploadResult;
      });
  }

  function startRun(uploadToken, armFile) {
    // Retry passes the failed job's stored upload + arm; a normal start reads
    // the arm select and, when the user only chose a file, uploads it first.
    if (starting) return;
    const arm = $("single-arm");
    const armValue = armFile || (arm && arm.value);
    if (!armValue) return;
    const file = $("single-file");
    const chosen = file && file.files && file.files[0];
    const known = uploadToken || (uploadResult && uploadResult.token);
    const image = known ? Promise.resolve(known)
      : chosen ? uploadFile().then((stored) => stored && stored.token)
        : Promise.resolve(null);
    starting = true;
    updateStartButton();
    image.then((upload) => {
      if (!upload) {
        starting = false;
        updateStartButton();
        return;
      }
      jobSettled = false;
      const override = $("single-override");
      const managed = $("single-managed");
      postJson(START_PATH, { upload: upload, arm: armValue, confirm: true,
                             override: !!(override && override.checked),
                             manage_services: !!(managed && managed.checked) })
        .then((result) => {
          if (!result.ok || !result.body) {
            const message = (result.body && result.body.detail) ||
              "the server did not answer";
            starting = false;
            renderStartError(message);
            updateStartButton();
            return;
          }
          options.job = result.body;
          renderJob(result.body);
          startPolling();
        });
    });
  }

  function renderStartError(message) {
    const host = $("single-job");
    if (host) {
      host.innerHTML = '<div class="single-error"><p>The run could not be ' +
        "started: " + esc(message) + "</p></div>";
    }
  }

  function cancelRun() {
    postJson(CANCEL_PATH, {}).then((result) => {
      if (result.ok && result.body) renderJob(result.body);
    });
  }

  // --- Job polling -----------------------------------------------------------

  function startPolling() {
    if (pollTimer) return;
    pollTimer = window.setInterval(pollJob, POLL_MS);
    const cancel = $("single-cancel-button");
    if (cancel) cancel.hidden = false;
  }

  function stopPolling() {
    if (pollTimer) {
      window.clearInterval(pollTimer);
      pollTimer = null;
    }
    const cancel = $("single-cancel-button");
    if (cancel) cancel.hidden = true;
  }

  function pollJob() {
    getJson(JOB_PATH).then((job) => {
      if (!job) return;
      options.job = job;
      renderJob(job);
      if (job.state !== "running") {
        stopPolling();
        onJobSettled(job);
      }
    });
  }

  function onJobSettled(job) {
    if (jobSettled) return;
    jobSettled = true;
    starting = false;
    refreshRuns().then(() => {
      if (job.state === "done" && job.run_id) {
        // The run may have been opened while it was still writing: force a
        // fresh read before showing it.
        detail = null;
        detailKey = null;
        setMode("view");
        selectRun(job.run_id);
      }
    });
  }

  function failureHtml(failure) {
    if (!failure) return "";
    return '<div class="single-failure"><p><b>What failed:</b> ' +
      esc(failure.summary) + "</p>" +
      (failure.action && failure.action !== failure.hint
        ? '<p class="single-hint">' + esc(failure.action) + "</p>" : "") +
      "</div>";
  }

  function logHtml(job) {
    if (!job.tail || !job.tail.length) return "";
    const log = '<pre class="single-log" id="single-log">' +
      esc(job.tail.join("\n")) + "</pre>";
    // A failed run's tail is the traceback area: collapsed by default, the
    // structured error above is the readable part.
    return job.state === "failed"
      ? '<details class="single-log-details"><summary>Runner log ' +
        "(last lines)</summary>" + log + "</details>"
      : log;
  }

  function lifecycleHtml(life) {
    if (!life) return "";
    const released = life.released === true ? "released"
      : life.released === false ? "not released" : "nothing stopped";
    const tone = life.released === true ? "up"
      : life.released === false ? "down" : "verdict";
    return '<section class="single-lifecycle" id="single-lifecycle">' +
      '<div class="single-lifecycle-head"><h4>GPU services</h4>' +
      Ex.chip("GPUs " + released, tone) + "</div>" +
      (life.actions.length
        ? '<ul class="single-lifecycle-actions">' + life.actions.map((entry) =>
          "<li><b>" + esc(entry.service) + "</b> " + esc(entry.action) +
          (entry.detail ? ' <span class="muted">' + esc(entry.detail) + "</span>"
            : "") + "</li>").join("") + "</ul>"
        : "") +
      (life.error ? '<p class="single-hint">' + esc(life.error) + "</p>" : "") +
      (life.rollback
        ? '<p class="muted">The services this run started were rolled back.</p>'
        : "") +
      factsHtml([
        { k: "GPUs before", v: life.gpu_before || DASH },
        { k: "GPUs after", v: life.gpu_after || DASH },
        { k: "SSH connections", v: life.ssh_connections == null
          ? DASH : String(life.ssh_connections) },
        { k: "Lifecycle time", v: life.wall || DASH },
      ]) +
      (life.release_detail
        ? '<p class="muted">' + esc(life.release_detail) + "</p>" : "") +
      "</section>";
  }

  function renderJob(job) {
    const host = $("single-job");
    if (!host) return;
    if (!job || job.state === "idle") {
      host.innerHTML = '<p class="muted">No run has been started from this ' +
        "page yet.</p>";
      return;
    }
    host.innerHTML = '<div class="single-job" data-state="' + esc(job.state) +
      '"><div class="single-job-head">' + jobChip(job.state) +
      '<span class="muted">' + esc(job.state_word || "") +
      '</span>' + (job.managed ? '<span class="chip">managed services</span>' : "") +
      '<span class="num">' + esc(job.elapsed || DASH) + "</span>" +
      (job.exit_code != null ? '<span class="muted num">exit ' +
        esc(String(job.exit_code)) + "</span>" : "") + "</div>" +
      failureHtml(job.failure) +
      lifecycleHtml(job.lifecycle) +
      (job.text ? '<p class="single-job-text">' + esc(job.text) + "</p>" : "") +
      (job.stages_seen && job.stages_seen.length
        ? '<ul class="single-progress">' + job.stages_seen.map((entry) =>
          "<li><b>" + esc(entry.stage) + "</b> <span class=\"muted\">" +
          esc(entry.evidence) + "</span></li>").join("") + "</ul>"
        : '<p class="muted">No stage artifact has appeared yet.</p>') +
      (job.error ? '<div class="single-error"><p>' + esc(job.error) + "</p>" +
        (job.hint ? '<p class="single-hint">' + esc(job.hint) + "</p>" : "") +
        "</div>" : "") +
      logHtml(job) +
      '<div class="single-actions">' +
      (job.state === "failed" && job.upload && job.arm_file
        ? '<button type="button" id="single-retry">Retry with the same image ' +
          "and arm</button>" : "") +
      (job.run_id ? '<button type="button" id="single-open-run">Open the run' +
        (job.state === "done" ? "" : " (partial trace)") + "</button>" : "") +
      "</div>" +
      (job.out_dir_display && job.out_dir_display !== DASH
        ? '<p class="muted">Run directory: <code>' + esc(job.out_dir_display) +
          "</code></p>" : "") +
      (job.log_path_display && job.log_path_display !== DASH
        ? '<p class="muted">Log: <code>' + esc(job.log_path_display) +
          "</code></p>" : "") +
      (job.argv && job.argv.length
        ? '<details class="single-argv"><summary>The exact command</summary>' +
          "<pre>" + esc(job.argv.join(" ")) + "</pre></details>" : "") +
      "</div>";
    const open = $("single-open-run");
    if (open && job.run_id) {
      open.addEventListener("click", () => {
        setMode("view");
        selectRun(job.run_id);
      });
    }
    const retry = $("single-retry");
    if (retry) {
      retry.addEventListener("click", () => startRun(job.upload, job.arm_file));
    }
  }

  // --- Boot ------------------------------------------------------------------

  function paint() {
    $("single-view").innerHTML = viewHtml();
    const refresh = $("single-refresh");
    if (refresh) refresh.addEventListener("click", refreshRuns);
    // Delegated: the list is re-rendered by Refresh without losing clicks.
    $("single-run-list").addEventListener("click", (event) => {
      if (event.target.closest("[data-runs-retry]")) {
        refreshRuns();
        return;
      }
      const button = event.target.closest(".single-run");
      if (button) selectRun(button.dataset.run);
    });
    loadDetail();
    if (mode === "start") renderStart();
    if ((options.job || {}).state === "running") startPolling();
  }

  function boot() {
    skeleton();
    fetchServices();
    startServicesPolling();
    // getJson resolves null on any failure, so the error is handled here (the
    // old .catch never fired): the view and the Start tab both say the payload
    // failed and offer a Retry.
    getJson(RUNS_PATH).then((payload) => {
      applyRunsPayload(payload);
      paint();
    });
  }

  boot();
})();
