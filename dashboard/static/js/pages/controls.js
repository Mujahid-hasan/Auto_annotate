// dashboard/static/js/pages/controls.js — allowlisted actions, preview/confirm, GPU refresh, audit.
(function () {
  "use strict";
  const { escapeHtml: esc, chip, getJson } = window.Dash;
  const EVENTS_PATH = "/api/events";
  const PREVIEW_PATH = "/api/workflows/controls/preview";
  const EXECUTE_PATH = "/api/workflows/controls/execute";
  // Exactly actions.COMMANDS plus the display-only open_gate. No new capability.
  const ACTIONS = ["launch_gpu", "release_gpu", "gpu_status", "start_annotate",
                   "stop_annotate", "cancel", "resume_last_frame", "open_gate"];
  const STAGES = ["propose", "verify", "score"];
  const el = document.getElementById("controls-panel");

  function postJson(path, body) {
    return fetch(path, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    }).then((r) => r.json().then((value) => ({ ok: r.ok, body: value })))
      .catch(() => ({ ok: false, body: null }));
  }

  function renderState(word, state, shape) {
    document.getElementById("ctl-state").innerHTML = chip(word, state, shape);
  }

  el.innerHTML =
    '<div class="settings-results">' +
    '<div class="settings"><h2>Allowlisted actions</h2>' +
    '<label>stage<select id="ctl-stage">' + STAGES.map((stage) =>
      '<option value="' + esc(stage) + '">' + esc(stage) + '</option>').join("") +
    '</select></label>' +
    '<label>class<input id="ctl-class" value="telehandler"></label>' +
    '<label>gate<input id="ctl-gate" value="07-verdict"></label>' +
    '<label>action<select id="ctl-action">' + ACTIONS.map((action) =>
      '<option value="' + esc(action) + '">' + esc(action) + '</option>').join("") +
    '</select></label>' +
    '<button id="ctl-preview" type="button">Preview command</button>' +
    '<button id="ctl-refresh" type="button">Refresh GPU once</button>' +
    '<div id="ctl-preview-out"></div>' +
    '<button id="ctl-confirm" type="button" disabled>Confirm and run</button></div>' +
    '<div class="results"><h2>Audit trail</h2><div id="ctl-state"></div>' +
    '<table class="data"><thead><tr><th>ts</th><th>action</th><th>result</th></tr></thead>' +
    '<tbody id="ctl-events"></tbody></table></div></div>';

  let preview = null;

  function optionsFor(action) {
    const options = { stage: document.getElementById("ctl-stage").value };
    if (action === "open_gate") {
      options["class"] = document.getElementById("ctl-class").value;
      options.gate = document.getElementById("ctl-gate").value;
    }
    return options;
  }

  function showPreview(result) {
    const out = document.getElementById("ctl-preview-out");
    if (!result.ok || !result.body || !result.body.preview_sha256) {
      preview = null;
      document.getElementById("ctl-confirm").disabled = true;
      out.innerHTML = chip("PREVIEW REFUSED", "down", "⊘") + " " +
        esc((result.body && result.body.detail) || "preview failed");
      return false;
    }
    preview = result.body;
    let html = '<pre>' + esc(JSON.stringify(preview.argv, null, 2)) + '</pre>' +
      '<p>SHA-256: <code>' + esc(preview.preview_sha256) + '</code></p>';
    if (preview.answer_file) {
      html += '<p>' + chip("DISPLAY ONLY", "locked", "□") + ' ' +
        esc(preview.answer_file) + '</p>';
    }
    out.innerHTML = html;
    document.getElementById("ctl-confirm").disabled = false;
    renderState("PREVIEW READY", "flight", "▲");
    return true;
  }

  function run(action, options) {
    renderState("IN-FLIGHT", "flight", "▲");
    return postJson(PREVIEW_PATH, { action: action, options: options })
      .then((result) => {
        if (!showPreview(result)) return null;
        return postJson(EXECUTE_PATH, { preview: preview, confirm: true });
      })
      .then((result) => {
        if (!result) return;
        if (!result.ok || !result.body) {
          renderState("RUN FAILED", "down", "⊘");
          return;
        }
        renderState(String(result.body.result).toUpperCase(),
                    result.body.result === "ok" ? "up" : "down",
                    result.body.result === "ok" ? "●" : "⊘");
        loadEvents();
      });
  }

  function loadEvents() {
    getJson(EVENTS_PATH + "?tail=12").then((rows) => {
      document.getElementById("ctl-events").innerHTML =
        (Array.isArray(rows) ? rows : []).map((event) =>
          '<tr><td>' + esc(event.ts) + '</td><td>' + esc(event.action) +
          '</td><td>' + esc(event.result || "") + '</td></tr>').join("");
    });
  }

  document.getElementById("ctl-preview").addEventListener("click", () => {
    const action = document.getElementById("ctl-action").value;
    postJson(PREVIEW_PATH, { action: action, options: optionsFor(action) })
      .then(showPreview);
  });

  document.getElementById("ctl-confirm").addEventListener("click", () => {
    if (!preview) return;
    renderState("IN-FLIGHT", "flight", "▲");
    postJson(EXECUTE_PATH, { preview: preview, confirm: true }).then((result) => {
      if (!result.ok || !result.body) {
        renderState("RUN FAILED", "down", "⊘");
        return;
      }
      renderState(String(result.body.result).toUpperCase(),
                  result.body.result === "ok" ? "up" : "down",
                  result.body.result === "ok" ? "●" : "⊘");
      loadEvents();
    });
  });

  // One-shot, never polled: gpu_status is read-only and refreshes the shell chip.
  document.getElementById("ctl-refresh").addEventListener("click",
    () => run("gpu_status", {}));

  renderState("NO ACTION", "verdict", "✕");
  loadEvents();
})();
