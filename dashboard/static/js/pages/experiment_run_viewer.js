// dashboard/static/js/pages/experiment_run_viewer.js - the frame viewer: the
// frame selection, the zoom/pan viewport, the two overlay tabs, the layer
// toggles and the recorded-boxes panel. Registered on window.ExperimentRun by
// experiment_run.js.
//
// The image is the plain thumbnail (the server draws no second box layer);
// the SVG overlay draws the active tab's boxes. Every name, count and
// sentence printed here is a server string from the match view
// (dashboard/outcomes.py).
(function () {
  "use strict";
  const ER = window.ExperimentRun;
  const S = ER.state;
  const { escapeHtml: esc, getJson } = window.Dash;
  const Ex = window.Experiment;
  const { ZOOM_MIN, ZOOM_MAX } = ER;
  const base = ER.base;

  function mount() {
    return '<section class="exp-section" id="frame-inspector"><h3>Frame viewer</h3>' +
      '<p class="exp-purpose">Pick a frame. Ground truth is the human boxes; ' +
      'the experiment result marks every proposed box right or wrong against ' +
      'them, with the recorded checker decisions.</p>' +
      '<div id="frame-inspector-body"></div></section>';
  }

  // --- Zoom and pan ----------------------------------------------------------

  function fmtZoom() {
    return Math.round(S.zoom.scale * 100) + "%";
  }

  function frameSize() {
    const frame = document.getElementById("preview-frame");
    return frame ? { width: frame.offsetWidth, height: frame.offsetHeight } : null;
  }

  function clampView() {
    const viewport = document.getElementById("preview-viewport");
    const size = frameSize();
    if (!viewport || !size || !size.width || !size.height) return;
    const scaledW = size.width * S.zoom.scale;
    const scaledH = size.height * S.zoom.scale;
    const vw = viewport.clientWidth;
    const vh = viewport.clientHeight;
    // When the frame is smaller than the viewport it stays centered; when it
    // is larger it cannot be dragged out of view.
    S.zoom.x = scaledW <= vw ? (vw - scaledW) / 2
      : Math.min(0, Math.max(vw - scaledW, S.zoom.x));
    S.zoom.y = scaledH <= vh ? (vh - scaledH) / 2
      : Math.min(0, Math.max(vh - scaledH, S.zoom.y));
  }

  function applyView() {
    clampView();
    const frame = document.getElementById("preview-frame");
    if (frame) {
      frame.style.transformOrigin = "0 0";
      frame.style.transform = "translate(" + S.zoom.x + "px," + S.zoom.y +
        "px) scale(" + S.zoom.scale + ")";
    }
    const label = document.getElementById("preview-zoom");
    if (label) label.textContent = fmtZoom();
    const viewport = document.getElementById("preview-viewport");
    if (viewport) viewport.classList.toggle("is-zoomed", S.zoom.scale > 1);
  }

  function actualSize() {
    S.zoom.scale = 1;
    S.zoom.x = 0;
    S.zoom.y = 0;
    applyView();
  }

  function fitView() {
    const viewport = document.getElementById("preview-viewport");
    const size = frameSize();
    if (!viewport || !size || !size.width || !size.height) return;
    S.zoom.scale = Math.max(ZOOM_MIN, Math.min(1,
      viewport.clientWidth / size.width, viewport.clientHeight / size.height));
    applyView();
  }

  function zoomBy(factor) {
    const viewport = document.getElementById("preview-viewport");
    if (!viewport) return;
    const px = viewport.clientWidth / 2;
    const py = viewport.clientHeight / 2;
    const next = Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, S.zoom.scale * factor));
    const ratio = next / S.zoom.scale;
    S.zoom.x = px - (px - S.zoom.x) * ratio;
    S.zoom.y = py - (py - S.zoom.y) * ratio;
    S.zoom.scale = next;
    applyView();
  }

  function whenImageReady(callback) {
    const image = document.getElementById("preview-image");
    if (!image) return;
    if (image.complete) callback();
    else image.addEventListener("load", callback, { once: true });
  }

  // --- Full detail mode ------------------------------------------------------
  // The viewer can ask the preview endpoint for the recorded frame itself
  // (native resolution, original encoding) instead of the 1600 px thumbnail.
  // The URL is the same endpoint with the `full=1` flag; the filmstrip never
  // uses it, so its tiles stay small. The overlay is SVG in the frame's own
  // coordinate space, so it aligns at either resolution.

  function detailUrl(url) {
    return url && S.fullDetail ? url + "&full=1" : url;
  }

  function previewUrl(frame) {
    return base + "/preview/" + encodeURIComponent(frame) + "?plain=1";
  }

  function setDetailState(text, tone) {
    const el = document.getElementById("preview-detail-state");
    if (!el) return;
    el.textContent = text || "";
    el.hidden = !text;
    if (tone) el.dataset.tone = tone;
    else delete el.dataset.tone;
  }

  function setFullDetail(on) {
    S.fullDetail = on;
    const toggle = document.getElementById("preview-full");
    if (toggle && toggle.checked !== on) toggle.checked = on;
    const image = document.getElementById("preview-image");
    if (!image || image.hidden || !S.selectedFrame) {
      setDetailState("");
      return;
    }
    S.detailPending = on;
    setDetailState(on ? "Loading full detail…" : "");
    image.src = detailUrl(previewUrl(S.selectedFrame));
  }

  function wireDetailMode() {
    const toggle = document.getElementById("preview-full");
    if (toggle) {
      toggle.addEventListener("change", () => setFullDetail(toggle.checked));
    }
    const image = document.getElementById("preview-image");
    if (!image) return;
    // Loading/too-large honesty: say the original is being decoded, and fall
    // back to the thumbnail (with a sentence) if it cannot be shown.
    image.addEventListener("load", () => {
      if (!S.detailPending) return;
      S.detailPending = false;
      setDetailState("");
    });
    image.addEventListener("error", () => {
      if (!S.detailPending) return;
      S.detailPending = false;
      S.fullDetail = false;
      if (toggle) toggle.checked = false;
      setDetailState("Full detail could not be loaded; showing the thumbnail.",
        "error");
      image.src = previewUrl(S.selectedFrame);
    });
  }

  function wireViewport() {
    const viewport = document.getElementById("preview-viewport");
    if (!viewport || viewport.dataset.wired === "1") return;
    viewport.dataset.wired = "1";
    // Wheel zooms around the cursor: the point under it stays under it.
    viewport.addEventListener("wheel", (event) => {
      event.preventDefault();
      const rect = viewport.getBoundingClientRect();
      const px = event.clientX - rect.left;
      const py = event.clientY - rect.top;
      const factor = event.deltaY < 0 ? 1.15 : 1 / 1.15;
      const next = Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, S.zoom.scale * factor));
      const ratio = next / S.zoom.scale;
      S.zoom.x = px - (px - S.zoom.x) * ratio;
      S.zoom.y = py - (py - S.zoom.y) * ratio;
      S.zoom.scale = next;
      applyView();
    }, { passive: false });
    let drag = null;
    // A drag inside the image pans - at every scale, so it can never fall
    // through to the page and scroll or select it instead.
    viewport.addEventListener("pointerdown", (event) => {
      if (event.button !== 0) return;
      event.preventDefault();
      drag = { x: event.clientX, y: event.clientY, ox: S.zoom.x, oy: S.zoom.y };
      try { viewport.setPointerCapture(event.pointerId); } catch (e) { /* synthetic */ }
      viewport.classList.add("is-panning");
    });
    viewport.addEventListener("pointermove", (event) => {
      if (!drag) return;
      event.preventDefault();
      S.zoom.x = drag.ox + event.clientX - drag.x;
      S.zoom.y = drag.oy + event.clientY - drag.y;
      applyView();
    });
    const end = () => {
      drag = null;
      viewport.classList.remove("is-panning");
    };
    viewport.addEventListener("pointerup", end);
    viewport.addEventListener("pointercancel", end);
    viewport.addEventListener("dragstart", (event) => event.preventDefault());
  }

  function previewHtml(frame) {
    return '<div class="stage-strip" id="stage-strip" role="tablist" ' +
      'aria-label="Stage output"></div>' +
      '<p class="stage-purpose-line" id="stage-purpose-line"></p>' +
      '<div class="stage-output" id="stage-output" aria-live="polite"></div>' +
      '<figure class="exp-preview"><div class="exp-preview-viewport" ' +
      'id="preview-viewport"><div class="exp-preview-frame" id="preview-frame">' +
      '<img id="preview-image" draggable="false" alt="' +
      esc("Preview of " + frame) + '" src="' + base + "/preview/" +
      encodeURIComponent(frame) + '?plain=1">' +
      '<svg class="exp-overlay" id="sidecar-overlay" aria-hidden="true"></svg>' +
      "</div></div>" +
      '<div class="exp-preview-controls">' +
      '<button type="button" id="preview-zoom-out">Zoom out</button>' +
      '<button type="button" id="preview-zoom-in">Zoom in</button>' +
      '<button type="button" id="preview-fit">Fit to window</button>' +
      '<button type="button" id="preview-actual">100%</button>' +
      '<span class="num" id="preview-zoom">100%</span>' +
      '<label class="exp-check exp-detail-toggle"><input type="checkbox" ' +
      'id="preview-full"> Full detail <span class="muted num" ' +
      'id="preview-full-size"></span></label>' +
      '<span class="exp-detail-state" id="preview-detail-state" ' +
      'role="status" aria-live="polite" hidden></span>' +
      '<span class="muted">scroll to zoom · drag to pan</span></div>' +
      '<p class="sidecar-note" id="frame-image-note" hidden></p>' +
      '<div class="exp-tabs" id="preview-tabs" role="tablist" ' +
      'aria-label="Overlay source"></div>' +
      '<div class="exp-overlay-toggles" id="overlay-toggles"></div>' +
      '<div class="exp-frame-stats" id="frame-stats"></div>' +
      '<p class="exp-frame-summary" id="frame-summary"></p>' +
      '<div id="match-legend-host"></div>' +
      '<figcaption class="muted">' + esc(frame) + "</figcaption></figure>" +
      '<details class="exp-recorded" id="recorded-details">' +
      '<summary id="recorded-summary">Recorded boxes and stats</summary>' +
      '<div class="exp-sidecar" id="sidecar-panel" aria-live="polite">' +
      "Loading the frame overlay…</div></details>";
  }

  // The run's result images, one tile per manifest frame. The gallery model
  // (labels, selected frame, servability, note) is built in Python; this only
  // creates buttons and images and makes a click select the frame.
  function galleryHtml(gallery) {
    if (!gallery) return "";
    if (!gallery.count) {
      return '<p class="exp-gallery-note" id="frame-gallery-note">' +
        esc(gallery.note || "No frames were recorded for this run.") + "</p>";
    }
    return '<div class="exp-gallery" id="frame-gallery" role="group" ' +
      'aria-label="Result images of this run">' +
      gallery.items.map((item) =>
        '<button type="button" class="exp-gallery-item' +
        (item.selected ? " is-selected" : "") + '" data-frame="' +
        esc(item.frame) + '" aria-pressed="' +
        (item.selected ? "true" : "false") + '" title="' + esc(item.frame) + '">' +
        (item.servable
          ? '<img loading="lazy" alt="' + esc(item.label + ": " + item.frame) +
            '" src="' + base + "/preview/" + encodeURIComponent(item.frame) +
            '?plain=1&max=320">'
          : '<span class="exp-gallery-missing">image not servable</span>') +
        '<span class="exp-gallery-label">' + esc(item.label) + "</span>" +
        "</button>").join("") + "</div>" +
      (gallery.note
        ? '<p class="exp-gallery-note" id="frame-gallery-note">' +
          esc(gallery.note) + "</p>" : "");
  }

  function markGallerySelected(frame) {
    document.querySelectorAll("#frame-gallery .exp-gallery-item").forEach((item) => {
      const selected = item.dataset.frame === frame;
      item.classList.toggle("is-selected", selected);
      item.setAttribute("aria-pressed", selected ? "true" : "false");
    });
  }

  // One frame selection drives the selector, the gallery, the image, the
  // overlay and the sidecar panel.
  function selectFrame(frame) {
    if (!frame) return;
    S.selectedFrame = frame;
    const select = document.getElementById("frame-select");
    if (select && select.value !== frame) select.value = frame;
    markGallerySelected(frame);
    const image = document.getElementById("preview-image");
    if (image) {
      S.detailPending = S.fullDetail;
      if (S.fullDetail) setDetailState("Loading full detail…");
      image.src = detailUrl(previewUrl(frame));
      image.alt = "Preview of " + frame;
      whenImageReady(fitView);
    }
    actualSize();
    loadFrameDetails(frame);
  }

  function renderFrameInspector() {
    const host = document.getElementById("frame-inspector-body");
    if (!host) return;
    const frames = S.detail.run && Array.isArray(S.detail.run.frames)
      ? S.detail.run.frames : [];
    // The live detail refreshes every second while a run is writing; keep the
    // user's frame selection and the view instead of snapping back.
    const selected = S.selectedFrame && frames.indexOf(S.selectedFrame) >= 0
      ? S.selectedFrame : frames[0];
    const key = frames.join("\u0000") + "\u0001" + (selected || "");
    if (key === S.inspectorKey) {
      if (selected) showFrameDetails(selected);
      return;
    }
    S.inspectorKey = key;
    S.panelRenderKey = null;
    if (!frames.length) {
      host.innerHTML = '<p class="muted">this run has no manifest frames</p>';
      return;
    }
    host.innerHTML =
      '<label class="exp-frame-pick">Frame <select id="frame-select">' +
      frames.map((frame) =>
        '<option value="' + esc(frame) + '"' +
        (frame === selected ? " selected" : "") + ">" + esc(frame) +
        "</option>").join("") + "</select></label>" +
      galleryHtml(S.detail.gallery) +
      previewHtml(selected);
    S.selectedFrame = selected;
    // The server gallery model always marks the first frame; a rebuild during
    // a live refresh must not steal the selection the owner made.
    markGallerySelected(selected);
    actualSize();
    wireViewport();
    whenImageReady(fitView);
    document.getElementById("preview-zoom-out").addEventListener(
      "click", () => zoomBy(1 / 1.25));
    document.getElementById("preview-zoom-in").addEventListener(
      "click", () => zoomBy(1.25));
    document.getElementById("preview-fit").addEventListener("click", fitView);
    document.getElementById("preview-actual").addEventListener(
      "click", actualSize);
    wireDetailMode();
    const select = document.getElementById("frame-select");
    if (select) {
      select.addEventListener("change", () => selectFrame(select.value));
    }
    const gallery = document.getElementById("frame-gallery");
    if (gallery) {
      gallery.addEventListener("click", (event) => {
        const item = event.target.closest(".exp-gallery-item");
        if (item) selectFrame(item.dataset.frame);
      });
    }
    loadFrameDetails(selected);
  }

  // --- Frame overlay, outcomes and checker definitions -----------------------
  // Every string printed below is built by dashboard/sidecars.py or
  // dashboard/outcomes.py and served by the experiment API; this section only
  // maps the views to SVG rectangles and DOM rows. Filters are server-side:
  // changing one re-reads both endpoints, so the rows and counts always agree.

  function filterQuery(filters) {
    const params = new URLSearchParams();
    if (filters.class) params.set("class", filters.class);
    if (filters.reason) params.set("reason", filters.reason);
    const query = params.toString();
    return query ? "?" + query : "";
  }

  function sidecarUrl(frame) {
    return base + "/sidecars/" + encodeURIComponent(frame) +
      filterQuery(S.sidecarFilters);
  }

  function outcomeUrl(frame) {
    return base + "/outcomes/" + encodeURIComponent(frame) +
      filterQuery(S.sidecarFilters);
  }

  function frameKey(frame) {
    return frame + "|" + S.sidecarFilters.class + "|" + S.sidecarFilters.reason;
  }

  function panelKey(frame, sidecar, outcome) {
    // The live detail refreshes every second: only a real change may rebuild
    // the panel, or every open row would collapse on each refresh.
    return frameKey(frame) + "|" + sidecar.verify.counts + "|" +
      (outcome ? outcome.summary.text + "|" + outcome.shown +
        "|" + (outcome.match ? outcome.match.tabs[1].summary : "") :
        "no-outcomes");
  }

  function showFrameDetails(frame) {
    const key = frameKey(frame);
    if (S.frameViews.key === key && S.frameViews.sidecar) {
      renderOverlay(S.frameViews.sidecar);
      const next = panelKey(frame, S.frameViews.sidecar, S.frameViews.outcome);
      if (next !== S.panelRenderKey) {
        S.panelRenderKey = next;
        renderSidecarPanel(S.frameViews.sidecar, S.frameViews.outcome);
      }
      return;
    }
    loadFrameDetails(frame);
  }

  function loadFrameDetails(frame) {
    const host = document.getElementById("sidecar-panel");
    if (!host) return;
    host.textContent = "Loading the frame overlay…";
    Promise.all([getJson(sidecarUrl(frame)), getJson(outcomeUrl(frame))])
      .then(([sidecar, outcome]) => {
        if (!sidecar) {
          host.textContent = "The frame overlay could not be loaded for " +
            frame + ".";
          return;
        }
        S.frameViews = { key: frameKey(frame), sidecar: sidecar, outcome: outcome };
        S.matchView = outcome && outcome.match ? outcome.match : null;
        S.stageTabs = outcome && outcome.stage_tabs ? outcome.stage_tabs : null;
        if (!S.stageTabs || !(S.stageTabs.stages || []).some(
          (stage) => stage.name === S.activeStage)) {
          S.activeStage = S.stageTabs ? S.stageTabs.default : "";
        }
        S.panelRenderKey = panelKey(frame, sidecar, outcome);
        renderOverlay(sidecar);
        renderSidecarPanel(sidecar, outcome);
      });
  }

  function rectAttrs(rect) {
    return ' x="' + rect.x + '" y="' + rect.y + '" width="' + rect.width +
      '" height="' + rect.height + '"';
  }

  // --- Recorded view: tabs, toggles, summary and boxes -----------------------
  // No formatting happens here: every name, count and sentence is a server
  // string built by dashboard/outcomes.py; this maps them to SVG rectangles
  // and DOM controls.

  function activeTab() {
    if (!S.matchView) return null;
    return (S.matchView.tabs || []).find((tab) => tab.value === S.viewerTab) ||
      (S.matchView.tabs || [])[0] || null;
  }

  function renderTabs() {
    const host = document.getElementById("preview-tabs");
    if (!host || !S.matchView) return;
    host.innerHTML = (S.matchView.tabs || []).map((tab) =>
      '<button type="button" role="tab" data-tab="' + esc(tab.value) +
      '" aria-selected="' + (tab.value === S.viewerTab ? "true" : "false") +
      '">' + esc(tab.label) + "</button>").join("");
    host.querySelectorAll("button").forEach((button) => {
      button.addEventListener("click", () => {
        S.viewerTab = button.dataset.tab;
        renderMatch();
      });
    });
  }

  function masterKey(value) {
    return S.viewerTab + ":master:" + value;
  }

  function masterOn(value) {
    return S.masterState[masterKey(value)] !== false;
  }

  function renderToggles() {
    const host = document.getElementById("overlay-toggles");
    const tab = activeTab();
    if (!host || !tab) return;
    // A layer's server default (tiling: off) is applied once; after that the
    // owner's choice survives tab switches and live refreshes.
    (tab.toggles || []).forEach((toggle) => {
      const key = toggle.attr + ":" + toggle.value;
      if (!(key in S.seenLayers)) {
        S.seenLayers[key] = true;
        if (!toggle.checked) S.hiddenLayers[key] = true;
      }
    });
    // The master layers are per tab: the tab's own layer starts on, the other
    // off (viewed separately); checking the other compares both on one image.
    (tab.masters || []).forEach((master) => {
      const key = masterKey(master.value);
      if (!(key in S.masterState)) S.masterState[key] = master.checked;
    });
    const masters = (tab.masters || []).map((master) =>
      '<label class="overlay-toggle master-toggle" data-master="' +
      esc(master.value) + '"><input type="checkbox"' +
      (S.masterState[masterKey(master.value)] ? " checked" : "") + "> " +
      esc(master.label) + ' <span class="num">' + esc(String(master.count)) +
      "</span></label>").join("");
    host.innerHTML = masters + (tab.toggles || []).map((toggle) => {
      const checked = !S.hiddenLayers[toggle.attr + ":" + toggle.value];
      const disabled = Boolean(toggle.disabled);
      return '<label class="overlay-toggle' + (disabled ? " is-empty" : "") +
        '" data-attr="' + esc(toggle.attr) + '" data-value="' +
        esc(toggle.value) + '"><input type="checkbox"' +
        (checked ? " checked" : "") + (disabled ? " disabled" : "") + "> " +
        esc(toggle.label) +
        ' <span class="num">' + esc(String(toggle.count)) + "</span></label>";
    }).join("");
    host.querySelectorAll("input").forEach((input) => {
      const label = input.closest(".overlay-toggle");
      input.addEventListener("change", () => {
        if (label.dataset.master) {
          S.masterState[masterKey(label.dataset.master)] = input.checked;
        } else {
          const key = label.dataset.attr + ":" + label.dataset.value;
          if (input.checked) delete S.hiddenLayers[key];
          else S.hiddenLayers[key] = true;
        }
        drawOverlay();
      });
    });
  }

  function layerHidden(rect) {
    const category = rect.getAttribute("data-category");
    const decision = rect.getAttribute("data-decision");
    return Boolean((category && S.hiddenLayers["category:" + category]) ||
      (decision && S.hiddenLayers["decision:" + decision]));
  }

  function matchRect(entry, category, style, decision) {
    if (!entry.rect) return "";
    return '<rect class="match-box" data-style="' + esc(style) +
      '" data-category="' + esc(category) + '" data-class="' + esc(entry.class) +
      '" data-decision="' + esc(decision || "") + '"' + rectAttrs(entry.rect) +
      "><title>" + esc(entry.title || entry.box_text) + "</title></rect>";
  }

  function drawOverlay() {
    const overlay = document.getElementById("sidecar-overlay");
    if (!overlay || !S.matchView) return;
    const tiles = (S.matchView.tiling || []).map((entry) =>
      '<rect class="match-tile" data-category="tiling"' + rectAttrs(entry) +
      "><title>" + esc(entry.title) + "</title></rect>").join("");
    const truth = masterOn("ground_truth")
      ? S.matchView.ground_truth.map((entry) =>
        matchRect(entry, "ground_truth", "gold", "")).join("")
      : "";
    const output = masterOn("output")
      ? S.matchView.result.map((entry) =>
        matchRect(entry, entry.category || entry.style, entry.style,
                  entry.decision)).join("") +
        S.matchView.missed.map((entry) =>
          matchRect(entry, "missed", "missed", "")).join("")
      : "";
    overlay.innerHTML = tiles + truth + output;
    overlay.querySelectorAll(".match-box, .match-tile").forEach((rect) => {
      if (layerHidden(rect)) rect.classList.add("is-hidden");
    });
  }

  function renderStats() {
    const host = document.getElementById("frame-stats");
    if (!host || !S.matchView) return;
    const stats = S.matchView.stats || { scored: false, chips: [], text: "" };
    host.innerHTML = stats.scored
      ? stats.chips.map((chip) =>
        '<span class="frame-stat" data-key="' + esc(chip.key) +
        '" data-tone="' + esc(chip.tone) + '"><b class="num">' +
        esc(chip.count) + "</b> " + esc(chip.label) + "</span>").join("")
      : '<span class="frame-stat-note">' + esc(stats.text) + "</span>";
    host.setAttribute("aria-label", stats.text);
  }

  function renderMatch() {
    const tab = activeTab();
    renderTabs();
    renderToggles();
    const summary = document.getElementById("frame-summary");
    if (summary && tab) summary.textContent = tab.summary;
    const legend = document.getElementById("match-legend-host");
    if (legend && S.matchView) {
      legend.innerHTML = Ex.matchLegendHtml(S.matchView.legend);
    }
    renderStats();
    drawOverlay();
  }

  function renderOverlay(view) {
    const overlay = document.getElementById("sidecar-overlay");
    const frame = document.getElementById("preview-frame");
    const image = document.getElementById("preview-image");
    const note = document.getElementById("frame-image-note");
    if (note) {
      // Outside the collapsed panel: an unservable image must be explained
      // where it is seen.
      note.textContent = view.image.note || "";
      note.hidden = !view.image.note;
    }
    if (overlay) {
      if (S.matchView && S.matchView.canvas) {
        overlay.setAttribute("viewBox", "0 0 " + S.matchView.canvas.width +
          " " + S.matchView.canvas.height);
        overlay.setAttribute("preserveAspectRatio", "none");
      } else {
        overlay.removeAttribute("viewBox");
      }
    }
    if (frame) {
      frame.classList.toggle("is-unserved", !view.image.servable);
      frame.style.aspectRatio = view.canvas && !view.image.servable
        ? view.canvas.width + " / " + view.canvas.height : "";
    }
    if (image) {
      if (view.image.servable) {
        image.hidden = false;
        image.alt = "Preview of " + view.frame;
        const url = detailUrl(view.image.url || previewUrl(view.frame));
        if (url && image.getAttribute("src") !== url) {
          image.src = url;
        }
      } else {
        // No servable image: say so (the note below does) instead of showing
        // a broken image, and keep the overlay on the recorded frame size.
        image.hidden = true;
        image.removeAttribute("src");
        S.detailPending = false;
        setDetailState("");
      }
    }
    // Full detail is only offered for a servable frame; its size hint is the
    // recorded frame size (never an estimate).
    const detailToggle = document.getElementById("preview-full");
    if (detailToggle) {
      detailToggle.disabled = !view.image.servable;
      detailToggle.checked = S.fullDetail;
    }
    const detailSize = document.getElementById("preview-full-size");
    if (detailSize) {
      detailSize.textContent = S.matchView && S.matchView.canvas
        ? "(" + S.matchView.canvas.width + "×" + S.matchView.canvas.height + " px)"
        : "";
    }
    renderMatch();
    ER.stages.renderStageStrip();
    applyView();
  }

  // --- Sidecar panel ---------------------------------------------------------

  function notesHtml(notes) {
    if (!notes || !notes.length) return "";
    return '<ul class="sidecar-notes">' + notes.map((note) =>
      "<li>" + esc(note) + "</li>").join("") + "</ul>";
  }

  function optionsHtml(options) {
    return (options || []).map((option) =>
      '<option value="' + esc(option.value) + '"' +
      (option.selected ? " selected" : "") + ">" + esc(option.label) +
      "</option>").join("");
  }

  function filtersHtml(filters) {
    if (!filters || !filters.visible) return "";
    return '<div class="exp-filters sidecar-filters">' +
      '<label>Class <select id="sidecar-class">' +
      optionsHtml(filters.classes) + "</select></label>" +
      '<label>Reason <select id="sidecar-reason">' +
      optionsHtml(filters.reasons) + "</select></label>" +
      (filters.clear_visible
        ? '<button type="button" class="sidecar-clear" id="sidecar-clear">' +
          "Clear filters</button>"
        : "") +
      "</div>";
  }

  function sidecarSection(id, title, body) {
    return '<section class="sidecar-section" id="' + id + '">' +
      "<h4>" + title + "</h4>" + body + "</section>";
  }

  function tilingHtml(tiling) {
    if (!tiling.recorded) {
      return sidecarSection("sidecar-tiling", "Tiling plan",
        '<p class="sidecar-note">' + esc(tiling.note) + "</p>");
    }
    const windows = tiling.windows.length
      ? '<details class="tiling-list"><summary>' + tiling.windows.length +
        " window" + (tiling.windows.length === 1 ? "" : "s") + " recorded</summary>" +
        '<table class="data"><thead><tr><th>Tile</th><th>Position</th>' +
        "<th>Size</th></tr></thead><tbody>" +
        tiling.windows.map((window, index) =>
          "<tr><td>" + (index + 1) + '</td><td class="num">' +
          esc(window.x + ", " + window.y) + '</td><td class="num">' +
          esc(window.width + " × " + window.height) + "</td></tr>").join("") +
        "</tbody></table></details>"
      : "";
    return sidecarSection("sidecar-tiling", "Tiling plan",
      '<p class="sidecar-meta num">' + esc(tiling.meta) + "</p>" +
      (tiling.note
        ? '<p class="sidecar-note">' + esc(tiling.note) + "</p>" : "") +
      windows);
  }

  function verifyHtml(verify) {
    if (!verify.recorded) {
      return sidecarSection("sidecar-verify", "Recorded boxes",
        '<p class="sidecar-note">' + esc(verify.note) + "</p>");
    }
    const rows = verify.rows.map((row) =>
      '<details class="sidecar-row" data-decision="' + esc(row.decision) + '">' +
      '<summary><span class="sidecar-swatch" data-decision="' +
      esc(row.decision) + '"></span>' + esc(row.summary) + "</summary>" +
      '<div class="sidecar-detail"><p class="num">box ' + esc(row.box_text) +
      (row.clipped ? " · clipped to the frame" : "") + "</p>" +
      '<p class="sidecar-reply">' + esc(row.reply_display) + "</p>" +
      '<p><a href="#" class="exp-link" data-definition="' + esc(row.class) +
      '">Checker definition for ' + esc(row.class) + " →</a></p>" +
      "</div></details>").join("");
    return sidecarSection("sidecar-verify", "Recorded boxes",
      (verify.counts
        ? '<p class="sidecar-meta num">' + esc(verify.counts) + "</p>" : "") +
      (verify.note
        ? '<p class="sidecar-note">' + esc(verify.note) + "</p>" : "") +
      rows);
  }

  function outcomeRowHtml(row) {
    const verify = row.verify;
    const badges = ['<span class="outcome-badge">' + esc(row.outcome_label) +
      "</span>"];
    if (row.accepted) badges.push('<span class="outcome-badge">accepted</span>');
    if (row.discarded) badges.push('<span class="outcome-badge">discarded</span>');
    return '<details class="outcome-row" data-outcome="' + esc(row.outcome) +
      '" data-kind="' + esc(row.kind) + '" data-class="' + esc(row.class) +
      '" data-reason="' + esc(verify ? verify.reason : "") + '">' +
      "<summary><span class=\"outcome-swatch\"></span>" +
      badges.join("") +
      '<span class="outcome-class">' + esc(row.class_label) + "</span>" +
      '<span class="num">' + esc(row.score) + "</span>" +
      (row.iou ? '<span class="muted num">IoU ' + esc(row.iou) + "</span>" : "") +
      (verify
        ? '<span class="muted">' + esc(verify.decision_label) + " · " +
          esc(verify.reason) + "</span>"
        : '<span class="muted">no checker row</span>') +
      "</summary><div class=\"outcome-detail\">" +
      "<p><b>" + esc(row.kind_label) + "</b> · box " + esc(row.box_text) +
      (row.gold_text
        ? " · matched gold " + esc(row.gold_class) + " box " + esc(row.gold_text)
        : "") + "</p>" +
      (verify
        ? "<p>Checker: " + esc(verify.decision_label) + " · reason " +
          esc(verify.reason) + (verify.reason_documented ? "" : " (not documented)") +
          (verify.reply_truncated ? " · reply truncated" : "") + "</p>" +
          '<p class="sidecar-reply">' + esc(verify.reply_display) + "</p>"
        : "<p>This box has no verify record (the checker was skipped for it).</p>") +
      '<p><a href="#" class="exp-link" data-definition="' + esc(row.class) +
      '">Checker definition for ' + esc(row.class) + " →</a></p>" +
      "</div></details>";
  }

  function outcomesHtml(outcome) {
    if (!outcome) {
      return sidecarSection("sidecar-outcomes", "Box outcomes",
        '<p class="sidecar-note">The outcome list could not be loaded.</p>');
    }
    if (!outcome.gold.available) {
      return sidecarSection("sidecar-outcomes", "Box outcomes",
        '<p class="sidecar-meta num outcome-summary">' +
        esc(outcome.summary.text) + "</p>" +
        '<p class="sidecar-note">Gold labels are not available for this frame, ' +
        "so boxes are listed but not scored.</p>" +
        notesHtml(outcome.gold.notes) +
        outcome.rows.map(outcomeRowHtml).join(""));
    }
    const states = (outcome.gold.judged_classes || []).map((entry) =>
      entry.class + ": " + entry.state).join(" · ");
    const missed = outcome.missed.length
      ? '<h5 class="outcome-heading">Missed gold boxes (' + outcome.missed.length +
        ")</h5>" + outcome.missed.map((row) =>
          '<div class="outcome-missed" data-class="' + esc(row.class) + '">' +
          '<span class="outcome-badge">missed</span>' +
          esc(row.class_label) + " · box " + esc(row.box_text) +
          ' <span class="muted">(' + esc(row.state) + ")</span></div>").join("")
      : "";
    return sidecarSection("sidecar-outcomes", "Box outcomes",
      '<p class="sidecar-meta num outcome-summary" id="outcome-summary">' +
      esc(outcome.summary.text) + "</p>" +
      '<p class="sidecar-note">' + esc(outcome.summary.detail) +
      ". Compared with the gold boxes at IoU 0.5; a dropped box is listed " +
      "separately so a checker mistake stays visible.</p>" +
      (states ? '<p class="sidecar-note">Gold state: ' + esc(states) + "</p>" : "") +
      notesHtml(outcome.notes) +
      (outcome.filters.active
        ? '<p class="sidecar-note">showing ' + outcome.shown + " of " +
          outcome.total_rows + " recorded boxes</p>" : "") +
      outcome.rows.map(outcomeRowHtml).join("") + missed);
  }

  function wireFilters(frame) {
    const classSelect = document.getElementById("sidecar-class");
    const reasonSelect = document.getElementById("sidecar-reason");
    const clear = document.getElementById("sidecar-clear");
    if (classSelect) {
      classSelect.addEventListener("change", () => {
        S.sidecarFilters.class = classSelect.value;
        loadFrameDetails(frame);
      });
    }
    if (reasonSelect) {
      reasonSelect.addEventListener("change", () => {
        S.sidecarFilters.reason = reasonSelect.value;
        loadFrameDetails(frame);
      });
    }
    if (clear) {
      clear.addEventListener("click", () => {
        S.sidecarFilters = { class: "", reason: "" };
        loadFrameDetails(frame);
      });
    }
  }

  function renderSidecarPanel(view, outcome) {
    const host = document.getElementById("sidecar-panel");
    if (!host) return;
    const summary = document.getElementById("recorded-summary");
    if (summary) {
      summary.textContent = "Recorded boxes and stats" +
        (view.verify.counts ? " · " + view.verify.counts : "");
    }
    host.innerHTML =
      notesHtml(view.notes) + filtersHtml(view.filters) +
      tilingHtml(view.tiling) + verifyHtml(view.verify) +
      outcomesHtml(outcome);
    wireFilters(view.frame);
  }

  // One delegated handler: any "checker definition" link opens the panel and
  // scrolls to the class it names.
  document.addEventListener("click", (event) => {
    const link = event.target.closest("[data-definition]");
    if (!link) return;
    event.preventDefault();
    const details = document.getElementById("checker-definitions");
    if (details) details.open = true;
    const target = document.getElementById("definition-" + link.dataset.definition);
    if (target) target.scrollIntoView({ behavior: "smooth", block: "start" });
  });

  ER.viewer = {
    mount, fmtZoom, applyView, actualSize, fitView, zoomBy, wireViewport,
    previewHtml, galleryHtml, markGallerySelected, selectFrame,
    renderFrameInspector, renderTabs, renderToggles, drawOverlay, renderStats,
    renderMatch, renderOverlay, renderSidecarPanel, loadFrameDetails,
    showFrameDetails, activeTab, masterKey, masterOn, layerHidden,
  };
})();
