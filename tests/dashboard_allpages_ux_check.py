"""Browser check for the all-pages dashboard UX restructure (design 9.2, 9.3).

Runs against a live dashboard (default ``http://127.0.0.1:8138``) with
Playwright at 1905x945 and 760x900, light and dark, and asserts for the 12
non-Experiment pages (``/``, ``/annotation``, ``/crop-verification``,
``/inference``, ``/controls``, ``/classifier/results``,
``/classifier/analysis``, ``/export``, ``/progress``, ``/runs``, ``/logs``,
``/compute``):

* no horizontal overflow;
* no banned strings (the word ``null``, ``not_measured``, ``NaN``,
  ``undefined``);
* key-text contrast >= 4.5:1 (``h1``, ``.nav-row``, ``.nav-group``,
  ``#gpu-strip``, ``body``);
* the nav has 5 groups plus the ungrouped Overview row, and no duplicate
  labels;
* exactly one ``h1``, equal to the manifest title;
* no lede longer than 25 words;
* no question-mark heading;
* Logs: no expanded ``<details>`` on load, and no single-line row is a
  ``<details>``;
* Compute: no chart heading contains ``?``;
* Progress: a finished attempt shows no hardware fact;
* Overview: no GPU number outside the attention line.

The budget table from design 9.3 is measured on the desktop light pass and
asserted, so undoing a cut fails the check. With ``--measurements`` the
readings and the budget table are written as JSON; with ``--shots`` one
screenshot per page, viewport and theme is written, plus the Runs report and
the Logs page with an error filter when the data allows them.

The Experiment group (``/experiment``, ``/experiment/run``,
``/experiment/compare``, ``/experiment/single``) is covered by
``tests/dashboard_experiment_ux_check.py`` and is not repeated here.

Usage::

    python tests/dashboard_allpages_ux_check.py
    python tests/dashboard_allpages_ux_check.py --shots reports/figures/dashboard-allpages-ux-audit/final --measurements reports/figures/dashboard-allpages-ux-audit/final/measurements.json
    python tests/dashboard_allpages_ux_check.py --base http://127.0.0.1:8138
"""

import argparse
import json
import os
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright

DEFAULT_BASE = "http://127.0.0.1:8138"
VIEWPORTS = {"desktop": (1905, 945), "narrow": (760, 900)}
THEMES = ("light", "dark")

# The 12 non-Experiment pages, in rail order with the detail page last.
ROUTES = (
    "/", "/annotation", "/crop-verification", "/inference", "/controls",
    "/classifier/results", "/classifier/analysis", "/export", "/progress",
    "/runs", "/logs", "/compute",
)

# What says the page module has rendered its first real content: waiting on
# the pending skeleton alone can read a page mid-flight.
READY = {
    "/": "#job-host h2",
    "/annotation": ".form-page, #annotation-panel .page-state",
    "/crop-verification": ".form-page, #crop-verification-panel .page-state",
    "/inference": ".form-page, #inference-panel .page-state",
    "/controls": ".action-group, #controls-panel .page-state",
    "/classifier/results": ".rank-row, #results-panel .page-state[data-state='error'], #results-panel .page-state[data-state='empty']",
    "/classifier/analysis": ".analysis-chart, #analysis-panel .page-state[data-state='error'], #analysis-panel .page-state[data-state='empty']",
    "/export": ".export-headline, #export-panel .form-page, #export-panel .page-state[data-state='error'], #export-panel .page-state[data-state='empty']",
    "/progress": ".run-row, .runs-title, #progress-panel .page-state",
    "/runs": ".runs-filters, .runs-title, #runs-panel .page-state",
    "/logs": ".log-entry, #logs-panel .page-state[data-state='error'], #logs-panel .page-state[data-state='empty']",
    "/compute": ".compute-host, .compute-empty, #compute-panel .compute-error",
}

_CANDIDATES = (
    os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH"),
    os.environ.get("CHROME_EXECUTABLE_PATH"),
    os.environ.get("CHROME_PATH"),
    r"D:\software\Installed\Util\chrlauncher\64\bin\chrome.exe",
    # Stale global path on this machine; the same fallback the other checks use.
    r"D:\software\Installed\Util\ungoogled-chromium_155.0.8059.79-1.1_windows_x64\chrome.exe",
)
CHROME = next((p for p in _CANDIDATES if p and Path(p).is_file()), None)

# Design 9.3: (page, metric, budget). Measured on the desktop light pass.
BUDGETS = (
    ("/", "chars", 600),
    ("/runs", "chars", 900),
    ("/progress", "chars", 3600),
    ("/progress", "progressButtons", 0),
    ("/compute", "chars", 2200),
    ("/compute", "computeQuestionHeadings", 0),
    ("/logs", "chars", 9000),
    ("/logs", "details", 40),
    ("/logs", "logsSourceColumns", 4),
    ("/controls", "chars", 800),
    ("/controls", "controlsGroupIntros", 1),
    ("/crop-verification", "resultEmptyLines", 3),
    ("/annotation", "resultEmptyLines", 3),
    ("/inference", "resultEmptyLines", 3),
    ("/inference", "inferenceModelDisclosures", 1),
    ("/export", "exportWriteButtons", 1),
    ("/export", "exportDestinations", 1),
    ("/classifier/results", "classifierMetricSentences", 0),
    ("*", "navRows", 14),
)

# The design's "Today" column, before the restructure: kept beside the measured
# after value so the budget table reads before -> budget -> after in one place.
BEFORE = {
    ("/", "chars"): 764,
    ("/runs", "chars"): 985,
    ("/progress", "chars"): 4996,
    ("/progress", "progressButtons"): 17,
    ("/compute", "chars"): 2593,
    ("/compute", "computeQuestionHeadings"): 8,
    ("/logs", "chars"): 15727,
    ("/logs", "details"): 201,
    ("/logs", "logsSourceColumns"): 5,
    ("/controls", "chars"): 1122,
    ("/controls", "controlsGroupIntros"): 4,
    ("/crop-verification", "resultEmptyLines"): 4,
    ("/annotation", "resultEmptyLines"): 4,
    ("/inference", "resultEmptyLines"): 4,
    ("/inference", "inferenceModelDisclosures"): 2,
    ("/export", "exportWriteButtons"): 2,
    ("/export", "exportDestinations"): 3,
    ("/classifier/results", "classifierMetricSentences"): 2,
    ("*", "navRows"): 15,
}

# The hardware fact rows Progress may print for a live attempt only (O3).
HARDWARE_FACTS = {"GPUS IN USE", "VRAM USED", "RAM USED"}


def chromium():
    if not CHROME:
        raise RuntimeError("No existing Chromium executable in " + repr(_CANDIDATES))
    return CHROME


def slug(route):
    return "root" if route == "/" else route.strip("/").replace("/", "-")


# --- Measuring ---------------------------------------------------------------

MEASURE_JS = r"""
() => {
  const doc = document.documentElement;
  const text = document.body.innerText || "";
  const q = (s) => [...document.querySelectorAll(s)];
  const nullWords = (text.match(/(?:^|[^\w-])null(?:$|[^\w-])/gi) || []).length;
  const headings = q("h1,h2,h3,h4,h5,h6").map((h) => ({
    tag: h.tagName.toLowerCase(),
    text: (h.innerText || "").trim().replace(/\s+/g, " "),
  }));
  const navRows = q(".rail .nav-row").map((a) => a.innerText.trim());
  // textContent: the group label is uppercased by CSS, its manifest name is not.
  const navGroups = q(".rail .nav-group").map((g) => g.textContent.trim());
  const h1 = q("h1").map((h) => h.innerText.trim());
  const ledes = q(".lede").map((l) => (l.innerText || "").trim());
  const overview = document.getElementById("overview-panel");
  let overviewOutside = "";
  let overviewAttention = "";
  if (overview) {
    const attention = overview.querySelector(".attention-line");
    overviewAttention = attention ? (attention.innerText || "") : "";
    const clone = overview.cloneNode(true);
    clone.querySelectorAll(".attention-line").forEach((el) => el.remove());
    overviewOutside = clone.innerText || clone.textContent || "";
  }
  const gpuNumber = /(?:\bGPU\b|\bVRAM\b|graphics)[^.\n]{0,24}\d|\d+(?:\.\d+)?\s*(?:°C|MiB|GiB|GB\/s|W\b)/i;
  const teaching = q(".teaching-empty")
    .filter((el) => el.offsetParent !== null || el.getClientRects().length)
    .map((el) => [...el.children].filter(
      (child) => (child.innerText || child.textContent || "").trim()).length);
  const shellButtons = new Set(["collapse-toggle", "theme-toggle"]);
  const pageButtons = q("button").filter((b) => !shellButtons.has(b.id));
  return {
    chars: text.length,
    height: document.body.scrollHeight,
    scrollWidth: doc.scrollWidth,
    clientWidth: doc.clientWidth,
    overflow: doc.scrollWidth > doc.clientWidth + 1,
    banned: {
      null: nullWords,
      not_measured: text.includes("not_measured"),
      NaN: text.includes("NaN"),
      undefined: text.includes("undefined"),
    },
    h1,
    headings,
    questionHeadings: headings.filter((h) => h.text.includes("?")).map((h) => h.text),
    ledes: ledes.map((l) => ({text: l, words: l ? l.split(/\s+/).length : 0})),
    nav: {
      rows: navRows,
      groups: navGroups,
      duplicateRows: navRows.filter((v, i) => navRows.indexOf(v) !== i),
      duplicateGroups: navGroups.filter((v, i) => navGroups.indexOf(v) !== i),
      firstRow: navRows[0] || "",
    },
    details: q("details").length,
    detailsOpen: q("details[open]").length,
    logDetails: q("#log-rows details.log-entry").length,
    logDetailsNotMultiline: q("#log-rows details.log-entry:not(.log-multiline)").length,
    logDetailsWithoutDetail: q("#log-rows details.log-entry")
      .filter((d) => !((d.querySelector(".log-detail") || {}).textContent || "")
        .includes("\n")).length,
    computeChartLabels: q("#compute-panel .chart-label").map((el) => el.innerText.trim()),
    computeQuestionHeadings: q("#compute-panel .chart-question").length,
    overview: {
      attention: overviewAttention,
      outside: overviewOutside,
      gpuOutsideAttention: overviewOutside.match(gpuNumber) || null,
      computeWidget: !!(overview && overview.querySelector("#compute-widget")),
      metricRows: overview ? overview.querySelectorAll("[data-metric]").length : 0,
    },
    progressButtons: pageButtons.length,
    logsSourceColumns: q("#log-sources table thead th").length,
    controlsGroupIntros: q(".group-intro").length,
    resultEmptyLines: teaching.length ? Math.max(...teaching) : 0,
    inferenceModelDisclosures: q("#inference-panel details.form-advanced").filter(
      (d) => /model|server/i.test(
        ((d.querySelector("summary") || {}).innerText || ""))).length,
    exportWriteButtons: q("#export-panel button").filter(
      (b) => /^write\b/i.test((b.innerText || "").trim())).length,
    exportDestinations: (text.match(/reports[\\/]exports/g) || []).length,
    classifierMetricSentences: q("#results-panel .metric-sentence")
      .filter((el) => !el.closest("details")).length,
    classifierMetricSentencesInHelp: q("#results-panel .metric-sentence")
      .filter((el) => el.closest("details")).length,
  };
}
"""

CONTRAST_JS = r"""
(selectors) => {
  const parse = (c) => {
    const m = c.match(/rgba?\(([^)]+)\)/);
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

CONTRAST_SELECTORS = ["h1", ".nav-row", ".nav-group", "#gpu-strip", "body"]


def manifest(base):
    """route -> manifest title, straight from /api/nav (the one manifest)."""
    with urllib.request.urlopen(base + "/api/nav", timeout=15) as response:
        payload = json.load(response)
    return {page["route"]: page["title"] for page in payload["pages"]}


def settle(page, route):
    page.wait_for_function(
        """() => {
            const p = document.querySelector('#page-panels .pending');
            return !p || !/Loading/i.test(p.innerText);
        }""", timeout=30000)
    page.wait_for_selector(READY[route], timeout=60000)
    # Attached, not visible: below 900 px the rail starts collapsed.
    page.wait_for_selector(".rail .nav-row", state="attached", timeout=30000)
    # Async fills (nav, strip, run list) land just after the first render.
    page.wait_for_timeout(1200)


def assert_reading(data, title, where):
    """Every page gate from design 9.2 that does not need an interaction."""
    problems = []
    if data["overflow"]:
        problems.append("horizontal overflow %s > %s"
                        % (data["scrollWidth"], data["clientWidth"]))
    for key, value in data["banned"].items():
        if value:
            problems.append("banned string %s=%r" % (key, value))
    if len(data["h1"]) != 1:
        problems.append("h1 count %s: %r" % (len(data["h1"]), data["h1"]))
    elif data["h1"][0] != title:
        problems.append("h1 %r != manifest title %r" % (data["h1"][0], title))
    if len(data["nav"]["groups"]) != 5:
        problems.append("nav groups %r" % (data["nav"]["groups"],))
    else:
        expected = ["Work", "Experiment", "Results", "Monitor", "Compute"]
        if data["nav"]["groups"] != expected:
            problems.append("nav groups %r != %r"
                            % (data["nav"]["groups"], expected))
    if len(data["nav"]["rows"]) != 14:
        problems.append("nav rows %s" % len(data["nav"]["rows"]))
    if data["nav"]["firstRow"] != "Overview":
        problems.append("first nav row %r" % data["nav"]["firstRow"])
    if data["nav"]["duplicateRows"]:
        problems.append("duplicate nav labels %r" % data["nav"]["duplicateRows"])
    if data["nav"]["duplicateGroups"]:
        problems.append("duplicate nav groups %r" % data["nav"]["duplicateGroups"])
    long_ledes = [entry for entry in data["ledes"] if entry["words"] > 25]
    if long_ledes:
        problems.append("lede over 25 words: %r" % long_ledes)
    if data["questionHeadings"]:
        problems.append("question headings %r" % data["questionHeadings"])
    for selector, value in data["contrast"].items():
        if value is None:
            problems.append("contrast selector missing: %s" % selector)
        elif value["ratio"] is not None and value["ratio"] < 4.5:
            problems.append("contrast %s = %s < 4.5" % (selector, value["ratio"]))
    assert not problems, "%s: %s" % (where, "; ".join(problems))
    # A blank page would pass the string gates for the wrong reason.
    assert data["chars"] > 0, where


def assert_page_specific(data, route, where):
    if route == "/logs":
        assert data["detailsOpen"] == 0, (where, "expanded details on load",
                                          data["detailsOpen"])
        assert data["logDetailsNotMultiline"] == 0, (
            where, "single-line row rendered as <details>",
            data["logDetailsNotMultiline"])
        assert data["logDetailsWithoutDetail"] == 0, (
            where, "multiline row without a multi-line detail",
            data["logDetailsWithoutDetail"])
    if route == "/compute":
        assert not [label for label in data["computeChartLabels"] if "?" in label], (
            where, data["computeChartLabels"])
    if route == "/":
        assert data["overview"]["gpuOutsideAttention"] is None, (
            where, "GPU number outside the attention line",
            data["overview"]["gpuOutsideAttention"])
        assert data["overview"]["computeWidget"] is False, where
        assert data["overview"]["metricRows"] == 0, where


def check_progress_finished(page, where):
    """Select a finished attempt: its facts carry no GPU/VRAM/RAM row (O3)."""
    page.wait_for_selector("#progress-runs .run-row", timeout=60000)
    rows = page.locator("#progress-runs .run-row")
    finished = []
    for index in range(rows.count()):
        row = rows.nth(index)
        status = row.locator(".run-status").inner_text().strip().upper()
        if status not in ("RUNNING", "STALLED"):
            finished.append((index, row.get_attribute("data-run")))
    assert finished, (where, "no finished attempt to read")
    index, run_id = finished[0]
    rows.nth(index).click()
    page.wait_for_function(
        """(id) => {
            const row = document.querySelector('#progress-runs .run-row[aria-current="true"]');
            const title = document.querySelector('#progress-facts .facts-title');
            return row && row.dataset.run === id && title &&
                title.textContent.trim().length > 1;
        }""", arg=run_id, timeout=30000)
    labels = [label.strip().upper() for label in page.locator(
        "#progress-facts .progress-fact .k").all_inner_texts()]
    leaked = [label for label in labels if label in HARDWARE_FACTS]
    assert not leaked, (where, run_id, leaked)
    return {"run": run_id, "facts": labels}


# --- Main --------------------------------------------------------------------

def budget_row(name, metric, actual, budget):
    return {"name": name, "metric": metric,
            "before": BEFORE.get((name, metric)),
            "budget": budget, "actual": actual, "pass": actual <= budget}


def check(browser, base, manifest_titles, shots_dir):
    readings = []
    extras = {}
    for viewport, (width, height) in VIEWPORTS.items():
        for theme in THEMES:
            context = browser.new_context(viewport={"width": width, "height": height})
            context.add_init_script(
                "localStorage.setItem('ls-theme', '%s');" % theme)
            page = context.new_page()
            page.set_default_timeout(30000)
            page.set_default_navigation_timeout(60000)
            page.route("**/favicon.ico", lambda route: route.fulfill(status=204))
            try:
                for route in ROUTES:
                    where = "%s/%s/%s" % (viewport, theme, route)
                    page.goto(base + route, wait_until="domcontentloaded")
                    settle(page, route)
                    data = page.evaluate(MEASURE_JS)
                    data["contrast"] = page.evaluate(
                        CONTRAST_JS, CONTRAST_SELECTORS)
                    assert_reading(data, manifest_titles[route], where)
                    assert_page_specific(data, route, where)
                    reading = {"route": route, "viewport": viewport,
                               "theme": theme, **data}
                    if route == "/progress":
                        reading["finishedAttempt"] = check_progress_finished(
                            page, where)
                    if shots_dir:
                        path = Path(shots_dir) / (
                            "%s-%s-%s.png" % (slug(route), viewport, theme))
                        page.screenshot(path=str(path), full_page=True)
                        reading["screenshot"] = str(path)
                    readings.append(reading)
                    print("[%s] %-24s chars=%-6s nav=%s details=%s open=%s"
                          % (where, route, data["chars"],
                             len(data["nav"]["rows"]), data["details"],
                             data["detailsOpen"]))
                # The two narrative acceptance shots on the desktop light pass.
                if viewport == "desktop" and theme == "light" and shots_dir:
                    page.goto(base + "/runs", wait_until="domcontentloaded")
                    settle(page, "/runs")
                    hrefs = page.eval_on_selector_all(
                        "#runs-panel a[href*='run=']",
                        "els => els.map((el) => el.getAttribute('href'))")
                    if hrefs:
                        page.goto(base + hrefs[0], wait_until="domcontentloaded")
                        page.wait_for_selector("#runs-panel .run-report",
                                               timeout=60000)
                        path = Path(shots_dir) / "runs-report-desktop-light.png"
                        page.screenshot(path=str(path), full_page=True)
                        extras["runsReport"] = str(path)
                    page.goto(base + "/logs", wait_until="domcontentloaded")
                    settle(page, "/logs")
                    options = page.eval_on_selector_all(
                        "#log-level-filter option",
                        "els => els.map((el) => el.value).filter(Boolean)")
                    error_option = next(
                        (value for value in options if value.lower() == "error"), None)
                    if error_option:
                        page.select_option("#log-level-filter", error_option)
                        page.wait_for_timeout(500)
                        path = Path(shots_dir) / "logs-error-desktop-light.png"
                        page.screenshot(path=str(path), full_page=True)
                        extras["logsErrorFilter"] = str(path)
            finally:
                context.close()
    return readings, extras


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default=DEFAULT_BASE,
                        help="the live dashboard (default %(default)s)")
    parser.add_argument("--shots", default="",
                        help="write the acceptance screenshots here")
    parser.add_argument("--measurements", default="",
                        help="write the readings and budgets here (JSON)")
    args = parser.parse_args()
    base = args.base.rstrip("/")
    shots_dir = Path(args.shots) if args.shots else None
    if shots_dir:
        shots_dir.mkdir(parents=True, exist_ok=True)
    titles = manifest(base)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=chromium())
        try:
            readings, extras = check(browser, base, titles, shots_dir)
        finally:
            browser.close()

    desktop_light = {(entry["route"], entry["viewport"], entry["theme"]): entry
                     for entry in readings}
    budgets = []
    for name, metric, budget in BUDGETS:
        if name == "*":
            actual = max(len(entry["nav"]["rows"]) for entry in readings)
        else:
            entry = desktop_light[(name, "desktop", "light")]
            actual = entry[metric]
        budgets.append(budget_row(name, metric, actual, budget))
    failed = [row for row in budgets if not row["pass"]]
    for row in budgets:
        print("BUDGET %-24s %-24s actual=%-6s budget=%-5s %s" % (
            row["name"], row["metric"], row["actual"], row["budget"],
            "pass" if row["pass"] else "OVER"))

    payload = {
        "base": base,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "routes": list(ROUTES),
        "manifest": titles,
        "budgets": budgets,
        "extras": extras,
        "readings": readings,
    }
    if args.measurements:
        path = Path(args.measurements)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, indent=1), encoding="utf-8")
        print("wrote", path)
    assert not failed, "budgets over: %r" % [
        (row["name"], row["metric"], row["actual"], row["budget"]) for row in failed]
    print("all-pages UX check OK: %d page readings, %d budgets"
          % (len(readings), len(budgets)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
