"""Owner feedback round 1 (/progress, /classifier/results, /runs) browser evidence.

Read-only against a dashboard already running:

    python -m uvicorn dashboard.app:app --host 127.0.0.1 --port 8124
    python tests/dashboard_owner_feedback_check.py --label after \
        --expect-owner-feedback --base http://127.0.0.1:8124

It never clicks a dashboard action that writes server data. Controlled states
are fulfilled in the browser only by routing one API endpoint to a payload the
real dashboard module built from a fixture; the server and its files are
untouched.

Writes reports/figures/dashboard-owner-feedback/<label>/:
  * <label>-<page>-<viewport>.png       screenshots at 1905x945 and 760x900
  * <label>-measurements.json          overflow, page height, banned strings,
                                      element counts and contrast ratios

--expect-owner-feedback turns the measurements into assertions: the stale
banner, the seven run facts (real values + explicit reasons), the run selector
with per-run facts, the extra classifier metrics table, named runs and the
gate-failed tag with its reasons, at both viewports, with no horizontal
overflow, zero banned strings and key-text contrast >= 4.5:1.
"""

import argparse
import json
import os
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8123"
VIEWPORTS = {"desktop": (1905, 945), "narrow": (760, 900)}
REPO = Path(__file__).resolve().parent.parent
OUT = REPO / "reports" / "figures" / "dashboard-owner-feedback"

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
PAGES = {"progress": "/progress", "classifier-results": "/classifier/results",
         "runs": "/runs"}


def new_page(browser, width, height, theme="light"):
    context = browser.new_context(viewport={"width": width, "height": height})
    context.add_init_script(f"localStorage.setItem('ls-theme', '{theme}');")
    page = context.new_page()
    page.set_default_timeout(30000)
    page.set_default_navigation_timeout(60000)
    page.route("**/favicon.ico", lambda route: route.fulfill(status=204))
    return context, page


def settle(page, selector):
    page.wait_for_selector(".rail .nav-row", timeout=30000)
    page.wait_for_selector("#gpu-strip .gpu-strip-host, #gpu-strip .gpu-strip-empty",
                           timeout=30000)
    page.wait_for_function(
        "(sel) => { const el = document.querySelector(sel);"
        " if (!el) return false; const text = el.innerText.trim();"
        " return text.length > 0 && !/^loading/i.test(text); }",
        arg=selector, timeout=30000)
    page.wait_for_timeout(500)


MEASURE_JS = """
(sel) => {
  const doc = document.documentElement;
  const text = document.body.innerText || "";
  const nullWords = (text.match(/(?:^|[^\\w-])null(?:$|[^\\w-])/gi) || []).length;
  const panel = document.querySelector(sel);
  const count = (s) => document.querySelectorAll(s).length;
  return {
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
    panelText: panel ? panel.innerText.slice(0, 1600) : "",
    progress: {
      banner: count("#progress-freshness .progress-banner"),
      bannerState: (document.querySelector("#progress-freshness .progress-banner") || {})
        .getAttribute ? document.querySelector("#progress-freshness .progress-banner")
        .getAttribute("data-state") : null,
      bannerText: (document.querySelector("#progress-freshness .progress-banner") || {})
        .innerText || "",
      facts: count("#progress-facts .progress-fact"),
      factKeys: [...document.querySelectorAll("#progress-facts .progress-fact .k")]
        .map((n) => n.innerText.trim()),
      missing: count("#progress-facts .progress-missing"),
      factValues: [...document.querySelectorAll("#progress-facts .progress-fact .v")]
        .map((n) => n.innerText.trim()),
      runChoices: count("#progress-runs .run-choice"),
      pressed: count("#progress-runs .run-choice[aria-pressed='true']"),
      runsSummary: (document.querySelector("#progress-runs summary") || {}).innerText || "",
      factsTitle: (document.querySelector("#progress-facts .facts-title") || {}).innerText || "",
      metricChips: count("#progress-facts .run-metric-chip"),
    },
    results: {
      metricTable: count("#metric-table"),
      metricColumns: count("#metric-table thead th"),
      metricRows: count("#metric-table tbody tr"),
      metricFirstValue: (document.querySelector("#metric-table tbody tr td:nth-child(2)") || {})
        .innerText || "",
      failed: count(".failed-models"),
      failedTags: [...document.querySelectorAll(".failed-models .failed-tag")]
        .map((n) => n.innerText.trim()),
      failedReasons: [...document.querySelectorAll(".failed-models .failed-reasons li")]
        .map((n) => n.innerText.trim()),
      rankingRows: count(".rank-table-block tbody tr"),
      baselineRows: count("tr[data-baseline='true']"),
      deltaWords: [...document.querySelectorAll(".rank-delta .delta-word, .rank-delta")]
        .map((n) => n.innerText.trim()).slice(0, 6),
      sentence: (document.querySelector(".metric-sentence") || {}).innerText || "",
    },
    runs: {
      rows: count(".runs-row"),
      workflowCells: [...document.querySelectorAll(".runs-row .run-workflow .workflow-word")]
        .map((n) => n.innerText.trim()),
      reportName: (document.querySelector(".run-title .run-name") || {}).innerText || "",
      empty: count(".runs-empty"),
    },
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

CONTRAST = {
    "progress": ["h1", ".nav-row", "#gpu-strip", ".progress-kpi .k",
                 ".progress-banner-headline", ".progress-banner-detail",
                 ".progress-fact .k", ".progress-missing", ".chart-question",
                 ".chart-caption"],
    "classifier-results": ["h1", ".nav-row", ".page-heading h2", ".metric-sentence",
                           ".rank-table th", ".rank-value", ".rank-delta",
                           ".metric-block > summary"],
    "runs": ["h1", ".nav-row", ".runs-range", ".runs-legend", ".runs-empty p"],
}


def measure(page, selector, page_name):
    data = page.evaluate(MEASURE_JS, selector)
    data["contrast"] = page.evaluate(CONTRAST_JS, CONTRAST[page_name])
    return data


def assert_common(data, where):
    problems = []
    if data["overflow"]:
        problems.append("horizontal overflow %s > %s"
                        % (data["scrollWidth"], data["clientWidth"]))
    for key, value in data["banned"].items():
        if value:
            problems.append("banned string %s=%r" % (key, value))
    for sel, value in data["contrast"].items():
        if value and value["ratio"] is not None and value["ratio"] < 4.5:
            problems.append("contrast %s = %s < 4.5" % (sel, value["ratio"]))
    assert not problems, "%s: %s" % (where, "; ".join(problems))


# --- controlled payloads (built by the real dashboard modules) --------------

def controlled_ranking_payload():
    sys.path.insert(0, str(REPO))  # tests/dashboard/ must not shadow the package
    from dashboard import results

    def row(model, seed, ap, label=None, gate=None, **metrics):
        values = dict(metrics)
        values["AP_PR_AUC"] = ap
        item = {"model": model, "table": "primary", "seed": seed,
                "in_flight": False, "label": label, "metrics": values,
                "provenance": {}}
        if gate:
            item["gate"] = gate
        return item

    payload = {
        "status": "complete",
        "baseline": {"model": "resnet18", "label": "current baseline"},
        "split_id": "8c545820d0e0270288c00a076c2515aa0180b2e6fb48386e5c0bf5751e9c7723",
        "generated_at": "2026-11-27T07:02:12Z",
        "source_path": r"G:\repo\reports\model_comparison\excavator\results.json",
        "rows": [
            row("resnet18", 1337, 0.30, "current baseline", F1=0.5, ROC_AUC=0.62),
            row("beit_base", 1337, 0.55, F1=0.6, ROC_AUC=0.7),
            row("swin_t", 1337, 0.9, F1=0.2,
                gate={"passed": False, "version": "gate-v1",
                      "failures": ["AP below chance", "site floor"]}),
        ],
    }
    return results.results_page(payload)


def controlled_runs_payload():
    sys.path.insert(0, str(REPO))
    from dashboard import runs

    events = [
        {"ts": "2026-12-10T07:00:00+00:00", "action": "infer", "target": "crop",
         "status": "ok", "rows": 4, "model": "qwen3-vl-verification"},
        {"ts": "2026-12-10T07:05:00+00:00", "action": "infer", "target": "full",
         "status": "ok", "rows": 2, "model": "qwen3-vl-verification"},
    ]
    return runs.runs_page(events, now_ts="2026-12-10T08:00:00+00:00")


def capture_real(browser, label, expect, results, theme="light"):
    for page_name, route in PAGES.items():
        selector = {"progress": "#progress-panel",
                    "classifier-results": "#results-panel",
                    "runs": "#runs-panel"}[page_name]
        for vp, (width, height) in VIEWPORTS.items():
            context, page = new_page(browser, width, height, theme)
            try:
                page.goto(BASE + route, wait_until="domcontentloaded")
                settle(page, selector)
                if page_name == "progress":
                    # The facts and the selector come from /api/progress/runs,
                    # a second fetch after the first paint.
                    page.wait_for_selector("#progress-facts .progress-fact")
                    page.wait_for_selector("#progress-runs .run-choice", state="attached")
                data = measure(page, selector, page_name)
                shot = OUT / label / f"{label}-{page_name}-{vp}.png"
                shot.parent.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(shot), full_page=True)
                data.update({"state": "real", "page": page_name, "route": route,
                             "viewport": vp, "width": width, "height": height,
                             "screenshot": str(shot)})
                results.append(data)
                print("[%s/%s/%s] real overflow=%s w=%s/%s h=%s banned=%s"
                      % (label, page_name, vp, data["overflow"],
                         data["scrollWidth"], data["clientWidth"],
                         data["bodyHeight"], data["banned"]))
                if expect:
                    assert_common(data, f"{label}/{page_name}/{vp}")
                    if page_name == "progress":
                        check_progress(page, data, f"{label}/{vp}")
                    elif page_name == "classifier-results":
                        check_results(page, data, f"{label}/{vp}")
                    else:
                        check_runs(data, f"{label}/{vp}")
            finally:
                context.close()


def check_progress(page, data, where):
    facts = data["progress"]
    problems = []
    if facts["banner"] != 1:
        problems.append("no single stale banner")
    if facts["bannerState"] != "stale":
        problems.append("banner state %r is not stale" % facts["bannerState"])
    if "STALE" not in facts["bannerText"]:
        problems.append("banner has no STALE badge")
    if not re.search(r"last data \d+ d ago", facts["bannerText"]):
        problems.append("banner does not state the age: %r" % facts["bannerText"])
    if "not live progress" not in facts["bannerText"]:
        problems.append("banner does not say the values are not live")
    expected = ["Elapsed runtime", "Estimated finish", "Throughput", "Epoch",
                "GPUs in use", "VRAM used", "RAM used"]
    if [key.lower() for key in facts["factKeys"]] != [key.lower() for key in expected]:
        problems.append("fact keys %r != %r" % (facts["factKeys"], expected))
    if facts["missing"] < 3:
        problems.append("only %s facts state a reason" % facts["missing"])
    if not any("no RAM sample" in value for value in facts["factValues"]):
        problems.append("RAM does not state its reason")
    if facts["runChoices"] != 2 or facts["pressed"] != 1:
        problems.append("run selector %r choices / %r pressed"
                        % (facts["runChoices"], facts["pressed"]))
    if "No run is active now" not in facts["runsSummary"]:
        problems.append("concurrency is not stated: %r" % facts["runsSummary"])
    if facts["metricChips"] < 1:
        problems.append("the selected run shows no metrics")
    assert not problems, "%s: %s" % (where, "; ".join(problems))

    # Selecting the classifier run swaps the facts and is URL-addressable.
    page.click("#progress-runs .progress-runs-details > summary")
    page.wait_for_selector("#progress-runs .run-choice[data-run='classifier:excavator']",
                           state="visible")
    page.click("#progress-runs .run-choice[data-run='classifier:excavator']")
    page.wait_for_function(
        "() => (document.querySelector('#progress-facts .facts-title') || {})"
        ".innerText && document.querySelector('#progress-facts .facts-title')"
        ".innerText.includes('Classifier comparison')")
    pressed = page.eval_on_selector_all(
        "#progress-runs .run-choice[aria-pressed='true']",
        "els => els.map(e => e.getAttribute('data-run'))")
    assert pressed == ["classifier:excavator"], pressed
    assert "run=classifier%3Aexcavator" in page.url, page.url
    epoch = page.inner_text("#progress-facts")
    assert "8 of 8" in epoch and "seeds/h" in epoch, epoch
    print("[%s] progress OK: stale banner, 7 facts, selector switches runs" % where)


def check_results(page, data, where):
    info = data["results"]
    problems = []
    if info["metricTable"] != 1:
        problems.append("the metrics table is missing")
    if info["metricColumns"] < 10:
        problems.append("only %s metric columns" % info["metricColumns"])
    if info["metricRows"] < 10:
        problems.append("only %s metric rows" % info["metricRows"])
    if info["baselineRows"] < 1:
        problems.append("the baseline row is not pinned in a table")
    if not info["sentence"].startswith("AP (average precision)"):
        problems.append("the plain-language AP sentence is gone")
    if info["failed"]:
        problems.append("the real results have no gate verdict but a failed section")
    assert not problems, "%s: %s" % (where, "; ".join(problems))

    # Open the metrics disclosure and read a real value.
    page.click("#metric-table > summary")
    page.wait_for_selector("#metric-table[open]")
    first = page.inner_text("#metric-table tbody tr:first-child")
    assert re.search(r"\d", first), first
    print("[%s] results OK: metrics table open, %s columns, baseline row pinned, sentence"
          % (where, info["metricColumns"]))


def check_runs(data, where):
    info = data["runs"]
    problems = []
    if info["rows"] or info["workflowCells"]:
        problems.append("the real audit log has no runs but rows were rendered")
    if info["empty"] != 1:
        problems.append("the runs empty state is missing")
    assert not problems, "%s: %s" % (where, "; ".join(problems))


# --- controlled state: gate-failed tag + named runs -------------------------

def check_controlled_results(browser, label):
    payload = controlled_ranking_payload()
    context, page = new_page(browser, 1905, 945)
    try:
        page.route("**/api/classifier/ranking", lambda route, *a: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(payload)))
        page.goto(BASE + "/classifier/results", wait_until="domcontentloaded")
        settle(page, "#results-panel")
        page.wait_for_selector(".failed-models")
        tags = page.eval_on_selector_all(
            ".failed-models .failed-tag", "els => els.map(e => e.innerText.trim())")
        reasons = page.eval_on_selector_all(
            ".failed-models .failed-reasons li", "els => els.map(e => e.innerText.trim())")
        assert [tag.lower() for tag in tags] == ["failed"], tags
        assert reasons == ["AP below chance", "site floor"], reasons
        ranked = page.eval_on_selector_all(
            ".rank-table-block tbody tr .rank-model",
            "els => els.map(e => e.innerText.trim())")
        assert not any("swin_t" in name for name in ranked), ranked
        shot = OUT / label / f"{label}-state-results-gate-failed-desktop.png"
        shot.parent.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(shot), full_page=True)
        print("[%s] gate-failed tag OK: kept, tagged Failed, reasons kept, not ranked"
              % label)
    finally:
        context.close()


def check_controlled_runs(browser, label):
    payload = controlled_runs_payload()
    context, page = new_page(browser, 1905, 945)
    try:
        page.route(re.compile(r"^.*/api/runs\?[^/]*$"),
                   lambda route, *a: route.fulfill(
                       status=200, content_type="application/json",
                       body=json.dumps(payload)))
        page.goto(BASE + "/runs", wait_until="domcontentloaded")
        settle(page, "#runs-panel")
        page.wait_for_selector(".runs-row")
        names = page.eval_on_selector_all(
            ".runs-row .run-workflow .workflow-word",
            "els => els.map(e => e.innerText.trim())")
        assert len(names) == 2, names
        assert all(name.startswith("Inference run · ") for name in names), names
        shot = OUT / label / f"{label}-state-runs-named-desktop.png"
        shot.parent.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(shot), full_page=True)
        print("[%s] run naming OK: %r" % (label, names))
    finally:
        context.close()


def main():
    global BASE
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", required=True, help="before|after|...")
    parser.add_argument("--expect-owner-feedback", action="store_true",
                        help="assert the owner-feedback acceptance gates")
    parser.add_argument("--theme", default="light", choices=("light", "dark"))
    parser.add_argument("--base", default=BASE)
    args = parser.parse_args()
    BASE = args.base.rstrip("/")
    if not CHROME:
        raise RuntimeError("No existing Chromium executable in " + repr(_CANDIDATES))
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=CHROME)
        try:
            results = []
            capture_real(browser, args.label, args.expect_owner_feedback,
                         results, args.theme)
            if args.expect_owner_feedback:
                check_controlled_results(browser, args.label)
                check_controlled_runs(browser, args.label)
            path = OUT / args.label / f"{args.label}-measurements.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(results, indent=1), encoding="utf-8")
            print("wrote", path)
        finally:
            browser.close()


if __name__ == "__main__":
    sys.exit(main())
