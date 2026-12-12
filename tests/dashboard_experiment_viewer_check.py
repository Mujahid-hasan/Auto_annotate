"""Playwright evidence for the redesigned experiment viewer (P1 list, P2 run).

Two halves, both read-only:

* **Real page** - against a dashboard already running (default
  ``http://127.0.0.1:8124``): captures the experiment list (with one experiment
  expanded) and the newest run detail at 1905x945 and 760x900, and measures
  overflow, banned strings and key-text contrast.
* **Controlled fixtures** - a fabricated run tree served by an in-process
  dashboard whose experiment settings point at it. The pages are driven in a
  real browser and every acceptance gate is asserted from the DOM:
  experiments grouped one row per arm·split with runs nested and time-labelled;
  the drill-down staged narrative with descriptions, tile preview and the
  checker definition; exactly two tabs; right/wrong classification with the
  summary counts; per-category toggles; slicing windows gone; the recorded
  panel collapsed; working pan (transform changes, page does not scroll),
  zoom and fit-to-window; and the missing-sidecar states that teach instead of
  going blank.

Usage::

    python tests/dashboard_experiment_viewer_check.py --label after --expect-viewer
    python tests/dashboard_experiment_viewer_check.py --label before --real-only

--expect-viewer turns the captured measurements into assertions (both
viewports: no horizontal overflow, no banned strings, key-text contrast
>= 4.5:1). Chromium uses the same ungoogled-chromium fallback as
tests/dashboard_browser_check.py (the chrlauncher path is stale here).

Writes reports/figures/dashboard-experiment-viewer/<label>/.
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
OUT = REPO / "reports" / "figures" / "dashboard-experiment-viewer"
BASE = "http://127.0.0.1:8124"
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

BANNED = ("not_measured", "NaN", "undefined")
FRAME_A = "20260907_010840__3391786.jpg"
FRAME_B = "20260907_010940__3391798.jpg"
RUN_A = "20261210T120837Z__A3__pilot__aa11bb"   # newest: grouping, viewer
RUN_B = "20261210T100000Z__A3__pilot__bb22cc"   # same experiment, older
RUN_C = "20261209T090000Z__A5__pilot__cc33dd"   # other experiment, no sidecars

CONTRAST_SELECTORS = [
    "h1", ".nav-row", ".experiment-name", ".experiment-meta",
    ".experiment-stages", ".run-time", ".exp-frame-pick", ".exp-tabs button",
    ".overlay-toggle", ".exp-frame-summary", ".exp-legend li",
    ".exp-recorded > summary", ".stage-what", ".stage-settings",
    ".sidecar-section h4", ".sidecar-meta", ".sidecar-note",
]


def chromium() -> str:
    if not CHROME:
        raise RuntimeError("No existing Chromium executable in " + repr(_CANDIDATES))
    return CHROME


# --- Fixture -----------------------------------------------------------------

class FakeProbe:
    def snapshot(self):
        return {"gpu": None, "ram": {}, "cpu_pct": None}


def _run_meta(run_id, frames, arm, split, started):
    return {"schema": 1, "run_id": run_id, "arm": arm, "split": split,
            "config_sha256": "a" * 64, "git_sha": "b" * 40, "frames": frames,
            "benchmark_lock_sha256": "c" * 64,
            "services": {"yolo11l": "http://detector:8092",
                         "vlm": "http://vlm:9013"},
            "started_at": started, "host": "ws-01"}


def _write_run(root, run_id, frames, arm, split, started, summary=None):
    run_dir = root / "experiments" / run_id
    run_dir.mkdir(parents=True)
    (run_dir / "run.json").write_text(
        json.dumps(_run_meta(run_id, frames, arm, split, started)),
        encoding="utf-8")
    for name in ("stats.jsonl", "events.jsonl", "predictions.jsonl"):
        (run_dir / name).write_text("", encoding="utf-8")
    if summary is not None:
        (run_dir / "summary.json").write_text(json.dumps(summary),
                                             encoding="utf-8")
    return run_dir


def _append(path, *rows):
    with open(path, "a", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(row if isinstance(row, str) else json.dumps(row))
            handle.write("\n")


def write_fixture(root):
    """Two experiments: A3 with two runs and sidecars, A5 with none."""
    from PIL import Image

    gold = root / "gold"
    gold.mkdir()
    sizes = {FRAME_A: (640, 1600), FRAME_B: (400, 300)}
    index = {}
    for frame, size in sizes.items():
        image = gold / (frame + ".png")
        Image.new("RGB", size, "white").save(image)
        index[frame] = str(image)
    (gold / "frame_index.json").write_text(
        json.dumps({"schema": 1, "frames": index}), encoding="utf-8")
    (gold / "gold_references.json").write_text("{}", encoding="utf-8")
    (gold / "gold_annotation.json").write_text(json.dumps({
        "schema": 1,
        "references": {
            "person": {FRAME_A: [
                {"box_xyxy": [10, 10, 100, 100], "status": "good", "drawn": True},
                {"box_xyxy": [400, 300, 500, 400], "status": "good", "drawn": True},
                {"box_xyxy": [350, 800, 450, 900], "status": "good", "drawn": True}],
                FRAME_B: []},
            "telehandler": {FRAME_A: [
                {"box_xyxy": [200, 20, 300, 120], "status": "good", "drawn": True}]},
            "mixer": {FRAME_A: []},
        }}), encoding="utf-8")
    (gold / "gold_manifest.json").write_text(json.dumps({
        "schema_version": 1,
        "frames": [{"image": FRAME_A,
                    "states": {"person": "present", "telehandler": "present",
                               "mixer": "verified absent"}},
                   {"image": FRAME_B,
                    "states": {"person": "present", "telehandler": "present",
                               "mixer": "unannotated"}}]}), encoding="utf-8")

    summary = {"schema": 1, "run_id": RUN_A, "frames_total": 2, "frames_done": 2,
               "gpu_s_total": 12.0, "wall_s_total": 90.0, "peak_vram_mb": 1024,
               "stage_ms": {"tile": 240, "detect": 8200, "nms": 40,
                            "verify": 12000, "find_all": 3000, "fuse": 60},
               "per_class": {"person": {"candidates": 4, "accepted": 2}},
               "exit_status": "ok", "exit_code": 0}
    run_a = _write_run(root, RUN_A, [FRAME_A, FRAME_B], "A3", "pilot",
                       "2026-12-10T12:08:37Z", summary)
    _write_run(root, RUN_B, [FRAME_A], "A3", "pilot",
               "2026-12-10T10:00:00Z",
               {"schema": 1, "run_id": RUN_B, "frames_total": 1,
                "frames_done": 1, "stage_ms": {"tile": 120, "detect": 4000},
                "exit_status": "ok", "exit_code": 0})
    _write_run(root, RUN_C, [FRAME_A], "A5", "pilot",
               "2026-12-09T09:00:00Z",
               {"schema": 1, "run_id": RUN_C, "frames_total": 1,
                "frames_done": 1, "stage_ms": {"detect": 1000},
                "exit_status": "ok", "exit_code": 0})

    _append(run_a / "predictions.jsonl", {
        "frame": FRAME_A, "arm": "A3", "seed": 0,
        "boxes": [
            {"class": "person", "box_xyxy": [10, 10, 100, 100], "score": 0.9,
             "sources": ["detect"]},
            {"class": "person", "box_xyxy": [370, 820, 470, 920], "score": 0.6,
             "sources": ["detect"]},
            {"class": "mixer", "box_xyxy": [200, 20, 300, 120], "score": 0.7,
             "sources": ["detect"]},
            {"class": "person", "box_xyxy": [600, 600, 650, 650], "score": 0.4,
             "sources": ["detect"]},
        ],
        "timing_ms": {"tile": 10, "detect": 400, "verify": 900, "total": 1310},
        "stages": {"tile": {"out": 2}, "detect": {"candidates": 4},
                   "verify": {"in": 4, "out": 2}},
    })
    _append(run_a / "tiles.jsonl", {
        "frame": FRAME_A, "image_size": [640, 1600], "tile_size": 320,
        "overlap": 0.2, "windows": [[0, 0, 320, 800], [320, 0, 320, 800]]})
    _append(
        run_a / "verify_boxes.jsonl",
        {"frame": FRAME_A, "class": "person", "box_xyxy": [10, 10, 100, 100],
         "score": 0.9, "decision": "kept", "reason": "yes",
         "reply": '{"human_feature_visible": true}'},
        {"frame": FRAME_A, "class": "person", "box_xyxy": [700, 700, 750, 750],
         "score": 0.3, "decision": "dropped", "reason": "clear_negative",
         "reply": '{"human_feature_visible": false}'},
    )


def _start_fixture_server(root):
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
    experiment_api.PROBE = FakeProbe()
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
         experiment_api.GOLD_MANIFEST_PATH, experiment_api.PROBE) = saved

    return "http://127.0.0.1:%d" % server.servers[0].sockets[0].getsockname()[1], stop


# --- Browser helpers ---------------------------------------------------------

def new_page(browser, width, height, theme="light"):
    context = browser.new_context(viewport={"width": width, "height": height})
    context.add_init_script(f"localStorage.setItem('ls-theme', '{theme}');")
    page = context.new_page()
    page.set_default_timeout(30000)
    page.set_default_navigation_timeout(60000)
    page.route("**/favicon.ico", lambda route: route.fulfill(status=204))
    return context, page


MEASURE_JS = """
() => {
  const doc = document.documentElement;
  const text = document.body.innerText || "";
  const nullWords = (text.match(/(?:^|[^\\w-])null(?:$|[^\\w-])/gi) || []).length;
  const count = (s) => document.querySelectorAll(s).length;
  const inner = (s) => (document.querySelector(s) || {}).innerText || "";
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
    navRows: count(".rail .nav-row"),
    experimentNav: count('.rail .nav-row[href="/experiment"]'),
    experimentGroups: count(".experiment-group"),
    runs: count(".experiment-run"),
    runTimes: [...document.querySelectorAll(".experiment-run .run-time")]
      .map((el) => el.textContent.trim()),
    stages: count(".stage-card"),
    stageWhat: [...document.querySelectorAll(".stage-what")]
      .map((el) => el.textContent.trim()),
    tabs: [...document.querySelectorAll("#preview-tabs button")]
      .map((el) => el.textContent.trim()),
    toggles: [...document.querySelectorAll(".overlay-toggle")]
      .map((el) => el.textContent.trim()),
    summary: inner("#frame-summary"),
    legend: count("#match-legend li"),
    tileWindows: count(".tile-window"),
    matchBoxes: count(".match-box"),
    accurate: count(".match-box[data-category='accurate']"),
    position: count(".match-box[data-category='position']"),
    classWrong: count(".match-box[data-category='class']"),
    extra: count(".match-box[data-category='extra']"),
    missed: count(".match-box[data-category='missed']"),
    groundTruth: count(".match-box[data-category='ground_truth']"),
    recordedOpen: (document.getElementById("recorded-details") || {}).open,
    zoom: inner("#preview-zoom"),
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


def measure(page):
    data = page.evaluate(MEASURE_JS)
    data["contrast"] = page.evaluate(CONTRAST_JS, CONTRAST_SELECTORS)
    return data


def assert_common(data, where):
    problems = []
    if data["overflow"]:
        problems.append("horizontal overflow %s > %s"
                        % (data["scrollWidth"], data["clientWidth"]))
    for key, value in data["banned"].items():
        if value:
            problems.append("banned string %s=%r" % (key, value))
    for selector, value in data["contrast"].items():
        if value and value["ratio"] is not None and value["ratio"] < 4.5:
            problems.append("contrast %s = %s < 4.5" % (selector, value["ratio"]))
    assert not problems, "%s: %s" % (where, "; ".join(problems))


def shot(page, label, name):
    path = OUT / label / name
    path.parent.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(path), full_page=True)
    return str(path)


# --- Real page ---------------------------------------------------------------

def capture_real(browser, label, base, expect_viewer):
    import urllib.request

    with urllib.request.urlopen(base + "/api/experiment/experiments",
                                timeout=10) as response:
        groups = json.load(response)
    if not groups:
        print("[%s] real: no experiment on this server - skipped" % label)
        return []
    run_id = groups[0]["runs"][0]["run_id"]
    results = []
    for viewport, (width, height) in VIEWPORTS.items():
        context, page = new_page(browser, width, height)
        try:
            page.goto(base + "/experiment?experiment=" + groups[0]["key"],
                      wait_until="domcontentloaded")
            page.wait_for_selector(".experiment-group[open]")
            page.wait_for_selector(".experiment-narrative .stage-card",
                                   timeout=60000)
            page.wait_for_timeout(300)
            listing = measure(page)
            listing.update({"state": "real-list", "viewport": viewport,
                            "width": width, "height": height,
                            "screenshot": shot(page, label,
                                               f"{label}-real-list-{viewport}.png")})
            results.append(listing)
            print("[%s/real-list/%s] overflow=%s w=%s/%s h=%s groups=%s runs=%s "
                  "stages=%s times=%s banned=%s"
                  % (label, viewport, listing["overflow"], listing["scrollWidth"],
                     listing["clientWidth"], listing["bodyHeight"],
                     listing["experimentGroups"], listing["runs"],
                     listing["stages"], listing["runTimes"][:3], listing["banned"]))

            page.goto(base + "/experiment/run?run=" + run_id,
                      wait_until="domcontentloaded")
            page.wait_for_selector("#frame-summary")
            page.wait_for_function(
                "() => document.getElementById('frame-summary').textContent.length > 0")
            page.wait_for_timeout(400)
            detail = measure(page)
            detail.update({"state": "real-run", "run_id": run_id,
                           "viewport": viewport, "width": width, "height": height,
                           "screenshot": shot(page, label,
                                              f"{label}-real-run-{viewport}.png")})
            results.append(detail)
            print("[%s/real-run/%s] overflow=%s w=%s/%s h=%s tabs=%s toggles=%s "
                  "boxes=%s recordedOpen=%s banned=%s"
                  % (label, viewport, detail["overflow"], detail["scrollWidth"],
                     detail["clientWidth"], detail["bodyHeight"], detail["tabs"],
                     len(detail["toggles"]), detail["matchBoxes"],
                     detail["recordedOpen"], detail["banned"]))
            if expect_viewer:
                assert_common(listing, f"{label}/real-list/{viewport}")
                assert listing["experimentGroups"] >= 1
                assert listing["runs"] >= 1
                assert listing["stages"] >= 1
                assert all(time for time in listing["runTimes"])
                assert listing["experimentNav"] == 1
                assert_common(detail, f"{label}/real-run/{viewport}")
                assert [tab.lower() for tab in detail["tabs"]] == [
                    "ground truth", "experiment result"]
                assert detail["legend"] >= 7
                assert detail["recordedOpen"] is False
        finally:
            context.close()
    return results


# --- Controlled fixture states ----------------------------------------------

def settle_run(page):
    page.wait_for_selector("#frame-summary")
    page.wait_for_function(
        "() => document.getElementById('frame-summary').textContent.length > 0")
    page.wait_for_timeout(200)


def frame_transform(page):
    return page.eval_on_selector("#preview-frame", "el => el.style.transform")


def check_fixture_states(browser, label, base):
    from dashboard.experiment_view import time_label

    results = []
    for viewport, (width, height) in VIEWPORTS.items():
        context, page = new_page(browser, width, height)
        try:
            # --- P1: experiments, grouped and timed -------------------------
            page.goto(base + "/experiment", wait_until="domcontentloaded")
            page.wait_for_selector(".experiment-group")
            expect(page.locator(".experiment-group")).to_have_count(2)
            expect(page.locator(".experiment-group[data-key='a3-pilot']")
                   ).to_have_count(1)
            expect(page.locator(".experiment-group[data-key='a5-pilot']")
                   ).to_have_count(1)
            # Newest experiment first; the A3 experiment nests two runs.
            names = page.locator(".experiment-name").all_inner_texts()
            assert names == ["A3 · pilot", "A5 · pilot"], names
            a3 = page.locator(".experiment-group[data-key='a3-pilot']")
            assert a3.locator(".experiment-run").count() == 2
            times = a3.locator(".experiment-run .run-time").evaluate_all(
                "els => els.map((el) => el.textContent.trim())")
            assert times == [time_label("2026-12-10T12:08:37Z"),
                             time_label("2026-12-10T10:00:00Z")], times
            # URL-addressable selection: opening writes ?experiment=<key>.
            a3.locator("summary").click()
            page.wait_for_function(
                "() => location.search === '?experiment=a3-pilot'")
            expect(a3.locator(".experiment-narrative .stage-card").first
                   ).to_be_visible()
            # The selection is URL-addressable: reloading the URL reopens it.
            page.goto(base + "/experiment?experiment=a3-pilot",
                      wait_until="domcontentloaded")
            page.wait_for_selector(
                ".experiment-group[data-key='a3-pilot'][open] .stage-card")
            assert page.locator(
                ".experiment-group[data-key='a3-pilot'][open]").count() == 1
            # Drill-down: the staged narrative describes the experiment.
            stage_names = a3.locator(".stage-card").evaluate_all(
                "els => els.map((el) => el.dataset.stage)")
            assert stage_names[:3] == ["tile", "detect", "nms"], stage_names
            assert "verify" in stage_names
            whats = a3.locator(".stage-what").all_inner_texts()
            assert all(text.strip() for text in whats)
            # The tile plan is previewed from the real windows.
            expect(a3.locator(".stage-tile-preview rect")).to_have_count(2)
            expect(a3.locator("#sidecar-tiling, .stage-card[data-stage='tile']")
                   ).to_have_count(1)
            # The verify definition carries the checker's own question.
            a3.locator("#checker-definitions > summary").click()
            expect(a3.locator("#definition-person")).to_be_visible()
            expect(a3.locator("#definition-person")).to_contain_text(
                "human_feature_visible")
            p1 = measure(page)
            p1.update({"state": "fixture-list", "viewport": viewport,
                       "screenshot": shot(page, label,
                                          f"{label}-state-list-{viewport}.png")})
            results.append(p1)
            assert_common(p1, f"{label}/fixture-list/{viewport}")

            # --- P2: the frame viewer ---------------------------------------
            page.goto(base + "/experiment/run?run=" + RUN_A,
                      wait_until="domcontentloaded")
            settle_run(page)
            # Exactly two tabs, from the server.
            expect(page.locator("#preview-tabs button")).to_have_count(2)
            assert [text.lower() for text in
                    page.locator("#preview-tabs button").all_inner_texts()] == [
                "ground truth", "experiment result"]
            # Ground truth tab: the three human boxes, no slicing windows.
            expect(page.locator(".match-box[data-category='ground_truth']")
                   ).to_have_count(4)
            expect(page.locator(".tile-window")).to_have_count(0)
            expect(page.locator("#frame-summary")).to_contain_text(
                "Ground truth: 4 objects")
            expect(page.locator("#match-legend li")).to_have_count(10)
            # One legend: colour = outcome, style = source/decision.
            legend = page.locator("#match-legend").inner_text()
            assert "Accurate" in legend and "Ground truth" in legend
            assert "Verify dropped" in legend
            # The recorded panel is collapsed on load.
            assert page.eval_on_selector("#recorded-details", "el => el.open") is False
            expect(page.locator("#recorded-details .sidecar-row")).to_have_count(2)
            page.click("#recorded-summary")
            expect(page.locator("#outcome-summary")).to_be_visible()
            expect(page.locator(".outcome-row")).to_have_count(5)

            # Result tab: right/wrong with the owner-shaped summary.
            page.click("#preview-tabs button[data-tab='result']")
            expect(page.locator("#frame-summary")).to_contain_text(
                "Ground truth has 4 objects; you proposed 4")
            summary = page.inner_text("#frame-summary")
            for piece in ("1 accurate", "1 with clearly different box positions",
                          "1 with a different class", "1 missed", "1 extra"):
                assert piece in summary, (piece, summary)
            expect(page.locator(".match-box[data-category='accurate']")
                   ).to_have_count(1)
            expect(page.locator(".match-box[data-category='position']")
                   ).to_have_count(1)
            expect(page.locator(".match-box[data-category='class']")
                   ).to_have_count(1)
            expect(page.locator(".match-box[data-category='extra']")
                   ).to_have_count(1)
            expect(page.locator(".match-box[data-category='missed']")
                   ).to_have_count(1)
            toggle_text = " ".join(page.locator(".overlay-toggle").all_inner_texts())
            for piece in ("Accurate", "Wrong · position", "Wrong · class",
                          "Wrong · extra", "Wrong · missed", "Verify kept",
                          "Verify dropped"):
                assert piece in toggle_text, (piece, toggle_text)

            # Per-category toggles hide their layer.
            total = page.locator(".match-box").count()
            page.locator(".overlay-toggle", has_text="Accurate"
                         ).locator("input").uncheck()
            assert page.locator(".match-box:not(.is-hidden)").count() < total
            page.locator(".overlay-toggle", has_text="Accurate"
                         ).locator("input").check()

            # Thin outlines only: no filled box, a non-scaling stroke of at
            # most 1.6 px, and a distinct style per outcome.
            strokes = page.eval_on_selector_all(".match-box", """els => els.map((el) => {
                const cs = getComputedStyle(el);
                return {style: el.dataset.style, fill: cs.fill,
                        width: cs.strokeWidth, vector: cs.vectorEffect,
                        dash: cs.strokeDasharray};
            })""")
            for row in strokes:
                assert row["fill"] == "none", row
                assert row["vector"] == "non-scaling-stroke", row
                assert float(row["width"].replace("px", "")) <= 1.6, row
            assert len({row["style"] for row in strokes}) >= 3, strokes
            # The tiling grid is an explicit toggle, off by default and thin.
            tile_toggle = page.locator(".overlay-toggle", has_text="Tiling windows")
            assert tile_toggle.locator("input").is_checked() is False
            assert page.locator(".match-tile:not(.is-hidden)").count() == 0
            tile_toggle.locator("input").check()
            expect(page.locator(".match-tile:not(.is-hidden)")).to_have_count(2)
            tile = page.eval_on_selector(".match-tile", """(el) => {
                const cs = getComputedStyle(el);
                return {fill: cs.fill, width: cs.strokeWidth,
                        dash: cs.strokeDasharray, opacity: cs.opacity};
            }""")
            assert tile["fill"] == "none" and tile["width"] == "1px", tile
            assert tile["dash"] not in ("none", ""), tile
            assert float(tile["opacity"]) < 1, tile

            # --- Viewport: zoom, pan, fit -----------------------------------
            page.click("#preview-zoom-in")
            page.click("#preview-zoom-in")
            zoomed = page.inner_text("#preview-zoom")
            assert zoomed != "100%", zoomed
            page.locator("#preview-viewport").scroll_into_view_if_needed()
            before = frame_transform(page)
            scroll_before = page.evaluate("window.scrollY")
            box = page.locator("#preview-viewport").bounding_box()
            cx, cy = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
            page.mouse.move(cx, cy)
            page.mouse.down()
            page.mouse.move(cx - 120, cy - 80, steps=8)
            page.mouse.up()
            assert frame_transform(page) != before
            assert page.evaluate("window.scrollY") == scroll_before
            # A drag at 100% must not scroll the page either.
            page.click("#preview-actual")
            scroll_before = page.evaluate("window.scrollY")
            page.mouse.move(cx, cy)
            page.mouse.down()
            page.mouse.move(cx, cy + 220, steps=8)
            page.mouse.up()
            assert page.evaluate("window.scrollY") == scroll_before
            # Fit to window: the tall frame shrinks to the viewport.
            page.click("#preview-fit")
            fitted = page.eval_on_selector("#preview-frame", """(el) => ({
                transform: el.style.transform,
                height: el.offsetHeight,
                scale: parseFloat((el.style.transform.match(/scale\\(([^)]+)\\)/) || [0, 1])[1]),
            })""")
            viewport_height = page.eval_on_selector(
                "#preview-viewport", "el => el.clientHeight")
            assert fitted["scale"] < 1, fitted
            assert fitted["height"] * fitted["scale"] <= viewport_height + 1, (
                fitted, viewport_height)
            # The boxes at fit-to-window: thin outlines over the image.
            page.locator("#frame-inspector").screenshot(
                path=str(OUT / label / f"{label}-state-boxes-{viewport}.png"))

            # --- Frame switch: per-frame states -----------------------------
            page.select_option("#frame-select", FRAME_B)
            page.wait_for_function(
                "() => document.getElementById('frame-summary').textContent.length > 0")
            expect(page.locator("#sidecar-verify .sidecar-note")).to_contain_text(
                "No verify boxes were recorded for this frame")
            expect(page.locator("#sidecar-tiling .sidecar-note")).to_contain_text(
                "No tiling row was recorded for this frame")

            # --- A run with no sidecars at all teaches, never blanks -------
            page.goto(base + "/experiment/run?run=" + RUN_C,
                      wait_until="domcontentloaded")
            settle_run(page)
            expect(page.locator("#sidecar-tiling .sidecar-note")).to_contain_text(
                "not recorded")
            expect(page.locator("#sidecar-verify .sidecar-note")).to_contain_text(
                "not recorded")
            expect(page.locator("#stage-missing")).to_contain_text("not recorded")
            expect(page.locator("#stage-missing-text")).to_contain_text(
                "Not recorded")
            expect(page.locator("#stage-cards .stage-card")).to_have_count(1)

            data = measure(page)
            data.update({"state": "fixture-run", "viewport": viewport,
                         "screenshot": shot(page, label,
                                            f"{label}-state-run-{viewport}.png")})
            results.append(data)
            assert_common(data, f"{label}/fixture-run/{viewport}")

            page.goto(base + "/experiment/run?run=" + RUN_A,
                      wait_until="domcontentloaded")
            settle_run(page)
            page.screenshot(path=str(OUT / label /
                                     f"{label}-state-viewer-{viewport}.png"),
                            full_page=True)
            print("[%s/fixture/%s] OK: 2 experiments grouped + timed, staged "
                  "drill-down, 2 tabs, right/wrong summary, toggles, pan/fit, "
                  "missing sidecars" % (label, viewport))
        finally:
            context.close()
    return results


# --- Main --------------------------------------------------------------------

def main():
    global BASE
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", required=True, help="before|after|...")
    parser.add_argument("--expect-viewer", action="store_true",
                        help="assert the acceptance gates")
    parser.add_argument("--theme", default="light", choices=("light", "dark"))
    parser.add_argument("--base", default=BASE)
    parser.add_argument("--real-only", action="store_true",
                        help="only capture the live page (no fixture server)")
    parser.add_argument("--fixture-only", action="store_true",
                        help="only run the controlled fixture states")
    args = parser.parse_args()
    BASE = args.base.rstrip("/")
    OUT.mkdir(parents=True, exist_ok=True)
    results = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=chromium())
        try:
            if not args.fixture_only:
                results += capture_real(browser, args.label, BASE,
                                        args.expect_viewer)
            if not args.real_only:
                root = Path(tempfile.mkdtemp(prefix="experiment-viewer-"))
                stop = None
                try:
                    write_fixture(root)
                    base, stop = _start_fixture_server(root)
                    results += check_fixture_states(browser, args.label, base)
                finally:
                    if stop is not None:
                        stop()
                    shutil.rmtree(root, ignore_errors=True)
            path = OUT / args.label / f"{args.label}-measurements.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(results, indent=1), encoding="utf-8")
            print("wrote", path)
        finally:
            browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
