const fmt = (v) => v == null ? "-" : String(v);

async function getJson(path) {
  const r = await fetch(path);
  return r.ok ? r.json() : null;
}

function renderStatus(s) {
  const pills = [
    `vLLM :9013 ${s.server.healthy ? "UP" : "DOWN"}`,
    `runner lock: ${s.lock.state}`,
    ...Object.entries(s.tasks).map(([k, v]) => `${k}: ${v.state}`),
    `GPU 0,5: other user - LOCKED`,
    "SSE live",
  ];
  document.getElementById("statusbar").innerHTML =
    pills.map(p => `<span class="pill">${p}</span>`).join("");
}

function renderClassifier(c) {
  const el = document.getElementById("classifier");
  if (!c || c.status === "unavailable") {
    el.innerHTML = `<p class="muted">Model comparison — results not yet available</p>`;
    return;
  }
  const table = (title, rows) => `<h4>${title}</h4>` + (rows.length
    ? `<table><tr><th>model</th><th>label</th><th>seed</th><th>status</th></tr>` +
      rows.map(r => `<tr><td>${fmt(r.model)}</td><td>${fmt(r.label)}</td>` +
        `<td>${fmt(r.seed)}</td><td>${r.in_flight ? "in flight" : "scored"}</td></tr>`).join("") +
      `</table>`
    : `<p class="muted">No scored rows</p>`);
  el.innerHTML =
    `<p><span class="badge">${fmt(c.status)}</span> <span class="muted">${fmt(c.message)}</span></p>` +
    table("Primary results - frozen production recipe", c.primary || []) +
    table("Secondary results - labelled ablations", c.secondary || []) +
    `<p class="muted">ResNet-18 = current baseline. ResNet-50 = candidate.</p>` +
    `<p class="muted">In flight - not yet scored:</p>` +
    `<table>${(c.in_flight || []).map(r => `<tr><td>${fmt(r.model)}</td>` +
      `<td>in flight - not yet scored</td></tr>`).join("")}</table>`;
}

function renderControl() {
  const el = document.getElementById("control");
  const actions = ["launch_gpu", "release_gpu", "gpu_status", "start_annotate", "stop_annotate"];
  el.innerHTML = actions.map(a =>
    `<button data-action="${a}">${a} (preview)</button>`).join("") +
    `<p class="muted" id="preview-box"></p>`;
  el.querySelectorAll("button").forEach(b => b.addEventListener("click", async () => {
    const p = await (await fetch("/api/actions/preview", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({action: b.dataset.action})
    })).json();
    document.getElementById("preview-box").textContent =
      `${p.action}: ${p.argv.join(" ")} | ${p.preview_sha256}`;
    if (confirm("Execute " + p.action + "? " + p.argv.join(" "))) {
      await fetch("/api/actions/execute", {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({preview: p, confirm: true})
      });
    }
  }));
}

async function boot() {
  const [state, classifierData, metrics] = await Promise.all([
    getJson("/api/state"), getJson("/api/classifier"), getJson("/api/metrics")
  ]);
  if (state) renderStatus(state);
  renderClassifier(classifierData);
  renderControl();
  document.getElementById("kpis").innerHTML =
    Object.entries(metrics || {}).map(([k, rows]) =>
      `<div class="kpi"><div class="muted">${k}</div>` +
      `<div class="v">${rows.length} metric points</div></div>`).join("");
  document.getElementById("progress").innerHTML =
    `<p class="muted">Frames, tokens and latency stream from /api/stream</p>`;
  document.getElementById("charts").innerHTML =
    `<p class="muted">Dial curve and Wilson band from committed curve.csv</p>`;
  document.getElementById("logs").innerHTML =
    `<p class="muted">Audit trail at /api/events</p>`;
  const es = new EventSource("/api/stream");
  es.onmessage = (event) => { try { renderStatus(JSON.parse(event.data)); } catch (_) {} };
}
boot();
