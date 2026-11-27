// dashboard/static/js/pages/inference.js — C1 two-tab ad-hoc inference.
(function () {
  "use strict";
  const { escapeHtml: esc, chip, getJson } = window.Dash;
  const el = document.getElementById("inference-panel");
  const SETTINGS_PATH = "/api/settings/inference";
  const EVENTS_PATH = "/api/events?tail=20";
  const PATHS = { crop: "/api/infer/crop", full: "/api/infer/full" };
  const FIELDS = {
    crop: ["image", "model", "classes", "prompt_mode", "score", "max_tokens"],
    full: ["image", "model", "classes", "box_rule", "discriminators", "save_crops", "max_tokens"]
  };
  const CHOICES = {
    prompt_mode: ["strict", "lenient"],
    box_rule: ["none", "whole"],
    discriminators: ["current", "sharpened"]
  };
  const LABELS = {
    image: "image (repo-relative path)", model: "model", classes: "classes",
    prompt_mode: "prompt mode", score: "detector score", max_tokens: "max tokens",
    box_rule: "box rule", discriminators: "discriminators",
    save_crops: "save per-box crops"
  };
  let settings = {};

  el.innerHTML =
    '<div class="annot-tabs" role="tablist">' +
    '<button type="button" role="tab" id="tab-crop" class="annot-tab" aria-selected="true" aria-controls="panel-crop">Crop</button>' +
    '<button type="button" role="tab" id="tab-full" class="annot-tab" aria-selected="false" aria-controls="panel-full">Full image</button>' +
    '</div>' +
    '<div id="panel-crop" role="tabpanel">' +
    '<div class="settings-results"><div class="settings"><h2>Crop settings</h2>' +
    '<div id="crop-fields" class="infer-fields"></div>' +
    '<button id="crop-run" type="button">Run crop inference</button></div>' +
    '<div class="results"><h2>Crop result</h2><div id="crop-state"></div>' +
    '<p>Prompt SHA-256: <code id="crop-hash">null</code></p>' +
    '<table class="data"><thead><tr><th>verdict</th><th>predicted</th><th>confidence</th>' +
    '<th>reason</th><th>status</th></tr></thead><tbody id="crop-rows"></tbody></table></div></div></div>' +
    '<div id="panel-full" role="tabpanel" hidden>' +
    '<div class="settings-results"><div class="settings"><h2>Full-image settings</h2>' +
    '<div id="full-fields" class="infer-fields"></div>' +
    '<button id="full-run" type="button">Run full-image inference</button></div>' +
    '<div class="results"><h2>Full-image result</h2><div id="full-state"></div>' +
    '<p>Prompt SHA-256: <code id="full-hash">null</code></p>' +
    '<table class="data"><thead><tr><th>bbox_2d</th><th>label</th><th>status</th><th>crop</th>' +
    '</tr></thead><tbody id="full-rows"></tbody></table></div></div></div>' +
    '<h2>History</h2><div id="infer-history"></div>';

  function state(target, word, kind, shape) {
    document.getElementById(target + "-state").innerHTML = chip(word, kind, shape);
  }

  function postJson(path, body) {
    return fetch(path, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    }).then((r) => r.json().then((value) => ({ ok: r.ok, body: value })))
      .catch(() => ({ ok: false, body: null }));
  }

  function cell(value) { return value == null ? "null" : esc(Array.isArray(value) ? JSON.stringify(value) : value); }

  function renderFields() {
    ["crop", "full"].forEach((target) => {
      document.getElementById(target + "-fields").innerHTML = FIELDS[target].map((key) => {
        const id = target + "-" + key;
        let control;
        if (key === "classes") {
          control = '<select id="' + id + '" multiple>' + (settings.classes || []).map((value) =>
            '<option value="' + esc(value) + '" selected>' + esc(value) + '</option>').join("") + '</select>';
        } else if (CHOICES[key]) {
          control = '<select id="' + id + '">' + CHOICES[key].map((value) =>
            '<option value="' + esc(value) + '"' +
            (value === settings[key] ? " selected" : "") + '>' + esc(value) + '</option>').join("") + '</select>';
        } else if (key === "save_crops") {
          control = '<input id="' + id + '" type="checkbox">';
        } else if (key === "score") {
          control = '<input id="' + id + '" type="number" step="0.1" min="0" max="1">';
        } else {
          control = '<input id="' + id + '" value="' +
            esc(settings[key] == null ? "" : settings[key]) + '">';
        }
        return '<label>' + esc(LABELS[key] || key) + control + '</label>';
      }).join("");
    });
  }

  function collect(target) {
    const values = {};
    FIELDS[target].forEach((key) => {
      const node = document.getElementById(target + "-" + key);
      if (!node) return;
      if (key === "classes") {
        values[key] = Array.from(node.selectedOptions).map((option) => option.value);
      } else if (key === "save_crops") {
        values[key] = node.checked;
      } else if (key === "score") {
        values[key] = node.value === "" ? null : Number(node.value);
      } else if (key === "max_tokens") {
        values[key] = Number(node.value || 0);
      } else {
        values[key] = node.value;
      }
    });
    return values;
  }

  function loadHistory() {
    getJson(EVENTS_PATH).then((rows) => {
      const mine = (rows || []).filter((row) => row.action === "infer");
      document.getElementById("infer-history").innerHTML =
        '<table class="data"><thead><tr><th>ts</th><th>target</th><th>status</th></tr></thead><tbody>' +
        mine.map((row) => '<tr><td>' + esc(row.ts) + '</td><td>' + esc(row.target || "infer") +
          '</td><td>' + esc(row.status || row.result || "not_measured") + '</td></tr>').join("") +
        '</tbody></table>';
    });
  }

  function run(target) {
    state(target, "IN-FLIGHT", "flight", "▲");
    postJson(PATHS[target], { options: collect(target), confirm: true }).then((result) => {
      const out = document.getElementById(target + "-rows");
      const hash = document.getElementById(target + "-hash");
      if (!result.ok || !result.body || result.body.status !== "ok") {
        state(target, "INFER FAILED", "down", "⊘");
        out.innerHTML = '<tr><td colspan="5">' + chip("INFER FAILED", "down", "⊘") + ' ' +
          esc((result.body && result.body.warning) || "inference failed") + '</td></tr>';
        return;
      }
      state(target, "INFER OK", "up", "●");
      const rows = result.body.rows || [];
      hash.textContent = rows.length && rows[0].prompt_sha256 ? rows[0].prompt_sha256 : "null";
      if (target === "crop") {
        out.innerHTML = rows.map((row) => {
          const word = row.validity == null ? "null" : String(row.validity).toUpperCase();
          const chipHtml = word === "GOOD"
            ? chip(word, "verdict", "✓")
            : chip(word, "verdict", "✕");
          return '<tr><td>' + chipHtml +
            '</td><td>' + cell(row.predicted_class) + '</td><td>' + cell(row.confidence) +
            '</td><td>' + cell(row.reason) + '</td><td>' + cell(row.status) + '</td></tr>';
        }).join("");
      } else {
        out.innerHTML = rows.map((row) => '<tr><td>' + cell(row.bbox_2d) + '</td><td>' +
          cell(row.label) + '</td><td>' + cell(row.status) + '</td><td>' +
          cell(row.crop_path) + '</td></tr>').join("");
      }
      loadHistory();
    });
  }

  function activate(next) {
    ["crop", "full"].forEach((name) => {
      document.getElementById("tab-" + name).setAttribute("aria-selected", String(name === next));
      document.getElementById("panel-" + name).hidden = name !== next;
    });
  }

  document.getElementById("tab-crop").addEventListener("click", () => activate("crop"));
  document.getElementById("tab-full").addEventListener("click", () => activate("full"));
  document.getElementById("crop-run").addEventListener("click", () => run("crop"));
  document.getElementById("full-run").addEventListener("click", () => run("full"));
  state("crop", "NO RUN", "verdict", "✕");
  state("full", "NO RUN", "verdict", "✕");
  getJson(SETTINGS_PATH).then((data) => { if (data) { settings = data; renderFields(); } });
  loadHistory();
})();
