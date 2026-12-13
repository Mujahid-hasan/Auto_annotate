"""Runs (/runs) slice-5 browser evidence: screenshots + DOM measurements.

Read-only against a dashboard already running on 8123:

    python -m uvicorn dashboard.app:app --host 127.0.0.1 --port 8123
    python tests/dashboard_runs_check.py --label before
    python tests/dashboard_runs_check.py --label after --expect-slice5

It never clicks a dashboard action that writes server data. The export
preview/write POSTs are mocked in the browser only, and controlled run views
are built by the real dashboard/runs.py from synthetic events, exactly as the
server builds them from the audit log.

Writes reports/figures/dashboard-runs/<label>/:
  * <label>-<viewport>.png           screenshots at 1905x945 and 760x900
  * <label>-measurements.json       overflow, page height, banned strings,
                                    element counts and contrast ratios

--expect-slice5 turns the measurements into assertions (the acceptance gate):
runs list rows/filters/search/default range, the report header/metrics/deltas/
charts/artifacts/log tail, URL-addressable drill-down, teaching empty states,
the error/retry state, no banned strings, no horizontal overflow and contrast
>= 4.5:1.
"""

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import sync_playwright

BASE = os.environ.get("DASHBOARD_URL", "http://127.0.0.1:8123")
VIEWPORTS = {"desktop": (1905, 945), "narrow": (760, 900)}
REPO = Path(__file__).resolve().parent.parent
OUT = REPO / "reports" / "figures" / "dashboard-runs"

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

BANNED = ("not_measured", "NaN", "undefined")


def new_page(browser, width, height, theme="light"):
    context = browser.new_context(viewport={"width": width, "height": height})
    context.add_init_script(f"localStorage.setItem('ls-theme', '{theme}');")
    page = context.new_page()
    page.set_default_timeout(30000)
    page.set_default_navigation_timeout(60000)
    page.route("**/favicon.ico", lambda route: route.fulfill(status=204))
    return context, page


def settle(page):
    """Wait for the shell nav, the strip and the Runs panel to render."""
    page.wait_for_selector(".rail .nav-row", state="attached", timeout=30000)
    page.wait_for_selector("#gpu-strip .gpu-strip-host, #gpu-strip .gpu-strip-empty",
                           state="attached", timeout=30000)
    page.wait_for_function(
        "() => { const el = document.getElementById('runs-panel');"
        " if (!el) return false;"
        " const text = el.innerText.trim();"
        " return text.length > 0 && !/loading runs/i.test(text); }",
        timeout=30000)
    page.wait_for_timeout(400)


MEASURE_JS = """
() => {
  const doc = document.documentElement;
  const text = document.body.innerText || "";
  const panel = document.getElementById("runs-panel") || document.body;
  const panelText = panel.innerText || "";
  const nullWords = (text.match(/(?:^|[^\\w-])null(?:$|[^\\w-])/gi) || []).length;
  const q = (sel) => [...panel.querySelectorAll(sel)];
  const qt = (sel) => q(sel).map((n) => (n.innerText || "").trim()).filter(Boolean);
  const filterValue = (name) => {
    const el = document.querySelector("[data-filter='" + name + "']");
    return el ? el.value : "";
  };
  return {
    title: document.title,
    scrollWidth: doc.scrollWidth,
    clientWidth: doc.clientWidth,
    overflow: doc.scrollWidth > doc.clientWidth + 1,
    bodyHeight: document.body.scrollHeight,
    search: location.search,
    banned: {
      null: nullWords,
      not_measured: text.includes("not_measured"),
      NaN: text.includes("NaN"),
      undefined: text.includes("undefined"),
    },
    navRows: document.querySelectorAll(".rail .nav-row").length,
    navHasRuns: [...document.querySelectorAll(".rail .nav-row")]
      .some((n) => n.getAttribute("href") === "/runs"),
    h1: (document.querySelector("h1") || {}).innerText || "",
    listRows: q(".runs-row").length,
    runIds: qt(".runs-row .run-id"),
    workflowCells: qt(".runs-row .run-workflow"),
    statusBadges: qt(".runs-row .run-status"),
    artifactCells: qt(".runs-row .run-artifacts"),
    numberCells: q(".runs-row .run-number").length,
    filters: q(".runs-filters [data-filter], .runs-filters [data-search]").length,
    rangeSelects: q("[data-filter='range']").length,
    rangeValue: filterValue("range"),
    workflowValue: filterValue("workflow"),
    statusValue: filterValue("status"),
    searchInput: q("[data-search]").length,
    emptyStates: qt(".runs-empty"),
    teachingLinks: q(".runs-empty a").length,
    errorStates: qt(".runs-error"),
    retryButtons: q("[data-retry]").length,
    report: q(".run-report").length,
    reportId: (document.querySelector(".run-report .run-id") || {}).innerText || "",
    reportStatus: (document.querySelector(".run-report .run-status") || {}).innerText || "",
    reportSections: q(".run-block").length,
    headerRows: q(".run-header .run-fact").length,
    headerFacts: qt(".run-header .run-fact"),
    inputRows: q(".run-inputs .run-input").length,
    metricRows: q(".run-metrics .run-metric").length,
    metricValues: qt(".run-metrics .run-metric .v"),
    deltaChips: q(".run-metrics .run-delta").length,
    deltaDirections: q(".run-metrics .run-delta").map((n) => n.dataset.direction),
    charts: q(".run-charts .run-chart").length,
    chartQuestions: qt(".run-chart .chart-question"),
    chartPlaceholders: qt(".run-chart .chart-empty"),
    chartNotes: qt(".run-chart .chart-note"),
    chartSvgs: q(".run-chart svg").length,
    timelineMarks: q(".run-timeline .run-mark").length,
    artifactRows: q(".run-artifact-table .artifact-row").length,
    artifactLinks: q(".run-artifact-table a[href*='/artifacts/']").length,
    logRows: q(".run-log .log-entry").length,
    logDetails: q(".run-log details.log-entry").length,
    logLevels: qt(".log-level"),
    logDownloads: q(".run-log-note a[href*='/artifacts/']").length,
    exportButtons: q("[data-export-preview]").length,
    exportState: (document.querySelector("[data-export-state]") || {}).innerText || "",
    backLinks: document.querySelectorAll("#breadcrumb a").length,
    breadcrumb: ((document.getElementById("breadcrumb") || {}).innerText || "").trim(),
    legendDetails: q(".runs-legend-details").length,
    legendOpen: q(".runs-legend-details[open]").length,
    legendText: q(".runs-legend").map((n) => n.textContent.trim()).join(" "),
    legends: qt(".runs-legend"),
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

CONTRAST_SELECTORS = [
    "h1", ".nav-row", "#gpu-strip", "body", ".lede",
    ".runs-row .run-id", ".runs-row .run-status", ".runs-row .run-workflow",
    ".runs-filters label", ".runs-empty",
]


def measure(page):
    data = page.evaluate(MEASURE_JS)
    data["contrast"] = page.evaluate(CONTRAST_JS, CONTRAST_SELECTORS)
    return data


# --- before: the problem state ---------------------------------------------

def capture_before(browser, label):
    """No Runs page exists; runs are raw audit rows only."""
    results = []
    for vp, (width, height) in VIEWPORTS.items():
        context, page = new_page(browser, width, height)
        try:
            response = page.goto(BASE + "/runs", wait_until="domcontentloaded")
            missing = {
                "state": "before", "viewport": vp, "width": width, "height": height,
                "runsRouteStatus": response.status if response else None,
                "runsRouteBody": (page.inner_text("body") or "").strip()[:120],
            }
            shot = OUT / label / f"{label}-runs-404-{vp}.png"
            shot.parent.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(shot), full_page=True)
            missing["screenshot"] = str(shot)
            results.append(missing)
            print("[%s/%s] /runs status=%s body=%r" % (
                label, vp, missing["runsRouteStatus"], missing["runsRouteBody"]))

            page.goto(BASE + "/", wait_until="domcontentloaded")
            page.wait_for_selector("#runs-host", timeout=30000)
            page.wait_for_timeout(600)
            data = measure(page)
            shot = OUT / label / f"{label}-overview-{vp}.png"
            page.screenshot(path=str(shot), full_page=True)
            data.update({"state": "before-overview", "viewport": vp,
                         "width": width, "height": height, "screenshot": str(shot)})
            results.append(data)
            print("[%s/%s] overview overflow=%s w=%s/%s h=%s nav=%s runsNav=%s "
                  "banned=%s" % (
                      label, vp, data["overflow"], data["scrollWidth"],
                      data["clientWidth"], data["bodyHeight"], data["navRows"],
                      data["navHasRuns"], data["banned"]))

            page.goto(BASE + "/logs", wait_until="domcontentloaded")
            page.wait_for_selector("#logs-panel table", timeout=30000)
            page.wait_for_timeout(400)
            audit = page.locator("#logs-panel table").last.locator("tbody tr").count()
            shot = OUT / label / f"{label}-logs-{vp}.png"
            page.screenshot(path=str(shot), full_page=True)
            results.append({"state": "before-logs", "viewport": vp,
                            "auditRows": audit, "screenshot": str(shot)})
            print("[%s/%s] logs raw audit rows=%s" % (label, vp, audit))
        finally:
            context.close()
    _write_measurements(label, results)


def _write_measurements(label, results):
    path = OUT / label / f"{label}-measurements.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(results, indent=1), encoding="utf-8")
    print("wrote", path)


# --- after: the real page ---------------------------------------------------

def capture_real(browser, label, expect, results, theme="light"):
    for vp, (width, height) in VIEWPORTS.items():
        context, page = new_page(browser, width, height, theme)
        try:
            response = page.goto(BASE + "/runs", wait_until="domcontentloaded")
            settle(page)
            data = measure(page)
            data["httpStatus"] = response.status if response else None
            shot = OUT / label / f"{label}-{vp}.png"
            shot.parent.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(shot), full_page=True)
            data.update({"state": "real", "viewport": vp, "width": width,
                         "height": height, "screenshot": str(shot)})
            results.append(data)
            print("[%s/%s] real status=%s overflow=%s w=%s/%s h=%s banned=%s "
                  "nav=%s filters=%s range=%s empty=%s" % (
                      label, vp, data["httpStatus"], data["overflow"],
                      data["scrollWidth"], data["clientWidth"], data["bodyHeight"],
                      data["banned"], data["navRows"], data["filters"],
                      data["rangeValue"], len(data["emptyStates"])))
            if expect:
                assert_real(data, f"{label}/{vp}/real")
        finally:
            context.close()


def _no_problems(problems, where):
    assert not problems, "%s: %s" % (where, "; ".join(problems))


def _common_checks(data, where, problems, list_page=True):
    if data["overflow"]:
        problems.append("horizontal overflow %s > %s"
                        % (data["scrollWidth"], data["clientWidth"]))
    for key, value in data["banned"].items():
        if value:
            problems.append("banned string %s=%r" % (key, value))
    for sel, value in data["contrast"].items():
        if value and value["ratio"] is not None and value["ratio"] < 4.5:
            problems.append("contrast %s = %s < 4.5" % (sel, value["ratio"]))
    if data["h1"] != "Runs":
        problems.append("h1 is not the page job: %r" % data["h1"])
    if not data["navHasRuns"]:
        problems.append("the nav has no Runs entry")
    if list_page:
        if data["filters"] != 4:
            problems.append("expected 4 filter controls, got %s" % data["filters"])
        if data["rangeValue"] != "24h":
            problems.append("default range is not 24h: %r" % data["rangeValue"])


def assert_real(data, where):
    problems = []
    _common_checks(data, where, problems)
    if data["httpStatus"] != 200:
        problems.append("runs route is not served: %s" % data["httpStatus"])
    if data["report"]:
        problems.append("the real empty state rendered a report")
    if data["listRows"]:
        problems.append("the real empty state rendered rows")
    empty = " ".join(data["emptyStates"])
    if "No runs recorded yet" not in empty:
        problems.append("no teaching empty state: %r" % empty[:120])
    if "one workflow execution" not in empty:
        problems.append("the empty state does not say what a run is")
    if not data["teachingLinks"]:
        problems.append("the empty state offers no action")
    _no_problems(problems, where)


# --- controlled states: real runs.py views over synthetic events ------------

def _iso(moment):
    return moment.astimezone(timezone.utc).isoformat()


def fixture_events(now):
    """Eight real-shaped audit rows around ``now`` (seven inside 24 h)."""
    def at(minutes):
        return _iso(now - timedelta(minutes=minutes))
    return [
        {"ts": at(60 * 26), "action": "infer", "target": "crop", "status": "ok",
         "rows": 3, "model": "qwen3-vl-verification"},
        {"ts": at(300), "action": "preview", "target": "start_annotate",
         "preview_sha256": "a" * 64},
        {"ts": at(299), "action": "execute", "target": "start_annotate",
         "result": "ok", "preview_sha256": "a" * 64,
         "argv": ["powershell", "-TaskName", "annotate_full"]},
        {"ts": at(240), "action": "execute", "target": "start_annotate",
         "result": "ok", "argv": ["powershell", "-TaskName", "annotate_full"]},
        {"ts": at(120), "action": "infer", "target": "crop", "status": "ok",
         "rows": 12, "model": "qwen3-vl-verification"},
        {"ts": at(90), "action": "workflow_execute", "target": "verify_crops",
         "result": "ok", "argv": ["python", "verify_crops.py", "--limit", "5"],
         "summary": {"agreement_rate": 0.8,
                     "rows": [{"crop_key": f"c{i}"} for i in range(5)]}},
        {"ts": at(80), "action": "workflow_execute", "target": "propose",
         "result": "failed", "argv": ["python", "propose.py", "--frames", "20"]},
        {"ts": at(70), "action": "export", "status": "ok", "source": "infer",
         "format": "json", "rows": 2,
         "destination": "reports/exports/infer-x.json"},
        {"ts": at(60), "action": "execute", "target": "stop_annotate",
         "result": "ok"},
        {"ts": at(30), "action": "execute", "target": "start_annotate",
         "result": "ok"},
    ]


def _serve_runs(route, events, now_iso, job_running=True):
    """Answer every /api/runs request with the real runs.py view of a fixture."""
    from dashboard import runs

    path = urlparse(route.request.url).path
    if path == "/api/runs":
        filters = {key: value[0] for key, value in
                   parse_qs(urlparse(route.request.url).query).items()}
        payload = runs.runs_page(events, filters, now_ts=now_iso,
                                 job_running=job_running)
    elif path.startswith("/api/runs/"):
        run_id = path.rsplit("/", 1)[-1]
        all_runs = runs.build_runs(events, now_ts=now_iso, job_running=job_running)
        run = runs.find_run(all_runs, run_id)
        if run is None:
            route.fulfill(status=404, content_type="application/json",
                          body=json.dumps({"detail": "run not found"}))
            return
        payload = runs.run_report(run, all_runs, now_ts=now_iso)
    else:
        route.fulfill(status=404, content_type="application/json",
                      body=json.dumps({"detail": "not found"}))
        return
    route.fulfill(status=200, content_type="application/json",
                  body=json.dumps(payload))


def _controlled_page(browser, events, now, job_running=True, viewport=(1905, 945)):
    from dashboard import runs

    context, page = new_page(browser, *viewport)
    now_iso = _iso(now)
    requests = []
    page.on("request", lambda request: requests.append(request.url)
            if "/api/runs" in request.url else None)
    page.route("**/api/runs**", lambda route: _serve_runs(
        route, events, now_iso, job_running))
    page.route("**/api/stream", lambda route: route.abort())
    page.goto(BASE + "/runs", wait_until="domcontentloaded")
    settle(page)
    return context, page, requests, runs


def check_list_rows(browser, label, now, shot_dir):
    events = fixture_events(now)
    context, page, requests, runs = _controlled_page(browser, events, now)
    try:
        data = measure(page)
        page.screenshot(path=str(shot_dir / f"{label}-state-list-desktop.png"),
                        full_page=True)
        problems = []
        _common_checks(data, f"{label}/controlled-list", problems)
        if data["listRows"] != 7:
            problems.append("expected 7 runs in 24h, got %s" % data["listRows"])
        if len(set(data["runIds"])) != len(data["runIds"]):
            problems.append("duplicate run ids: %r" % data["runIds"])
        for run_id in data["runIds"]:
            assert run_id.startswith(("AN-", "CV-", "IN-", "EX-")), run_id
        if not data["numberCells"]:
            problems.append("no key numbers rendered")
        if not data["artifactCells"]:
            problems.append("no artifact indicator rendered")
        words = [word.lower() for word in data["statusBadges"]]
        for word in data["statusBadges"]:
            if word.lower() not in ("running", "succeeded", "failed", "cancelled",
                                   "stale"):
                problems.append("status outside the fixed vocabulary: %r" % word)
        if "running" not in words:
            problems.append("the open run is not Running: %r" % data["statusBadges"])
        if "stale" not in words:
            problems.append("the superseded run is not Stale: %r" % data["statusBadges"])
        if "failed" not in words:
            problems.append("the failed run is not Failed: %r" % data["statusBadges"])
        if data["deltaChips"]:
            problems.append("a list row rendered report deltas")
        # The first list request carries the default range.
        first = next(url for url in requests if "/api/runs?" in url)
        if "range=24h" not in first:
            problems.append("the page did not ask for the default 24h range: %r" % first)
        if data["legendText"] and "Stale" not in data["legendText"]:
            problems.append("the status legend does not explain the vocabulary")
        if data["legendDetails"] != 1:
            problems.append("the status legend is not behind one details")
        if data["legendOpen"]:
            problems.append("the status legend is open on load")
        _no_problems(problems, f"{label}/controlled-list")
        print("[%s] controlled list OK: %d rows, statuses %r, numbers=%d, "
              "default range=24h" % (label, data["listRows"],
                                    sorted(set(data["statusBadges"])),
                                    data["numberCells"]))
    finally:
        context.close()


def check_filters_and_search(browser, label, now):
    events = fixture_events(now)
    context, page, requests, runs = _controlled_page(browser, events, now)
    try:
        page.select_option("[data-filter='workflow']", "annotation")
        page.wait_for_function(
            "() => location.search.includes('workflow=annotation')")
        page.wait_for_function(
            "() => document.querySelectorAll('.runs-row').length === 4")
        assert "workflow=annotation" in requests[-1], requests[-1]

        page.select_option("[data-filter='workflow']", "")
        page.wait_for_function(
            "() => !location.search.includes('workflow=') && "
            "document.querySelectorAll('.runs-row').length === 7")

        # Search by artifact path: only the export run wrote infer-x.json.
        page.fill("[data-search]", "infer-x")
        page.click(".runs-filters button[type='submit']")
        page.wait_for_function("() => location.search.includes('q=infer-x')")
        page.wait_for_function(
            "() => document.querySelectorAll('.runs-row').length === 1")
        assert "Export" in page.inner_text(".runs-row")
        assert "q=infer-x" in requests[-1], requests[-1]

        # Search by ID: exactly the inference run.
        page.fill("[data-search]", "")
        page.click(".runs-filters button[type='submit']")
        page.wait_for_function(
            "() => document.querySelectorAll('.runs-row').length === 7")
        inference_id = next(text for text in
                            page.eval_on_selector_all(
                                ".runs-row .run-id", "els => els.map((e) => e.innerText)")
                            if text.startswith("IN-"))
        page.fill("[data-search]", inference_id)
        page.click(".runs-filters button[type='submit']")
        page.wait_for_function("(id) => location.search.includes('q=' + id)",
                               arg=inference_id)
        page.wait_for_function(
            "() => document.querySelectorAll('.runs-row').length === 1")
        assert "Inference" in page.inner_text(".runs-row")

        # Reloading the shared URL restores the same filtered view.
        page.reload(wait_until="domcontentloaded")
        settle(page)
        assert page.eval_on_selector("[data-search]", "el => el.value") == inference_id
        assert page.locator(".runs-row").count() == 1
        page.screenshot(path=str(OUT / label / f"{label}-state-filtered-desktop.png"),
                        full_page=True)
        print("[%s] filters OK: workflow narrows 7->4, path search ->1, id search "
              "->1, URL restores the view" % label)
    finally:
        context.close()


def check_report(browser, label, now, shot_dir):
    events = fixture_events(now)
    context, page, requests, runs = _controlled_page(browser, events, now)
    try:
        # The succeeded annotation pair (start 4 h ago, stop 1 h ago) has a
        # real timeline; single-event runs have no chart at all now.
        annotation_rows = page.locator(".runs-row", has=page.locator(
            ".run-workflow:has-text('Annotation')")).filter(
            has=page.locator(".run-status:has-text('Succeeded')"))
        assert annotation_rows.count() >= 1, annotation_rows.count()
        link = annotation_rows.first.locator(".run-id")
        run_id = link.inner_text()
        link.click()
        page.wait_for_selector(".run-report")
        page.wait_for_function(
            "(id) => location.search.includes('run=' + id)", arg=run_id)
        data = measure(page)
        page.screenshot(path=str(shot_dir / f"{label}-state-report-desktop.png"),
                        full_page=True)

        problems = []
        _common_checks(data, f"{label}/report", problems, list_page=False)
        if data["reportId"] != run_id:
            problems.append("report id %r != clicked %r" % (data["reportId"], run_id))
        if data["reportStatus"].lower() != "succeeded":
            problems.append("report status %r" % data["reportStatus"])
        if data["reportSections"] < 6:
            problems.append("report lost sections: %s" % data["reportSections"])
        if data["headerRows"] < 4:
            problems.append("header facts missing: %s" % data["headerRows"])
        facts = " ".join(data["headerFacts"]).lower()
        for word in ("started", "ended", "duration", "started by"):
            if word not in facts:
                problems.append("header misses %r: %r" % (word, facts))
        if data["inputRows"] < 1:
            problems.append("no inputs summary")
        if data["metricRows"] < 2:
            problems.append("metrics missing: %s" % data["metricRows"])
        if data["deltaChips"] < 1:
            problems.append("no deltas vs the previous run")
        if data["charts"] < 1:
            problems.append("the timeline chart is missing: %s" % data["charts"])
        if data["timelineMarks"] < 2:
            problems.append("the event timeline is not drawn: marks=%s"
                            % data["timelineMarks"])
        if data["chartPlaceholders"]:
            problems.append("empty chart frames are rendered: %r"
                            % data["chartPlaceholders"])
        for title in data["chartQuestions"]:
            if title.endswith("?"):
                problems.append("chart title is a question: %r" % title)
        if data["logDetails"]:
            problems.append("single-line log rows are disclosures: %s"
                            % data["logDetails"])
        if data["artifactRows"] < 1 or data["artifactLinks"] < 1:
            problems.append("artifacts missing: rows=%s links=%s"
                            % (data["artifactRows"], data["artifactLinks"]))
        if data["logRows"] < 2:
            problems.append("log tail missing: %s" % data["logRows"])
        for level in data["logLevels"]:
            if level.lower() not in ("info", "warning", "error"):
                problems.append("log level outside the vocabulary: %r" % level)
        if not data["logDownloads"]:
            problems.append("the log is not downloadable")
        if not data["exportButtons"]:
            problems.append("no export control")
        if not data["backLinks"]:
            problems.append("no back link")
        _no_problems(problems, f"{label}/report")

        # Export this run: preview -> confirm -> write, both POSTs mocked.
        posts = []

        def preview_route(route):
            body = json.loads(route.request.post_data or "{}")
            posts.append(("preview", body))
            assert body["source"] == "run" and body["filter_value"] == run_id, body
            route.fulfill(status=200, content_type="application/json", body=json.dumps({
                "status": "ok", "columns": ["ts", "workflow", "action", "target",
                                           "result", "status", "reason"],
                "row_count": 2, "destination": "reports/exports/run-abc.json",
                "sha256": "b" * 64, "warning": None}))

        def write_route(route):
            body = json.loads(route.request.post_data or "{}")
            posts.append(("write", body))
            route.fulfill(status=200, content_type="application/json", body=json.dumps({
                "status": "ok", "destination": "reports/exports/run-abc.json",
                "row_count": 2, "warning": None}))

        page.route("**/api/export/preview", preview_route)
        page.route("**/api/export", write_route)
        page.click("[data-export-preview]")
        page.wait_for_selector("[data-export-write]")
        assert "2 rows" in page.inner_text("[data-export-state]")
        page.click("[data-export-write]")
        page.wait_for_function(
            "() => /Exported 2 rows/.test(document.querySelector('[data-export-state]').innerText)")
        assert posts[0][0] == "preview" and posts[1][0] == "write"
        assert posts[1][1]["sha256"] == "b" * 64
        assert posts[1][1]["confirm"] is True
        page.screenshot(path=str(shot_dir / f"{label}-state-report-export-desktop.png"),
                        full_page=True)

        # URL-addressable: the same URL reloads the same report.
        page.reload(wait_until="domcontentloaded")
        settle(page)
        assert page.locator(".run-report").count() == 1
        assert run_id in page.inner_text(".run-report .run-id")
        # The breadcrumb leads back to the filtered list, keeping the query.
        assert run_id in data["breadcrumb"], data["breadcrumb"]
        with page.expect_navigation():
            page.click("#breadcrumb a")
        page.wait_for_selector(".runs-table")
        assert "run=" not in page.evaluate("location.search")
        print("[%s] report OK: breadcrumb, header, metrics+deltas, one real chart "
              "(no empty frames), artifacts, one-line log, export preview->write "
              "(mocked), URL reload" % label)
    finally:
        context.close()


def check_empty_with_older(browser, label, now, shot_dir):
    from dashboard import runs

    old = [
        {"ts": _iso(now - timedelta(hours=30)), "action": "infer", "target": "crop",
         "status": "ok", "rows": 2},
        {"ts": _iso(now - timedelta(hours=28)), "action": "export", "status": "ok",
         "source": "infer", "format": "json", "rows": 1,
         "destination": "reports/exports/old.json"},
    ]
    context, page, requests, _ = _controlled_page(browser, old, now,
                                                 job_running=False)
    try:
        text = page.inner_text(".runs-empty")
        assert "No runs in the last 24 hours" in text, text
        assert "2 runs recorded outside this range" in text, text
        page.screenshot(path=str(shot_dir / f"{label}-state-empty-range-desktop.png"),
                        full_page=True)
        page.click(".runs-empty a")
        page.wait_for_function("() => location.search.includes('range=all')")
        page.wait_for_selector(".runs-table")
        assert page.locator(".runs-row").count() == 2
        print("[%s] range empty state OK: teaches, offers all time, rows return" % label)
    finally:
        context.close()


def check_error_retry(browser, label):
    context, page = new_page(browser, 1905, 945)
    try:
        page.route("**/api/runs**", lambda route: route.abort())
        page.route("**/api/stream", lambda route: route.abort())
        page.goto(BASE + "/runs", wait_until="domcontentloaded")
        page.wait_for_selector(".runs-error")
        assert page.locator("[data-retry]").count() == 1
        page.screenshot(path=str(OUT / label / f"{label}-state-error-desktop.png"),
                        full_page=True)
        page.unroute("**/api/runs**")
        page.click("[data-retry]")
        page.wait_for_selector(".runs-empty")
        assert page.locator(".runs-error").count() == 0
        print("[%s] error/retry OK: failure teaches, Retry recovers from the "
              "real server" % label)
    finally:
        context.close()


# --- main -------------------------------------------------------------------

def run_after(browser, label, expect, theme):
    results = []
    capture_real(browser, label, expect, results, theme)
    if not expect:
        _write_measurements(label, results)
        return
    shot_dir = OUT / label
    shot_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc).replace(microsecond=0)
    check_list_rows(browser, label, now, shot_dir)
    check_filters_and_search(browser, label, now)
    check_report(browser, label, now, shot_dir)
    check_empty_with_older(browser, label, now, shot_dir)
    check_error_retry(browser, label)
    _write_measurements(label, results)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", required=True, help="before|after|...")
    parser.add_argument("--expect-slice5", action="store_true",
                        help="assert the slice-5 acceptance gates")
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
            if args.label == "before" and not args.expect_slice5:
                capture_before(browser, args.label)
            else:
                run_after(browser, args.label, args.expect_slice5, args.theme)
        finally:
            browser.close()


if __name__ == "__main__":
    sys.exit(main())
