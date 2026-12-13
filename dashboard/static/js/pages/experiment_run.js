// dashboard/static/js/pages/experiment_run.js - one run: data and orchestration.
// It owns the page state, the SSE/poll timers and the boot; the render is split
// into experiment_run_header.js, experiment_run_viewer.js,
// experiment_run_stages.js and experiment_run_log.js, which register themselves
// on window.ExperimentRun.
//
// Data: GET /api/experiment/runs/{id} for the header/summary/predictions and
// the staged narrative, /api/experiment/runs/{id}/sidecars/{frame} and
// /outcomes/{frame} for the frame viewer, /api/system/live for the hardware
// cards, and the run's SSE stream for stats and events. The stream ends with
// {"type": "done"}; EventSource would reconnect and replay, so the page closes
// on done and dedupes by seq.
(function () {
  "use strict";
  const { escapeHtml: esc, getJson } = window.Dash;
  const DASH = window.Experiment.DASH;
  const panel = document.getElementById("experiment-run-panel");
  const runId = new URLSearchParams(location.search).get("run") || "";

  const base = runId ? "/api/experiment/runs/" + encodeURIComponent(runId) : "";
  const SSE_RETRY_MS = 10_000;
  const LIVE_MS = 2_000;
  const POLL_MS = 1_000;
  // Charts and tables only ever need a window, and a long run must not grow
  // the browser's memory without bound.
  const MAX_ROWS = 600;
  const ZOOM_MIN = 0.1;
  const ZOOM_MAX = 8;

  // All mutable page state, owned here and read by the render modules.
  const S = {
    detail: null,
    stats: [],
    events: [],
    lastSeq: -1,
    lastEventSeq: -1,
    source: null,
    pollTimer: null,
    liveTimer: null,
    sseRetryTimer: null,
    sseFailed: false,
    level: "",
    stage: "",
    // One explicit owner for the GPU card: the stats display while the SSE
    // stream delivers rows, the live probe while polling. Two writers with an
    // implicit priority is exactly how the card used to freeze.
    gpuOwner: "probe",
    lastStatsDisplay: null,
    liveGpu: null,
    liveGpuDisplay: null,
    renderPending: false,
    // The frame inspector: one frame selection shared by the preview, the
    // overlay and the outcome list, and filters that survive frame switches
    // (the server validates the values).
    selectedFrame: null,
    inspectorKey: null,
    sidecarFilters: { class: "", reason: "" },
    frameViews: { key: null, sidecar: null, outcome: null },
    panelRenderKey: null,
    // The frame viewer's client-only state: the active tab, the layers the
    // owner hid, and the zoom/pan of the preview. The overlay rides in the
    // transformed element, so it stays aligned by construction.
    matchView: null,
    viewerTab: "ground_truth",
    hiddenLayers: {},
    seenLayers: {},
    // Full detail: the viewer asks the preview endpoint for the recorded
    // frame itself (native resolution) instead of the 1600 px thumbnail. Off
    // by default; the filmstrip is unaffected and keeps small thumbnails.
    fullDetail: false,
    detailPending: false,
    // Master layer switches are per tab (the tab's own layer starts on, the
    // other off, so truth and output are separate by default and comparable
    // when both are on). Key: "<tab>:<layer>".
    masterState: {},
    // The stage strip above the image: the active stage and its server model.
    stageTabs: null,
    activeStage: "",
    zoom: { scale: 1, x: 0, y: 0 },
  };

  function num(value) {
    return typeof value === "number" && isFinite(value) ? value : null;
  }

  function setText(id, value) {
    const el = document.getElementById(id);
    if (el) el.textContent = value;
  }

  function setWidth(id, value) {
    const el = document.getElementById(id);
    if (el) el.style.width = value;
  }

  // A recorded timestamp in the reader's local time, HH:MM:SS. The store
  // writes UTC ISO strings; the page shows the clock the owner reads.
  function clock(ts) {
    if (!ts) return DASH;
    const moment = new Date(ts);
    if (isNaN(moment.getTime())) return DASH;
    const pad = (value) => String(value).padStart(2, "0");
    return pad(moment.getHours()) + ":" + pad(moment.getMinutes()) + ":" +
      pad(moment.getSeconds());
  }

  // The shared surface: the state and helpers the render modules read, and the
  // slots they fill with their own render functions.
  const ER = window.ExperimentRun = {
    base, runId, state: S, ZOOM_MIN, ZOOM_MAX,
    util: { num, setText, setWidth, clock },
  };

  // --- Skeleton --------------------------------------------------------------

  function skeleton() {
    panel.classList.remove("pending");
    panel.innerHTML = ER.header.mountHeader() + ER.viewer.mount() +
      ER.stages.mount() + ER.header.mountTotals() + ER.log.mount();
    ER.log.wire();
  }

  // --- Data flow -------------------------------------------------------------

  function trim(rows) {
    if (rows.length > MAX_ROWS) rows.splice(0, rows.length - MAX_ROWS);
    return rows;
  }

  function scheduleRender() {
    // One repaint per animation frame, however many rows arrive in a drain.
    if (S.renderPending) return;
    S.renderPending = true;
    window.requestAnimationFrame(() => {
      S.renderPending = false;
      ER.stages.renderStages();
      ER.header.renderCharts();
      ER.header.renderCardRanges();
      ER.header.renderSparks();
    });
  }

  function applyStats(row, display) {
    const seq = typeof row.seq === "number" ? row.seq : null;
    if (seq != null) {
      if (seq <= S.lastSeq) return; // a reconnect replays: never double-count
      S.lastSeq = seq;
    }
    trim(S.stats).push(row);
    if (display) {
      // Streaming owns the GPU card; a stats row with gpu:null says
      // "unavailable" on purpose and the probe must not overwrite it.
      S.lastStatsDisplay = display;
      S.gpuOwner = "stats";
      ER.header.renderGpuCard(display.gpu || null);
      ER.header.renderLastSample(display);
    }
    scheduleRender();
  }

  function applyEvent(row) {
    const seq = typeof row.seq === "number" ? row.seq : null;
    if (seq != null) {
      if (seq <= S.lastEventSeq) return; // same replay rule as stats
      S.lastEventSeq = seq;
    }
    trim(S.events).push(row);
    ER.log.renderLog();
  }

  // --- Detail-derived panels -------------------------------------------------

  function renderDetail() {
    ER.header.renderHeader();
    ER.viewer.renderFrameInspector();
    ER.stages.renderStages();
    ER.header.renderMetricsTables();
    ER.log.renderRawDetails();
  }

  function setDetail(next) {
    S.detail = next;
    renderDetail();
    syncTimers();
  }

  // --- One owner for every timer ---------------------------------------------

  function syncTimers() {
    const visible = !document.hidden;
    // Nothing is live before the run detail says it is: a finished run never
    // polls the machine or the run again.
    const running = Boolean(S.detail) && S.detail.status === "running";

    const wantLive = visible && running;
    if (wantLive && !S.liveTimer) {
      S.liveTimer = window.setInterval(refreshLive, LIVE_MS);
      refreshLive();
    } else if (!wantLive && S.liveTimer) {
      window.clearInterval(S.liveTimer);
      S.liveTimer = null;
    }

    // Polling is only the fallback for a failed stream, never a second reader.
    const wantPoll = visible && running && S.sseFailed && !S.source;
    if (wantPoll && !S.pollTimer) {
      S.pollTimer = window.setInterval(pollOnce, POLL_MS);
    } else if (!wantPoll && S.pollTimer) {
      window.clearInterval(S.pollTimer);
      S.pollTimer = null;
    }

    // SSE is retried while nothing else is streaming: seq dedupe makes a
    // replay safe, and the fallback keeps the page current in the meantime.
    const wantRetry = visible && running && S.sseFailed && !S.source;
    if (wantRetry && !S.sseRetryTimer) {
      S.sseRetryTimer = window.setTimeout(() => {
        S.sseRetryTimer = null;
        connect();
      }, SSE_RETRY_MS);
    } else if (!wantRetry && S.sseRetryTimer) {
      window.clearTimeout(S.sseRetryTimer);
      S.sseRetryTimer = null;
    }
  }

  function pollOnce() {
    getJson(base + "/stats?since=" + S.lastSeq).then((rows) => {
      (rows || []).forEach((row) => applyStats(row));
    });
    getJson(base + "/events?since=" + S.lastEventSeq).then((rows) => {
      (rows || []).forEach(applyEvent);
    });
    getJson(base).then((next) => { if (next) setDetail(next); });
  }

  function connect() {
    if (S.source) return;
    S.source = new EventSource(base + "/stream");
    S.source.onopen = () => {
      S.sseFailed = false; // the stream is back: polling and its retry can stop
      syncTimers();
    };
    S.source.onmessage = (event) => {
      let payload;
      try { payload = JSON.parse(event.data); } catch (e) { return; }
      if (payload.type === "stats") applyStats(payload.row, payload.display);
      else if (payload.type === "event") applyEvent(payload.row);
      else if (payload.type === "done" && S.source) {
        // EventSource reconnects and replays after the server closes; close
        // on done instead, and let the detail refresh report the final status.
        S.source.close();
        S.source = null;
        getJson(base).then((next) => { if (next) setDetail(next); });
        syncTimers();
      }
    };
    S.source.onerror = () => {
      if (S.source) { S.source.close(); S.source = null; }
      S.sseFailed = true;
      S.gpuOwner = "probe"; // no stream: the probe is the live GPU source again
      syncTimers();
    };
  }

  function refreshLive() {
    getJson("/api/system/live").then((payload) => {
      if (payload && payload.display) {
        ER.header.renderProbe(payload.display, payload.gpu);
      }
    });
  }

  function load() {
    skeleton();
    getJson(base).then((payload) => {
      if (!payload) {
        panel.innerHTML = '<p class="empty-state">Run ' + esc(runId) +
          ' could not be loaded. <a href="/experiment">Back to the overview</a>.</p>';
        return;
      }
      setDetail(payload);
      ER.header.renderProbe(payload.display && payload.display.hardware);
      ER.log.renderLog();
      connect();
    });
  }

  function boot() {
    if (!runId) {
      panel.classList.remove("pending");
      panel.innerHTML = '<p class="empty-state" id="run-empty">No run selected. ' +
        'Open one from the <a href="/experiment">Experiments</a> list.</p>';
      return;
    }
    load();
    syncTimers();
    document.addEventListener("visibilitychange", syncTimers);
    window.addEventListener("beforeunload", () => {
      if (S.source) S.source.close();
      if (S.pollTimer) window.clearInterval(S.pollTimer);
      if (S.liveTimer) window.clearInterval(S.liveTimer);
      if (S.sseRetryTimer) window.clearTimeout(S.sseRetryTimer);
    });
  }

  // The render modules register on window.ExperimentRun while the document
  // parses; boot after them.
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
