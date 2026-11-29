// dashboard/static/js/pages/annotation.js — tab switching and the propose.py Run tab.
(function () {
  "use strict";
  const { escapeHtml: esc, numOrNull, getJson, onSnapshot } = window.Dash;
  const SETTINGS = "/api/settings/annotation";
  const PREVIEW = "/api/workflows/annotation/preview";
  const EXECUTE = "/api/workflows/annotation/execute";
  const PROGRESS = "/api/progress";
  const EVENTS = "/api/events";
  const FIELDS = [
    { key: "dataset", label: "dataset", kind: "text" },
    { key: "frames", label: "frames", kind: "number" },
    { key: "images", label: "explicit images (comma separated)", kind: "text" },
    { key: "workers", label: "workers", kind: "number" },
    { key: "size", label: "tile size", kind: "number" },
    { key: "overlap", label: "overlap", kind: "number" },
    { key: "upscale", label: "upscale", kind: "number" },
    { key: "resample", label: "resample", kind: "text" },
    { key: "max_tokens", label: "max tokens", kind: "number" },
    { key: "discriminators", label: "discriminator wording", kind: "text" },
    { key: "box_rule", label: "box rule", kind: "select", choices: ["none", "whole"] },
    { key: "expand", label: "box expand fraction", kind: "number" },
    { key: "out", label: "output JSONL (allowlisted path)", kind: "text" },
  ];
  let previewRecord = null;
  let progress = null;
  let jobState = null;
  let lastJobFetch = 0;
  const $ = (id) => document.getElementById(id);

  function activate(which) {
    const run = which === "run";
    $("tab-run").setAttribute("aria-selected", String(run));
    $("tab-gold").setAttribute("aria-selected", String(!run));
    $("run-panel").hidden = !run;
    $("gold-panel").hidden = run;
  }
  function fieldHtml(f, value) {
    const id = "f-" + f.key;
    const v = value == null ? "" : String(value);
    let control;
    if (f.kind === "select") {
      control = "<select id='" + id + "'>" + f.choices.map((c) =>
        "<option value='" + esc(c) + "'" + (c === v ? " selected" : "") + ">" +
        esc(c) + "</option>").join("") + "</select>";
    } else {
      control = "<input id='" + id + "' type='" + (f.kind === "number" ? "number" : "text") +
        "' value='" + esc(v) + "'>";
    }
    return "<label>" + esc(f.label) + control + "</label>";
  }
  function renderSettings(data) {
    // B1 returns a flat allowlisted settings object, not a {settings:...} wrapper.
    const settings = (data && typeof data === "object" && !Array.isArray(data)) ? data : {};
    const shown = FIELDS.filter((f) => Object.prototype.hasOwnProperty.call(settings, f.key));
    if (!shown.length) {
      $("run-settings").innerHTML = '<p class="muted">annotation settings unavailable — preview disabled.</p>';
      return;
    }
    $("run-settings").innerHTML = shown.map((f) => fieldHtml(f, settings[f.key])).join("") +
      '<button id="run-preview-btn" type="button">Preview argv</button>' +
      '<button id="run-execute-btn" type="button">Confirm and run</button>';
    $("run-preview-btn").onclick = doPreview;
    $("run-execute-btn").onclick = doExecute;
  }
  function optionsFromForm() {
    const out = {};
    FIELDS.forEach((f) => {
      const el = $("f-" + f.key);
      if (!el) return;
      out[f.key] = f.kind === "number" ? Number(el.value) : el.value;
    });
    return out;
  }
  function renderPreview(record) {
    const checks = (record.checks && typeof record.checks === "object") ? record.checks : {};
    const entries = Object.keys(checks);
    $("run-preview").innerHTML =
      "<h3>PREVIEW — exact argv</h3><pre>" + esc((record.argv || []).join(" ")) + "</pre>" +
      "<p>preview sha256 " + esc(record.preview_sha256 || "null") + "</p>" +
      "<table class='data'><thead><tr><th>check</th><th>allowlisted value</th></tr></thead><tbody>" +
      (entries.length ? entries.map((k) => "<tr><td>" + esc(k) + "</td><td>" +
        esc(JSON.stringify(checks[k])) + "</td></tr>").join("")
        : "<tr><td>null</td><td>null</td></tr>") + "</tbody></table>";
  }
  function renderRows(record) {
    // B1's execute record carries stdout/argv, not parsed box rows. Show the real
    // provenance hashes from stdout and an explicit placeholder; never invent rows.
    const out = String(record.stdout || "");
    const pick = (name) => {
      const m = out.match(new RegExp(name + "=([0-9a-fA-F]{64})"));
      return m ? m[1] : "null";
    };
    $("run-rows").innerHTML = "<h3>PROPOSAL PROVENANCE</h3>" +
      "<table class='data'><tbody>" +
      "<tr><td>prompt sha256</td><td>" + esc(pick("prompt_sha256")) + "</td></tr>" +
      "<tr><td>discriminators sha256</td><td>" + esc(pick("discriminators_sha256")) + "</td></tr>" +
      "<tr><td>result</td><td>" + esc(record.result || "null") + "</td></tr>" +
      "</tbody></table>" +
      '<p class="muted">no proposal rows returned by the run endpoint — none are invented.</p>';
  }
  function paintProgress() {
    const p = progress;
    const running = !!jobState && jobState.state === "running";
    const body = running
      ? "<table class='data'><tbody>" +
        "<tr><td>frames</td><td>" + esc(p && p.done != null ? p.done : "null") +
        " / " + esc(p && p.planned != null ? p.planned : "null") + "</td></tr>" +
        "<tr><td>tokens/s</td><td>" + numOrNull(p && p.tokens_per_s) + "</td></tr>" +
        "<tr><td>ETA</td><td>" + esc(p && p.eta_s != null ? p.eta_s + "s" : "null") +
        "</td></tr><tr><td>last update</td><td>" +
        esc(p && p.last_write != null ? p.last_write : "null") + "</td></tr>" +
        "</tbody></table>"
      : '<p class="empty-state">Idle — no job running</p>';
    $("run-progress").innerHTML = "<h3>LIVE PROGRESS</h3>" + body +
      '<details class="decision-extra"><summary>Last result</summary>' +
      "<p class='muted'>last frame " +
      esc(p && p.last_frame != null ? p.last_frame : "null") +
      " · errors " + esc(p && p.errors != null ? p.errors : "null") +
      " · tiles " + esc(p && p.tiles_ok != null ? p.tiles_ok : "null") +
      "</p></details>";
  }
  function refreshJob() {
    const now = Date.now();
    if (now - lastJobFetch < 10000) return;
    lastJobFetch = now;
    getJson("/api/operator/job").then((job) => {
      if (job) { jobState = job; paintProgress(); }
    });
  }
  function doPreview() {
    fetch(PREVIEW, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "propose", options: optionsFromForm() }),
    }).then((r) => {
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    }).then((record) => {
      previewRecord = record; renderPreview(record);
    }).catch((err) => {
      previewRecord = null;
      $("run-preview").innerHTML = "<h3>PREVIEW</h3><p class='muted'>preview refused: " +
        esc(err.message) + "</p>";
    });
  }
  function doExecute() {
    if (!previewRecord || !previewRecord.preview_sha256) {
      $("run-rows").innerHTML = '<p class="muted">preview required before run — no run was sent.</p>';
      return;
    }
    fetch(EXECUTE, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ preview: previewRecord, confirm: true }),
    }).then((r) => {
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    }).then((record) => {
      renderRows(record);
      $("run-preview").innerHTML += "<p>execution " + esc(record.result || "null") +
        " · preview sha256 " + esc(previewRecord.preview_sha256) + "</p>";
    }).catch((err) => {
      $("run-rows").innerHTML = "<p class='muted'>run refused: " + esc(err.message) + "</p>";
    });
  }

  $("tab-run").addEventListener("click", () => activate("run"));
  $("tab-gold").addEventListener("click", () => activate("gold"));
  activate("run");
  window.DashAnnotationGold.mount();

  getJson(SETTINGS).then(renderSettings);
  getJson(PROGRESS).then((p) => { if (p) { progress = p; paintProgress(); } });
  getJson("/api/operator/job").then((job) => { if (job) { jobState = job; paintProgress(); } });
  onSnapshot((s) => {
    if (s && s.progress) { progress = s.progress; paintProgress(); }
    refreshJob();
  });
  getJson(EVENTS + "?tail=12").then((events) => {
    $("run-audit").innerHTML = "<h3>AUDIT TAIL</h3><table class='data'><tbody>" +
      (Array.isArray(events) ? events.slice(-8) : []).map((e) =>
        "<tr><td>" + esc(e.ts) + "</td><td>" + esc(e.action) + "</td><td>" +
        esc(e.result || "") + "</td></tr>").join("") + "</tbody></table>";
  });
  paintProgress();
})();
