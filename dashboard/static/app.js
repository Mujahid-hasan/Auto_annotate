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

function escapeHtml(v) {
  return String(v == null ? "-" : v).replace(/[&<>"']/g, (c) => (
    {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
}

function metric(k, val, cls) {
  return `<div class="metric ${cls || ""}"><div class="k">${escapeHtml(k)}</div>` +
         `<div class="val">${escapeHtml(val)}</div></div>`;
}

function renderProgress(p) {
  if (!p) return;
  const el = document.getElementById("progress");
  const pct = p.planned ? Math.min(100, (p.done / p.planned) * 100) : 0;
  el.innerHTML =
    `<div class="bar-track" role="progressbar" aria-valuenow="${p.done}" ` +
    `aria-valuemin="0" aria-valuemax="${p.planned}"><div class="bar-fill" ` +
    `style="width:${pct}%"></div></div>` +
    `<div class="metric-grid">` +
    metric("frames", `${p.done}/${p.planned}`) +
    metric("tokens", p.tokens) +
    metric("tok/s", p.tokens_per_s == null ? "-" : p.tokens_per_s) +
    metric("ETA", p.eta_s == null ? "-" : `${p.eta_s}s`) +
    metric("latency p50", p.latency_p50 == null ? "-" : `${p.latency_p50}s`) +
    metric("latency p95", p.latency_p95 == null ? "-" : `${p.latency_p95}s`) +
    metric("latency max", p.latency_max == null ? "-" : `${p.latency_max}s`) +
    metric("errors", p.errors) + metric("quarantine", p.quarantine) +
    metric("tiles", `${p.tiles_ok}/${p.tiles_expected}` +
      (p.tiles_balanced ? " OK" : " CHECK")) +
    metric("stall", p.stalled ? "STALLED" : "clear", p.stalled ? "stall" : "") +
    `</div><p class="muted">source: ${escapeHtml(p.source)} · ${escapeHtml(p.rate_basis)}` +
    ` · last write ${escapeHtml(p.last_write)} · last frame ${escapeHtml(p.last_frame)}</p>`;
}

function renderGpu(g) {
  if (!g) return;
  const tiles = (g.gpus || []).map((card) => {
    const cls = card.forbidden ? "forbidden" : (card.ours ? "ours" : "");
    const label = card.forbidden ? "other user - NEVER touched" :
                  (card.ours ? "ours - allowed" : "not ours");
    return `<div class="gpu-tile ${cls}"><div class="g-n">GPU ${card.index} · ${label}</div>` +
           `<div class="g-mib">${card.mib == null ? "?" : card.mib} MiB</div></div>`;
  }).join("");
  document.getElementById("gpus").innerHTML = tiles +
    `<p class="muted snapshot-age">GPU snapshot ${escapeHtml(g.age_s)}s old — ` +
    `Refresh GPU makes one SSH connection; nothing polls automatically.</p>`;
}

function renderCharts(c) {
  if (!c) return;
  const svgFor = (d) => {
    const xs = d.points.map((p) => p.threshold);
    const lo = Math.min(...xs), hi = Math.max(...xs), span = hi - lo || 1;
    const pts = d.points.map((p) =>
      `${((p.threshold - lo) / span * 200).toFixed(1)},${(60 - p.rate * 60).toFixed(1)}`).join(" ");
    const band = (d.band && d.band[3]) || "";
    const ref = d.metric === "false_accept" ? 60 - 0.01 * 60 :
                (d.metric === "touches" ? 60 - 0.30 * 60 : null);
    return `<svg viewBox="${d.viewBox}" role="img" aria-label="${escapeHtml(d.title)}">` +
      (band ? `<polygon points="${band}" fill="rgba(76,201,240,.18)"></polygon>` : "") +
      (ref == null ? "" : `<line class="ref" x1="0" y1="${ref}" x2="200" y2="${ref}"></line>`) +
      `<polyline points="${pts}" fill="none" stroke="var(--accent)" stroke-width="1.5"></polyline>` +
      `</svg>`;
  };
  const tiles = (c.multiples || []).map((t) =>
    `<div class="chart-tile"><h5>${escapeHtml(t.title)}</h5>` + (() => {
      const d = (c.dials || []).find((x) => `${x.title} | ${x.source}` === t.title);
      return d ? svgFor(d) : `<p class="muted">no points</p>`;
    })() + `</div>`).join("");
  document.getElementById("charts").innerHTML =
    `<p class="muted">Committed curve.csv · Wilson 95% bands · dashed line = project decision bar</p>` +
    `<div class="chart-tiles">${tiles || `<p class="muted">No curve data</p>`}</div>`;
}

function renderLogs(data) {
  if (!data) return;
  const el = document.getElementById("logs");
  el.innerHTML = `<div class="filterbar"><input id="log-filter" placeholder="crop / image / detail">` +
    `<select id="log-severity"><option value="">all severities</option>` +
    `<option>info</option><option>warning</option><option>error</option></select></div>` +
    `<div id="log-rows"></div><h4>RUN HISTORY — artifact paths and hashes</h4>` +
    `<table><tr><th>artifact</th><th>rows</th><th>sha256</th><th>last ts</th></tr>` +
    (data.history || []).map((h) => `<tr><td>${escapeHtml(h.path)}</td><td>${h.rows}</td>` +
      `<td>${escapeHtml(h.sha256)}</td><td>${escapeHtml(h.last_ts)}</td></tr>`).join("") +
    `</table>`;
  const paint = () => {
    const q = (document.getElementById("log-filter").value || "").toLowerCase();
    const sev = document.getElementById("log-severity").value;
    const rows = (data.logs || []).filter((r) =>
      (!sev || r.severity === sev) && (!q ||
        `${r.crop} ${r.arm} ${r.verdict} ${r.detail}`.toLowerCase().includes(q)));
    document.getElementById("log-rows").innerHTML =
      `<table><tr><th>ts</th><th>source</th><th>crop</th><th>arm</th><th>verdict</th>` +
      `<th>severity</th><th>detail</th></tr>` + rows.map((r) =>
        `<tr><td>${escapeHtml(r.ts)}</td><td>${escapeHtml(r.source)}</td>` +
        `<td>${escapeHtml(r.crop)}</td><td>${escapeHtml(r.arm)}</td>` +
        `<td>${escapeHtml(r.verdict)}</td><td>${escapeHtml(r.severity)}</td>` +
        `<td>${escapeHtml(r.detail)}</td></tr>`).join("") + `</table>`;
  };
  document.getElementById("log-filter").addEventListener("input", paint);
  document.getElementById("log-severity").addEventListener("change", paint);
  paint();
}

function renderControl(c) {
  const el = document.getElementById("control");
  const actions = ["launch_gpu", "release_gpu", "gpu_status", "start_annotate",
                   "stop_annotate", "cancel", "resume_last_frame", "open_gate"];
  const stages = ["propose", "verify", "score"];
  const classes = ["concrete_mixer_truck", "telehandler"];
  const gates = ["01-design-screening", "02-definition", "03-server-go",
                 "03b-discovery-go", "03c-discovery-decision", "04-round-1",
                 "05-round-2", "06-sealed-go", "07-verdict"];
  const select = (id, label, values) =>
    `<label class="muted">${escapeHtml(label)} <select id="${id}">` +
    values.map((v) => `<option>${escapeHtml(v)}</option>`).join("") + `</select></label>`;
  el.innerHTML = `<div class="filterbar">${select("stage-select", "stage", stages)}` +
    `${select("class-select", "class", classes)}${select("gate-select", "gate", gates)}</div>` +
    actions.map((a) => `<button data-action="${a}">${a} (preview)</button>`).join("") +
    `<p class="muted" id="preview-box">Stage is display-only context; tasks continue by frame.</p>` +
    `<p class="muted">Audit trail: /api/events. Gates display the owner's answers.txt path only.</p>`;
  const modal = document.getElementById("confirm-modal");
  let pending = null;
  el.querySelectorAll("button[data-action]").forEach((b) => b.addEventListener("click", async () => {
    const options = {stage: document.getElementById("stage-select").value,
                     class: document.getElementById("class-select").value,
                     gate: document.getElementById("gate-select").value};
    const r = await fetch("/api/actions/preview", {method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({action: b.dataset.action, options})});
    const p = await r.json();
    pending = p;
    document.getElementById("preview-box").textContent =
      `${p.action}: ${(p.argv || ["(no command - display only)"]).join(" ")} | ` +
      `${p.preview_sha256}` + (p.answer_file ? ` | answer file: ${p.answer_file}` : "");
    document.getElementById("confirm-detail").textContent =
      `${p.action}\ncommand: ${(p.argv || []).join(" ")}\n` +
      `checks: ${JSON.stringify(p.checks)}\n` +
      (p.answer_file ? `answer file (display only): ${p.answer_file}` : "");
    modal.hidden = false;
  }));
  modal.querySelectorAll("button[data-act]").forEach((b) => b.addEventListener("click", async () => {
    if (b.dataset.act === "confirm" && pending) {
      const r = await fetch("/api/actions/execute", {method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({preview: pending, confirm: true})});
      document.getElementById("preview-box").textContent += ` | result: ${r.status}`;
    }
    pending = null;
    modal.hidden = true;
  }));
}

function renderClassifier(c) {
  const el = document.getElementById("classifier");
  if (!c || c.status === "unavailable") {
    el.innerHTML = `<p class="muted">Model comparison — results not yet available</p>`;
    return;
  }
  const tone = c.status === "complete" ? "success" : (c.status === "running" ? "warning" : "error");
  const prov = (r) => {
    const p = r.provenance_view || {};
    const libs = p.library_versions && typeof p.library_versions === "object"
      ? Object.entries(p.library_versions).map(([k, v]) => `${k}=${v}`).join(" ") : p.library_versions;
    return `<details class="prov"><summary>provenance</summary>` +
      `<div>checkpoint hash: <code>${escapeHtml(p.checkpoint_sha256 || "not recorded")}</code></div>` +
      `<div>library versions: <code>${escapeHtml(libs || "not recorded")}</code></div>` +
      `<div>split id: <code>${escapeHtml(p.split_id || "not recorded")}</code></div>` +
      `<div>source path: <code>${escapeHtml(p.source_path || "not recorded")}</code></div>` +
      `<div>source sha256: <code>${escapeHtml(p.source_sha256 || "not recorded")}</code></div></details>`;
  };
  const table = (title, rows) => `<h4>${title}</h4>` + (rows.length
    ? `<table><tr><th>model</th><th>label</th><th>seed</th><th>status</th><th>provenance</th></tr>` +
      rows.map((r) => `<tr><td>${escapeHtml(r.model)}</td><td>${escapeHtml(r.label)}</td>` +
        `<td>${escapeHtml(r.seed)}</td><td>${r.in_flight ? "in flight" : "scored"}</td>` +
        `<td>${prov(r)}</td></tr>`).join("") + `</table>`
    : `<p class="muted">No scored rows</p>`);
  el.innerHTML =
    `<p><span class="badge" data-tone="${tone}">${escapeHtml(c.status)}</span> ` +
    `<span class="muted">${escapeHtml(c.message)} · split ${escapeHtml(c.split_id)}</span></p>` +
    table("Primary results - frozen production recipe", c.primary || []) +
    table("Secondary results - labelled ablations", c.secondary || []) +
    `<p class="muted">ResNet-18 = current baseline. ResNet-50 = candidate. ` +
    `ECE and Brier are diagnostics, not ranking criteria.</p>` +
    `<h4>In flight - not yet scored</h4>` +
    `<table>${(c.in_flight || []).map((r) => `<tr><td>${escapeHtml(r.model)}</td>` +
      `<td>in flight - not yet scored</td><td>${prov(r)}</td></tr>`).join("")}</table>` +
    `<p class="muted">source: ${escapeHtml(c.source_path)} · sha256 ${escapeHtml(c.source_sha256)}</p>`;
}

async function boot() {
  const [state, classifierData, metrics, progressData, chartData, logData] = await Promise.all([
    getJson("/api/state"), getJson("/api/classifier"), getJson("/api/metrics"),
    getJson("/api/progress"), getJson("/api/charts"), getJson("/api/logs")
  ]);
  if (state) renderStatus(state);
  renderGpu(state && state.gpu);
  renderClassifier(classifierData);
  renderControl(classifierData);
  document.getElementById("kpis").innerHTML =
    Object.entries(metrics || {}).map(([k, rows]) =>
      `<div class="kpi"><div class="muted">${escapeHtml(k)}</div>` +
      `<div class="v">${escapeHtml(rows.length)} metric points</div></div>`).join("");
  renderProgress(progressData);
  renderCharts(chartData);
  renderLogs(logData);
  const es = new EventSource("/api/stream");
  es.onmessage = (event) => {
    try {
      const s = JSON.parse(event.data);
      renderStatus(s); renderGpu(s.gpu); renderProgress(s.progress);
    } catch (_) {}
  };
}
boot();
