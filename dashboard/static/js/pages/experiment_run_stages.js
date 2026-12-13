// dashboard/static/js/pages/experiment_run_stages.js - the stage strip above
// the image and the stage reference below it. Registered on
// window.ExperimentRun by experiment_run.js.
//
// The strip is the run's pipeline in order: every stage stays listed (a stage
// with no record is a fact, not a gap), one line says how many recorded, the
// purpose line describes the active stage and the output panel prints what it
// really recorded for the selected frame. The reference holds the unique
// content of the old stage cards - the documented definitions, the checker
// questions and the not-recorded chips - collapsed.
(function () {
  "use strict";
  const ER = window.ExperimentRun;
  const S = ER.state;
  const { escapeHtml: esc } = window.Dash;

  function mount() {
    // The stage descriptions and numbers live in the strip above the image;
    // what is unique to the old cards - the documented definitions, the
    // checker questions and the absent stages - is one collapsed reference.
    return '<section class="exp-section" id="stages">' +
      '<details class="exp-stage-reference" id="stage-reference">' +
      '<summary>Stage reference</summary>' +
      '<div id="stage-reference-body"></div></details></section>';
  }

  // --- Stage reference -------------------------------------------------------

  function definitionHtml(stage) {
    const definition = stage.definition;
    return '<section class="stage-reference-entry" data-stage="' +
      esc(stage.name) + '"><h4>' + esc(stage.title) + "</h4>" +
      '<details class="stage-definition"' +
      (definition.classes ? ' id="checker-definitions"' : "") + ">" +
      "<summary>" + esc(definition.title || "Definition") +
      (definition.source
        ? ' <span class="muted">(' + esc(definition.source) + ")</span>" : "") +
      "</summary>" +
      (definition.text ? "<p>" + esc(definition.text) + "</p>" : "") +
      (definition.classes || []).map((entry) =>
        '<section class="stage-definition-class" id="definition-' +
        esc(entry.class) + '"><h5>' + esc(entry.label) +
        ' <span class="muted">(' + esc(entry.class) + ")</span></h5>" +
        '<p class="muted">' + esc(entry.file) + "</p>" +
        (entry.lines || []).map((line) => "<p>" + esc(line) + "</p>").join("") +
        (entry.sharpened
          ? "<details><summary>Full discriminator text</summary><pre>" +
            esc(entry.sharpened) + "</pre></details>" : "") +
        (entry.note ? '<p class="muted">' + esc(entry.note) + "</p>" : "") +
        "</section>").join("") +
      "</details></section>";
  }

  function renderStages() {
    const host = document.getElementById("stage-reference-body");
    if (!host) return;
    const stages = S.detail.stages || { stages: [], missing: [], missing_text: "" };
    const missing = stages.missing || [];
    const html = (stages.stages || []).filter((stage) => stage.definition)
      .map(definitionHtml).join("") +
      (missing.length
        ? '<ul class="stage-missing-list" id="stage-missing"' +
          (stages.missing_text
            ? ' aria-label="' + esc(stages.missing_text) + '"' : "") + ">" +
          missing.map((row) =>
            '<li class="stage-missing-chip" data-state="not recorded">' +
            esc(row.title) + " · not recorded</li>").join("") + "</ul>"
        : "");
    if (host.innerHTML === html) return;
    // The live detail refreshes every 2 s: keep the definition rows the owner
    // opened instead of collapsing them on every repaint.
    const open = Array.from(host.querySelectorAll("details")).map((el) => el.open);
    host.innerHTML = html;
    host.querySelectorAll("details").forEach((el, index) => {
      if (open[index]) el.open = true;
    });
  }

  // --- Stage strip -----------------------------------------------------------
  // Above the image, in pipeline order: the purpose of each stage and the
  // output it really recorded for the selected frame. Every string comes from
  // dashboard/experiment_view.py; a stage with no record says so.

  function activeStageEntry() {
    if (!S.stageTabs) return null;
    return (S.stageTabs.stages || []).find((stage) => stage.name === S.activeStage) ||
      (S.stageTabs.stages || [])[0] || null;
  }

  function updateStageCount(stages) {
    let line = document.getElementById("stage-strip-count");
    if (!line) {
      const strip = document.getElementById("stage-strip");
      if (!strip) return;
      line = document.createElement("p");
      line.id = "stage-strip-count";
      line.className = "stage-strip-count";
      strip.insertAdjacentElement("afterend", line);
    }
    if (!stages || !stages.length) {
      line.textContent = "";
      return;
    }
    const recorded = stages.filter((stage) => stage.state === "recorded").length;
    line.textContent = recorded + " of " + stages.length + " stages recorded";
  }

  function renderStageStrip() {
    const host = document.getElementById("stage-strip");
    if (!host) return;
    const stages = S.stageTabs ? S.stageTabs.stages || [] : [];
    if (!stages.length) {
      host.innerHTML = "";
      updateStageCount(null);
      renderStageOutput();
      return;
    }
    host.innerHTML = stages.map((stage) =>
      '<button type="button" role="tab" data-stage="' + esc(stage.name) +
      '" data-state="' + esc(stage.state) + '" aria-selected="' +
      (stage.name === S.activeStage ? "true" : "false") + '">' +
      '<span class="stage-marker" aria-hidden="true">' +
      (stage.state === "recorded" ? "●" : "○") + "</span>" +
      esc(stage.title) + "</button>").join("");
    host.querySelectorAll("button").forEach((button) => {
      button.addEventListener("click", () => selectStage(button.dataset.stage));
    });
    updateStageCount(stages);
    renderStageOutput();
  }

  function renderStageOutput() {
    const stage = activeStageEntry();
    const purpose = document.getElementById("stage-purpose-line");
    if (purpose) {
      purpose.textContent = stage ? stage.title + ": " + stage.what : "";
    }
    const host = document.getElementById("stage-output");
    if (!host) return;
    if (!stage) {
      host.removeAttribute("data-state");
      host.innerHTML = '<p class="stage-output-none">No stage output was ' +
        "recorded for this run.</p>";
      return;
    }
    host.dataset.state = stage.state;
    host.innerHTML = "<h4>" + esc(stage.title) + " output</h4>" +
      ((stage.lines || []).length
        ? '<ul class="stage-output-lines">' + stage.lines.map((line) =>
          "<li>" + esc(line) + "</li>").join("") + "</ul>"
        : '<p class="stage-output-none">' +
          "No output was recorded for this stage in this run.</p>");
  }

  function selectStage(name) {
    S.activeStage = name;
    document.querySelectorAll("#stage-strip button").forEach((button) => {
      button.setAttribute("aria-selected",
        button.dataset.stage === name ? "true" : "false");
    });
    const stage = activeStageEntry();
    renderStageOutput();
    if (!stage || !(stage.layers || []).length) return;
    if (stage.tab) S.viewerTab = stage.tab;
    (stage.layers || []).forEach((layer) => {
      if (layer === "tiling") delete S.hiddenLayers["category:tiling"];
      else if (layer === "kept" || layer === "dropped") {
        delete S.hiddenLayers["decision:" + layer];
      }
    });
    // A stage that draws output means "show the output layer", so its master
    // is on; the owner's per-category choices are left alone.
    if (stage.tab === "result") S.masterState[ER.viewer.masterKey("output")] = true;
    ER.viewer.renderMatch();
  }

  ER.stages = {
    mount, renderStages, activeStageEntry, renderStageStrip, renderStageOutput,
    selectStage,
  };
})();
