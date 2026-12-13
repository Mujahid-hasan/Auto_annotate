"""Slice-7 browser evidence: the five Results/System pages, before and after.

Read-only against a dashboard already running on 8123:

    python -m uvicorn dashboard.app:app --host 127.0.0.1 --port 8123
    python tests/dashboard_results_check.py --label before
    python tests/dashboard_results_check.py --label after --expect-slice7

It never clicks a dashboard action that writes server data. Every export write
and every controls execute POST is fulfilled in the browser only; controlled
states are built by the real dashboard/results.py from synthetic payloads,
exactly as the server builds them from the real data.

Writes reports/figures/dashboard-results/<label>/:
  * <label>-<page>-<viewport>.png   screenshots at 1905x945 and 760x900
  * <label>-measurements.json      overflow, height, banned strings, counts

--expect-slice7 turns the measurements into assertions (the acceptance gate).
"""

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

# One matcher for the log tail, shared by routing and unrouting.
LOGS_TAIL = re.compile(r".*/api/logs\?.*")

BASE = "http://127.0.0.1:8123"
VIEWPORTS = {"desktop": (1905, 945), "narrow": (760, 900)}
REPO = Path(__file__).resolve().parent.parent
OUT = REPO / "reports" / "figures" / "dashboard-results"

_CANDIDATES = (
    os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH"),
    os.environ.get("CHROME_EXECUTABLE_PATH"),
    os.environ.get("CHROME_PATH"),
    r"D:\software\Installed\Util\chrlauncher\64\bin\chrome.exe",
    # The configured chrlauncher path is stale on this machine; the same check
    # in dashboard_browser_check.py already falls back to this installed build.
    r"D:\software\Installed\Util\ungoogled-chromium_155.0.8059.79-1.1_windows_x64\chrome.exe",
)
CHROME = next((p for p in _CANDIDATES if p and Path(p).is_file()), None)

PAGES = {
    "classifier-results": ("/classifier/results", "results-panel"),
    "classifier-analysis": ("/classifier/analysis", "analysis-panel"),
    "export": ("/export", "export-panel"),
    "logs": ("/logs", "logs-panel"),
    "controls": ("/controls", "controls-panel"),
}


def new_page(browser, width, height, theme="light"):
    context = browser.new_context(viewport={"width": width, "height": height})
    context.add_init_script(f"localStorage.setItem('ls-theme', '{theme}');")
    page = context.new_page()
    page.set_default_timeout(30000)
    page.set_default_navigation_timeout(60000)
    page.route("**/favicon.ico", lambda route: route.fulfill(status=204))
    return context, page


def settle(page, panel):
    """Wait for the shell nav, the strip and the page panel to have content."""
    page.wait_for_selector(".rail .nav-row", timeout=30000)
    page.wait_for_selector("#gpu-strip .gpu-strip-host, #gpu-strip .gpu-strip-empty",
                           timeout=30000)
    page.wait_for_function(
        "(id) => { const el = document.getElementById(id);"
        " if (!el) return false;"
        " const text = el.innerText.trim();"
        " return text.length > 0 && !/loading/i.test(text); }",
        arg=panel, timeout=60000)
    page.wait_for_timeout(400)


MEASURE_COMMON = """
() => {
  const doc = document.documentElement;
  const text = document.body.innerText || "";
  const nullWords = (text.match(/(?:^|[^\\w-])null(?:$|[^\\w-])/gi) || []).length;
  return {
    title: document.title,
    scrollWidth: doc.scrollWidth,
    clientWidth: doc.clientWidth,
    overflow: doc.scrollWidth > doc.clientWidth + 1,
    bodyHeight: document.body.scrollHeight,
    banned: {
      null: nullWords,
      not_measured: text.includes("not_measured"),
      NaN: text.includes("NaN"),
      undefined: text.includes("undefined"),
    },
    navRows: document.querySelectorAll(".rail .nav-row").length,
  };
}
"""

CONTRAST_JS = """
(selectors) => {
  const parse = (c) => {
    const m = c.match(/rgba?\\(([^)]+)\\)/);
    if (!m) return null;
    const parts = m[1].split(",").map((v) => parseFloat(v));
    return {r: parts[0], g: parts[1], b: parts[2], a: parts.length > 3 ? parts[3] : 1};
  };
  const bgOf = (el) => {
    while (el) {
      const c = parse(getComputedStyle(el).backgroundColor);
      if (c && c.a > 0.99) return c;
      el = el.parentElement;
    }
    return {r: 255, g: 255, b: 255, a: 1};
  };
  const lum = ({r, g, b}) => {
    const f = (v) => {
      v /= 255;
      return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
    };
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
  };
  const ratio = (fg, bg) => {
    const a = lum(fg), b = lum(bg);
    return Math.round(((Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)) * 100) / 100;
  };
  const out = {};
  for (const sel of selectors) {
    const el = document.querySelector(sel);
    if (!el) { out[sel] = null; continue; }
    const cs = getComputedStyle(el);
    const fg = parse(cs.color);
    out[sel] = {ratio: fg ? ratio(fg, bgOf(el)) : null, color: cs.color,
                fontSize: cs.fontSize, text: (el.innerText || "").slice(0, 60)};
  }
  return out;
}
"""

# --- before: the problem state ------------------------------------------------

BEFORE_JS = {
    "classifier-results": """
() => {
  const q = (s) => [...document.querySelectorAll(s)];
  const panel = document.getElementById("results-panel");
  const boxes = q("input[type='checkbox']");
  const accessible = (el) => {
    if (el.getAttribute("aria-label") || el.getAttribute("aria-labelledby")) return true;
    if (el.closest("label")) return true;
    if (el.id && document.querySelector(`label[for='${el.id}']`)) return true;
    return false;
  };
  const text = panel.innerText || "";
  return {
    modelSelectOptions: q("#model-select option").length,
    decisionRows: q(".results table.data tbody tr").length,
    tables: q("table.data").length,
    checkboxes: boxes.length,
    unnamedCheckboxes: boxes.filter((b) => !accessible(b)).length,
    chartSvgs: q("#results-panel svg").length,
    baselineRows: q("[data-baseline='true']").length,
    sixDecimalNumbers: (text.match(/\\d+\\.\\d{5,}/g) || []).length,
    filterControls: q("#results-panel input[type='search'], #results-panel [data-model-filter]").length,
    metricSentence: /average precision|area under/i.test(text) ? 1 : 0,
    inFlightWords: /in flight/i.test(text) ? 1 : 0,
  };
}
""",
    "classifier-analysis": """
() => {
  const q = (s) => [...document.querySelectorAll(s)];
  const panel = document.getElementById("analysis-panel");
  const titles = q("#analysis-panel h3, #analysis-panel h5").map((h) => h.innerText.trim());
  const text = panel.innerText || "";
  return {
    modelOptions: q("#analysis-model option").length,
    viewValue: (document.getElementById("analysis-view") || {}).value || "",
    titledTiles: titles.length,
    machineIdTitles: titles.filter((t) => t.includes("|")).length,
    confusionTiles: q(".cm-grid").length,
    latencyRows: q(".bar-row").length,
    prCharts: q(".pr-chart").length,
    vramTiles: q(".vram-track").length,
    perSeedDetail: q("details").length,
    notMeasuredWords: (text.match(/not_measured/g) || []).length,
  };
}
""",
    "export": """
() => {
  const q = (s) => [...document.querySelectorAll(s)];
  const text = (document.getElementById("export-panel") || document.body).innerText || "";
  const summary = document.getElementById("export-summary");
  return {
    previewRowsOnLoad: summary ? (/row count:/i.test(summary.innerText) ? 1 : 0) : 0,
    columnsOnLoad: (document.getElementById("export-columns") || {}).innerText || "",
    hashValue: (document.getElementById("export-hash") || {}).innerText || "",
    destinationValue: (document.getElementById("export-destination") || {}).innerText || "",
    noPreviewWords: /no preview yet/i.test(text) ? 1 : 0,
    recentExports: q("#export-history tbody tr").length,
    sizeWords: /\\b(KB|MB|bytes)\\b/.test(text) ? 1 : 0,
    placeholderNulls: (text.match(/\\bnull\\b/gi) || []).length,
    runDisabled: (document.getElementById("export-run") || {}).disabled,
  };
}
""",
    "logs": """
() => {
  const q = (s) => [...document.querySelectorAll(s)];
  const panel = document.getElementById("logs-panel");
  return {
    tableRows: q("#logs-panel table tbody tr").length,
    levelBadges: q("#logs-panel .log-level").length,
    severityClassRows: q("#logs-panel tbody tr td:nth-child(6)").length,
    sourceFilter: q("#logs-panel select").length,
    searchInputs: q("#logs-panel input").length,
    downloadButtons: q("#logs-panel button:not(#log-pause)").length,
    pauseButtons: q("#log-pause").length,
    expandableRows: q("#logs-panel details").length,
    auditTailRows: q("#logs-panel table").length,
    filterPlaceholder: (document.getElementById("log-filter") || {}).placeholder || "",
  };
}
""",
    "controls": """
() => {
  const q = (s) => [...document.querySelectorAll(s)];
  const panel = document.getElementById("controls-panel");
  const selects = q("#controls-panel select");
  const actionOptions = q("#ctl-action option").map((o) => o.value);
  return {
    selects: selects.length,
    decorativeSelects: selects.filter((s) => s.id !== "ctl-action").length,
    actionOptions,
    snakeCaseActions: actionOptions.filter((a) => /^[a-z]+(_[a-z]+)+$/.test(a)).length,
    groupedActions: q("#controls-panel .action-group").length,
    dangerZone: q("[data-danger-zone]").length,
    auditRows: q("#ctl-events tr").length,
    consequenceLines: q("#controls-panel .action-consequence").length,
  };
}
""",
}


def measure(page, page_key):
    data = page.evaluate(MEASURE_COMMON)
    data.update(page.evaluate(BEFORE_JS[page_key]))
    return data


def write_measurements(label, results):
    path = OUT / label / f"{label}-measurements.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(results, indent=1), encoding="utf-8")
    print("wrote", path)


def capture_before(browser, label, theme):
    results = []
    for vp, (width, height) in VIEWPORTS.items():
        for page_key, (route, panel) in PAGES.items():
            context, page = new_page(browser, width, height, theme)
            try:
                started = time.monotonic()
                page.goto(BASE + route, wait_until="domcontentloaded")
                settle(page, panel)
                elapsed = (time.monotonic() - started) * 1000
                data = measure(page, page_key)
                data.update({"state": "before", "page": page_key, "route": route,
                             "viewport": vp, "width": width, "height": height,
                             "settleMs": round(elapsed)})
                shot = OUT / label / f"{label}-{page_key}-{vp}.png"
                shot.parent.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(shot), full_page=True)
                data["screenshot"] = str(shot)
                results.append(data)
                print("[%s/%s/%s] overflow=%s w=%s/%s h=%s banned=%s settle=%sms" % (
                    label, page_key, vp, data["overflow"], data["scrollWidth"],
                    data["clientWidth"], data["bodyHeight"], data["banned"],
                    data["settleMs"]))
                print("    " + json.dumps({k: v for k, v in data.items()
                     if k not in ("state", "page", "route", "viewport", "width",
                                  "height", "screenshot", "title", "scrollWidth",
                                  "clientWidth", "overflow", "bodyHeight", "banned",
                                  "navRows", "settleMs")}))
            finally:
                context.close()
    write_measurements(label, results)


# --- after: the real pages ---------------------------------------------------

READY = {
    "classifier-results": ".rank-row",
    "classifier-analysis": ".analysis-chart",
    "export": ".export-headline, .page-state[data-state='error']",
    "logs": ".log-entry, .page-state",
    "controls": ".action-group",
}

TITLES = {
    "classifier-results": "Classifier Results",
    "classifier-analysis": "Classifier Analysis",
    "export": "Export",
    "logs": "Logs",
    "controls": "Controls",
}

AFTER_JS = {
    "classifier-results": """
() => {
  const q = (s) => [...document.querySelectorAll(s)];
  const panel = document.getElementById("results-panel");
  const text = panel.innerText || "";
  const firstTable = document.querySelector(".rank-table-block .rank-table");
  return {
    rankingRows: firstTable ? firstTable.querySelectorAll("tbody tr").length : 0,
    chartRows: q(".rank-row").length,
    baselineFirst: q(".rank-row")[0] ? q(".rank-row")[0].dataset.baseline === "true" : false,
    baselineBadges: q(".rank-row[data-baseline='true'] .rank-badge").length,
    dots: q(".rank-dot").length,
    ticks: q(".rank-tick").length,
    metricSentence: q(".metric-sentence").length,
    filterInputs: q("#rank-filter").length,
    checkboxes: q(".metric-column input").length,
    labelledCheckboxes: q(".metric-column").filter(
      (label) => (label.textContent || "").trim().length > 0 &&
                 label.querySelector("input")).length,
    tableRows: q(".rank-table tbody tr").length,
    secondaryRows: q("#rank-secondary tbody tr").length,
    apCells: q(".rank-ap").length,
    deltaCells: q(".rank-delta").length,
    betterWords: (text.match(/\\bbetter\\b/g) || []).length,
    worseWords: (text.match(/\\bworse\\b/g) || []).length,
    sixDecimals: (text.match(/\\d+\\.\\d{5,}/g) || []).length,
    settingsDrawer: q("#settings-drawer").length,
    inFlight: q(".inflight").length,
    emptyStates: q("#results-panel .page-state[data-state='empty']").length,
    state: (document.querySelector("#results-panel .page-state") || {}).dataset?.state || "",
    showAll: q("#rank-show-all").length,
  };
}
""",
    "classifier-analysis": """
() => {
  const q = (s) => [...document.querySelectorAll(s)];
  const titles = q("#analysis-panel h2, #analysis-panel h3, #analysis-panel h4")
    .map((h) => h.innerText.trim());
  const detail = document.getElementById("per-seed-detail");
  return {
    modelOptions: q("#analysis-model option").length,
    machineTitles: titles.filter((t) => t.includes("|")).length,
    prCharts: q("[data-chart='pr']").length,
    prSeries: q(".analysis-svg .chart-line").length,
    legendItems: q(".legend-item").length,
    confusionBlocks: q(".cm-block").length,
    confusionTiles: q(".cm-grid").length,
    latencyRows: q("[data-block='latency'] .bar-row").length,
    vramRows: q("[data-block='vram'] .bar-row").length,
    vramBar: q(".vram-track").length,
    perSeedClosed: detail ? !detail.open : null,
    perSeedRows: q("#per-seed-detail tbody tr").length,
    notMeasured: (document.getElementById("analysis-panel").innerText.match(/not_measured/g) || []).length,
    emptyStates: q("#analysis-panel .page-state[data-state='empty']").length,
    seedSeriesLabels: q("[data-chart='pr'] .legend-item").map((n) => n.innerText.trim()),
  };
}
""",
    "export": """
() => {
  const q = (s) => [...document.querySelectorAll(s)];
  const host = document.getElementById("export-preview-host");
  const text = (document.getElementById("export-panel") || document.body).innerText || "";
  return {
    previewState: host && host.querySelector("[data-state]")
      ? host.querySelector("[data-state]").dataset.state : "",
    headline: host && host.querySelector(".export-headline")
      ? host.querySelector(".export-headline").innerText : "",
    facts: q(".export-facts div").length,
    destination: host && host.querySelector(".export-destination code")
      ? host.querySelector(".export-destination code").innerText : "",
    columns: q(".column-chip").length,
    hashLength: host && host.querySelector(".export-hash code")
      ? host.querySelector(".export-hash code").innerText.length : 0,
    writeButton: q("#export-write").length,
    writeDisabled: (document.getElementById("export-write") || {}).disabled === true,
    staleNote: q(".stale-note").length,
    recentRows: q(".recent-exports tbody tr").length,
    recentEmpty: q(".recent-exports").length ? 0 : q("[data-state='empty']").length,
    root: (document.querySelector(".export-root code") || {}).innerText || "",
    sourceOptions: q("#export-source option").length,
    formatOptions: q("#export-format option").length,
    placeholderWords: /no preview yet|no columns yet/i.test(text) ? 1 : 0,
    emptyStates: q("#export-panel .page-state[data-state='empty']").length,
  };
}
""",
    "logs": """
() => {
  const q = (s) => [...document.querySelectorAll(s)];
  const sources = document.querySelector("#log-sources table");
  return {
    rows: q(".log-entry").length,
    levelBadges: q(".log-entry .log-level").length,
    errorBadges: q(".log-entry .log-level[data-tone='error']").length,
    warningBadges: q(".log-entry .log-level[data-tone='warning']").length,
    sourceOptions: q("#log-source-filter option").length,
    rangeOptions: q("#log-range option").length,
    liveWord: (document.getElementById("log-live") || {}).innerText || "",
    pauseWord: (document.getElementById("log-pause") || {}).innerText || "",
    copyButton: q("#log-copy").length,
    downloadButton: q("#log-download").length,
    sourcesDetails: q(".log-sources-details").length,
    sourcesColumns: sources
      ? [...sources.querySelectorAll("thead th")].map((th) => th.innerText.trim()) : [],
    noteLines: q("#log-note .log-note-line").length,
    multilineRows: q("details.log-entry").length,
    plainRows: q("div.log-entry").length,
    filters: q(".logs-toolbar input, .logs-toolbar select").length,
    emptyStates: q("#logs-panel .page-state[data-state='empty']").length,
  };
}
""",
    "controls": """
() => {
  const q = (s) => [...document.querySelectorAll(s)];
  const names = q(".action-button").map((b) => b.innerText.trim());
  return {
    groups: q(".action-group").map((g) => g.dataset.group),
    actions: names.length,
    snakeCase: names.filter((n) => /^[a-z]+(_[a-z]+)+$/.test(n)).length,
    dangerZone: q("[data-danger-zone='true']").length,
    dangerActions: q("[data-danger-zone='true'] .action-button").length,
    selects: q("#controls-panel select").length,
    historyRows: q(".history-list .history-row").length,
    historyLinks: q(".history-list a[href*='/runs?']").length,
    auditTables: q("#controls-panel table.data").length,
    consequences: q(".action-consequence").length,
    emptyStates: q("#controls-panel .page-state[data-state='empty']").length,
  };
}
""",
}

CONTRAST_SELECTORS = {
    "classifier-results": ["h1", ".nav-row", "#gpu-strip", ".metric-sentence",
                           ".rank-name", ".rank-value", ".rank-table th",
                           ".page-note", ".rank-badge", ".sort-button"],
    "classifier-analysis": ["h1", ".nav-row", ".analysis-ap", ".model-picker",
                            ".chart-question", ".cm-cell b", ".cm-share",
                            ".chart-note", ".legend-item"],
    "export": ["h1", ".nav-row", ".field-label", ".field-help", ".export-headline",
               ".export-facts dt", ".column-chip", ".export-destination code"],
    "logs": ["h1", ".nav-row", ".log-level", ".log-when", ".log-what", ".log-source",
             ".logs-notes"],
    "controls": ["h1", ".nav-row", ".action-group h3", ".group-intro",
                 ".action-button", ".action-consequence", ".history-row .run-link"],
}


def measure_after(page, page_key):
    data = page.evaluate(MEASURE_COMMON)
    data.update(page.evaluate(AFTER_JS[page_key]))
    data["contrast"] = page.evaluate(CONTRAST_JS, CONTRAST_SELECTORS[page_key])
    return data


def _no_problems(problems, where):
    assert not problems, "%s: %s" % (where, "; ".join(problems))


def _common_after(data, where, problems):
    if data["overflow"]:
        problems.append("horizontal overflow %s > %s"
                        % (data["scrollWidth"], data["clientWidth"]))
    for key, value in data["banned"].items():
        if value:
            problems.append("banned string %s=%r" % (key, value))
    for selector, value in (data.get("contrast") or {}).items():
        if value and value["ratio"] is not None and value["ratio"] < 4.5:
            problems.append("contrast %s = %s < 4.5" % (selector, value["ratio"]))


def capture_real(browser, label, theme):
    """Screenshot and measure all five pages at both viewports."""
    rows = []
    for viewport, (width, height) in VIEWPORTS.items():
        for page_key, (route, panel_selector) in PAGES.items():
            context, page = new_page(browser, width, height, theme)
            try:
                page.goto(BASE + route, wait_until="domcontentloaded")
                settle(page, panel_selector)
                page.wait_for_selector(READY[page_key].split(", ")[0], timeout=60000)
                page.wait_for_timeout(300)
                data = measure_after(page, page_key)
                shot = OUT / label / f"{label}-{page_key}-{viewport}.png"
                shot.parent.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(shot), full_page=True)
                data.update({"state": "real", "page": page_key, "route": route,
                             "viewport": viewport, "width": width, "height": height,
                             "screenshot": str(shot)})
                rows.append(data)
                print("[%s/%s/%s] overflow=%s w=%s/%s h=%s banned=%s contrast_min=%s" % (
                    label, page_key, viewport, data["overflow"], data["scrollWidth"],
                    data["clientWidth"], data["bodyHeight"], data["banned"],
                    min((v["ratio"] for v in (data.get("contrast") or {}).values()
                         if v and v["ratio"] is not None), default=None)))
            finally:
                context.close()
    write_measurements(label, rows)
    return rows


def assert_real(rows, where):
    for data in rows:
        where_one = f"{where}/{data['page']}/{data['viewport']}"
        problems = []
        _common_after(data, where_one, problems)
        if data["page"] == "classifier-results":
            if data["rankingRows"] < 2:
                problems.append("ranking has %s rows" % data["rankingRows"])
            if not data["baselineFirst"]:
                problems.append("the baseline is not pinned first in the chart")
            if not data["baselineBadges"]:
                problems.append("the baseline has no badge")
            if not data["dots"]:
                problems.append("no seed dots in the chart")
            if data["ticks"] != 5:
                problems.append("the AP scale has %s ticks" % data["ticks"])
            if not data["metricSentence"]:
                problems.append("no plain-language AP sentence")
            if data["filterInputs"] != 1:
                problems.append("no model filter")
            if data["checkboxes"] != data["labelledCheckboxes"]:
                problems.append("an unnamed metric checkbox")
            if not data["settingsDrawer"]:
                problems.append("no comparison-settings drawer")
            if data["sixDecimals"]:
                problems.append("six-decimal numbers still rendered")
            if data["chartRows"] > 16:
                problems.append("the chart is not capped: %s rows" % data["chartRows"])
        if data["page"] == "classifier-analysis":
            if data["machineTitles"]:
                problems.append("%s machine-id titles" % data["machineTitles"])
            if data["prCharts"] != 1 or data["prSeries"] != 3:
                problems.append("PR not consolidated: charts=%s series=%s" % (
                    data["prCharts"], data["prSeries"]))
            if data["confusionTiles"] > 3:
                problems.append("confusion repeated per seed: %s tiles" % data["confusionTiles"])
            if data["latencyRows"] < 3:
                problems.append("latency rows missing: %s" % data["latencyRows"])
            if data["notMeasured"]:
                problems.append("not_measured rendered")
            if data["perSeedClosed"] is not True:
                problems.append("the per-seed detail is open by default")
        if data["page"] == "export":
            if not data["headline"]:
                problems.append("no preview headline on load")
            if not data["destination"]:
                problems.append("no destination before writing")
            if data["columns"] < 1:
                problems.append("no column list")
            if data["hashLength"] != 64:
                problems.append("preview hash missing")
            if data["placeholderWords"]:
                problems.append("the old placeholder text is back")
            if not data["root"]:
                problems.append("the export root is not stated")
        if data["page"] == "logs":
            if not data["rows"]:
                problems.append("no log rows")
            if data["levelBadges"] != data["rows"]:
                problems.append("rows without a level badge: %s/%s" % (
                    data["levelBadges"], data["rows"]))
            if data["sourceOptions"] < 2:
                problems.append("no source filter options")
            if data["rangeOptions"] != 4:
                problems.append("time range options missing")
            if not data["copyButton"] or not data["downloadButton"]:
                problems.append("copy/download missing")
            if data["pauseWord"] != "Pause":
                problems.append("the tail does not start live: %r" % data["pauseWord"])
        if data["page"] == "controls":
            for group in ("annotation", "gpu", "gate", "danger"):
                if group not in data["groups"]:
                    problems.append("missing group %s: %r" % (group, data["groups"]))
            if data["snakeCase"]:
                problems.append("%s snake_case action names" % data["snakeCase"])
            if not data["dangerZone"] or not data["dangerActions"]:
                problems.append("no separated danger zone")
            if data["selects"]:
                problems.append("decorative selects are back: %s" % data["selects"])
            if data["auditTables"]:
                problems.append("the raw audit table is back")
        _no_problems(problems, where_one)


# --- per-page interaction checks --------------------------------------------

def _context(browser, width=1905, height=945):
    context, page = new_page(browser, width, height)
    page.goto(BASE + "/", wait_until="domcontentloaded")
    return context, page


def check_results(browser, label):
    from dashboard import results

    context, page = _context(browser)
    try:
        page.goto(BASE + "/classifier/results", wait_until="domcontentloaded")
        settle(page, "results-panel")
        page.wait_for_selector(".rank-row")
        # Sorting: re-clicking AP flips the order but never unpins the baseline.
        first_ap = page.eval_on_selector(
            ".rank-table-block .rank-table tbody tr:not([data-baseline]) .rank-ap",
            "el => el.innerText")
        page.click(".rank-table-block .sort-button[data-sort='ap']")
        second_ap = page.eval_on_selector(
            ".rank-table-block .rank-table tbody tr:not([data-baseline]) .rank-ap",
            "el => el.innerText")
        assert first_ap != second_ap, (first_ap, second_ap)
        assert page.eval_on_selector(
            ".rank-table-block .rank-table tbody tr:first-child",
            "el => el.dataset.baseline") == "true"
        page.click(".rank-table-block .sort-button[data-sort='model']")
        names = page.eval_on_selector(
            ".rank-table-block .rank-table",
            "table => [...table.querySelectorAll('tbody tr:not([data-baseline])')]"
            ".map((e) => e.dataset.sortModel)")
        assert names == sorted(names, key=str.lower), names
        # Filter narrows both tables and the count follows.
        total = page.locator(".rank-table tbody tr").count()
        page.fill("#rank-filter", "resnet")
        page.wait_for_timeout(200)
        shown = page.locator(".rank-table-block .rank-table tbody tr:visible").count()
        assert 0 < shown < total, (shown, total)
        assert "resnet" in page.inner_text(".rank-table-block .rank-table tbody")
        page.fill("#rank-filter", "")
        # Show all expands the capped chart.
        before = page.locator(".rank-row").count()
        page.click("#rank-show-all")
        after = page.locator(".rank-row").count()
        assert after > before, (before, after)
        # A metric checkbox hides its column and can restore it.
        page.click("#settings-drawer summary")
        headers_js = "table => table.querySelectorAll('th').length"
        headers = page.eval_on_selector(".rank-table", headers_js)
        page.click(".metric-column input[data-metric='AP_PR_AUC']")
        assert page.eval_on_selector(".rank-table", headers_js) == headers - 1
        page.click(".metric-column input[data-metric='AP_PR_AUC']")
        assert page.eval_on_selector(".rank-table", headers_js) == headers
        page.screenshot(path=str(OUT / label / f"{label}-state-results-all.png"),
                        full_page=True)
        print("[%s] results OK: sort (AP and model), baseline pinned, filter, "
              "show-all, metric checkbox toggles" % label)
    finally:
        context.close()
    check_teaching_empty(browser, label, "/classifier/results",
                         "**/api/classifier/ranking",
                         results.results_page(None),
                         "#results-panel .page-state[data-state='empty']")


def check_analysis(browser, label):
    context, page = _context(browser)
    try:
        page.goto(BASE + "/classifier/analysis", wait_until="domcontentloaded")
        settle(page, "analysis-panel")
        page.wait_for_selector(".analysis-chart")
        head_before = page.inner_text(".analysis-head h2")
        page.locator("#per-seed-detail summary").click()
        assert page.eval_on_selector("#per-seed-detail", "el => el.open") is True
        rows = page.locator("#per-seed-detail tbody tr").count()
        assert rows >= 2, rows
        page.screenshot(path=str(OUT / label / f"{label}-state-analysis-seed-detail.png"),
                        full_page=True)
        page.select_option("#analysis-model", index=1)
        page.wait_for_function(
            "(before) => { const el = document.querySelector('.analysis-head h2');"
            " return !!el && el.innerText !== before; }", arg=head_before)
        print("[%s] analysis OK: per-seed detail opens (%s rows), model switch "
              "re-renders the consolidated view" % (label, rows))
    finally:
        context.close()


def check_export(browser, label):
    from dashboard import results

    context, page = _context(browser)
    try:
        posts = []

        def preview_route(route):
            body = json.loads(route.request.post_data or "{}")
            posts.append(("preview", body))
            payload = {"status": "ok", "columns": ["ts", "source", "crop"],
                       "row_count": 42, "size_label": "3.2 KB", "size_bytes": 3277,
                       "destination": r"G:\repo\reports\exports\logs-abc.json",
                       "sha256": "a" * 64, "warning": None}
            payload["view"] = results.export_preview_view(payload, body)
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps(payload))

        def write_route(route):
            body = json.loads(route.request.post_data or "{}")
            posts.append(("write", body))
            payload = {"status": "ok", "destination": r"G:\repo\reports\exports\logs-abc.json",
                       "row_count": 42, "warning": None,
                       "view": results.export_written_view(
                           {"status": "ok", "row_count": 42,
                            "destination": r"G:\repo\reports\exports\logs-abc.json"})}
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps(payload))

        page.route("**/api/export/preview", preview_route)
        page.route("**/api/export", write_route)
        page.goto(BASE + "/export", wait_until="domcontentloaded")
        settle(page, "export-panel")
        page.wait_for_selector(".export-headline")
        # The page previews the defaults by itself.
        assert posts and posts[0][0] == "preview", posts
        assert page.inner_text(".export-headline").startswith("42 rows")
        # Changing a setting makes the preview stale and blocks the write.
        page.select_option("#export-format", "csv")
        page.wait_for_selector(".stale-note")
        assert page.locator("#export-write").is_disabled()
        page.click("#export-preview")
        page.wait_for_function(
            "() => !document.querySelector('#export-write')?.disabled")
        page.click("#export-write")
        page.wait_for_selector("[data-state='written']")
        assert posts[-1][0] == "write"
        assert posts[-1][1]["confirm"] is True
        assert posts[-1][1]["sha256"] == "a" * 64
        page.screenshot(path=str(OUT / label / f"{label}-state-export-written.png"),
                        full_page=True)
        # Error then retry against the mocked endpoint.
        page.unroute("**/api/export/preview")
        page.route("**/api/export/preview", lambda route: route.abort())
        page.click("#export-preview")
        page.wait_for_selector("[data-state='error']")
        assert page.locator("#export-preview-retry").count() == 1
        page.unroute("**/api/export/preview")
        page.route("**/api/export/preview", preview_route)
        page.click("#export-preview-retry")
        page.wait_for_selector(".export-headline")
        print("[%s] export OK: auto-preview, stale guard, mocked write with the "
              "previewed hash, error -> retry" % label)
    finally:
        context.close()


def check_logs(browser, label):
    context, page = _context(browser)
    try:
        requests = []
        page.on("request", lambda request: requests.append(request.url)
                if "/api/logs?" in request.url else None)
        page.goto(BASE + "/logs", wait_until="domcontentloaded")
        settle(page, "logs-panel")
        page.wait_for_selector(".log-entry")
        seen = len(requests)
        page.wait_for_timeout(6000)
        assert len(requests) > seen, (seen, len(requests))  # the tail is live
        page.click("#log-pause")
        assert page.inner_text("#log-pause") == "Resume"
        # The badge is styled uppercase, so compare the word, not its casing.
        assert page.inner_text("#log-live").strip().lower() == "paused"
        paused_at = len(requests)
        page.wait_for_timeout(6500)
        assert len(requests) == paused_at, (paused_at, len(requests))
        page.click("#log-pause")
        page.wait_for_timeout(1500)
        assert len(requests) > paused_at, (paused_at, len(requests))
        # Search keeps only matching rows, and a nonsense needle empties them.
        page.fill("#log-search", "sealed")
        page.wait_for_timeout(200)
        rows = page.locator(".log-entry").count()
        assert rows and all("sealed" in page.locator(".log-entry").nth(i).inner_text().lower()
                            for i in range(rows)), rows
        page.fill("#log-search", "zzz-no-such-entry")
        page.wait_for_timeout(200)
        assert page.locator(".log-entry").count() == 0
        page.fill("#log-search", "")
        # The level filter shows that level only (picked from the rows on screen).
        present = {word.lower() for word in
                   page.locator(".log-entry .log-level").all_inner_texts()}
        level = next((name for name in ("Error", "Warning", "Info")
                      if name.lower() in present), "Info")
        page.select_option("#log-level-filter", level)
        page.wait_for_timeout(200)
        shown = page.locator(".log-entry .log-level").all_inner_texts()
        assert shown and all(word.lower() == level.lower() for word in shown), (level, shown[:3])
        page.select_option("#log-level-filter", "")
        # Time range is a server request and the note explains undated rows.
        page.select_option("#log-range", "1h")
        page.wait_for_function(
            "() => [...document.querySelectorAll('#log-note .log-note-line')]"
            ".some((n) => /time range hides/i.test(n.innerText))")
        assert "range=1h" in requests[-1]
        # Back to all time (the stored logs are weeks old, so 1 h is empty),
        # then Show older and, for a multi-line message, row expansion.
        page.select_option("#log-range", "all")
        page.wait_for_selector(".log-entry")
        more = page.locator("#log-more")
        if more.count():
            before = page.locator(".log-entry").count()
            more.click()
            assert page.locator(".log-entry").count() > before
        multiline = page.locator("details.log-entry summary")
        if multiline.count():
            multiline.first.click()
            assert page.locator("details.log-entry[open] .log-detail").first.is_visible()
        else:
            assert page.locator("div.log-entry").count() > 0
        # Download the shown rows.
        with page.expect_download() as download_info:
            page.click("#log-download")
        assert download_info.value.suggested_filename == "logs-tail.tsv"
        page.screenshot(path=str(OUT / label / f"{label}-state-logs-paused.png"),
                        full_page=True)
        print("[%s] logs OK: live tail, Pause stops every request, Resume "
              "restarts it, search/level/range filters, Show older, expansion, "
              "download" % label)
    finally:
        context.close()


def check_controls(browser, label):
    from dashboard import results

    context, page = _context(browser)
    try:
        posts = []

        def preview_route(route):
            body = json.loads(route.request.post_data or "{}")
            posts.append(("preview", body))
            payload = {"action": body["action"],
                       "argv": ["powershell", "-NoProfile", "-File",
                                "scripts/launch_gpu.ps1"],
                       "checks": {"gpus": ["1", "2"], "port": 9013},
                       "preview_sha256": "b" * 64, "answer_file": None}
            payload["view"] = results.control_preview_view(payload)
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps(payload))

        def execute_route(route):
            body = json.loads(route.request.post_data or "{}")
            posts.append(("execute", body))
            record = {"target": body.get("preview", {}).get("action"),
                      "result": "ok", "stdout": "done"}
            record["view"] = results.control_result_view(record)
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps(record))

        page.route("**/api/workflows/controls/preview", preview_route)
        page.route("**/api/workflows/controls/execute", execute_route)
        page.goto(BASE + "/controls", wait_until="domcontentloaded")
        settle(page, "controls-panel")
        page.wait_for_selector(".action-group")
        # Selecting a mutating action shows its consequence and a preview step.
        page.click(".action-button[data-action='stop_annotate']")
        page.wait_for_selector(".action-consequence")
        assert "Stops the scheduled annotation task" in page.inner_text(".action-consequence")
        page.click("#ctl-preview")
        page.wait_for_selector("#ctl-confirm")
        assert page.inner_text(".preview-headline") == "Will run: Stop annotation"
        assert page.locator(".preview-hash code").inner_text() == "b" * 64
        page.click("#ctl-confirm")
        page.wait_for_selector(".action-result")
        preview_post = next(body for kind, body in posts if kind == "preview")
        execute_post = next(body for kind, body in posts if kind == "execute")
        assert preview_post["action"] == "stop_annotate"
        assert "view" not in execute_post["preview"]
        assert execute_post["confirm"] is True
        # The gate action is the only one with option fields.
        page.click(".action-button[data-action='open_gate']")
        page.wait_for_selector("[data-option='class']")
        assert page.locator("[data-option]").count() == 2
        # A read-only action previews and then runs in one step.
        posts.clear()
        page.click(".action-button[data-action='gpu_status']")
        page.click("#ctl-preview")
        page.wait_for_selector(".action-result")
        kinds = [kind for kind, _ in posts]
        assert kinds == ["preview", "execute"], kinds
        page.screenshot(path=str(OUT / label / f"{label}-state-controls-confirmed.png"),
                        full_page=True)
        print("[%s] controls OK: named grouped actions, consequence, preview -> "
              "confirm (mocked), gate options only for the gate, read-only "
              "runs in one step" % label)
    finally:
        context.close()


def check_controls_history(browser, label):
    from dashboard import results, runs
    from dashboard.actions import COMMANDS, DISPLAY_ONLY_ACTIONS

    now = "2026-12-10T08:00:00+00:00"
    events = [
        {"ts": "2026-12-10T07:00:00+00:00", "action": "execute",
         "target": "start_annotate", "result": "ok"},
        {"ts": "2026-12-10T07:30:00+00:00", "action": "execute",
         "target": "stop_annotate", "result": "ok"},
    ]
    run_list = runs.build_runs(events, now_ts=now)
    payload = results.controls_page(run_list, now, tuple(COMMANDS),
                                    DISPLAY_ONLY_ACTIONS, ("telehandler",),
                                    ("07-verdict",))
    context, page = new_page(browser, 1905, 945)
    try:
        page.route("**/api/controls", lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(payload)))
        page.route("**/api/stream", lambda route: route.abort())
        page.goto(BASE + "/controls", wait_until="domcontentloaded")
        page.wait_for_selector(".history-list .history-row")
        assert page.locator(".history-list a[href*='/runs?']").count() >= 1
        page.screenshot(path=str(OUT / label / f"{label}-state-controls-history.png"),
                        full_page=True)
        print("[%s] controls history OK: summary rows link the run reports" % label)
    finally:
        context.close()


def check_export_history(browser, label):
    from dashboard import results

    now = "2026-12-10T08:00:00+00:00"
    events = [{"ts": "2026-12-10T07:00:00+00:00", "action": "export",
               "status": "ok", "source": "logs", "format": "json", "rows": 12,
               "destination": r"G:\repo\reports\exports\logs-a.json"}]
    payload = results.export_page(events=events, now=now)
    preview = {"status": "ok", "columns": ["ts", "source"], "row_count": 12,
               "size_label": "1.2 KB", "size_bytes": 1229,
               "destination": r"G:\repo\reports\exports\logs-a.json",
               "sha256": "c" * 64, "warning": None}
    preview["view"] = results.export_preview_view(
        preview, {"source": "logs", "format": "json", "filter_field": None,
                  "filter_value": None})
    context, page = new_page(browser, 1905, 945)
    try:
        page.route("**/api/export/options", lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(payload)))
        page.route("**/api/export/preview", lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(preview)))
        page.route("**/api/stream", lambda route: route.abort())
        page.goto(BASE + "/export", wait_until="domcontentloaded")
        page.wait_for_selector(".recent-exports tbody tr")
        assert page.locator(".recent-exports tbody tr").count() == 1
        assert "logs-a.json" in page.inner_text(".recent-exports")
        page.screenshot(path=str(OUT / label / f"{label}-state-export-recent.png"),
                        full_page=True)
        print("[%s] export history OK: recent export with its destination" % label)
    finally:
        context.close()


def check_teaching_empty(browser, label, route, pattern, payload, selector):
    context, page = new_page(browser, 1905, 945)
    try:
        page.route(pattern, lambda route: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(payload)))
        page.route("**/api/stream", lambda route: route.abort())
        page.goto(BASE + route, wait_until="domcontentloaded")
        page.wait_for_selector(selector)
        assert page.locator(selector + " a").count() >= 1
        print("[%s] %s empty state teaches with an action" % (label, route))
    finally:
        context.close()


def check_logs_empty(browser, label):
    from dashboard import results
    payload = {"logs": [], "history": [], "undated": 0, "range": "all",
               "view": results.logs_page({"logs": [], "history": []})}
    check_teaching_empty(browser, label, "/logs", LOGS_TAIL, payload,
                         "#logs-panel .page-state[data-state='empty']")


def check_analysis_empty(browser, label):
    from dashboard import results
    check_teaching_empty(browser, label, "/classifier/analysis",
                         "**/api/classifier/analysis*", results.analysis_page(None),
                         "#analysis-panel .page-state[data-state='empty']")


def check_results_error(browser, label):
    context, page = new_page(browser, 1905, 945)
    try:
        page.route("**/api/classifier/ranking", lambda route: route.abort())
        page.route("**/api/stream", lambda route: route.abort())
        page.goto(BASE + "/classifier/results", wait_until="domcontentloaded")
        page.wait_for_selector("#results-panel .page-state[data-state='error']")
        assert page.locator("#results-retry").count() == 1
        page.unroute("**/api/classifier/ranking")
        page.click("#results-retry")
        page.wait_for_selector(".rank-row")
        print("[%s] results error/retry OK: failure teaches, Retry recovers" % label)
    finally:
        context.close()


def check_logs_error(browser, label):
    context, page = new_page(browser, 1905, 945)
    try:
        page.route(LOGS_TAIL, lambda route: route.abort())
        page.route("**/api/stream", lambda route: route.abort())
        page.goto(BASE + "/logs", wait_until="domcontentloaded")
        page.wait_for_selector("#logs-panel .page-state[data-state='error']")
        assert page.locator("#logs-retry").count() == 1
        page.unroute(LOGS_TAIL)
        page.click("#logs-retry")
        page.wait_for_selector(".log-entry")
        print("[%s] logs error/retry OK: failure teaches, Retry recovers" % label)
    finally:
        context.close()


def run_after(browser, label, theme):
    rows = capture_real(browser, label, theme)
    assert_real(rows, label)
    check_results(browser, label)
    check_analysis(browser, label)
    check_export(browser, label)
    check_logs(browser, label)
    check_controls(browser, label)
    check_controls_history(browser, label)
    check_export_history(browser, label)
    check_analysis_empty(browser, label)
    check_logs_empty(browser, label)
    check_results_error(browser, label)
    check_logs_error(browser, label)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", required=True, help="before|after|after-dark")
    parser.add_argument("--expect-slice7", action="store_true",
                        help="assert the slice-7 acceptance gates")
    parser.add_argument("--theme", default="light", choices=("light", "dark"))
    args = parser.parse_args()
    if not CHROME:
        raise RuntimeError("No existing Chromium executable in " + repr(_CANDIDATES))
    OUT.mkdir(parents=True, exist_ok=True)
    if str(REPO) not in sys.path:
        sys.path.insert(0, str(REPO))
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=CHROME)
        try:
            if args.expect_slice7:
                run_after(browser, args.label, args.theme)
            else:
                capture_before(browser, args.label, args.theme)
        finally:
            browser.close()


if __name__ == "__main__":
    sys.exit(main())
