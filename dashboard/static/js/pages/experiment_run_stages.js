// dashboard/static/js/pages/experiment_run_stages.js - the stage strip above
// the image and the staged narrative below it. Registered on
// window.ExperimentRun by experiment_run.js.
//
// The staged narrative is built by dashboard/experiment_view.py; this maps it
// to cards (the shared renderer) and keeps the purpose line. The strip is in
// pipeline order with the purpose of each stage and the output it really
// recorded for the selected frame.
(function () {
  "use strict";
  const ER = window.ExperimentRun;
  const S = ER.state;
  const { escapeHtml: esc } = window.Dash;

  function mount() {
    // The stage descriptions and numbers live in the strip above the image;
    // what is unique to the old cards - the documented definitions and the
    // checker questions - is one collapsed reference.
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
    const html = (stages.stages || []).filter((stage) => stage.definition)
      .map(definitionHtml).join("") +
      (stages.missing_text
        ? '<p class="stage-missing" id="stage-missing-text">' +
          esc(stages.missing_text) + "</p>" : "");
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

  function renderStageStrip() {
    const host = document.getElementById("stage-strip");
    if (!host) return;
    const stages = S.stageTabs ? S.stageTabs.stages || [] : [];
    if (!stages.length) {
      host.innerHTML = "";
      renderStageOutput();
      return;
    }
    host.innerHTML = stages.map((stage) =>
      '<button type="button" role="tab" data-stage="' + esc(stage.name) +
      '" data-state="' + esc(stage.state) + '" aria-selected="' +
      (stage.name === S.activeStage ? "true" : "false") + '">' +
      esc(stage.title) +
      '<span class="stage-strip-state">' + esc(stage.state_label) +
      "</span></button>").join("");
    host.querySelectorAll("button").forEach((button) => {
      button.addEventListener("click", () => selectStage(button.dataset.stage));
    });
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
      host.innerHTML = '<p class="stage-output-none">No stage output was ' +
        "recorded for this run.</p>";
      return;
    }
    host.dataset.state = stage.state;
    host.innerHTML =
      '<h4>Recorded output <span class="stage-output-state" data-state="' +
      esc(stage.state) + '">' + esc(stage.state_label) + "</span></h4>" +
      ((stage.lines || []).length
        ? '<ul class="stage-output-lines">' + stage.lines.map((line) =>
          "<li>" + esc(line) + "</li>").join("") + "</ul>"
        : '<p class="stage-output-none">No output was recorded for this ' +
          "stage.</p>");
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
