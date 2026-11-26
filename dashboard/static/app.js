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
    `<div class="bar-track" role="progressbar" aria-label="frame progress" ` +
    `aria-valuenow="${escapeHtml(p.done)}" aria-valuemin="0" ` +
    `aria-valuemax="${escapeHtml(p.planned)}" ` +
    `aria-valuetext="${escapeHtml(p.done)} of ${escapeHtml(p.planned)} frames">` +
    `<div class="bar-fill" style="width:${escapeHtml(pct)}%"></div></div>` +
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
    return `<div class="gpu-tile ${cls}"><div class="g-n">GPU ${escapeHtml(card.index)} · ${label}</div>` +
           `<div class="g-mib">${card.mib == null ? "?" : escapeHtml(card.mib)} MiB</div></div>`;
  }).join("");
  const age = g.age_s == null ? "age unknown" : `${escapeHtml(g.age_s)}s old`;
  document.getElementById("gpus").innerHTML = tiles +
    `<p class="muted snapshot-age">GPU snapshot ${age} — ` +
    `Refresh GPU makes one SSH connection; nothing polls automatically.</p>`;
}

function renderCharts(c) {
  if (!c) return;
  const el = document.getElementById("charts");
  const dials = c.dials || [];
  const tiles = c.multiples || [];
  if (!dials.length || !tiles.length) {
    el.innerHTML = `<p class="muted">No curve data — committed curve.csv not available</p>`;
    return;
  }
  const source = dials[0].source || "committed curve.csv";
  const metrics = [...new Set(dials.map((d) => d.metric))];
  const decision = {
    false_accept: {y: 0.01, label: "FA 1% ceiling"},
    false_reject: {y: 0.10, label: "FR 10% ceiling"},
    touches: {y: 0.30, label: "touch 30% PASS · 30-50% MARGINAL"},
  };
  const svgFor = (d) => {
    if (!d.points || !d.points.length) return `<p class="muted">no points</p>`;
    const xs = d.points.map((p) => p.threshold);
    const lo = Math.min(...xs), hi = Math.max(...xs), span = hi - lo || 1;
    const px = (t) => ((t - lo) / span * 200).toFixed(1);
    const py = (r) => (60 - r * 60).toFixed(1);
    const pts = d.points.map((p) => `${px(p.threshold)},${py(p.rate)}`).join(" ");
    const band = (d.band && d.band[3]) || "";
    const bar = decision[d.metric];
    const dots = d.points.map((p, i) => {
      const iv = (d.intervals || [])[i] || {};
      const tip = `threshold ${p.threshold} · rate ${(p.rate * 100).toFixed(2)}%` +
        (iv.lo == null ? "" : ` · Wilson 95% ${iv.lo}-${iv.hi}`);
      return `<circle class="chart-dot" cx="${px(p.threshold)}" cy="${py(p.rate)}" r="1.7">` +
        `<title>${escapeHtml(tip)}</title></circle>`;
    }).join("");
    return `<svg viewBox="${escapeHtml(d.viewBox || "0 0 200 60")}" ` +
      `role="img" aria-label="${escapeHtml(d.title)} Wilson 95% band">` +
      `<line class="chart-grid" x1="0" y1="0" x2="200" y2="0"></line>` +
      `<line class="chart-grid" x1="0" y1="30" x2="200" y2="30"></line>` +
      `<line class="chart-grid" x1="0" y1="60" x2="200" y2="60"></line>` +
      `<text class="chart-axis" x="2" y="6">100%</text>` +
      `<text class="chart-axis" x="2" y="36">50%</text>` +
      `<text class="chart-axis" x="2" y="58">0%</text>` +
      (band ? `<polygon points="${escapeHtml(band)}" fill="rgba(76,201,240,.22)"></polygon>` : "") +
      (bar ? `<line class="ref" x1="0" y1="${escapeHtml(py(bar.y))}" ` +
        `x2="200" y2="${escapeHtml(py(bar.y))}"></line>` +
        `<text class="chart-ref-label" x="198" ` +
        `y="${Math.max(7, Math.min(55, +py(bar.y) - 2))}" ` +
        `text-anchor="end">${escapeHtml(bar.label)}</text>` : "") +
      `<polyline points="${escapeHtml(pts)}" fill="none" stroke="var(--accent)" stroke-width="1.5"></polyline>` +
      dots + `</svg>`;
  };
  const options = ["all", ...metrics].map((m) =>
    `<option value="${escapeHtml(m)}">${escapeHtml(m === "all" ? "all metrics" : m)}</option>`).join("");
  const card = (t) => {
    const d = dials.find((x) => `${x.title} | ${x.source}` === t.title);
    if (!d) return "";
    const short = t.title.split(" | ")[0];
    const range = d.points.length
      ? `${d.points[0].threshold} to ${d.points[d.points.length - 1].threshold} · ${d.points.length} points`
      : "no points";
    return `<div class="chart-tile" data-metric="${escapeHtml(d.metric)}" tabindex="0" ` +
      `aria-label="${escapeHtml(short)}"><h5>${escapeHtml(short)}</h5>` +
      svgFor(d) + `<p class="muted">threshold ${escapeHtml(range)}</p></div>`;
  };
  el.innerHTML =
    `<p class="muted">Committed curve.csv · Wilson 95% band (shaded) · source: ` +
    `<code>${escapeHtml(source)}</code></p>` +
    `<div class="filterbar"><label class="muted">metric ` +
    `<select id="chart-metric">${options}</select></label></div>` +
    `<p class="muted" id="chart-detail">Select a tile for exact values; hover a point for its Wilson interval.</p>` +
    `<div class="chart-tiles">${tiles.map(card).join("") || `<p class="muted">No curve data</p>`}</div>`;
  const detail = (tile) => {
    const heading = tile.querySelector("h5");
    const d = heading && dials.find((x) => heading.textContent === x.title);
    if (!d) return;
    el.querySelectorAll(".chart-tile").forEach((n) => n.classList.remove("is-selected"));
    tile.classList.add("is-selected");
    const rows = d.points.map((p, i) => {
      const iv = (d.intervals || [])[i] || {};
      return `t=${p.threshold} rate=${(p.rate * 100).toFixed(2)}%` +
        (iv.lo == null ? "" : ` Wilson ${iv.lo}-${iv.hi}`);
    }).join(" · ");
    document.getElementById("chart-detail").textContent = `${d.title}: ${rows}`;
  };
  el.querySelectorAll(".chart-tile").forEach((tile) => {
    tile.addEventListener("click", () => detail(tile));
    tile.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); detail(tile); }
    });
  });
  document.getElementById("chart-metric").addEventListener("change", (e) => {
    const chosen = e.target.value;
    el.querySelectorAll(".chart-tile").forEach((tile) => {
      tile.hidden = chosen !== "all" && tile.dataset.metric !== chosen;
    });
  });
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
  const harnessRunning = !!(c && c.progress && c.progress.status === "running");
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
  const buttons = actions.map((a) => {
    const blocked = harnessRunning && (a === "launch_gpu" || a === "release_gpu");
    return `<button data-action="${a}"${blocked ? " disabled" : ""}>${a} (preview)</button>`;
  }).join("");
  el.innerHTML = `<div class="filterbar">${select("stage-select", "stage", stages)}` +
    `${select("class-select", "class", classes)}${select("gate-select", "gate", gates)}</div>` +
    buttons +
    `<p class="muted" id="preview-box">Stage is display-only context; tasks continue by frame.</p>` +
    `<p class="muted" id="gpu-owner-note"${harnessRunning ? "" : " hidden"}>` +
    `GPU actions disabled — harness running</p>` +
    `<p class="muted">Audit trail: /api/events. Gates display the owner's answers.txt path only.</p>`;
  const modal = document.getElementById("confirm-modal");
  let pending = null;
  let opener = null;
  // One close path for Confirm, Cancel and Escape so focus is always restored.
  const closeModal = () => {
    modal.hidden = true;
    pending = null;
    if (opener && typeof opener.focus === "function") opener.focus();
    opener = null;
  };
  // Dedupe modal listeners if renderControl is ever called again.
  if (modal._controlKeydown) modal.removeEventListener("keydown", modal._controlKeydown);
  modal._controlKeydown = (event) => {
    if (modal.hidden) return;
    if (event.key === "Escape") {
      event.preventDefault();
      closeModal();
      return;
    }
    if (event.key === "Tab") {
      const focusables = Array.from(modal.querySelectorAll("button:not([disabled])"));
      if (!focusables.length) return;
      const first = focusables[0], last = focusables[focusables.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault(); last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault(); first.focus();
      }
    }
  };
  modal.addEventListener("keydown", modal._controlKeydown);
  if (modal._controlClicks) {
    modal._controlClicks.forEach(({button, handler}) =>
      button.removeEventListener("click", handler));
  }
  modal._controlClicks = [];
  modal.querySelectorAll("button[data-act]").forEach((b) => {
    const handler = async () => {
      try {
        if (b.dataset.act === "confirm" && pending) {
          const r = await fetch("/api/actions/execute", {method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({preview: pending, confirm: true})});
          document.getElementById("preview-box").textContent += ` | result: ${r.status}`;
        }
      } catch (err) {
        document.getElementById("preview-box").textContent +=
          ` | execute failed: ${err && err.message ? err.message : err}`;
      } finally {
        closeModal();
      }
    };
    b.addEventListener("click", handler);
    modal._controlClicks.push({button: b, handler});
  });
  el.querySelectorAll("button[data-action]").forEach((b) => b.addEventListener("click", async () => {
    try {
      const options = {stage: document.getElementById("stage-select").value,
                       class: document.getElementById("class-select").value,
                       gate: document.getElementById("gate-select").value};
      const r = await fetch("/api/actions/preview", {method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({action: b.dataset.action, options})});
      const p = await r.json().catch(() => null);
      if (!r.ok || !p || typeof p !== "object") {
        document.getElementById("preview-box").textContent =
          `preview failed: ${(p && p.detail) || r.status}`;
        return;
      }
      pending = p;
      document.getElementById("preview-box").textContent =
        `${p.action}: ${(p.argv || ["(no command - display only)"]).join(" ")} | ` +
        `${p.preview_sha256}` + (p.answer_file ? ` | answer file: ${p.answer_file}` : "");
      document.getElementById("confirm-detail").textContent =
        `${p.action}\ncommand: ${(p.argv || []).join(" ")}\n` +
        `checks: ${JSON.stringify(p.checks)}\n` +
        (p.answer_file ? `answer file (display only): ${p.answer_file}` : "");
      opener = document.activeElement;
      modal.hidden = false;
      modal.querySelector("button[data-act]").focus();
    } catch (err) {
      document.getElementById("preview-box").textContent =
        `preview failed: ${err && err.message ? err.message : err}`;
    }
  }));
}

function updateGpuActionState(c) {
  // Display-only sync: toggle attributes in place so pending preview/modal state survives.
  const running = !!(c && c.progress && c.progress.status === "running");
  for (const action of ["launch_gpu", "release_gpu"]) {
    const button = document.querySelector(`#control button[data-action="${action}"]`);
    if (button) button.disabled = running;
  }
  const note = document.getElementById("gpu-owner-note");
  if (note) note.hidden = !running;
}

function noChartData() {
  return `<p class="muted">no chart data recorded</p>`;
}

function chartEntries(entries) {
  // The adapter normalises to [{key, payload}]; anything else fails closed.
  return Array.isArray(entries) ? entries : [];
}

function chartValue(obj, names) {
  if (!obj || typeof obj !== "object") return null;
  for (const name of names) {
    const value = obj[name];
    if (typeof value === "number" && Number.isFinite(value)) return value;
  }
  return null;
}

function chartCounts(obj) {
  if (!obj || typeof obj !== "object") return null;
  const counts = {
    TP: chartValue(obj, ["TP", "tp"]), FP: chartValue(obj, ["FP", "fp"]),
    FN: chartValue(obj, ["FN", "fn"]), TN: chartValue(obj, ["TN", "tn"]),
  };
  return Object.values(counts).every((v) => v != null) ? counts : null;
}

function specTiles(tiles) {
  return tiles.length ? `<div class="spec-tiles">${tiles.join("")}</div>` : noChartData();
}

function barRow(label, value, width, unit, cssClass) {
  return `<div class="bar-row"><span class="muted">${escapeHtml(label)}</span>` +
    `<div class="bar-track-sm"><div class="bar-fill-sm ${escapeHtml(cssClass)}" ` +
    `style="width:${escapeHtml(width.toFixed(1))}%"></div></div>` +
    `<span class="bar-value">${escapeHtml(value.toFixed(2))} ${escapeHtml(unit)}</span></div>`;
}

function prCurveSection(entries) {
  const tiles = [];
  for (const entry of chartEntries(entries)) {
    if (!entry || typeof entry !== "object") continue;
    const payload = entry.payload;
    const raw = (payload && Array.isArray(payload.points)) ? payload.points : [];
    const pts = raw.map((p) => Array.isArray(p)
      ? {recall: p[0], precision: p[1]}
      : {recall: p && p.recall, precision: p && p.precision})
      .filter((p) => typeof p.recall === "number" && Number.isFinite(p.recall)
                && typeof p.precision === "number" && Number.isFinite(p.precision));
    if (!pts.length) continue;
    const px = (v) => (Math.max(0, Math.min(200, v * 200))).toFixed(1);
    const py = (v) => (Math.max(0, Math.min(60, 60 - v * 60))).toFixed(1);
    const points = pts.map((p) => `${px(p.recall)},${py(p.precision)}`).join(" ");
    tiles.push(`<div class="spec-tile"><h5>${escapeHtml(entry.key)}</h5>` +
      `<svg viewBox="0 0 200 60" role="img" ` +
      `aria-label="${escapeHtml("PR curve " + entry.key)}">` +
      `<line class="chart-grid" x1="0" y1="0" x2="200" y2="0"></line>` +
      `<line class="chart-grid" x1="0" y1="30" x2="200" y2="30"></line>` +
      `<line class="chart-grid" x1="0" y1="60" x2="200" y2="60"></line>` +
      `<text class="chart-axis" x="2" y="6">precision 1.0</text>` +
      `<text class="chart-axis" x="2" y="36">0.5</text>` +
      `<text class="chart-axis" x="2" y="58">0.0</text>` +
      `<polyline class="chart-line" points="${escapeHtml(points)}"></polyline></svg>` +
      `<p class="muted">recall 0 → 1 · precision ↑ · ${escapeHtml(pts.length)} points</p></div>`);
  }
  return specTiles(tiles);
}

function confusionGrid(counts, label) {
  if (!counts) return "";
  const cell = (name, meaning) =>
    `<div class="cm-cell"><b>${escapeHtml(counts[name])}</b>` +
    `<span>${escapeHtml(name)} — ${escapeHtml(meaning)}</span></div>`;
  return `<div class="spec-tile"><h5>${escapeHtml(label)}</h5>` +
    `<div class="cm-grid">` +
    cell("TP", "true positive") + cell("FP", "false positive") +
    cell("FN", "false negative") + cell("TN", "true negative") +
    `</div></div>`;
}

function confusionSection(entries) {
  const tiles = [];
  for (const entry of chartEntries(entries)) {
    if (!entry || typeof entry !== "object") continue;
    const payload = entry.payload;
    const pooled = confusionGrid(chartCounts(payload && payload.pooled),
      `${entry.key} · pooled`);
    if (pooled) tiles.push(pooled);
    const perSite = payload && payload.per_site;
    if (perSite && !Array.isArray(perSite) && typeof perSite === "object") {
      for (const [site, counts] of Object.entries(perSite)) {
        const grid = confusionGrid(chartCounts(counts),
          `${entry.key} · per-site · ${site}`);
        if (grid) tiles.push(grid);
      }
    } else if (Array.isArray(perSite)) {
      for (const row of perSite) {
        if (!row || typeof row !== "object") continue;
        const site = row.site == null ? "site ?" : row.site;
        const grid = confusionGrid(chartCounts(row),
          `${entry.key} · per-site · ${site}`);
        if (grid) tiles.push(grid);
      }
    }
  }
  return specTiles(tiles);
}

function latencySection(entries) {
  const tiles = [];
  for (const entry of chartEntries(entries)) {
    if (!entry || typeof entry !== "object") continue;
    const payload = entry.payload;
    const p50 = chartValue(payload, ["p50", "p50_ms", "latency_p50_ms"]);
    const p90 = chartValue(payload, ["p90", "p90_ms", "latency_p90_ms"]);
    const p99 = chartValue(payload, ["p99", "p99_ms", "latency_p99_ms"]);
    if ([p50, p90, p99].some((v) => v == null)) continue;
    const scale = Math.max(p50, p90, p99) || 1;
    tiles.push(`<div class="spec-tile"><h5>${escapeHtml(entry.key)}</h5>` +
      `<div class="bar-grid">` +
      barRow("p50", p50, p50 / scale * 100, "ms", "") +
      barRow("p90", p90, p90 / scale * 100, "ms", "") +
      barRow("p99", p99, p99 / scale * 100, "ms", "") +
      `</div></div>`);
  }
  return specTiles(tiles);
}

function vramSection(entries) {
  const tiles = [];
  for (const entry of chartEntries(entries)) {
    if (!entry || typeof entry !== "object") continue;
    const payload = entry.payload;
    const alloc = chartValue(payload,
      ["alloc", "peak_alloc_MiB", "peak_VRAM_alloc_MiB", "alloc_MiB"]);
    const reserved = chartValue(payload,
      ["reserved", "peak_reserved_MiB", "peak_VRAM_reserved_MiB", "reserved_MiB"]);
    if (alloc == null || reserved == null) continue;
    const scale = Math.max(alloc, reserved) || 1;
    tiles.push(`<div class="spec-tile"><h5>${escapeHtml(entry.key)}</h5>` +
      `<div class="bar-grid">` +
      barRow("alloc", alloc, alloc / scale * 100, "MiB", "alloc") +
      barRow("reserved", reserved, reserved / scale * 100, "MiB", "reserved") +
      `</div><p class="muted">peak vs reserved from the same run · ` +
      `reserved is allocator footprint, not the fit criterion.</p></div>`);
  }
  return specTiles(tiles);
}

function renderClassifier(c) {
  const el = document.getElementById("classifier");
  // A.2 supplies these labels; keep the fail-closed literals for a partial payload.
  const progressLabel = (c && c.progress_label) || "in-flight - not a scored result";
  const p = (c && c.progress) || null;
  const progressPanel = p ? `<h4>IN-FLIGHT ENGINE — ${escapeHtml(progressLabel)}</h4>` +
    `<p class="muted">${escapeHtml(p.label || progressLabel)} · status ${escapeHtml(p.status)} · ` +
    `run ${escapeHtml(p.run_id)} · ${escapeHtml(p.table)} / ${escapeHtml(p.current_model)} ` +
    `(${escapeHtml(p.adaptation)}) · seed ${escapeHtml(p.current_seed)} ` +
    `${escapeHtml(p.seeds_completed)}/${escapeHtml(p.seeds_total)} · ` +
    `${escapeHtml(p.stage)} epoch ${escapeHtml(p.current_epoch)}/${escapeHtml(p.epochs_total)} · ` +
    `ETA ${escapeHtml(p.eta)} · checkpoint ${escapeHtml(p.checkpoint_sha256)}</p>` +
    `<p class="muted">${escapeHtml(p.label || progressLabel)}: ${escapeHtml(JSON.stringify(p.current_metrics || {}))} ` +
    `· errors ${escapeHtml(JSON.stringify(p.errors || []))}</p>` : "";
  if (!c || c.status === "unavailable") {
    el.innerHTML = progressPanel +
      `<p class="muted">Model comparison — results not yet available</p>`; return;
  }
  const tone = c.status === "complete" ? "success" : (c.status === "running" ? "warning" : "error");
  const badge = `<span class="badge" data-tone="${tone}">${escapeHtml(c.status)}</span>`;
  const wording = c.wording || "for this grouped split";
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
  const fullMetrics = (agg) => (agg || []).map((a) =>
    `<h5>${escapeHtml(a.model)} · ${escapeHtml(a.table)} · ${escapeHtml(a.label)}</h5>` +
    `<p class="muted">seeds ${escapeHtml((a.seeds || []).join(", "))} · ` +
    `charts keyed ${escapeHtml((a.chart_keys || []).join(", "))}</p>` +
    `<table><tr><th>metric</th><th>for this grouped split (mean ± std, n=${escapeHtml(c.n_seeds)})</th>` +
    `<th>per-seed values</th></tr>` +
    (c.metric_columns || []).filter((name) => a.metrics[name]).map((name) => {
      const m = a.metrics[name];
      // Task 6 fix: threshold/seed/split_id carry values only, never a mean ± std.
      const grouped = (m.mean == null || m.std == null)
        ? "per-seed values (not averaged)"
        : `${escapeHtml(m.mean)} ± ${escapeHtml(m.std)}`;
      return `<tr><td>${escapeHtml(name)}</td><td>${grouped}</td>` +
        `<td>${escapeHtml((m.values || []).join(", "))}</td></tr>`;
    }).join("") + `</table>`).join("");
  // The baseline row is pinned first in BOTH scored tables; the sort is stable
  // and never touches the adapter's arrays or the separate in-flight rows.
  const pinBaseline = (rows) => [...rows].sort((a, b) =>
    (b.label === "current baseline" ? 1 : 0) - (a.label === "current baseline" ? 1 : 0));
  const table = (title, rows, agg) => {
    const ordered = pinBaseline(rows || []);
    return `<h4>${title}</h4>` + (ordered.length
      ? `<table><tr><th>model</th><th>label</th><th>seed</th><th>AP_delta_vs_baseline</th>` +
        `<th>AP estimator: ${escapeHtml(c.ap_estimator)}</th><th>provenance</th></tr>` +
        ordered.map((r) => `<tr><td>${escapeHtml(r.model)}</td><td>${escapeHtml(r.label)}</td>` +
          `<td>${escapeHtml(r.seed)}</td>` +
          `<td>${escapeHtml((r.metrics || {}).AP_delta_vs_baseline)}</td>` +
          `<td>${escapeHtml((r.metrics || {}).AP_PR_AUC)}</td><td>${prov(r)}</td></tr>`).join("") +
        `</table>` + fullMetrics(agg)
      : `<p class="muted">No scored rows</p>`);
  };
  // The legend is derived from the payload, never hardcoded to a known backbone.
  const legend = () => {
    const base = c && c.baseline;
    if (!base || !base.model) return `<p class="muted">baseline not recorded</p>`;
    const rows = [...(c.primary || []), ...(c.secondary || [])];
    const candidates = [...new Set(rows
      .filter((r) => r && r.label !== "current baseline" && r.model)
      .map((r) => r.model))];
    const suffix = candidates.length
      ? ` ${candidates.map((m) => escapeHtml(m)).join(", ")} = candidate.` : "";
    return `<p class="muted">${escapeHtml(base.model)} = ` +
      `${escapeHtml(base.label || "current baseline")}.${suffix}</p>`;
  };
  el.innerHTML = badge + `<p class="muted">${escapeHtml(c.message)} · ` +
    `split ${escapeHtml(c.split_id)} · ${escapeHtml(wording)}. ` +
    `ECE is diagnostic, not a ranking criterion. F1 ignores true negatives. ` +
    `ROC-AUC can look optimistic under skew. No p-values: n=${escapeHtml(c.n_seeds)}.</p>` +
    legend() +
    progressPanel +
    table("PRIMARY — frozen production recipe", c.primary || [], c.primary_aggregate || []) +
    table("SECONDARY — labelled ablations", c.secondary || [], c.secondary_aggregate || []) +
    `<h4>PR CURVES</h4>` + prCurveSection(c.pr_curves) +
    `<h4>CONFUSION MATRICES</h4>` + confusionSection(c.confusion_matrices) +
    `<h4>LATENCY</h4>` + latencySection(c.latency) +
    `<h4>PEAK VRAM — ALLOC vs RESERVED</h4>` + vramSection(c.vram) +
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
  let lastClassifier = classifierData ? JSON.stringify(classifierData) : null;
  let classifierRefreshInFlight = false;
  const es = new EventSource("/api/stream");
  es.onmessage = (event) => {
    try {
      const s = JSON.parse(event.data);
      renderStatus(s); renderGpu(s.gpu); renderProgress(s.progress);
    } catch (_) {}
    // The authoritative classifier state comes from /api/classifier, not the
    // SSE status frame. Re-render only on change; the 409 guard stays server-side.
    if (classifierRefreshInFlight) return;
    classifierRefreshInFlight = true;
    (async () => {
      try {
        const c = await getJson("/api/classifier");
        if (!c) return;
        const key = JSON.stringify(c);
        if (key === lastClassifier) return;
        lastClassifier = key;
        renderClassifier(c);
        updateGpuActionState(c);
      } catch (_) {
        // A failed classifier fetch must never break the SSE stream.
      } finally {
        classifierRefreshInFlight = false;
      }
    })();
  };
}
boot();
