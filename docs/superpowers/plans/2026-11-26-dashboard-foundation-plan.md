# Dashboard Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the shared Editorial Grid shell (measured light/dark tokens, grouped 01–10 navigation, details table, footer legend, one SSE) and the five read-only pages (Overview, Progress, Classifier Results, Classifier Analysis, Logs), with placeholder pages for the five workflows added by later plans.

**Architecture:** Static multi-page HTML under `dashboard/static/`, one shared `shell.js` that owns the single `/api/stream` `EventSource` and publishes snapshots to page modules via `Dash.onSnapshot(fn)`. Each page fetches only its own endpoints. `app.py` gains page-serving routes; every API contract and fail-closed behavior stays unchanged. This is Plan A of three: Plan B adds workflow settings/run controls, Plan C adds inference and export.

**Tech Stack:** Python 3 + FastAPI, static HTML/CSS/vanilla JS (no router, no Jinja2, no CDN), pytest, Playwright browser check against `127.0.0.1:8123`.

---

## File structure

| File | Responsibility |
|---|---|
| `dashboard/static/css/tokens.css` | Measured light `:root` and `[data-theme="dark"]` tokens; no other colors |
| `dashboard/static/css/shell.css` | Rail, header, KPI band, pulse band, details table, chips, legend, settings/results split, responsive |
| `dashboard/static/js/shell.js` | Nav/header/status/footer, theme toggle, one EventSource, shared helpers, snapshot pub/sub |
| `dashboard/static/js/pages/{overview,progress,results,analysis,logs}.js` | Page-owned fetches and renderers |
| `dashboard/static/{index,progress,logs}.html` | Real pages |
| `dashboard/static/classifier/{results,analysis}.html` | Real pages |
| `dashboard/static/{crop-verification,annotation,inference,export,controls}.html` | Placeholder empty states for Plans B/C |
| `dashboard/app.py` | Nine new page routes; `/` already exists |
| `tests/test_dashboard_contrast.py` | Pure-math token contrast checks, both modes |
| `tests/test_dashboard_shell_contract.py` | Static structure, one EventSource, theme, routes |
| `tests/test_dashboard_ui_contract.py` | Migrated source-string assertions (old `app.js` is retired) |
| `tests/dashboard_browser_check.py` | Ten routes in both modes; wait on selectors, never `networkidle` |

Commit rule for every task: `git add <named files>` only. Never `-A`, `.`, `-a`, `-am`. Do not touch `CONTEXT.md`, `CLAUDE.md`, `docs/agents/*`, `DEEP_RESEARCH_*`, `HANDOFF*`, chapter/report markdown, `dashboard/events.jsonl`, `.planning/*`, `.scratch/*`, or the classifier harness.

---

### Task 1: Measured token system

**Files:**
- Create: `dashboard/static/css/tokens.css`
- Test: `tests/test_dashboard_contrast.py`

- [ ] **Step 1: Write the failing contrast test**

```python
# tests/test_dashboard_contrast.py
import re

from dashboard import config

CSS = config.DASHBOARD_DIR / "static" / "css" / "tokens.css"


def _block(text, selector):
    return text.split(selector, 1)[1].split("}", 1)[0]


def _tokens(text, selector=":root"):
    return dict(re.findall(r"(--[a-z-]+):\s*(#[0-9a-fA-F]{6})\s*;",
                           _block(text, selector)))


def _lum(hex_color):
    rgb = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _ratio(a, b):
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_both_modes_pin_the_approved_values():
    text = CSS.read_text(encoding="utf-8")
    light = _tokens(text, ":root")
    dark = _tokens(text, '[data-theme="dark"]')
    assert light["--edge"] == "#5b6775"
    assert light["--accent"] == "#0e7490"
    assert dark["--edge"] == "#7a8797"
    assert dark["--accent"] == "#2dd4bf"
    assert "#0369a1" not in text and "#4338ca" not in text


def test_every_ui_boundary_clears_three_to_one():
    text = CSS.read_text(encoding="utf-8")
    for selector in (":root", '[data-theme="dark"]'):
        tokens = _tokens(text, selector)
        for surface in ("--page", "--surface", "--raised", "--high"):
            assert _ratio(tokens["--edge"], tokens[surface]) >= 3.0, (selector, surface)


def test_text_and_dim_stay_legible():
    text = CSS.read_text(encoding="utf-8")
    for selector in (":root", '[data-theme="dark"]'):
        tokens = _tokens(text, selector)
        assert _ratio(tokens["--text"], tokens["--surface"]) >= 4.5
        assert _ratio(tokens["--dim"], tokens["--surface"]) >= 4.5
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m pytest tests/test_dashboard_contrast.py -q`
Expected: FAIL — `FileNotFoundError` for `tokens.css`.

- [ ] **Step 3: Create the token file**

```css
/* dashboard/static/css/tokens.css — measured Editorial Grid tokens, both modes. */
:root {
  color-scheme: light;
  --page: #f3f5f7;
  --surface: #ffffff;
  --raised: #e9edf1;
  --high: #dde3e9;
  --edge: #5b6775;
  --text: #0f172a;
  --dim: #475569;
  --accent: #0e7490;
  --emerald: #047857;
  --amber: #b45309;
  --rose: #b91c1c;
  --violet: #6d28d9;
  --font-display: "Space Grotesk", "Segoe UI", "Trebuchet MS", sans-serif;
  --font-data: "JetBrains Mono", "Cascadia Mono", Consolas, monospace;
  --rail-w: 206px;
  --radius: 2px;
}

[data-theme="dark"] {
  color-scheme: dark;
  --page: #0a0c10;
  --surface: #12151a;
  --raised: #1b2027;
  --high: #262d36;
  --edge: #7a8797;
  --text: #f0f3f7;
  --dim: #a3afbe;
  --accent: #2dd4bf;
  --emerald: #34d399;
  --amber: #fbbf24;
  --rose: #fb7185;
  --violet: #a78bfa;
}
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `python -m pytest tests/test_dashboard_contrast.py -q`
Expected: 3 passed.

- [ ] **Step 5: Commit**

```bash
git add dashboard/static/css/tokens.css tests/test_dashboard_contrast.py
git commit -m "feat(dashboard): add measured light/dark Editorial Grid tokens"
```

---

### Task 2: Shared shell core

**Files:**
- Create: `dashboard/static/css/shell.css`
- Create: `dashboard/static/js/shell.js`
- Test: `tests/test_dashboard_shell_contract.py`

- [ ] **Step 1: Write the failing shell contract test**

```python
# tests/test_dashboard_shell_contract.py
from dashboard import config

STATIC = config.DASHBOARD_DIR / "static"
JS = (STATIC / "js" / "shell.js").read_text(encoding="utf-8")
CSS = (STATIC / "css" / "shell.css").read_text(encoding="utf-8")


def test_one_owned_stream_and_snapshot_pubsub():
    assert JS.count('new EventSource("/api/stream")') == 1
    assert "function onSnapshot" in JS
    assert "Dash.onSnapshot" in JS


def test_nav_has_ten_grouped_rows_and_legend_states():
    for n in ("01", "02", "03", "04", "05", "06", "07", "08", "09", "10"):
        assert f'n: "{n}"' in JS
    for group in ("Monitor", "Workflows", "Results", "System"):
        assert f'["{group}"' in JS
    for word in ("UP", "IN-FLIGHT", "DOWN", "LIVE", "LOCKED", "BASELINE",
                 "GOOD / BAD"):
        assert f'"{word}"' in JS


def test_theme_toggle_writes_only_data_theme_and_localstorage():
    assert "dataset.theme" in JS
    assert "localStorage.setItem" in JS
    assert "fetch(" not in JS.split("function initTheme", 1)[1].split("function mount", 1)[0]


def test_shell_css_has_structural_rules():
    for selector in (".shell", ".rail", ".kpi-band", ".pulse-band",
                     ".detail-table", ".legend", ".settings-results",
                     "prefers-reduced-motion", "max-width: 900px"):
        assert selector in CSS
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m pytest tests/test_dashboard_shell_contract.py -q`
Expected: FAIL — `FileNotFoundError` for `shell.js`.

- [ ] **Step 3: Write `shell.css`**

```css
/* dashboard/static/css/shell.css — structure only; colors live in tokens.css. */
* { box-sizing: border-box; }
html { background: var(--page); }
body {
  margin: 0; background: var(--page); color: var(--text);
  font: 13px/1.45 var(--font-data); -webkit-font-smoothing: antialiased;
}
h1, h2, h3, h4, h5 { font-family: var(--font-display); font-weight: 600; }
code, pre, .num, .val { font-variant-numeric: tabular-nums; }
.muted { color: var(--dim); }

.shell { display: grid; grid-template-columns: var(--rail-w) minmax(0, 1fr); min-height: 100vh; }
.rail {
  border-right: 2px solid var(--edge); background: var(--surface);
  padding: 18px 12px; position: sticky; top: 0; height: 100vh; overflow: auto;
}
.brand { font: 600 15px/1.2 var(--font-display); letter-spacing: .02em; }
.nav-group { color: var(--dim); font-size: 11px; text-transform: uppercase;
  letter-spacing: .12em; margin: 18px 0 6px; }
.nav-row { display: flex; gap: 8px; align-items: baseline; padding: 6px 4px;
  border-bottom: 1px solid var(--edge); color: var(--text); text-decoration: none; }
.nav-row:hover { background: var(--raised); }
.nav-row[aria-current="page"] { background: var(--high); outline: 2px solid var(--accent); }
.nav-row .n { color: var(--dim); font-size: 11px; }
.nav-row .state { margin-left: auto; font-size: 10px; color: var(--dim); }
.session-meta { margin-top: 18px; border-top: 2px solid var(--edge); padding-top: 8px; }
.theme-toggle { width: 100%; margin-top: 10px; }

.canvas { min-width: 0; padding: 22px 26px 32px; }
.eyebrow { color: var(--dim); text-transform: uppercase; letter-spacing: .14em; font-size: 11px; }
h1 { font-size: 46px; line-height: 1.05; letter-spacing: -.03em; margin: 4px 0 6px; }
.lede { max-width: 62ch; color: var(--dim); margin: 0 0 16px; }
.status-strip { display: flex; flex-wrap: wrap; gap: 8px; border-top: 2px solid var(--text);
  border-bottom: 1px solid var(--edge); padding: 8px 0; margin-bottom: 18px; }

.chip { display: inline-flex; align-items: center; gap: 6px; padding: 2px 8px;
  border: 1px solid var(--edge); border-radius: var(--radius); background: var(--raised);
  font-size: 11px; letter-spacing: .04em; white-space: nowrap; }
.chip .shape { font-size: 12px; }
.chip[data-state="up"] .shape { color: var(--emerald); }
.chip[data-state="flight"] .shape { color: var(--amber); }
.chip[data-state="down"] .shape { color: var(--rose); }
.chip[data-state="live"] .shape { color: var(--accent); }
.chip[data-state="baseline"] { border-left: 4px solid var(--violet); }
.chip[data-state="verdict"], .chip[data-state="locked"] { color: var(--dim); }

.kpi-band { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr));
  border-top: 2px solid var(--text); margin-bottom: 18px; }
.kpi { padding: 10px 12px; border-right: 1px solid var(--edge); min-width: 0; }
.kpi:first-child { border-left: 1px solid var(--edge); }
.kpi .k { color: var(--dim); font-size: 11px; text-transform: uppercase; letter-spacing: .1em; }
.kpi .val { font-size: 34px; line-height: 1.1; }
.kpi.is-live .val { color: var(--accent); }

.pulse-band { display: grid; grid-template-columns: 1.5fr 1fr; gap: 16px;
  border: 1px solid var(--edge); padding: 14px; margin-bottom: 22px; background: var(--surface); }
.bar-track { background: var(--raised); border: 1px solid var(--edge); height: 14px; }
.bar-fill { height: 100%; background: var(--accent); }
.spark { width: 100%; height: 60px; }
.spark polyline { fill: none; stroke: var(--accent); stroke-width: 1.5; }

.detail-table { width: 100%; border-collapse: collapse; }
.detail-table th { text-align: left; border-top: 2px solid var(--text);
  border-bottom: 1px solid var(--edge); padding: 8px 6px; font-size: 11px;
  text-transform: uppercase; letter-spacing: .1em; color: var(--dim); }
.detail-table td { border-bottom: 1px solid var(--edge); padding: 8px 6px; vertical-align: top; }
.detail-table a { color: var(--text); text-decoration: none; }
.detail-table a:hover { color: var(--accent); }

.settings-results { display: grid; grid-template-columns: 300px minmax(0, 1fr); gap: 0;
  border-top: 2px solid var(--text); }
.settings-results > .settings { padding: 14px 16px 14px 0; border-right: 2px solid var(--edge); }
.settings-results > .results { padding: 14px 0 14px 16px; min-width: 0; overflow-x: auto; }
.settings label { display: block; margin-bottom: 10px; color: var(--dim); font-size: 11px; }
.settings select, .settings input { display: block; width: 100%; margin-top: 4px;
  background: var(--raised); color: var(--text); border: 1px solid var(--edge);
  padding: 5px 6px; font: inherit; }
button { background: var(--raised); color: var(--text); border: 1px solid var(--edge);
  border-radius: var(--radius); padding: 6px 12px; font: inherit; cursor: pointer; }
button:hover { background: var(--high); }
button:focus-visible, a:focus-visible, select:focus-visible, input:focus-visible {
  outline: 2px solid var(--accent); outline-offset: 2px; }
button[data-danger="true"] { border-color: var(--rose); color: var(--rose); }
button:disabled { opacity: .5; cursor: not-allowed; }

table.data { width: 100%; border-collapse: collapse; }
table.data th, table.data td { border-bottom: 1px solid var(--edge); padding: 6px;
  text-align: left; font-size: 12px; }
table.data th { color: var(--dim); font-weight: 400; border-top: 2px solid var(--text); }
tr[data-baseline="true"] td:first-child { border-left: 4px solid var(--violet); }
.chart-axis { font-size: 11px; fill: var(--dim); }
.chart-grid { stroke: var(--edge); }
.chart-line { stroke: var(--accent); fill: none; }
.chart-ref-label { font-size: 11px; fill: var(--dim); }

.legend { border-top: 2px solid var(--text); padding-top: 10px; margin-top: 24px;
  display: flex; flex-wrap: wrap; gap: 8px; }
.empty-state { border: 1px dashed var(--edge); padding: 18px; color: var(--dim); }
.pending { background: var(--raised); border: 1px solid var(--edge); min-height: 42px; }

@keyframes live-pulse { 0%, 100% { opacity: 1; } 50% { opacity: .45; } }
.chip[data-state="live"] .shape { animation: live-pulse 2s ease-in-out infinite; }
@media (prefers-reduced-motion: reduce) {
  * { animation: none !important; transition: none !important; }
}
@media (max-width: 900px) {
  .shell { grid-template-columns: 1fr; }
  .rail { position: static; height: auto; border-right: 0; border-bottom: 2px solid var(--edge); }
  .canvas { padding: 14px; }
  .kpi-band { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .pulse-band, .settings-results { grid-template-columns: 1fr; }
  .settings-results > .settings { border-right: 0; border-bottom: 2px solid var(--edge);
    padding: 14px 0; }
  .detail-table, .results { overflow-x: auto; display: block; }
}
```

- [ ] **Step 4: Write `shell.js`**

```js
// dashboard/static/js/shell.js — the only SSE owner and the shared UI shell.
(function () {
  "use strict";

  const PAGES = [
    { n: "01", label: "Overview", href: "/", holds: "pulse, KPIs, destination table" },
    { n: "02", label: "Progress", href: "/progress", holds: "live frames, latency, dial curve" },
    { n: "03", label: "Crop Verification", href: "/crop-verification", holds: "settings, runs, verdicts" },
    { n: "04", label: "Full-image Annotation", href: "/annotation", holds: "tiling settings, boxes" },
    { n: "05", label: "Single-image Inference", href: "/inference", holds: "crop and full-image probes" },
    { n: "06", label: "Classifier Results", href: "/classifier/results", holds: "score tables, baseline" },
    { n: "07", label: "Classifier Analysis", href: "/classifier/analysis", holds: "PR, confusion, latency, VRAM" },
    { n: "08", label: "Export", href: "/export", holds: "JSON/CSV/Markdown results" },
    { n: "09", label: "Logs", href: "/logs", holds: "tailed logs, run history" },
    { n: "10", label: "Controls", href: "/controls", holds: "allowlisted actions, audit" },
  ];
  const GROUPS = [
    ["Monitor", "01", "02"], ["Workflows", "03", "05"],
    ["Results", "06", "08"], ["System", "09", "10"],
  ];
  const LEGEND = [
    ["UP", "up", "●"], ["IN-FLIGHT", "flight", "▲"], ["DOWN", "down", "◆"],
    ["LIVE", "live", "◎"], ["LOCKED", "locked", "□"],
    ["BASELINE", "baseline", "▮"], ["GOOD / BAD", "verdict", "✓ / ✕"],
  ];

  function escapeHtml(v) {
    return String(v == null ? "-" : v).replace(/[&<>"']/g, (c) => (
      { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }
  function numOrNull(v) {
    return (v == null || !Number.isFinite(Number(v))) ? "null" : String(v);
  }
  function chip(word, state, shape) {
    const glyph = shape == null ? "" : shape;
    return `<span class="chip" data-state="${escapeHtml(state)}">` +
      `<span class="shape" aria-hidden="true">${escapeHtml(glyph)}</span>` +
      `${escapeHtml(word)}</span>`;
  }
  function getJson(path) {
    return fetch(path).then((r) => (r.ok ? r.json() : null)).catch(() => null);
  }

  function initTheme() {
    let saved = null;
    try { saved = localStorage.getItem("ls-theme"); } catch (e) { saved = null; }
    const dark = saved === "dark" ||
      (saved !== "light" && window.matchMedia &&
       window.matchMedia("(prefers-color-scheme: dark)").matches);
    document.documentElement.dataset.theme = dark ? "dark" : "light";
  }

  let last = null;
  const subs = [];
  function onSnapshot(fn) { subs.push(fn); if (last) fn(last); }
  function publish(s) { last = s; subs.forEach((fn) => fn(s)); }

  function railHtml(current) {
    const byNo = (n) => PAGES.find((p) => p.n === n);
    let html = '<div class="brand">AUTO-ANNOTATE</div>';
    for (const [name, from, to] of GROUPS) {
      html += `<div class="nav-group">${escapeHtml(name)}</div>`;
      for (let n = Number(from); n <= Number(to); n++) {
        const page = byNo(String(n).padStart(2, "0"));
        if (!page) continue;
        const active = page.href === current ? ' aria-current="page"' : "";
        html += `<a class="nav-row" href="${escapeHtml(page.href)}"${active}>` +
          `<span class="n">${escapeHtml(page.n)}</span>` +
          `<span>${escapeHtml(page.label)}</span>` +
          `<span class="state">${active ? "LIVE" : "—"}</span></a>`;
      }
    }
    html += '<div class="session-meta"><span class="muted">local operator · single session</span>' +
      '<button id="theme-toggle" class="theme-toggle" type="button">Toggle light / dark</button></div>';
    return html;
  }

  function statusHtml(s) {
    if (!s) return chip("SSE CONNECTING", "flight", "▲");
    const server = s.server || {};
    const lock = s.lock || {};
    const rows = [chip(server.healthy ? "UP" : "DOWN",
                       server.healthy ? "up" : "down", server.healthy ? "●" : "◆")];
    rows.push(chip(`LOCK ${lock.state || "unknown"}`, "locked", "□"));
    for (const [name, task] of Object.entries(s.tasks || {})) {
      const running = task && task.state === "running";
      rows.push(chip(`${name}: ${running ? "IN-FLIGHT" : "IDLE"}`,
                     running ? "flight" : "locked", running ? "▲" : "□"));
    }
    rows.push(chip("GPU 0,5: LOCKED", "locked", "□"));
    rows.push(chip("SSE LIVE", "live", "◎"));
    return rows.join("");
  }

  function gpuHtml(g) {
    if (!g) return '<p class="muted">GPU snapshot pending…</p>';
    const rows = (g.gpus || []).map((card) => {
      const ours = !!card.ours;
      const forbidden = !!card.forbidden;
      const state = forbidden ? "locked" : (ours ? "up" : "locked");
      const word = forbidden ? "RESTRICTED" : (ours ? "OURS" : "NOT OURS");
      return `<span class="chip" data-state="${state}">GPU ${escapeHtml(card.index)} · ` +
        `${escapeHtml(word)} · ${numOrNull(card.mib)} MiB</span>`;
    }).join(" ");
    const age = g.age_s == null ? "age unknown" : `${escapeHtml(g.age_s)}s old`;
    return `<div>${rows || '<span class="muted">no GPU rows</span>'}</div>` +
      `<p class="muted">GPU snapshot ${escapeHtml(age)} — refresh is one-shot, never polled.</p>`;
  }

  function mount() {
    const page = document.body.dataset.page || "overview";
    const current = PAGES.find((p) => p.href === location.pathname);
    const title = current ? current.label : page;
    document.getElementById("shell").innerHTML =
      `<aside class="rail">${railHtml(location.pathname)}</aside>` +
      `<div class="canvas"><header><div class="eyebrow">OPERATOR CONSOLE / 01–10</div>` +
      `<h1>${escapeHtml(title)}</h1>` +
      `<p class="lede">${escapeHtml(current ? current.holds : "local instrument ledger")}</p>` +
      `<div class="status-strip" id="status-strip"></div>` +
      `<div id="gpu-snapshot"></div></header>` +
      `<main id="page"></main>` +
      `<footer class="legend">${LEGEND.map(([w, st, sh]) => chip(w, st, sh)).join("")}</footer>` +
      `</div>`;
    document.getElementById("theme-toggle").addEventListener("click", () => {
      const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
      document.documentElement.dataset.theme = next;
      try { localStorage.setItem("ls-theme", next); } catch (e) { /* private mode */ }
    });
  }

  function boot() {
    initTheme();
    mount();
    getJson("/api/state").then((s) => { if (s) publish(s); });
    const es = new EventSource("/api/stream");
    es.onmessage = (event) => {
      try { publish(JSON.parse(event.data)); } catch (e) { /* keep last good snapshot */ }
    };
    onSnapshot((s) => {
      document.getElementById("status-strip").innerHTML = statusHtml(s);
      document.getElementById("gpu-snapshot").innerHTML = gpuHtml(s && s.gpu);
    });
  }

  window.Dash = { escapeHtml, numOrNull, chip, getJson, onSnapshot, PAGES, LEGEND };
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
```

- [ ] **Step 5: Run the shell test to verify it passes**

Run: `python -m pytest tests/test_dashboard_shell_contract.py -q`
Expected: 4 passed.

- [ ] **Step 6: Commit**

```bash
git add dashboard/static/css/shell.css dashboard/static/js/shell.js tests/test_dashboard_shell_contract.py
git commit -m "feat(dashboard): add shared Editorial Grid shell and single SSE owner"
```

---

### Task 3: Static page skeletons and page routes

**Files:**
- Create: `dashboard/static/index.html`, `progress.html`, `logs.html`, `crop-verification.html`, `annotation.html`, `inference.html`, `export.html`, `controls.html`
- Create: `dashboard/static/classifier/results.html`, `dashboard/static/classifier/analysis.html`
- Modify: `dashboard/app.py`
- Test: `tests/test_dashboard_shell_contract.py` (add route test)

- [ ] **Step 1: Add the failing route test**

Append to `tests/test_dashboard_shell_contract.py`:

```python
def test_all_ten_page_files_exist_and_are_html():
    pages = ["index.html", "progress.html", "crop-verification.html",
             "annotation.html", "inference.html", "logs.html", "export.html",
             "controls.html", "classifier/results.html", "classifier/analysis.html"]
    for name in pages:
        text = (STATIC / name).read_text(encoding="utf-8")
        assert "<!doctype html>" in text.lower()
        assert 'id="shell"' in text and 'id="page"' in text
        assert "css/tokens.css" in text and "css/shell.css" in text
        if name != "index.html":
            assert 'data-page="' in text


def test_each_page_loads_shell_then_its_own_module():
    for name, module in (("progress.html", "progress.js"),
                         ("logs.html", "logs.js"),
                         ("classifier/results.html", "results.js"),
                         ("classifier/analysis.html", "analysis.js")):
        text = (STATIC / name).read_text(encoding="utf-8")
        assert "js/shell.js" in text and module in text
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m pytest tests/test_dashboard_shell_contract.py -q`
Expected: FAIL — `FileNotFoundError` for `progress.html`.

- [ ] **Step 3: Create the ten HTML skeletons**

Use this exact head/body pattern; only `data-page`, title, and the page module script differ. For the five pages owned by Plans B/C, put the placeholder `<section>` shown below inside `<main id="page">` and no page module script.

```html
<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PROGRESS — Auto-Annotate</title>
<script>
  try {
    var t = localStorage.getItem("ls-theme");
    document.documentElement.dataset.theme = t ||
      (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  } catch (e) { document.documentElement.dataset.theme = "light"; }
</script>
<link rel="stylesheet" href="/static/css/tokens.css">
<link rel="stylesheet" href="/static/css/shell.css"></head>
<body data-page="progress">
<div id="shell"></div>
<main id="page"><section id="progress-panel" class="pending">Loading progress…</section></main>
<script src="/static/js/shell.js"></script>
<script src="/static/js/pages/progress.js"></script></body></html>
```

File-specific values:

| File | `data-page` | `<main id="page">` section id | page module |
|---|---|---|---|
| `index.html` | `overview` | `overview-panel` | `overview.js` |
| `progress.html` | `progress` | `progress-panel` | `progress.js` |
| `logs.html` | `logs` | `logs-panel` | `logs.js` |
| `classifier/results.html` | `results` | `results-panel` | `results.js` |
| `classifier/analysis.html` | `analysis` | `analysis-panel` | `analysis.js` |
| `crop-verification.html` | `crop-verification` | `future-panel` | none |
| `annotation.html` | `annotation` | `future-panel` | none |
| `inference.html` | `inference` | `future-panel` | none |
| `export.html` | `export` | `future-panel` | none |
| `controls.html` | `controls` | `future-panel` | none |

For each of the five `future-panel` files, replace the `<section>` line with:

```html
<main id="page"><section id="future-panel" class="empty-state">
  This page is planned for a later implementation plan. It will hold the settings,
  results and audit trail for this workflow. No controls are rendered yet.
</section></main>
```

- [ ] **Step 4: Add nine page routes to `app.py`**

Append after the existing `/` route:

```python
PAGE_FILES = {
    "/progress": "progress.html",
    "/crop-verification": "crop-verification.html",
    "/annotation": "annotation.html",
    "/inference": "inference.html",
    "/classifier/results": "classifier/results.html",
    "/classifier/analysis": "classifier/analysis.html",
    "/export": "export.html",
    "/logs": "logs.html",
    "/controls": "controls.html",
}


def _serve_page(filename):
    return FileResponse(config.DASHBOARD_DIR / "static" / filename)


for _route, _filename in PAGE_FILES.items():
    app.add_api_route(_route, lambda filename=_filename: _serve_page(filename),
                      methods=["GET"], include_in_schema=False)
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python -m pytest tests/test_dashboard_shell_contract.py tests/test_dashboard_app.py -q`
Expected: all pass; existing API route tests unchanged.

- [ ] **Step 6: Commit**

```bash
git add dashboard/static/index.html dashboard/static/progress.html dashboard/static/logs.html \
  dashboard/static/crop-verification.html dashboard/static/annotation.html \
  dashboard/static/inference.html dashboard/static/export.html dashboard/static/controls.html \
  dashboard/static/classifier/results.html dashboard/static/classifier/analysis.html \
  dashboard/app.py tests/test_dashboard_shell_contract.py
git commit -m "feat(dashboard): add ten static pages and page-serving routes"
```

---

### Task 4: Overview page

**Files:**
- Create: `dashboard/static/js/pages/overview.js`
- Modify: `dashboard/static/index.html`
- Test: `tests/test_dashboard_ui_contract.py` (add overview assertions)

- [ ] **Step 1: Write the failing overview test**

Append to `tests/test_dashboard_ui_contract.py`:

```python
def test_overview_is_one_pulse_not_an_inventory():
    js = (STATIC / "js" / "pages" / "overview.js").read_text(encoding="utf-8")
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    for marker in ("kpi-band", "pulse-band", "detail-table", "NO", "DESTINATION",
                   "WHAT IT HOLDS", "STATE", "sparkline", "frame progress",
                   "tok/s", "ETA", "not_measured"):
        assert marker in js
    assert 'id="overview-panel"' in html
    assert "js/pages/overview.js" in html
    assert "chart-tile" not in js and "renderClassifier" not in js
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m pytest tests/test_dashboard_ui_contract.py -q -k overview`
Expected: FAIL — `FileNotFoundError` for `overview.js`.

- [ ] **Step 3: Write `overview.js`**

```js
// dashboard/static/js/pages/overview.js — four KPIs, one pulse band, one details table.
(function () {
  "use strict";
  const { escapeHtml: esc, numOrNull, chip, getJson, onSnapshot, PAGES } = window.Dash;

  function kpi(label, value, live) {
    return `<div class="kpi${live ? " is-live" : ""}">` +
      `<div class="k">${esc(label)}</div><div class="val num">${esc(value)}</div></div>`;
  }

  function sparkline(points) {
    if (!points || !points.length) return '<p class="muted">no throughput samples yet</p>';
    const values = points.slice(-60);
    const max = Math.max.apply(null, values);
    const min = Math.min.apply(null, values);
    const span = (max - min) || 1;
    const coords = values.map((v, i) =>
      `${(i / Math.max(1, values.length - 1) * 300).toFixed(1)},` +
      `${(58 - ((v - min) / span) * 50).toFixed(1)}`).join(" ");
    const host = document.getElementById("sparkline-host");
    const w = Math.max(300, Math.round(host.clientWidth || 300));
    return `<svg class="spark" viewBox="0 0 ${w} 60" role="img" ` +
      `aria-label="throughput sparkline, last ${values.length} samples">` +
      `<polyline points="${esc(coords)}"></polyline></svg>`;
  }

  function detailsTable() {
    const rows = PAGES.slice(1).map((p) => {
      const state = p.n <= "05" ? chip("PLANNED", "locked", "□")
                                : chip("READY", "locked", "□");
      return `<tr><td class="num">${esc(p.n)}</td>` +
        `<td><a href="${esc(p.href)}">${esc(p.label)}</a></td>` +
        `<td>${esc(p.holds)}</td><td>${state}</td></tr>`;
    }).join("");
    return `<table class="detail-table"><thead><tr><th>NO</th><th>DESTINATION</th>` +
      `<th>WHAT IT HOLDS</th><th>STATE</th></tr></thead><tbody>${rows}</tbody></table>`;
  }

  function paint(p, s, samples) {
    const stage = (s && s.tasks && s.tasks.annotate_full)
      ? s.tasks.annotate_full.state : "unknown";
    const done = p ? numOrNull(p.done) : "null";
    const planned = p ? numOrNull(p.planned) : "null";
    const tps = p && p.tokens_per_s != null ? numOrNull(p.tokens_per_s) : "null";
    const eta = p && p.eta_s != null ? `${esc(p.eta_s)}s` : "null";
    const pct = p && p.planned ? Math.min(100, (p.done / p.planned) * 100) : 0;
    document.getElementById("kpi-host").innerHTML =
      kpi("stage", stage, true) + kpi("frames", `${done}/${planned}`, false) +
      kpi("tok/s", tps, false) + kpi("ETA", eta, false);
    document.getElementById("pulse-host").innerHTML =
      `<div><div class="muted">frame progress · ${esc(pct.toFixed(1))}%</div>` +
      `<div class="bar-track" role="progressbar" aria-label="frame progress" ` +
      `aria-valuenow="${esc(done)}" aria-valuemin="0" aria-valuemax="${esc(planned)}" ` +
      `aria-valuetext="${esc(done)} of ${esc(planned)} frames">` +
      `<div class="bar-fill" style="width:${esc(pct.toFixed(1))}%"></div></div>` +
      `<p class="muted">source: ${esc(p ? p.source : "pending")} · ` +
      `unmeasured values render null (status: not_measured)</p></div>` +
      `<div id="sparkline-host" class="pending"></div>`;
    document.getElementById("sparkline-host").innerHTML = sparkline(samples);
    document.getElementById("details-host").innerHTML = detailsTable();
  }

  // /api/progress has no history array; sample tokens_per_s from the one SSE
  // stream so the sparkline is real live data, not an invented series.
  let latestProgress = null;
  const samples = [];
  function record(progress) {
    if (!progress || progress.tokens_per_s == null) return;
    samples.push(progress.tokens_per_s);
    if (samples.length > 60) samples.shift();
  }
  function render() { paint(latestProgress, window.Dash._last || null, samples); }
  onSnapshot((s) => {
    window.Dash._last = s;
    if (s && s.progress) { latestProgress = s.progress; record(s.progress); }
    render();
  });
  getJson("/api/progress").then((p) => { latestProgress = p; record(p); render(); });
  render();
})();
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `python -m pytest tests/test_dashboard_ui_contract.py -q -k overview`
Expected: 1 passed.

- [ ] **Step 5: Commit**

```bash
git add dashboard/static/index.html dashboard/static/js/pages/overview.js tests/test_dashboard_ui_contract.py
git commit -m "feat(dashboard): build Overview pulse page"
```

---

### Task 5: Progress page

**Files:**
- Create: `dashboard/static/js/pages/progress.js`
- Test: `tests/test_dashboard_shell_contract.py` (add progress assertions)

- [ ] **Step 1: Write the failing test**

Append to `tests/test_dashboard_shell_contract.py`:

```python
def test_progress_page_owns_only_progress_endpoints():
    js = (STATIC / "js" / "pages" / "progress.js").read_text(encoding="utf-8")
    for path in ("/api/progress", "/api/metrics", "/api/curve", "/api/charts"):
        assert f'"{path}"' in js
    assert "/api/logs" not in js and "/api/classifier" not in js
    assert "Wilson 95%" in js and "chart-axis" in js
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m pytest tests/test_dashboard_shell_contract.py -q -k progress`
Expected: FAIL — `FileNotFoundError` for `progress.js`.

- [ ] **Step 3: Write `progress.js`**

```js
// dashboard/static/js/pages/progress.js — full live progress and the dial curve.
(function () {
  "use strict";
  const { escapeHtml: esc, numOrNull, getJson } = window.Dash;

  function metric(label, value) {
    return `<div class="kpi"><div class="k">${esc(label)}</div>` +
      `<div class="val num">${esc(value)}</div></div>`;
  }

  function dial(d) {
    if (!d.points || !d.points.length) return '<p class="muted">no curve data recorded</p>';
    const xs = d.points.map((p) => p.threshold);
    const lo = Math.min.apply(null, xs), hi = Math.max.apply(null, xs);
    const span = (hi - lo) || 1;
    const px = (t) => ((t - lo) / span * 300).toFixed(1);
    const py = (r) => (60 - r * 60).toFixed(1);
    const pts = d.points.map((p) => `${px(p.threshold)},${py(p.rate)}`).join(" ");
    const host = document.getElementById("dial-host");
    const w = Math.max(300, Math.round(host.clientWidth || 300));
    return `<svg viewBox="0 0 ${w} 60" role="img" aria-label="${esc(d.title)} Wilson 95% band">` +
      `<line class="chart-grid" x1="0" y1="0" x2="${w}" y2="0"></line>` +
      `<line class="chart-grid" x1="0" y1="30" x2="${w}" y2="30"></line>` +
      `<line class="chart-grid" x1="0" y1="60" x2="${w}" y2="60"></line>` +
      `<text class="chart-axis" x="2" y="8">100%</text>` +
      `<text class="chart-axis" x="2" y="38">50%</text>` +
      `<text class="chart-axis" x="2" y="58">0%</text>` +
      `<polyline class="chart-line" points="${esc(pts)}"></polyline></svg>` +
      `<p class="muted">${esc(d.title)} · Wilson 95% band · ` +
      `${esc(d.points.length)} points</p>`;
  }

  function paint(p, charts) {
    if (!p) { document.getElementById("progress-panel").innerHTML =
      '<p class="muted">progress unavailable</p>'; return; }
    document.getElementById("progress-panel").innerHTML =
      `<div class="kpi-band">` +
      metric("frames", `${numOrNull(p.done)}/${numOrNull(p.planned)}`) +
      metric("tokens", numOrNull(p.tokens)) +
      metric("latency p50", p.latency_p50 == null ? "null" : `${esc(p.latency_p50)}s`) +
      metric("latency p95", p.latency_p95 == null ? "null" : `${esc(p.latency_p95)}s`) +
      metric("errors", numOrNull(p.errors)) +
      metric("quarantine", numOrNull(p.quarantine)) +
      metric("tiles", `${numOrNull(p.tiles_ok)}/${numOrNull(p.tiles_expected)}`) +
      metric("ETA", p.eta_s == null ? "null" : `${esc(p.eta_s)}s`) + `</div>` +
      `<p class="muted">last frame ${esc(p.last_frame)} · last write ${esc(p.last_write)} · ` +
      `source ${esc(p.source)} · rate basis ${esc(p.rate_basis)}</p>` +
      `<section class="pulse-band"><div id="dial-host" class="pending"></div></section>`;
    const dials = (charts && charts.dials) || [];
    document.getElementById("dial-host").innerHTML = dials.length
      ? dials.map(dial).join("") : '<p class="muted">no curve data recorded</p>';
  }

  let progress = null, charts = null;
  function render() { paint(progress, charts); }
  Promise.all([getJson("/api/progress"), getJson("/api/charts")]).then(([p, c]) => {
    progress = p; charts = c; render();
  });
  window.Dash.onSnapshot((s) => {
    if (s && s.progress) { progress = s.progress; render(); }
  });
  render();
})();
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `python -m pytest tests/test_dashboard_shell_contract.py -q -k progress`
Expected: 1 passed.

- [ ] **Step 5: Commit**

```bash
git add dashboard/static/js/pages/progress.js tests/test_dashboard_shell_contract.py
git commit -m "feat(dashboard): build Progress page with dial curve"
```

---

### Task 6: Classifier Results page

**Files:**
- Create: `dashboard/static/js/pages/results.js`
- Test: `tests/test_dashboard_ui_contract.py` (migrate classifier assertions)

- [ ] **Step 1: Replace the old classifier string assertions**

In `tests/test_dashboard_ui_contract.py`, replace every `(STATIC / "app.js").read_text(encoding="utf-8")` used for classifier labels with `(STATIC / "js" / "pages" / "results.js").read_text(encoding="utf-8")`. Keep the same asserted strings: `PRIMARY — frozen production recipe`, `SECONDARY — labelled ablations`, `current baseline`, `in flight - not yet scored`, `c.baseline`, `AP_delta_vs_baseline`, `for this grouped split`, `per-seed values (not averaged)`, `In flight - not yet scored`.

Add:

```python
def test_results_page_owns_its_endpoints_and_baseline_stripe():
    js = (STATIC / "js" / "pages" / "results.js").read_text(encoding="utf-8")
    assert '"/api/classifier"' in js and '"/api/events"' in js
    assert '"/api/logs"' not in js and '"/api/stream"' not in js
    assert 'data-baseline="true"' in js
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m pytest tests/test_dashboard_ui_contract.py -q -k results`
Expected: FAIL — `FileNotFoundError` for `results.js`.

- [ ] **Step 3: Write `results.js`**

```js
// dashboard/static/js/pages/results.js — score tables, pinned baseline, in-flight rows.
(function () {
  "use strict";
  const { escapeHtml: esc, numOrNull, chip, getJson } = window.Dash;

  function rows(list) {
    return (list || []).map((r) => {
      const metrics = r.metrics || {};
      const base = typeof r.label === "string" && r.label === "current baseline";
      return `<tr${base ? ' data-baseline="true"' : ""}>` +
        `<td>${esc(r.model || "unknown")} · ${esc(r.label || "unlabelled")}` +
        `${base ? " " + chip("BASELINE · PINNED", "baseline", "▮") : ""}</td>` +
        `<td>${esc(r.seed == null ? "seed ?" : r.seed)}</td>` +
        `<td class="num">${numOrNull(metrics.AP_PR_AUC)}</td>` +
        `<td class="num">${numOrNull(metrics.AP_delta_vs_baseline)}</td></tr>`;
    }).join("");
  }

  function table(title, list) {
    return `<h3>${esc(title)}</h3><table class="data">` +
      `<thead><tr><th>model</th><th>seed</th><th>AP PR-AUC</th><th>Δ AP</th></tr></thead>` +
      `<tbody>${rows(list || [])}</tbody></table>`;
  }

  function render(c, events) {
    if (!c) { document.getElementById("results-panel").innerHTML =
      '<p class="muted">classifier backend unavailable</p>'; return; }
    const primary = c.primary || [];
    const secondary = c.secondary || [];
    const inflight = c.in_flight || [];
    const candidates = [...new Set([...primary, ...secondary]
      .filter((r) => r && r.label !== "current baseline" && r.model)
      .map((r) => r.model))];
    const base = c.baseline || {};
    const inFlightHtml = inflight.length
      ? `<h3>In flight - not yet scored</h3><table class="data"><tbody>` +
        inflight.map((r) => `<tr><td>${esc(r.model || "run")}</td>` +
          `<td>in flight - not yet scored</td></tr>`).join("") +
        `</tbody></table>`
      : '<p class="muted">In flight - not yet scored</p>';
    document.getElementById("results-panel").innerHTML =
      `<p class="muted">${esc(base.model || "baseline not recorded")} = ` +
      `${esc(base.label || "current baseline")}` +
      `${candidates.length ? " · candidates: " + esc(candidates.join(", ")) : ""}</p>` +
      table("PRIMARY — frozen production recipe", primary) +
      table("SECONDARY — labelled ablations", secondary) +
      inFlightHtml +
      `<p class="muted">Δ AP is AP_delta_vs_baseline · for this grouped split · ` +
      `per-seed values (not averaged) · current baseline is pinned, not re-derived.</p>` +
      `<h3>Audit tail</h3><table class="data"><tbody>` +
      (events || []).slice(-8).map((e) => `<tr><td>${esc(e.ts)}</td>` +
        `<td>${esc(e.action)} ${esc(e.target || "")}</td>` +
        `<td>${esc(e.result || "")}</td></tr>`).join("") + `</tbody></table>`;
  }

  Promise.all([getJson("/api/classifier"), getJson("/api/events?tail=20")]).then(([c, e]) => {
    render(c, Array.isArray(e) ? e : []);
  });
})();
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `python -m pytest tests/test_dashboard_ui_contract.py -q -k results`
Expected: all migrated result tests pass.

- [ ] **Step 5: Commit**

```bash
git add dashboard/static/js/pages/results.js tests/test_dashboard_ui_contract.py
git commit -m "feat(dashboard): migrate classifier results to its own page"
```

---

### Task 7: Classifier Analysis page

**Files:**
- Create: `dashboard/static/js/pages/analysis.js`
- Test: `tests/test_dashboard_ui_contract.py` (migrate chart assertions)

- [ ] **Step 1: Migrate chart string assertions**

In `tests/test_dashboard_ui_contract.py`, change the chart-heavy assertions that still read `STATIC / "app.js"` to read `STATIC / "js" / "pages" / "analysis.js"` for the titles `PR CURVES`, `CONFUSION MATRICES`, `LATENCY`, `PEAK VRAM — ALLOC vs RESERVED`, and for labels `per-site`, `peak vs reserved`, `pooled`, `precision`, `recall`, `TP`, `FP`, `FN`, `TN`, `p50`, `p90`, `p99`, `no chart data recorded`. Add:

```python
def test_analysis_page_has_eleven_pixel_axes():
    js = (STATIC / "js" / "pages" / "analysis.js").read_text(encoding="utf-8")
    assert "chart-axis" in js
    assert 'font-size: 11px' in js or "chart-axis" in (STATIC / "css" / "shell.css").read_text(encoding="utf-8")
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m pytest tests/test_dashboard_ui_contract.py -q -k analysis`
Expected: FAIL — `FileNotFoundError` for `analysis.js`.

- [ ] **Step 3: Write `analysis.js`**

```js
// dashboard/static/js/pages/analysis.js — PR, confusion, latency, VRAM in own tiles.
(function () {
  "use strict";
  const { escapeHtml: esc, numOrNull, getJson } = window.Dash;

  // Same alias discipline as the incumbent renderers: the source file decides
  // the field name, and an unmeasured field renders null, never 0.
  function value(obj, names) {
    if (!obj || typeof obj !== "object") return null;
    for (const name of names) {
      const v = obj[name];
      if (typeof v === "number" && Number.isFinite(v)) return v;
    }
    return null;
  }

  function prSection(entries) {
    const tiles = [];
    for (const entry of Array.isArray(entries) ? entries : []) {
      const points = (entry && entry.payload && entry.payload.points) || [];
      if (!points.length) continue;
      const pts = points.map((p) => {
        const r = Array.isArray(p) ? p[0] : p.recall;
        const q = Array.isArray(p) ? p[1] : p.precision;
        return `${(Math.max(0, Math.min(1, r)) * 300).toFixed(1)},` +
               `${(60 - Math.max(0, Math.min(1, q)) * 60).toFixed(1)}`;
      }).join(" ");
      tiles.push(`<div class="spec-tile"><h5>${esc(entry.key)}</h5>` +
        `<svg viewBox="0 0 300 60" role="img" aria-label="PR curve ${esc(entry.key)}">` +
        `<line class="chart-grid" x1="0" y1="0" x2="300" y2="0"></line>` +
        `<line class="chart-grid" x1="0" y1="30" x2="300" y2="30"></line>` +
        `<text class="chart-axis" x="2" y="8">precision 1.0</text>` +
        `<text class="chart-axis" x="2" y="38">0.5</text>` +
        `<polyline class="chart-line" points="${esc(pts)}"></polyline></svg>` +
        `<p class="muted">recall 0 → 1 · ${points.length} points</p></div>`);
    }
    return `<h3>PR CURVES</h3>` + (tiles.length
      ? `<div class="spec-tiles">${tiles.join("")}</div>`
      : '<p class="muted">no chart data recorded</p>');
  }

  function confusion(entries) {
    const tiles = [];
    for (const entry of Array.isArray(entries) ? entries : []) {
      const payload = (entry && entry.payload) || {};
      const groups = [["pooled", payload.pooled]];
      if (payload.per_site && typeof payload.per_site === "object") {
        for (const [site, counts] of Object.entries(payload.per_site)) {
          groups.push([`per-site · ${site}`, counts]);
        }
      }
      for (const [name, counts] of groups) {
        if (!counts) continue;
        const cells = ["TP", "FP", "FN", "TN"].map((k) =>
          `<div class="cm-cell"><b>${esc(numOrNull(counts[k]))}</b><span>${k}</span></div>`).join("");
        tiles.push(`<div class="spec-tile"><h5>${esc(entry.key)} · ${esc(name)}</h5>` +
          `<div class="cm-grid">${cells}</div></div>`);
      }
    }
    return `<h3>CONFUSION MATRICES</h3>` + (tiles.length
      ? `<div class="spec-tiles">${tiles.join("")}</div>`
      : '<p class="muted">no chart data recorded</p>');
  }

  function bars(title, entries, aliasSets, unit, note) {
    const rows = [];
    for (const entry of Array.isArray(entries) ? entries : []) {
      for (const aliases of aliasSets) {
        const v = value(entry && entry.payload, aliases);
        rows.push(`<div class="bar-row"><span class="muted">${esc(entry.key)} · ${esc(aliases[0])}</span>` +
          `<span class="bar-value num">${numOrNull(v)} ${esc(unit)}</span></div>`);
      }
    }
    return `<h3>${esc(title)}</h3>` + (rows.length ? rows.join("")
      : `<p class="muted">no chart data recorded${note ? " · " + esc(note) : ""}</p>`);
  }

  Promise.all([getJson("/api/classifier"), getJson("/api/metrics"),
               getJson("/api/charts"),
               getJson("/api/curve?key=crop-verification%2Ftelehandler")]).then(([c, metrics, charts, curve]) => {
    document.getElementById("analysis-panel").innerHTML =
      prSection(c && c.pr_curves) + confusion(c && c.confusion_matrices) +
      bars("LATENCY", c && c.latency, [
        ["p50", "p50_ms", "latency_p50_ms"],
        ["p90", "p90_ms", "latency_p90_ms"],
        ["p99", "p99_ms", "latency_p99_ms"],
      ], "ms", "p50 p90 p99") +
      bars("PEAK VRAM — ALLOC vs RESERVED", c && c.vram, [
        ["alloc", "peak_alloc_MiB", "peak_VRAM_alloc_MiB", "alloc_MiB"],
        ["reserved", "peak_reserved_MiB", "peak_VRAM_reserved_MiB", "reserved_MiB"],
      ], "MiB", "allocator footprint, not the fit criterion") +
      `<p class="muted">fit criterion and pooled/per-site counts come from the results file; ` +
      `unmeasured values are null (status: not_measured). ` +
      `${curve ? "Dial curve available." : "Dial curve unavailable."} ` +
      `${charts ? "Chart payload loaded." : "Chart payload unavailable."}</p>`;
  });
})();
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `python -m pytest tests/test_dashboard_ui_contract.py -q -k analysis`
Expected: migrated analysis tests pass.

- [ ] **Step 5: Commit**

```bash
git add dashboard/static/js/pages/analysis.js tests/test_dashboard_ui_contract.py
git commit -m "feat(dashboard): migrate analysis charts to its own page"
```

---

### Task 8: Logs page

**Files:**
- Create: `dashboard/static/js/pages/logs.js`
- Test: `tests/test_dashboard_shell_contract.py` (add logs assertions)

- [ ] **Step 1: Write the failing test**

Append to `tests/test_dashboard_shell_contract.py`:

```python
def test_logs_page_filters_and_owns_its_endpoints():
    js = (STATIC / "js" / "pages" / "logs.js").read_text(encoding="utf-8")
    assert '"/api/logs"' in js and '"/api/events"' in js
    assert "log-filter" in js and "log-severity" in js
    assert "RUN HISTORY" in js and "sha256" in js
    assert '"/api/classifier"' not in js
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m pytest tests/test_dashboard_shell_contract.py -q -k logs`
Expected: FAIL — `FileNotFoundError` for `logs.js`.

- [ ] **Step 3: Write `logs.js`**

```js
// dashboard/static/js/pages/logs.js — filterable tailed logs and run history.
(function () {
  "use strict";
  const { escapeHtml: esc, getJson } = window.Dash;

  Promise.all([getJson("/api/logs?tail=200"), getJson("/api/events?tail=100")]).then(([data, events]) => {
    const el = document.getElementById("logs-panel");
    el.innerHTML = `<div class="settings"><label>filter<input id="log-filter" placeholder="crop / image / detail"></label>` +
      `<label>severity<select id="log-severity"><option value="">all severities</option>` +
      `<option>info</option><option>warning</option><option>error</option></select></label>` +
      `<button id="log-pause" type="button">Pause</button></div>` +
      `<div class="results"><div id="log-rows"></div><h3>RUN HISTORY — artifact paths and hashes</h3>` +
      `<table class="data"><thead><tr><th>artifact</th><th>rows</th><th>sha256</th><th>last ts</th></tr></thead>` +
      `<tbody>${(data && data.history || []).map((h) => `<tr><td>${esc(h.path)}</td>` +
        `<td>${esc(h.rows)}</td><td>${esc(h.sha256)}</td><td>${esc(h.last_ts)}</td></tr>`).join("")}` +
      `</tbody></table><h3>Audit tail</h3><table class="data"><tbody>` +
      (Array.isArray(events) ? events.slice(-12) : []).map((e) =>
        `<tr><td>${esc(e.ts)}</td><td>${esc(e.action)}</td>` +
        `<td>${esc(e.result || "")}</td></tr>`).join("") + `</tbody></table></div>`;
    const rows = (data && data.logs) || [];
    let paused = false;
    const paint = () => {
      const q = (document.getElementById("log-filter").value || "").toLowerCase();
      const sev = document.getElementById("log-severity").value;
      const shown = rows.filter((r) => (!sev || r.severity === sev) && (!q ||
        `${r.crop} ${r.arm} ${r.verdict} ${r.detail}`.toLowerCase().includes(q)));
      document.getElementById("log-rows").innerHTML =
        `<table class="data"><thead><tr><th>ts</th><th>source</th><th>crop</th><th>arm</th>` +
        `<th>verdict</th><th>severity</th><th>detail</th></tr></thead><tbody>` +
        shown.map((r) => `<tr><td>${esc(r.ts)}</td><td>${esc(r.source)}</td>` +
          `<td>${esc(r.crop)}</td><td>${esc(r.arm)}</td><td>${esc(r.verdict)}</td>` +
          `<td>${esc(r.severity)}</td><td>${esc(r.detail)}</td></tr>`).join("") + `</tbody></table>`;
    };
    document.getElementById("log-filter").addEventListener("input", paint);
    document.getElementById("log-severity").addEventListener("change", paint);
    document.getElementById("log-pause").addEventListener("click", (e) => {
      paused = !paused;
      e.target.textContent = paused ? "Resume" : "Pause";
    });
    paint();
  });
})();
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `python -m pytest tests/test_dashboard_shell_contract.py -q -k logs`
Expected: 1 passed.

- [ ] **Step 5: Commit**

```bash
git add dashboard/static/js/pages/logs.js tests/test_dashboard_shell_contract.py
git commit -m "feat(dashboard): build Logs page"
```

---

### Task 9: Browser check and final verification

**Files:**
- Modify: `tests/dashboard_browser_check.py`

- [ ] **Step 1: Update the browser check to cover ten routes in both modes**

Replace the incumbent `dashboard_browser_check.py` page loop with this structure (keep its existing server-start and teardown code):

```python
ROUTES = [
    ("/", "overview-panel", "NO"),
    ("/progress", "progress-panel", "latency p50"),
    ("/crop-verification", "future-panel", "planned for a later"),
    ("/annotation", "future-panel", "planned for a later"),
    ("/inference", "future-panel", "planned for a later"),
    ("/classifier/results", "results-panel", "PRIMARY"),
    ("/classifier/analysis", "analysis-panel", "PR CURVES"),
    ("/export", "future-panel", "planned for a later"),
    ("/logs", "logs-panel", "RUN HISTORY"),
    ("/controls", "future-panel", "planned for a later"),
]

for theme in ("light", "dark"):
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    context.add_init_script(
        "localStorage.setItem('ls-theme', '%s');" % theme)
    page = context.new_page()
    for route, selector, text in ROUTES:
        page.goto(BASE + route, wait_until="domcontentloaded")
        page.wait_for_selector("#" + selector)
        assert text in page.inner_text("#" + selector)
        assert page.locator(".rail .nav-row").count() == 10
        assert page.locator(".legend .chip").count() == 7
        assert page.evaluate("document.documentElement.dataset.theme") == theme
    context.close()
```

Never use `wait_until="networkidle"` — `/api/stream` is endless SSE. Chromium binary:
`D:\software\Installed\Util\ungoogled-chromium_155.0.8059.79-1.1_windows_x64\chrome.exe`.

- [ ] **Step 2: Run the full verification gate**

Run each command and record real output:

```bash
python -m pytest tests -q -k dashboard
python -m pytest tests -q
node --check dashboard/static/js/shell.js
node --check dashboard/static/js/pages/overview.js
node --check dashboard/static/js/pages/progress.js
node --check dashboard/static/js/pages/results.js
node --check dashboard/static/js/pages/analysis.js
node --check dashboard/static/js/pages/logs.js
python -m pytest tests/test_dashboard_contrast.py -q
```

Expected: all green; no real GPU/SSH/subprocess action.

- [ ] **Step 3: Start the loopback server and run the browser check**

```bash
uvicorn dashboard.app:app --host 127.0.0.1 --port 8123
python tests/dashboard_browser_check.py
```

Expected: ten routes × two modes pass; DOWN is not cyan; baseline violet only on results; legend visible on every page.

- [ ] **Step 4: Commit**

```bash
git add tests/dashboard_browser_check.py
git commit -m "test(dashboard): verify ten routes in both themes"
```

---

## Self-review checklist (run before declaring the plan complete)

- **Spec coverage:** §2 decisions 1/4/6/7/8 covered by Tasks 1–3; §4 Overview/Progress/Classifier Results/Classifier Analysis/Logs by Tasks 4–8; the five later pages by Task 3 placeholders; §5 tokens by Task 1, shell/chips/legend/responsive by Task 2; §6 hard requirements by Tasks 1/2/9; §8 verification by Task 9. New backend endpoints and the five real workflow pages belong to Plans B/C, not this plan.
- **Placeholder scan:** no "TBD", "TODO", "implement later", "similar to Task N", or bare "write tests" steps.
- **Type consistency:** `Dash.onSnapshot`, `Dash.escapeHtml`, `Dash.numOrNull`, `Dash.chip`, `Dash.getJson`, `Dash.PAGES`, `Dash.LEGEND` are defined in Task 2 and used with the same names in Tasks 4–8. Section ids (`overview-panel`, `progress-panel`, `results-panel`, `analysis-panel`, `logs-panel`, `future-panel`) match between Task 3 HTML and Tasks 4–8 JS.
- **Known deviation:** self-hosted `woff2` font files are not present in the repo; `tokens.css` therefore uses a system sans/mono fallback with no CDN, as the spec permits. Record this in the execution handoff; do not silently add a CDN.
