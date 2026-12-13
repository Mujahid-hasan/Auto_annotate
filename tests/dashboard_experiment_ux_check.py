"""Browser check for the Experiment group UX (design 8.2).

Runs against a live dashboard (default ``http://127.0.0.1:8137``) at
1905x945 and 760x900, light theme, and asserts for /experiment,
/experiment/run (a finished run), /experiment/compare and /experiment/single:

* no horizontal overflow;
* no banned strings (the word ``null``, ``not_measured``, ``NaN``,
  ``undefined``);
* key-text contrast >= 4.5:1;
* the shell has no slogan line;
* the finished run page keeps no machine telemetry (no
  ``[data-metric="gpu"]``, no GPU/temp/throughput chart, no ``#last-sample``);
* the frame viewer keyboard: left/right move the filmstrip selection and the
  preview src, Home/End jump, F/1 change the zoom readout;
* arm tabs, and version sub-tabs only for an arm with more than one run;
* one stage presentation (no ``#stage-cards``, one purpose line);
* the log level filter narrows the rows and an error row expands.

States the real pages cannot cover (an error event, a controlled arm/version
shape) are asserted on an in-process dashboard over a fabricated run root, as
the existing checks do.

Usage::

    python tests/dashboard_experiment_ux_check.py
    python tests/dashboard_experiment_ux_check.py --shots reports/figures/.../final
    python tests/dashboard_experiment_ux_check.py --measurements final/measurements.json
    python tests/dashboard_experiment_ux_check.py --base http://127.0.0.1:8137 --real-only
"""

import argparse
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

REPO = Path(__file__).resolve().parent.parent
DEFAULT_BASE = "http://127.0.0.1:8137"
VIEWPORTS = {"desktop": (1905, 945), "narrow": (760, 900)}

_CANDIDATES = (
    os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH"),
    os.environ.get("CHROME_EXECUTABLE_PATH"),
    os.environ.get("CHROME_PATH"),
    r"D:\software\Installed\Util\chrlauncher\64\bin\chrome.exe",
    # Stale global path on this machine; the same fallback the other checks use.
    r"D:\software\Installed\Util\ungoogled-chromium_155.0.8059.79-1.1_windows_x64\chrome.exe",
)
CHROME = next((p for p in _CANDIDATES if p and Path(p).is_file()), None)

# Budgets from design 8.3: measured and recorded, not style targets. The
# button/input budgets are a run-page property owned by another slice, so this
# check reports them instead of failing on them.
BUDGETS = (
    ("/experiment collapsed", "chars", 900),
    ("/experiment one open", "chars", 1700),
    ("/experiment stage cards", "stageCards", 0),
    ("/experiment/run finished", "chars", 2600),
    ("/experiment/run finished", "details", 40),
    ("/experiment/run finished", "buttons", 14),
    ("/experiment/run finished", "inputs", 8),
    ("/experiment/run finished", "selects", 4),
    ("/experiment/run finished", "hwCards", 0),
    ("/experiment/run finished", "gpuCharts", 0),
    ("/experiment/compare", "chars", 3800),
    ("/experiment/compare", "emptyCharts", 0),
)


def chromium() -> str:
    if not CHROME:
        raise RuntimeError("No existing Chromium executable in " + repr(_CANDIDATES))
    return CHROME


# --- Measuring ---------------------------------------------------------------

MEASURE_JS = """
() => {
  const doc = document.documentElement;
  const text = document.body.innerText || "";
  const nullWords = (text.match(/(?:^|[^\\w-])null(?:$|[^\\w-])/gi) || []).length;
  const count = (s) => document.querySelectorAll(s).length;
  const inner = (s) => {
    const el = document.querySelector(s);
    return el ? (el.textContent || "").trim() : "";
  };
  const charts = ["chart-gpu", "chart-temp", "chart-throughput"]
    .filter((id) => document.getElementById(id)).length;
  const emptyCharts = [...document.querySelectorAll(".exp-chart")].filter((fig) =>
    !fig.querySelector("svg, .bar-row, .pareto-point, polyline, canvas")).length;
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
    slogan: text.includes("FOUR WORKFLOWS") || text.includes("OPERATOR CONSOLE"),
    details: count("details"),
    buttons: count("button"),
    inputs: count("input"),
    selects: count("select"),
    stageCards: count("#stage-cards"),
    purposeLines: [...document.querySelectorAll("#stage-purpose-line")]
      .map((el) => (el.textContent || "").trim()),
    stageStrip: count("#stage-strip button"),
    filmstrip: count("#frame-filmstrip .exp-filmstrip-item"),
    filmstripSelected:
      (document.querySelector("#frame-filmstrip .exp-filmstrip-item.is-selected")
       || {dataset: {}}).dataset.frame || "",
    previewSrc:
      (document.getElementById("preview-image") || {}).getAttribute
        ? document.getElementById("preview-image").getAttribute("src") || "" : "",
    frameCounter: inner("#frame-counter"),
    zoom: inner("#preview-zoom"),
    logRows: count("#log-body tr[data-seq]"),
    logErrors: count("#log-body tr .log-level[data-level='error']"),
    logMessageDetails: count("#log-body details.log-message"),
    hwCards: count("[data-metric]"),
    gpuCharts: charts,
    lastSample: count("#last-sample"),
    armTabs: count(".arm-tab"),
    versionTabs: count(".version-tab"),
    experimentGroups: count(".experiment-group"),
    pareto: count("#pareto-chart"),
    paretoPoints: count("#pareto-chart .pareto-point"),
    emptyCharts,
    singleRuns: count(".single-run"),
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

SHARED_SELECTORS = ["h1", ".nav-row", "body"]
EXPERIMENT_SELECTORS = SHARED_SELECTORS + [
    ".experiment-name", ".experiment-date", ".experiment-meta", ".run-time",
    ".arm-tab", ".version-tab", ".chip", ".muted",
]
RUN_SELECTORS = SHARED_SELECTORS + [
    "#run-title", "#run-subtitle", "#frame-counter", "#frame-hint",
    ".exp-filmstrip-label", "#preview-tabs button", ".overlay-toggle",
    "#frame-summary", "#stage-strip button", "#stage-purpose-line",
    ".log-level", "#log-body td", "table.data th", "table.data td", ".muted",
]
COMPARE_SELECTORS = SHARED_SELECTORS + [
    ".lede", "#compare-table th", "#compare-table td", ".bar-badge", ".muted",
]
SINGLE_SELECTORS = SHARED_SELECTORS + [
    ".lede", ".single-run-id", ".single-run-meta", ".chip", ".muted",
]


def measure(page, selectors):
    data = page.evaluate(MEASURE_JS)
    data["contrast"] = page.evaluate(CONTRAST_JS, selectors)
    return data


def assert_common(data, where):
    """The gates every page must pass: overflow, banned strings, contrast, slogan."""
    problems = []
    if data["overflow"]:
        problems.append("horizontal overflow %s > %s"
                        % (data["scrollWidth"], data["clientWidth"]))
    for key, value in data["banned"].items():
        if value:
            problems.append("banned string %s=%r" % (key, value))
    if data["slogan"]:
        problems.append("a slogan line is in the shell")
    for selector, value in data["contrast"].items():
        if value and value["ratio"] is not None and value["ratio"] < 4.5:
            problems.append("contrast %s = %s < 4.5"
                            % (selector, value["ratio"]))
    assert not problems, "%s: %s" % (where, "; ".join(problems))
    # The page's own text must actually exist: a blank page would pass the
    # banned-string and contrast gates for the wrong reason.
    assert data["chars"] > 0, where
    assert data["contrast"].get("h1"), where


def settle_panel(page):
    """Wait for the page module's first render (the pending skeleton is gone)."""
    page.wait_for_function(
        """() => {
            const p = document.querySelector('#page-panels .pending');
            return !p || !/Loading/i.test(p.innerText);
        }""", timeout=30000)


def new_page(browser, width, height):
    context = browser.new_context(viewport={"width": width, "height": height})
    context.add_init_script("localStorage.setItem('ls-theme', 'light');")
    page = context.new_page()
    page.set_default_timeout(30000)
    page.set_default_navigation_timeout(60000)
    page.route("**/favicon.ico", lambda route: route.fulfill(status=204))
    return context, page


# --- Page checks -------------------------------------------------------------

def check_experiment_page(page, where):
    """The list: tree rows, arm tabs, version sub-tabs only when > 1 run."""
    page.wait_for_selector(".experiment-group, #experiments-empty")
    settle_panel(page)
    data = measure(page, EXPERIMENT_SELECTORS)
    assert_common(data, where)
    assert data["stageCards"] == 0, where

    groups = page.locator(".experiment-group")
    assert groups.count() >= 1, where
    for index in range(groups.count()):
        group = groups.nth(index)
        if not group.evaluate("el => el.open"):
            group.locator("summary").first.click()
            page.wait_for_function(
                "(el) => el.open",
                arg=group.element_handle())
        arms = group.locator(".arm-tab")
        if arms.count() == 0:
            # One arm: the experiment's run count is the arm's run count, and
            # the sub-tab strip exists only when there is more than one run.
            meta = group.locator(".experiment-meta").first.inner_text()
            match = re.search(r"(\d+)\s+runs?", meta)
            assert match, (where, meta)
            runs = int(match.group(1))
            assert (group.locator(".version-tab").count() > 0) == (runs > 1), (
                where, meta, group.locator(".version-tab").count())
            continue
        names = group.locator(".arm-tab").evaluate_all(
            "els => els.map((el) => el.dataset.arm)")
        for name in names:
            tab = group.locator('.arm-tab[data-arm="%s"]' % name)
            badge = tab.locator(".tab-count")
            expected = int(badge.inner_text()) if badge.count() else 1
            tab.click()
            page.wait_for_function(
                """([group, name]) => {
                    const el = group.querySelector('.arm-tab[data-arm="' + name + '"]');
                    return el && el.getAttribute('aria-selected') === 'true';
                }""", arg=[group.element_handle(), name])
            versions = group.locator(".version-tab").count()
            if expected > 1:
                assert versions == expected, (where, name, expected, versions)
            else:
                assert versions == 0, (where, name, versions)
    return data


def frame_state(page):
    return page.evaluate(
        """() => ({
            counter: (document.getElementById('frame-counter') || {}).textContent || '',
            selected: (document.querySelector(
                '#frame-filmstrip .exp-filmstrip-item.is-selected')
                || {dataset: {}}).dataset.frame || '',
            src: (document.getElementById('preview-image') || {}).src || '',
            zoom: (document.getElementById('preview-zoom') || {}).textContent || '',
        })""")


def check_frame_viewer_keys(page, where):
    """Left/right move selection + preview, Home/End jump, F/1 change zoom."""
    page.wait_for_selector("#frame-filmstrip .exp-filmstrip-item")
    page.wait_for_function(
        """() => {
            const s = document.getElementById('frame-summary');
            return s && s.textContent.trim().length > 0;
        }""", timeout=30000)
    items = page.locator("#frame-filmstrip .exp-filmstrip-item")
    assert items.count() >= 2, (where, items.count())
    first = items.first.get_attribute("data-frame")
    last = items.last.get_attribute("data-frame")

    start = frame_state(page)
    assert start["selected"] == first, (where, start)

    page.keyboard.press("ArrowRight")
    page.wait_for_function(
        """(before) => {
            const item = document.querySelector(
                '#frame-filmstrip .exp-filmstrip-item.is-selected');
            const image = document.getElementById('preview-image');
            return item && item.dataset.frame !== before.selected &&
                image && image.getAttribute('src') !== before.src &&
                document.getElementById('frame-counter').textContent !== before.counter;
        }""", arg=start)
    right = frame_state(page)

    page.keyboard.press("ArrowLeft")
    page.wait_for_function(
        "(before) => (document.querySelector('#frame-filmstrip .exp-filmstrip-item.is-selected') || {dataset: {}}).dataset.frame === before.selected",
        arg=start)

    page.keyboard.press("End")
    page.wait_for_function(
        "(last) => (document.querySelector('#frame-filmstrip .exp-filmstrip-item.is-selected') || {dataset: {}}).dataset.frame === last",
        arg=last)
    assert frame_state(page)["selected"] == last
    assert frame_state(page)["counter"].startswith(
        "Frame " + str(items.count()) + " / "), frame_state(page)

    page.keyboard.press("Home")
    page.wait_for_function(
        "(first) => (document.querySelector('#frame-filmstrip .exp-filmstrip-item.is-selected') || {dataset: {}}).dataset.frame === first",
        arg=first)
    assert frame_state(page)["counter"].startswith("Frame 1 / "), frame_state(page)

    # F and 1 change the readout: zoom in first, so fit and actual size have
    # something to change back from.
    page.click("#preview-zoom-in")
    zoomed = frame_state(page)["zoom"]
    assert zoomed != "100%", (where, zoomed)
    page.keyboard.press("F")
    page.wait_for_function(
        "(before) => document.getElementById('preview-zoom').textContent !== before",
        arg=zoomed)
    fitted = frame_state(page)["zoom"]
    page.click("#preview-zoom-in")
    page.wait_for_function(
        "(before) => document.getElementById('preview-zoom').textContent !== before",
        arg=fitted)
    page.keyboard.press("1")
    page.wait_for_function(
        "() => document.getElementById('preview-zoom').textContent === '100%'")
    return right


def check_log_level_filter(page, where):
    """Selecting a level narrows the rows; clearing it restores them."""
    page.click("#log-details summary")
    page.wait_for_function(
        "() => document.querySelectorAll('#log-body tr[data-seq]').length > 0",
        timeout=15000)
    rows = page.locator("#log-body tr[data-seq]")
    before = rows.count()
    assert before >= 1, where
    levels = page.locator("#log-body .log-level").evaluate_all(
        "els => els.map((el) => el.dataset.level)")
    choice = next((level for level in ("error", "warning", "info")
                   if level not in levels), "error")
    page.select_option("#log-level", choice)
    page.wait_for_function(
        "(before) => document.querySelectorAll('#log-body tr[data-seq]').length"
        " < before", arg=before)
    page.select_option("#log-level", "")
    expect(rows).to_have_count(before)


def check_run_page(page, where, log_filter=True):
    """A finished run: no machine telemetry, one stage presentation, keys."""
    page.wait_for_selector("#stage-strip button")
    data = measure(page, RUN_SELECTORS)
    assert_common(data, where)

    # A finished run shows its outcome, never stale machine telemetry.
    assert page.locator('[data-metric="gpu"]').count() == 0, where
    assert page.locator("#chart-gpu, #chart-temp, #chart-throughput").count() == 0, where
    assert page.locator("#last-sample").count() == 0, where
    assert page.locator("#run-machine").count() == 0, where
    # One stage presentation: the strip above the image, one purpose line,
    # and no stage cards in the main flow.
    assert page.locator("#stage-cards").count() == 0, where
    assert page.locator("#stage-purpose-line").count() == 1, where
    assert page.inner_text("#stage-purpose-line").strip(), where
    assert data["stageStrip"] >= 1, where
    check_frame_viewer_keys(page, where)
    if log_filter:
        check_log_level_filter(page, where)
    return data


def check_compare_page(page, where):
    page.wait_for_selector("#compare-table, #compare-empty")
    settle_panel(page)
    data = measure(page, COMPARE_SELECTORS)
    assert_common(data, where)
    # An empty chart frame is a chart figure with nothing drawn in it.
    assert data["emptyCharts"] == 0, where
    if page.locator("#pareto-chart").count():
        assert page.locator("#pareto-chart .pareto-point").count() >= 1, where
    return data


def check_single_page(page, where):
    settle_panel(page)
    page.wait_for_selector(".single-run, #single-view .single-note, #single-view .empty-state")
    data = measure(page, SINGLE_SELECTORS)
    assert_common(data, where)
    return data


def shot(page, shots_dir, name):
    if not shots_dir:
        return ""
    path = Path(shots_dir) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(path), full_page=True)
    return str(path)


def budget_row(name, metric, actual, budget):
    return {"name": name, "metric": metric, "budget": budget,
            "actual": actual, "pass": actual <= budget}


# --- Real pages --------------------------------------------------------------

def real_run_id(base, preferred=""):
    """The finished run to read: ``--run`` when given, else the newest one
    with more than one frame (the viewer needs two)."""
    import urllib.request

    if preferred:
        return preferred
    with urllib.request.urlopen(base + "/api/experiment/runs", timeout=15) as response:
        rows = json.load(response)
    for row in rows:
        if row.get("status") != "done":
            continue
        with urllib.request.urlopen(
                base + "/api/experiment/runs/" + row["run_id"], timeout=15) as response:
            detail = json.load(response)
        frames = (detail.get("run") or {}).get("frames") or []
        if len(frames) >= 2:
            return row["run_id"]
    raise AssertionError("no finished run with at least two frames on " + base)


def check_real_pages(browser, base, label, shots_dir, run_id=""):
    results = []
    run_id = real_run_id(base, run_id)
    for viewport, (width, height) in VIEWPORTS.items():
        context, page = new_page(browser, width, height)
        try:
            page.goto(base + "/experiment", wait_until="domcontentloaded")
            page.wait_for_selector(".experiment-group, #experiments-empty")
            # The page opens the newest experiment on arrival; the collapsed
            # budget is the list with every experiment closed.
            opened = page.locator("details.experiment-group[open] summary")
            if opened.count():
                opened.first.click()
            listing = check_experiment_page(page, f"{label}/experiment/{viewport}")
            listing.update({"state": "experiment", "viewport": viewport,
                            "screenshot": shot(page, shots_dir,
                                              f"experiment-{viewport}.png")})
            results.append(listing)
            # One experiment open - the one with the most content - for the
            # expanded budget reading.
            target = page.evaluate("""() => {
                const groups = [...document.querySelectorAll(
                    'details.experiment-group')];
                let best = null, score = -1;
                groups.forEach((group) => {
                    const value = group.querySelectorAll(
                        '.arm-tab, .version-tab, .experiment-run').length;
                    if (value > score) { score = value; best = group.dataset.id; }
                });
                return best;
            }""")
            for group in page.locator("details.experiment-group").all():
                if group.evaluate("el => el.open"):
                    group.locator("summary").first.click()
            target_group = page.locator(
                'details.experiment-group[data-id="%s"]' % target)
            target_group.locator("summary").first.click()
            page.wait_for_function("(el) => el.open",
                                   arg=target_group.element_handle())
            page.wait_for_timeout(300)
            listing["openChars"] = page.evaluate(
                "() => (document.body.innerText || '').length")

            page.goto(base + "/experiment/run?run=" + run_id,
                      wait_until="domcontentloaded")
            run = check_run_page(page, f"{label}/run/{viewport}")
            run.update({"state": "run", "run_id": run_id, "viewport": viewport,
                        "screenshot": shot(page, shots_dir, f"run-{viewport}.png")})
            results.append(run)

            page.goto(base + "/experiment/compare", wait_until="domcontentloaded")
            compare = check_compare_page(page, f"{label}/compare/{viewport}")
            compare.update({"state": "compare", "viewport": viewport,
                            "screenshot": shot(page, shots_dir,
                                               f"compare-{viewport}.png")})
            results.append(compare)

            page.goto(base + "/experiment/single", wait_until="domcontentloaded")
            single = check_single_page(page, f"{label}/single/{viewport}")
            single.update({"state": "single", "viewport": viewport,
                           "screenshot": shot(page, shots_dir,
                                              f"single-{viewport}.png")})
            results.append(single)

            if viewport == "desktop" and shots_dir:
                page.goto(base + "/experiment/run?run=" + run_id,
                          wait_until="domcontentloaded")
                page.wait_for_selector("#preview-tabs button")
                page.wait_for_selector("#stage-strip button")
                stage = page.locator("#stage-strip button").nth(1)
                stage.click()
                page.click("#preview-tabs button[data-tab='result']")
                assert stage.get_attribute("aria-selected") == "true"
                assert page.locator(
                    "#preview-tabs button[data-tab='result']"
                ).get_attribute("aria-selected") == "true"
                page.wait_for_timeout(400)
                shot(page, shots_dir, "run-result-stage-desktop.png")
        finally:
            context.close()
    return results


# --- Controlled fixture ------------------------------------------------------
# A fabricated run root served by the real dashboard in-process: one
# experiment with three arms (A1, A3 with three versions, A5) and a finished
# run carrying a multi-line error event. Nothing here reads or writes a real
# experiment, dataset, GPU or service.

EXPERIMENT_ID = "exp-20261213-1"
FRAME_A = "20260907_010840__3391786.jpg"
FRAME_B = "20260907_010940__3391798.jpg"
FIXTURE_RUNS = (
    ("20261213T090000Z__A1__pilot__aa11bb", "A1"),
    ("20261213T090500Z__A3__pilot__bb22cc", "A3"),
    ("20261213T091000Z__A3__pilot__cc33dd", "A3"),
    ("20261213T091500Z__A3__pilot__dd44ee", "A3"),
    ("20261213T092000Z__A5__pilot__ee55ff", "A5"),
)
FIXTURE_RUN = FIXTURE_RUNS[3][0]  # A3 v3: the rich run


class _FakeProbe:
    """No hardware at all: the fixture never depends on this machine's GPU."""

    def snapshot(self):
        return {"gpu": None, "ram": {}, "cpu_pct": None}


def _append(path, *rows):
    with open(path, "a", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(row if isinstance(row, str) else json.dumps(row))
            handle.write("\n")


def _results_payload(run_id, arm):
    return {
        "schema": 1, "run_id": run_id, "arm": arm, "split": "pilot",
        "iou_threshold": 0.5, "classes": ["person", "telehandler"],
        "per_class": {
            "person": {"precision": 0.9, "recall": 0.8, "f1": 0.85, "tp": 8,
                       "fp": 1, "fn": 2, "mean_iou": 0.7,
                       "ci": {"f1": {"interval": [0.7, 0.9]}}},
            "telehandler": {"precision": 0.7, "recall": 0.6, "f1": 0.64,
                            "tp": 3, "fp": 2, "fn": 2, "mean_iou": 0.6,
                            "ci": {"f1": {"interval": [0.4, 0.8]}}},
        },
        "micro": {"precision": 0.88, "recall": 0.8, "f1": 0.84,
                  "ci": {"f1": {"interval": [0.74, 0.94]}}},
        "mean_iou": 0.71,
        "tightness": {"median": 1.02, "p90": 1.3, "in_range_share": 0.93,
                      "range": [0.7, 1.4]},
        "cost": {"gpu_s_per_frame": 61.7, "wall_s_per_frame": 228.35,
                 "peak_vram_mb": 15234, "usd_per_1k_frames": 0.42,
                 "usd_rate_per_gpu_hour": 1.5},
        "bars": {"B1": {"pass": True}, "B2": {"pass": True},
                 "B3": {"pass": True}, "B5": {"pass": False}},
        "inputs": {},
    }


def write_fixture(root):
    """The 3-arm experiment, the 3-version arm and the rich finished run."""
    from PIL import Image

    gold = root / "gold"
    gold.mkdir()
    image = gold / "frame.png"
    Image.new("RGB", (320, 240), "white").save(image)
    (gold / "frame_index.json").write_text(json.dumps(
        {"schema": 1, "frames": {FRAME_A: str(image), FRAME_B: str(image)}}),
        encoding="utf-8")
    (gold / "gold_references.json").write_text(json.dumps(
        {"person": {FRAME_A: [{"box_xyxy": [10, 10, 100, 100],
                               "status": "good", "drawn": True}]},
         "telehandler": {}, "mixer": {}}), encoding="utf-8")
    (gold / "gold_annotation.json").write_text(json.dumps({
        "schema": 1,
        "references": {
            "person": {FRAME_A: [{"box_xyxy": [10, 10, 100, 100],
                                  "status": "good", "drawn": True}]},
            "telehandler": {FRAME_A: [{"box_xyxy": [200, 100, 280, 200],
                                       "status": "good", "drawn": True}]},
            "mixer": {},
        }}), encoding="utf-8")
    (gold / "gold_manifest.json").write_text(json.dumps({
        "schema_version": 1,
        "frames": [{"image": FRAME_A,
                    "states": {"person": "present", "telehandler": "present",
                               "mixer": "unannotated"}},
                   {"image": FRAME_B,
                    "states": {"person": "present",
                               "telehandler": "verified absent",
                               "mixer": "unannotated"}}]}), encoding="utf-8")

    registry = root / "experiments" / "_registry"
    registry.mkdir(parents=True)
    (registry / (EXPERIMENT_ID + ".json")).write_text(json.dumps({
        "schema": 1, "experiment_id": EXPERIMENT_ID, "label": "Experiment 1",
        "date": "2026-12-13", "split": "pilot",
        "created_at": "2026-12-13T08:00:00Z", "created_by": "check",
        "host": "test", "legacy_runs": []}), encoding="utf-8")

    for run_id, arm in FIXTURE_RUNS:
        run_dir = root / "experiments" / run_id
        run_dir.mkdir(parents=True)
        started = "2026-12-13T%02d:%02d:00Z" % (
            9 + FIXTURE_RUNS.index((run_id, arm)) // 60,
            (FIXTURE_RUNS.index((run_id, arm)) * 5) % 60)
        (run_dir / "run.json").write_text(json.dumps({
            "schema": 2, "run_id": run_id, "arm": arm, "split": "pilot",
            "experiment_id": EXPERIMENT_ID,
            "config_sha256": "a" * 64, "git_sha": "b" * 40,
            "frames": [FRAME_A, FRAME_B] if run_id == FIXTURE_RUN else [FRAME_A],
            "started_at": started,
            "services": {"detector": "yolo11l@9090"}, "host": "ws-01"}),
            encoding="utf-8")
        (run_dir / "stats.jsonl").write_text("".join(json.dumps(row) + "\n" for row in (
            {"seq": 1, "ts": "2026-12-13T09:15:20Z", "mono_s": 10.0,
             "frame_idx": 1, "frames_total": 2, "stage": "detect",
             "gpu": {"util_pct": 55, "mem_used_mb": 12000,
                     "mem_total_mb": 24564, "temp_c": 62, "power_w": 180},
             "cpu_pct": 31, "ram_used_mb": 16000, "ram_total_mb": 32768,
             "elapsed_s": 10.0, "eta_s": 10.0},
            {"seq": 2, "ts": "2026-12-13T09:15:30Z", "mono_s": 20.0,
             "frame_idx": 2, "frames_total": 2, "stage": "verify",
             "gpu": {"util_pct": 61, "mem_used_mb": 12500,
                     "mem_total_mb": 24564, "temp_c": 64, "power_w": 190},
             "cpu_pct": 33, "ram_used_mb": 16100, "ram_total_mb": 32768,
             "elapsed_s": 20.0, "eta_s": 0.0})), encoding="utf-8")
        # The rich run owns the multi-line error the log filter expands.
        events = [
            {"seq": 0, "ts": "2026-12-13T09:15:00Z", "level": "info",
             "stage": "detect", "message": "run started"},
            {"seq": 1, "ts": "2026-12-13T09:15:10Z", "level": "warning",
             "stage": "detect", "message": "slow frame"},
            {"seq": 2, "ts": "2026-12-13T09:15:20Z", "level": "error",
             "stage": "verify",
             "message": "verify failed\nTraceback (most recent call last):\n"
                        "RuntimeError: fixture boom"},
        ] if run_id == FIXTURE_RUN else [
            {"seq": 0, "ts": "2026-12-13T09:00:00Z", "level": "info",
             "stage": "detect", "message": "run started"},
        ]
        (run_dir / "events.jsonl").write_text(
            "".join(json.dumps(row) + "\n" for row in events), encoding="utf-8")
        (run_dir / "summary.json").write_text(json.dumps({
            "schema": 1, "run_id": run_id, "frames_total": 2,
            "frames_done": 2, "gpu_s_total": 123.4, "wall_s_total": 90.0,
            "peak_vram_mb": 15234,
            "stage_ms": {"tile": 240, "detect": 8200, "verify": 12000},
            "per_class": {"person": {"candidates": 14, "accepted": 8}},
            "exit_status": "ok", "exit_code": 0}), encoding="utf-8")
        (run_dir / "results.json").write_text(
            json.dumps(_results_payload(run_id, arm)), encoding="utf-8")
        if run_id != FIXTURE_RUN:
            continue
        _append(run_dir / "predictions.jsonl", {
            "frame": FRAME_A, "arm": arm, "seed": 0,
            "boxes": [
                {"class": "person", "box_xyxy": [10, 10, 100, 100],
                 "score": 0.91, "sources": ["detect"]},
                {"class": "person", "box_xyxy": [300, 200, 350, 250],
                 "score": 0.4, "sources": ["detect"]},
            ],
            "timing_ms": {"detect": 410, "total": 413},
            "stages": {"detect": {"candidates": 2}, "verify": {"in": 2, "out": 1}}})
        _append(run_dir / "tiles.jsonl", {
            "frame": FRAME_A, "image_size": [320, 240], "tile_size": 160,
            "overlap": 0.2, "windows": [[0, 0, 160, 120], [160, 0, 160, 120]]})
        _append(run_dir / "verify_boxes.jsonl",
                {"frame": FRAME_A, "class": "person",
                 "box_xyxy": [10, 10, 100, 100], "score": 0.91,
                 "decision": "kept", "reason": "score_gate", "reply": ""},
                {"frame": FRAME_A, "class": "person",
                 "box_xyxy": [300, 200, 350, 250], "score": 0.4,
                 "decision": "dropped", "reason": "ambiguous",
                 "reply": "{\"human_feature_visible\": false}"})


def start_fixture_server(root):
    """Run the real dashboard in-process over the fixture; returns (base, stop)."""
    import uvicorn

    if str(REPO) not in sys.path:
        sys.path.insert(0, str(REPO))
    from dashboard import experiment_api
    from dashboard.app import app

    saved = (experiment_api.OUT_ROOT, experiment_api.FRAME_INDEX_PATH,
             experiment_api.GOLD_REFERENCES_PATH,
             experiment_api.GOLD_ANNOTATION_PATH,
             experiment_api.GOLD_MANIFEST_PATH, experiment_api.PROBE)
    experiment_api.OUT_ROOT = root / "experiments"
    experiment_api.FRAME_INDEX_PATH = root / "gold" / "frame_index.json"
    experiment_api.GOLD_REFERENCES_PATH = root / "gold" / "gold_references.json"
    experiment_api.GOLD_ANNOTATION_PATH = root / "gold" / "gold_annotation.json"
    experiment_api.GOLD_MANIFEST_PATH = root / "gold" / "gold_manifest.json"
    experiment_api.PROBE = _FakeProbe()
    server = uvicorn.Server(uvicorn.Config(
        app, host="127.0.0.1", port=0, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(200):
        if server.started:
            break
        time.sleep(0.05)
    if not server.started:
        raise RuntimeError("the fixture dashboard did not start")

    def stop():
        server.should_exit = True
        thread.join(timeout=10)
        (experiment_api.OUT_ROOT, experiment_api.FRAME_INDEX_PATH,
         experiment_api.GOLD_REFERENCES_PATH,
         experiment_api.GOLD_ANNOTATION_PATH,
         experiment_api.GOLD_MANIFEST_PATH,
         experiment_api.PROBE) = saved

    return "http://127.0.0.1:%d" % server.servers[0].sockets[0].getsockname()[1], stop


def check_fixture(browser, base, label):
    """The controlled shapes: 3 arms, a 3-version arm and the expandable error."""
    results = []
    for viewport, (width, height) in VIEWPORTS.items():
        context, page = new_page(browser, width, height)
        try:
            page.goto(base + "/experiment", wait_until="domcontentloaded")
            page.wait_for_selector(".experiment-group")
            group = page.locator(".experiment-group").first
            if not group.evaluate("el => el.open"):
                group.locator("summary").first.click()
                page.wait_for_function("(el) => el.open",
                                       arg=group.element_handle())
            expect(group.locator(".arm-tab")).to_have_count(3)
            group.locator('.arm-tab[data-arm="A3"]').click()
            expect(group.locator(".version-tab")).to_have_count(3)
            group.locator('.arm-tab[data-arm="A1"]').click()
            expect(group.locator(".version-tab")).to_have_count(0)
            data = measure(page, EXPERIMENT_SELECTORS)
            assert_common(data, f"{label}/fixture-experiment/{viewport}")
            assert data["stageCards"] == 0
            results.append({"state": "fixture-experiment", "viewport": viewport,
                            "armTabs": 3, "a3Versions": 3, "a1Versions": 0})

            page.goto(base + "/experiment/run?run=" + FIXTURE_RUN,
                      wait_until="domcontentloaded")
            run = check_run_page(page, f"{label}/fixture-run/{viewport}",
                                 log_filter=False)
            results.append(run)

            # The log level filter: error narrows the rows, and the error
            # row's multi-line message expands.
            page.click("#log-details summary")
            expect(page.locator("#log-body tr[data-seq]")).to_have_count(3)
            page.select_option("#log-level", "error")
            page.wait_for_function(
                "() => document.querySelectorAll('#log-body tr[data-seq]').length === 1")
            assert page.locator("#log-body .log-level[data-level='error']").count() == 1
            details = page.locator("#log-body details.log-message")
            expect(details).to_have_count(1)
            details.locator("summary").click()
            expect(details).to_have_attribute("open", "")
            page.select_option("#log-level", "")
            expect(page.locator("#log-body tr[data-seq]")).to_have_count(3)
        finally:
            context.close()
    return results


# --- Main --------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default=DEFAULT_BASE,
                        help="the live dashboard (default %(default)s)")
    parser.add_argument("--label", default="final")
    parser.add_argument("--run", default="",
                        help="the finished run to read (default: newest with 2+ frames)")
    parser.add_argument("--shots", default="",
                        help="write the acceptance screenshots here")
    parser.add_argument("--measurements", default="",
                        help="write the measurements and budgets here (JSON)")
    parser.add_argument("--real-only", action="store_true")
    parser.add_argument("--fixture-only", action="store_true")
    args = parser.parse_args()
    base = args.base.rstrip("/")
    shots_dir = Path(args.shots) if args.shots else None
    if shots_dir:
        shots_dir.mkdir(parents=True, exist_ok=True)

    results = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=chromium())
        try:
            if not args.fixture_only:
                results += check_real_pages(browser, base, args.label, shots_dir,
                                            args.run)
            if not args.real_only:
                root = Path(tempfile.mkdtemp(prefix="experiment-ux-"))
                stop = None
                try:
                    write_fixture(root)
                    fixture_base, stop = start_fixture_server(root)
                    results += check_fixture(browser, fixture_base, args.label)
                finally:
                    if stop is not None:
                        stop()
                    shutil.rmtree(root, ignore_errors=True)
        finally:
            browser.close()

    # The design's budgets, measured on the desktop real pages.
    desktop = {entry["state"]: entry for entry in results
               if entry.get("viewport") == "desktop"}
    actual = {
        ("/experiment collapsed", "chars"): desktop["experiment"]["chars"],
        ("/experiment one open", "chars"): desktop["experiment"]["openChars"],
        ("/experiment stage cards", "stageCards"): desktop["experiment"]["stageCards"],
        ("/experiment/run finished", "chars"): desktop["run"]["chars"],
        ("/experiment/run finished", "details"): desktop["run"]["details"],
        ("/experiment/run finished", "buttons"): desktop["run"]["buttons"],
        ("/experiment/run finished", "inputs"): desktop["run"]["inputs"],
        ("/experiment/run finished", "selects"): desktop["run"]["selects"],
        ("/experiment/run finished", "hwCards"): desktop["run"]["hwCards"],
        ("/experiment/run finished", "gpuCharts"): desktop["run"]["gpuCharts"],
        ("/experiment/compare", "chars"): desktop["compare"]["chars"],
        ("/experiment/compare", "emptyCharts"): desktop["compare"]["emptyCharts"],
    }
    budgets = [budget_row(name, metric, actual[(name, metric)], budget)
               for name, metric, budget in BUDGETS]
    payload = {"base": base, "run_id": desktop["run"]["run_id"],
               "pages": results, "budgets": budgets}
    if args.measurements:
        path = Path(args.measurements)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, indent=1), encoding="utf-8")
        print("wrote", path)
    for row in budgets:
        print("BUDGET %-28s %-11s actual=%-6s budget=%-5s %s" % (
            row["name"], row["metric"], row["actual"], row["budget"],
            "pass" if row["pass"] else "OVER"))
    print("experiment UX check OK: %d page readings" % len(results))
    return 0


if __name__ == "__main__":
    sys.exit(main())
