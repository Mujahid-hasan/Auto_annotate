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
  const Ex = window.Experiment;

  function mount() {
    return '<section class="exp-section" id="stages"><h3>Stages</h3>' +
      '<p class="exp-purpose" id="stage-purpose">The stages this run has been ' +
      'through, in pipeline order: what each one does, the numbers it recorded ' +
      'and the definitions the docs give.</p>' +
      '<div id="stage-cards"></div></section>';
  }

  // --- Stage cards -----------------------------------------------------------

  function renderStages() {
    const host = document.getElementById("stage-cards");
    if (!host) return;
    const stages = S.detail.stages || { stages: [], missing: [], purpose: "" };
    const purpose = document.getElementById("stage-purpose");
    if (purpose && stages.purpose) purpose.textContent = stages.purpose;
    const html = Ex.stageCardsHtml(stages.stages, stages.missing_text,
      stages.missing);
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
          "stage.</p>") +
      '<p class="stage-output-note">' + esc(stage.note) + "</p>";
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
