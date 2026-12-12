"""Playwright evidence for the round-3 experiment results viewer.

Two halves, both read-only:

* **Real page** - against a dashboard already running (default
  ``http://127.0.0.1:8124``): captures the newest experiment run at 1905x945
  and 760x900 and measures the gallery, the stage strip, the master toggles,
  the per-image stats, overflow, banned strings and key-text contrast.
* **Controlled fixture** - a fabricated run tree with TEN frames (the owner's
  "ten image results") served by an in-process dashboard. Every acceptance
  gate is asserted from the DOM: the gallery has one tile per frame and a
  click selects it; the stage strip is in pipeline order, every stage prints
  a one-line purpose, a click switches the shown output, and a stage without
  a record says so; the ground-truth and output master toggles overlay and
  hide independently; every outcome has its own thin non-scaling style; the
  per-image stats carry the real correct/wrong counts; both tabs and the
  tiling toggle work.

Usage::

    python tests/dashboard_experiment_results_check.py --label after --expect-results
    python tests/dashboard_experiment_results_check.py --label before --real-only

--expect-results turns the captured measurements into assertions (both
viewports: no horizontal overflow, no banned strings, key-text contrast
>= 4.5:1). Chromium uses the same ungoogled-chromium fallback as
tests/dashboard_browser_check.py (the chrlauncher path is stale here).

Writes reports/figures/dashboard-experiment-results-round2/<label>/.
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
OUT = REPO / "reports" / "figures" / "dashboard-experiment-results-round2"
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
RUN = "20261211T183722Z__A4__pilot__5e6358"
FRAMES = [f"20260101_0000{index:02d}__10{index:04d}.jpg" for index in range(10)]
FRAME = FRAMES[0]

CONTRAST_SELECTORS = [
    "h1", ".exp-purpose", ".exp-frame-pick", ".exp-tabs button",
    ".overlay-toggle", ".exp-frame-summary", ".exp-legend li",
    ".stage-what", ".stage-settings", ".stage-strip button",
    ".stage-purpose-line", ".stage-output-note", ".exp-gallery-label",
    ".frame-stat", ".sidecar-section h4", ".sidecar-note", ".exp-detail-toggle",
]


def chromium() -> str:
    if not CHROME:
        raise RuntimeError("No existing Chromium executable in " + repr(_CANDIDATES))
    return CHROME


# --- Fixture -----------------------------------------------------------------

class FakeProbe:
    def snapshot(self):
        return {"gpu": None, "ram": {}, "cpu_pct": None}


def _append(path, *rows):
    with open(path, "a", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(row if isinstance(row, str) else json.dumps(row))
            handle.write("\n")


def _write_run(root):
    from PIL import Image

    gold = root / "gold"
    gold.mkdir()
    index = {}
    for frame in FRAMES:
        image = gold / (frame + ".png")
        # Bigger than the 1600 px thumbnail cap, so the Full detail mode is
        # provably a different resolution (not just a different URL).
        Image.new("RGB", (3200, 2400), "white").save(image)
        index[frame] = str(image)
    (gold / "frame_index.json").write_text(
        json.dumps({"schema": 1, "frames": index}), encoding="utf-8")
    (gold / "gold_references.json").write_text("{}", encoding="utf-8")
    (gold / "gold_annotation.json").write_text(json.dumps({
        "schema": 1,
        "references": {
            "person": {FRAME: [
                {"box_xyxy": [10, 10, 100, 100], "status": "good", "drawn": True},
                {"box_xyxy": [200, 120, 280, 200], "status": "good", "drawn": True}]},
            "telehandler": {FRAME: [
                {"box_xyxy": [120, 20, 200, 100], "status": "good", "drawn": True}]},
            "mixer": {FRAME: [
                {"box_xyxy": [30, 150, 90, 220], "status": "good", "drawn": True}]},
        }}), encoding="utf-8")
    (gold / "gold_manifest.json").write_text(json.dumps({
        "schema_version": 1,
        "frames": [{"image": frame,
                    "states": {"person": "present", "telehandler": "present",
                               "mixer": "present"}} for frame in FRAMES]}),
        encoding="utf-8")

    run_dir = root / "experiments" / RUN
    run_dir.mkdir(parents=True)
    (run_dir / "run.json").write_text(json.dumps({
        "schema": 1, "run_id": RUN, "arm": "A4", "split": "pilot",
        "config_sha256": "a" * 64, "git_sha": "b" * 40, "frames": FRAMES,
        "benchmark_lock_sha256": "c" * 64,
        "services": {"yolo11l": "http://detector:8092",
                     "vlm": "http://vlm:9013"},
        "started_at": "2026-12-11T18:37:22Z", "host": "ws-01"}),
        encoding="utf-8")
    (run_dir / "stats.jsonl").write_text(
        json.dumps({"seq": 1, "ts": "2026-12-11T18:37:22Z", "frame_idx": 10,
                    "frames_total": 10, "stage": "fuse",
                    "gpu": {"util_pct": 40, "mem_used_mb": 1024,
                            "mem_total_mb": 24564, "temp_c": 50, "power_w": 90},
                    "cpu_pct": 12, "ram_used_mb": 2048, "ram_total_mb": 32768,
                    "elapsed_s": 120, "eta_s": 0}) + "\n", encoding="utf-8")
    (run_dir / "events.jsonl").write_text(
        json.dumps({"seq": 0, "ts": "2026-12-11T18:37:22Z", "level": "info",
                    "stage": None, "message": "run started"}) + "\n",
        encoding="utf-8")
    (run_dir / "summary.json").write_text(json.dumps({
        "schema": 1, "run_id": RUN, "frames_total": 10, "frames_done": 10,
        "gpu_s_total": 120.0, "wall_s_total": 300.0, "peak_vram_mb": 1024,
        "stage_ms": {"tile": 240, "detect": 8200, "nms": 40, "verify": 12000,
                     "find_all": 3000, "merge": 5, "fuse": 60},
        "per_class": {"person": {"candidates": 4, "accepted": 2}},
        "exit_status": "ok", "exit_code": 0}), encoding="utf-8")
    (run_dir / "results.json").write_text(json.dumps({
        "schema": 1, "run_id": RUN, "arm": "A4", "split": "pilot",
        "micro": {"precision": 0.8, "recall": 0.7, "f1": 0.75},
        "mean_iou": 0.65,
        "tightness": {"median": 1.1, "in_range_share": 0.9},
        "per_class": {"person": {"precision": 0.8, "recall": 0.7, "f1": 0.75}},
    }), encoding="utf-8")

    stages = {
        "tile": {"out": 2},
        "detect": {"in": 0, "out": 4, "below_conf": 0},
        "nms": {"in": 4, "out": 4},
        "verify": {"in": 4, "accepted": 2, "rejected": 0, "out": 4},
        "find_all": {"added": 1, "candidates": 5},
        "merge": {"in": 5, "merged": 1, "out": 4},
        "fuse": {"in": 4, "merged": 0, "out": 4},
    }
    boxes = [
        {"class": "person", "box_xyxy": [10, 10, 100, 100], "score": 0.9,
         "sources": ["detect"]},
        {"class": "person", "box_xyxy": [240, 120, 340, 200], "score": 0.6,
         "sources": ["detect"]},
        {"class": "mixer", "box_xyxy": [120, 20, 200, 100], "score": 0.7,
         "sources": ["detect"]},
        {"class": "person", "box_xyxy": [280, 20, 310, 50], "score": 0.4,
         "sources": ["detect"]},
    ]
    for frame in FRAMES:
        _append(run_dir / "predictions.jsonl", {
            "frame": frame, "arm": "A4", "seed": 0,
            "boxes": boxes if frame == FRAME else [],
            "timing_ms": {"tile": 10, "detect": 400, "verify": 900,
                          "total": 1310},
            "stages": stages,
        })
    _append(run_dir / "tiles.jsonl", {
        "frame": FRAME, "image_size": [3200, 2400], "tile_size": 1600,
        "overlap": 0.2, "windows": [[0, 0, 1600, 1200], [1600, 0, 1600, 1200]]})
    _append(
        run_dir / "verify_boxes.jsonl",
        {"frame": FRAME, "class": "person", "box_xyxy": [150, 150, 180, 180],
         "score": 0.9, "decision": "kept", "reason": "yes",
         "reply": '{"human_feature_visible": true}'},
        {"frame": FRAME, "class": "person", "box_xyxy": [250, 200, 280, 230],
         "score": 0.3, "decision": "dropped", "reason": "clear_negative",
         "reply": '{"human_feature_visible": false}'},
    )
    return root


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
  const boxes = [...document.querySelectorAll(".match-box")].slice(0, 120)
    .map((el) => {
      const cs = getComputedStyle(el);
      return {style: el.dataset.style || "", width: cs.strokeWidth,
              vector: cs.vectorEffect, fill: cs.fill,
              dash: cs.strokeDasharray, stroke: cs.stroke};
    });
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
    galleryItems: count("#frame-gallery .exp-gallery-item"),
    galleryImages: count("#frame-gallery img"),
    gallerySelected: count("#frame-gallery .exp-gallery-item.is-selected"),
    galleryNote: inner("#frame-gallery-note"),
    stageTabs: count("#stage-strip button"),
    stageNames: [...document.querySelectorAll("#stage-strip button")]
      .map((el) => el.dataset.stage),
    stageStates: [...document.querySelectorAll("#stage-strip button")]
      .map((el) => el.dataset.state),
    stageSelected: (document.querySelector(
      "#stage-strip button[aria-selected='true']") || {}).dataset
      ? document.querySelector("#stage-strip button[aria-selected='true']").dataset.stage
      : "",
    stagePurpose: inner("#stage-purpose-line"),
    stageOutput: inner("#stage-output"),
    stageOutputState: (document.getElementById("stage-output") || {}).dataset
      ? document.getElementById("stage-output").dataset.state : "",
    masters: [...document.querySelectorAll(".master-toggle")].map((el) => ({
      layer: el.dataset.master,
      checked: el.querySelector("input").checked,
      text: el.innerText.trim(),
    })),
    toggles: [...document.querySelectorAll(".overlay-toggle")]
      .map((el) => el.innerText.trim()),
    toggleRows: [...document.querySelectorAll(".overlay-toggle")].map((el) => {
      const input = el.querySelector("input");
      return {value: el.dataset.value || "", attr: el.dataset.attr || "",
              master: el.dataset.master || "", disabled: input.disabled,
              checked: input.checked, text: el.innerText.trim()};
    }),
    fullDetail: (() => {
      const el = document.getElementById("preview-full");
      return el ? {checked: el.checked, disabled: el.disabled} : null;
    })(),
    fullSize: inner("#preview-full-size"),
    detailState: inner("#preview-detail-state"),
    detailStateHidden: (document.getElementById("preview-detail-state") || {}).hidden,
    previewNatural: (() => {
      const el = document.getElementById("preview-image");
      return el ? {width: el.naturalWidth, height: el.naturalHeight} : null;
    })(),
    galleryNatural: [...document.querySelectorAll("#frame-gallery img")]
      .map((el) => el.naturalWidth),
    visibleByCategory: (() => {
      const out = {};
      document.querySelectorAll(".match-box:not(.is-hidden)").forEach((el) => {
        const key = el.dataset.category || ("decision:" + (el.dataset.decision || ""));
        out[key] = (out[key] || 0) + 1;
      });
      return out;
    })(),
    tabs: [...document.querySelectorAll("#preview-tabs button")]
      .map((el) => el.textContent.trim()),
    tabSelected: (document.querySelector(
      "#preview-tabs button[aria-selected='true']") || {}).dataset
      ? document.querySelector("#preview-tabs button[aria-selected='true']").dataset.tab
      : "",
    stats: [...document.querySelectorAll("#frame-stats .frame-stat")].map((el) => ({
      key: el.dataset.key, tone: el.dataset.tone,
      count: (el.querySelector("b") || {}).textContent,
      text: el.innerText.trim(),
    })),
    statsNote: inner("#frame-stats .frame-stat-note"),
    summary: inner("#frame-summary"),
    legend: count("#match-legend li"),
    tileWindows: count(".match-tile"),
    visibleTiles: count(".match-tile:not(.is-hidden)"),
    matchBoxes: count(".match-box"),
    visibleBoxes: count(".match-box:not(.is-hidden)"),
    boxStyles: boxes,
    recordedOpen: (document.getElementById("recorded-details") || {}).open,
    zoom: inner("#preview-zoom"),
    previewSrc: (document.getElementById("preview-image") || {}).src || "",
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

def _preview_cost(base, run_id, frame):
    """Bytes and wall time of the thumbnail vs the full-detail frame."""
    import urllib.parse
    import urllib.request

    url = (base + "/api/experiment/runs/" + run_id + "/preview/"
           + urllib.parse.quote(frame))
    out = {}
    for name, suffix in (("thumbnail", "?plain=1"), ("full", "?plain=1&full=1")):
        start = time.perf_counter()
        with urllib.request.urlopen(url + suffix, timeout=120) as response:
            payload = response.read()
            media = response.headers.get("content-type", "")
        out[name] = {"bytes": len(payload),
                     "ms": round((time.perf_counter() - start) * 1000, 1),
                     "content_type": media}
    return out


def capture_real(browser, label, base, expect_results):
    import urllib.request

    with urllib.request.urlopen(base + "/api/experiment/experiments",
                                timeout=10) as response:
        groups = json.load(response)
    if not groups:
        print("[%s] real: no experiment on this server - skipped" % label)
        return []
    run_id = groups[0]["runs"][0]["run_id"]
    with urllib.request.urlopen(base + "/api/experiment/runs/" + run_id,
                                timeout=30) as response:
        run_detail = json.load(response)
    frames = (run_detail.get("run") or {}).get("frames") or []
    cost = _preview_cost(base, run_id, frames[0]) if frames else {}
    results = []
    for viewport, (width, height) in VIEWPORTS.items():
        context, page = new_page(browser, width, height)
        try:
            page.goto(base + "/experiment/run?run=" + run_id,
                      wait_until="domcontentloaded")
            page.wait_for_selector("#frame-summary")
            page.wait_for_function(
                "() => document.getElementById('frame-summary').textContent.length > 0")
            page.wait_for_selector("#stage-strip button")
            page.wait_for_timeout(500)
            # Full detail: the viewer swaps the 1600 px thumbnail for the
            # recorded frame; the overlay's viewBox is the frame's real size,
            # so it must equal the full image's natural width.
            page.wait_for_function(
                "() => { const img = document.getElementById('preview-image');"
                " return img && img.complete && img.naturalWidth > 0; }")
            thumb_width = page.eval_on_selector(
                "#preview-image", "el => el.naturalWidth")
            page.check("#preview-full")
            page.wait_for_function(
                "(thumb) => document.getElementById('preview-image')"
                ".naturalWidth > thumb", arg=thumb_width)
            full_width = page.eval_on_selector(
                "#preview-image", "el => el.naturalWidth")
            viewbox = page.eval_on_selector(
                "#sidecar-overlay", "el => el.getAttribute('viewBox')")
            page.wait_for_function(
                "() => document.getElementById('preview-detail-state').hidden")
            page.uncheck("#preview-full")
            page.wait_for_function(
                "(thumb) => document.getElementById('preview-image')"
                ".naturalWidth === thumb", arg=thumb_width)
            detail = measure(page)
            detail.update({"state": "real-run", "run_id": run_id,
                           "viewport": viewport, "width": width,
                           "height": height,
                           "thumbnail_width": thumb_width,
                           "full_width": full_width,
                           "overlay_viewbox": viewbox,
                           "preview_cost": cost,
                           "screenshot": shot(page, label,
                                              f"{label}-real-run-{viewport}.png")})
            results.append(detail)
            print("[%s/real-run/%s] overflow=%s w=%s/%s h=%s gallery=%s/%s "
                  "stageTabs=%s masters=%s toggles=%s stats=%s "
                  "thumb=%s full=%s cost=%s banned=%s"
                  % (label, viewport, detail["overflow"], detail["scrollWidth"],
                     detail["clientWidth"], detail["bodyHeight"],
                     detail["galleryImages"], detail["galleryItems"],
                     detail["stageTabs"],
                     [m["layer"] for m in detail["masters"]],
                     len([row for row in detail["toggleRows"]
                          if not row["master"]]),
                     [(s["key"], s["count"]) for s in detail["stats"]],
                     thumb_width, full_width,
                     {name: (value["bytes"], value["ms"])
                      for name, value in cost.items()},
                     detail["banned"]))
            if expect_results:
                assert_common(detail, f"{label}/real-run/{viewport}")
                assert detail["galleryItems"] >= 1
                assert detail["gallerySelected"] == 1
                assert detail["stageTabs"] >= 1
                assert detail["stagePurpose"].strip()
                assert detail["stageOutput"].strip()
                assert [tab.lower() for tab in detail["tabs"]] == [
                    "ground truth", "experiment result"]
                assert {m["layer"] for m in detail["masters"]} == {
                    "ground_truth", "output"}
                assert detail["recordedOpen"] is False
                # Every layer has a stable tick box, Missed included, even in
                # the ground-truth tab that starts active.
                layers = {row["value"] for row in detail["toggleRows"]
                          if not row["master"]}
                for name in ("accurate", "position", "class", "extra",
                             "missed", "unjudged", "kept", "dropped"):
                    assert name in layers, (name, sorted(layers))
                # Full detail is the original frame, and the overlay is drawn
                # in that same coordinate space.
                assert full_width > thumb_width, (thumb_width, full_width)
                assert int(viewbox.split()[2]) == full_width, (viewbox, full_width)
                # The gallery stays on small thumbnails.
                loaded = [width for width in detail["galleryNatural"] if width]
                assert loaded and max(loaded) <= 320, detail["galleryNatural"]
        finally:
            context.close()
    return results


# --- Controlled fixture states ----------------------------------------------

def settle_run(page):
    page.wait_for_selector("#frame-summary")
    page.wait_for_function(
        "() => document.getElementById('frame-summary').textContent.length > 0")
    page.wait_for_selector("#stage-strip button")
    page.wait_for_timeout(200)


def style_map(data):
    grouped = {}
    for row in data["boxStyles"]:
        if row["style"]:
            grouped.setdefault(row["style"], row)
    return grouped


def check_fixture_states(browser, label, base):
    results = []
    for viewport, (width, height) in VIEWPORTS.items():
        context, page = new_page(browser, width, height)
        try:
            # --- P1: the scored result leads the experiment narrative -------
            page.goto(base + "/experiment?experiment=a4-pilot",
                      wait_until="domcontentloaded")
            page.wait_for_selector(".experiment-narrative .stage-card")
            result = page.locator("#narrative-result")
            expect(result).to_have_attribute("data-recorded", "true")
            expect(result).to_contain_text("Micro-F1 75%")
            expect(result).to_contain_text("Mean IoU 65%")
            # A stage with no record is a labelled chip, not a silent gap.
            expect(page.locator(".stage-missing-chip").first).to_be_visible()
            expect(page.locator(".stage-missing-chip").first).to_contain_text(
                "not recorded")

            page.goto(base + "/experiment/run?run=" + RUN,
                      wait_until="domcontentloaded")
            settle_run(page)

            # --- Gallery: ten frames, one selected, a click selects another --
            expect(page.locator("#frame-gallery .exp-gallery-item")).to_have_count(10)
            expect(page.locator("#frame-gallery img")).to_have_count(10)
            expect(page.locator("#frame-gallery .exp-gallery-item.is-selected")
                   ).to_have_count(1)
            assert page.eval_on_selector(
                "#frame-gallery .exp-gallery-item.is-selected",
                "el => el.dataset.frame") == FRAME
            page.locator("#frame-gallery .exp-gallery-item").nth(3).click()
            page.wait_for_function(
                "() => document.getElementById('frame-select').value === "
                "document.querySelectorAll('#frame-gallery .exp-gallery-item')[3]"
                ".dataset.frame")
            assert page.eval_on_selector("#frame-select", "el => el.value") == FRAMES[3]
            assert FRAMES[3] in page.eval_on_selector(
                "#preview-image", "el => el.getAttribute('src')")
            assert page.eval_on_selector(
                "#frame-gallery .exp-gallery-item.is-selected",
                "el => el.dataset.frame") == FRAMES[3]
            # Back to the frame with recorded sidecars.
            page.locator("#frame-gallery .exp-gallery-item").first.click()
            page.wait_for_function(
                "() => document.getElementById('frame-summary').textContent.length > 0")
            # The gallery stays on small thumbnails (max=320): never full size.
            page.evaluate("window.scrollTo(0, 0)")
            page.wait_for_timeout(300)
            gallery_widths = page.eval_on_selector_all(
                "#frame-gallery img", "els => els.map((el) => el.naturalWidth)")
            loaded_widths = [value for value in gallery_widths if value]
            assert loaded_widths and max(loaded_widths) <= 320, gallery_widths

            # --- Stage strip: pipeline order, purpose, real output ----------
            names = page.locator("#stage-strip button").evaluate_all(
                "els => els.map((el) => el.dataset.stage)")
            assert names == ["tile", "detect", "nms", "tighten", "verify",
                             "find_all", "merge", "track", "fuse"], names
            expect(page.locator("#stage-strip button")).to_have_count(9)
            # A stage with no record is labelled, not hidden.
            expect(page.locator("#stage-strip button[data-stage='track']")
                   ).to_have_attribute("data-state", "not recorded")
            page.click("#stage-strip button[data-stage='track']")
            expect(page.locator("#stage-output")).to_contain_text(
                "No output was recorded for this stage")
            expect(page.locator("#stage-purpose-line")).to_contain_text("Track:")
            # The tile stage shows its real windows and enables the tiling layer.
            page.click("#stage-strip button[data-stage='tile']")
            expect(page.locator("#stage-output")).to_contain_text(
                "2 windows on this frame")
            expect(page.locator("#stage-purpose-line")).to_contain_text("Tile:")
            tile_toggle = page.locator(".overlay-toggle", has_text="Tiling windows")
            assert tile_toggle.locator("input").is_checked() is True
            expect(page.locator(".match-tile:not(.is-hidden)")).to_have_count(2)
            # The verify stage switches to the result tab and shows kept/dropped.
            page.click("#stage-strip button[data-stage='verify']")
            expect(page.locator("#stage-output")).to_contain_text(
                "1 kept · 1 dropped")
            expect(page.locator("#preview-tabs button[data-tab='result']")
                   ).to_have_attribute("aria-selected", "true")
            kept = page.locator(".overlay-toggle", has_text="Verify kept")
            dropped = page.locator(".overlay-toggle", has_text="Verify dropped")
            assert kept.locator("input").is_checked() is True
            assert dropped.locator("input").is_checked() is True
            expect(page.locator(".match-box[data-style='kept']")).to_have_count(1)
            expect(page.locator(".match-box[data-style='dropped']")).to_have_count(1)
            # The fuse stage shows the final output.
            page.click("#stage-strip button[data-stage='fuse']")
            expect(page.locator("#stage-output")).to_contain_text(
                "4 final boxes on this frame")
            assert page.eval_on_selector(
                "#preview-tabs button[aria-selected='true']", "el => el.dataset.tab"
            ) == "result"

            # --- Exactly two tabs ------------------------------------------
            expect(page.locator("#preview-tabs button")).to_have_count(2)
            assert [text.lower() for text in
                    page.locator("#preview-tabs button").all_inner_texts()] == [
                "ground truth", "experiment result"]

            # --- Master toggles: output over ground truth, then hide truth ---
            page.click("#preview-tabs button[data-tab='ground_truth']")
            gt_master = page.locator(".master-toggle[data-master='ground_truth'] input")
            out_master = page.locator(".master-toggle[data-master='output'] input")
            assert gt_master.is_checked() is True
            assert out_master.is_checked() is False
            expect(page.locator(".match-box[data-style='gold']")).to_have_count(4)
            expect(page.locator(".match-box[data-style='accurate']")).to_have_count(0)
            out_master.check()
            expect(page.locator(".match-box[data-style='accurate']")).to_have_count(1)
            expect(page.locator(".match-box[data-style='gold']")).to_have_count(4)
            gt_master.uncheck()
            assert page.locator(
                ".match-box[data-style='gold']:not(.is-hidden)").count() == 0
            gt_master.check()
            # The result tab starts with the output layer on and truth off.
            page.click("#preview-tabs button[data-tab='result']")
            gt_master = page.locator(".master-toggle[data-master='ground_truth'] input")
            out_master = page.locator(".master-toggle[data-master='output'] input")
            assert out_master.is_checked() is True
            assert gt_master.is_checked() is False
            gt_master.check()
            expect(page.locator(".match-box[data-style='gold']")).to_have_count(4)

            # --- Box styles: distinct, thin, non-scaling ---------------------
            styles = style_map(measure(page))
            for name in ("accurate", "position", "class", "extra", "missed",
                         "kept", "dropped"):
                assert name in styles, (name, sorted(styles))
                row = styles[name]
                assert row["fill"] == "none", row
                assert row["vector"] == "non-scaling-stroke", row
                assert float(row["width"].replace("px", "")) <= 1.6, row
            widths = {name: styles[name]["width"]
                      for name in ("accurate", "position", "class", "extra",
                                   "missed", "kept", "dropped")}
            assert len(set(widths.values())) >= 3, widths
            dashes = {name: styles[name]["dash"] for name in widths}
            assert dashes["accurate"] in ("none", "") and dashes["class"] != dashes[
                "accurate"], dashes

            # --- Per-image stats: real correct/wrong counts -----------------
            stats = {row["key"]: row for row in page.locator(
                "#frame-stats .frame-stat").evaluate_all(
                    "els => els.map((el) => ({key: el.dataset.key, "
                    "tone: el.dataset.tone, "
                    "count: (el.querySelector('b') || {}).textContent}))")}
            assert stats["correct"]["count"] == "1", stats
            assert stats["wrong"]["count"] == "3", stats
            assert stats["position"]["count"] == "1", stats
            assert stats["class"]["count"] == "1", stats
            assert stats["extra"]["count"] == "1", stats
            assert stats["missed"]["count"] == "1", stats
            expect(page.locator("#frame-summary")).to_contain_text(
                "Ground truth has 4 objects; you proposed 4")

            # --- Tiling toggle: off by default, thin grey when on ------------
            page.click("#preview-tabs button[data-tab='result']")
            tile_toggle = page.locator(".overlay-toggle", has_text="Tiling windows")
            tile_toggle.locator("input").uncheck()
            assert page.locator(".match-tile:not(.is-hidden)").count() == 0
            tile_toggle.locator("input").check()
            expect(page.locator(".match-tile:not(.is-hidden)")).to_have_count(2)
            tile_style = page.eval_on_selector(".match-tile", """(el) => {
                const cs = getComputedStyle(el);
                return {fill: cs.fill, width: cs.strokeWidth,
                        dash: cs.strokeDasharray, opacity: cs.opacity,
                        vector: cs.vectorEffect};
            }""")
            assert tile_style["fill"] == "none" and tile_style["width"] == "1px"
            assert tile_style["dash"] not in ("none", "")
            assert float(tile_style["opacity"]) < 1
            assert tile_style["vector"] == "non-scaling-stroke"

            # --- Stable toggles: every layer present, in both tabs -----------
            def layer_rows():
                return page.eval_on_selector_all(
                    ".overlay-toggle:not(.master-toggle)",
                    "els => els.map((el) => ({value: el.dataset.value, "
                    "attr: el.dataset.attr, "
                    "disabled: el.querySelector('input').disabled, "
                    "checked: el.querySelector('input').checked, "
                    "count: el.querySelector('.num').textContent}))")

            result_rows = layer_rows()
            by_value = {row["value"]: row for row in result_rows}
            for name in ("accurate", "position", "class", "extra", "missed",
                         "unjudged", "kept", "dropped", "tiling"):
                assert name in by_value, (name, sorted(by_value))
            # A zero-count layer keeps its tick box, disabled with its 0.
            assert by_value["unjudged"]["disabled"] is True
            assert by_value["unjudged"]["count"] == "0"
            assert by_value["missed"]["disabled"] is False
            assert by_value["missed"]["count"] == "1"

            page.click("#preview-tabs button[data-tab='ground_truth']")
            gt_rows = layer_rows()
            assert [(row["value"], row["count"], row["disabled"])
                    for row in gt_rows] == [
                (row["value"], row["count"], row["disabled"])
                for row in result_rows], (gt_rows, result_rows)
            page.click("#preview-tabs button[data-tab='result']")

            # --- Every toggle hides exactly its layer ------------------------
            for name in ("accurate", "position", "class", "extra", "missed"):
                toggle = page.locator(
                    ".overlay-toggle[data-value='" + name + "'] input")
                selector = (".match-box[data-category='" + name
                            + "']:not(.is-hidden)")
                before = page.locator(selector).count()
                assert before >= 1, name
                toggle.uncheck()
                assert page.locator(selector).count() == 0, name
                toggle.check()
                assert page.locator(selector).count() == before, name
            for name in ("kept", "dropped"):
                toggle = page.locator(
                    ".overlay-toggle[data-value='" + name + "'] input")
                selector = (".match-box[data-decision='" + name
                            + "']:not(.is-hidden)")
                before = page.locator(selector).count()
                assert before >= 1, name
                toggle.uncheck()
                assert page.locator(selector).count() == 0, name
                toggle.check()
                assert page.locator(selector).count() == before, name

            # --- A frame with no boxes: the same tick boxes, all disabled ----
            page.locator("#frame-gallery .exp-gallery-item").nth(1).click()
            page.wait_for_function(
                "() => (document.getElementById('frame-summary').textContent"
                " || '').includes('you proposed 0')")
            empty_rows = layer_rows()
            assert [row["value"] for row in empty_rows] == [
                "accurate", "position", "class", "extra", "missed",
                "unjudged", "kept", "dropped"], empty_rows
            assert all(row["disabled"] and row["count"] == "0"
                       for row in empty_rows), empty_rows
            page.locator("#frame-gallery .exp-gallery-item").first.click()
            page.wait_for_function(
                "() => (document.getElementById('frame-summary').textContent"
                " || '').includes('you proposed 4')")

            # --- Full detail: native resolution, not a bigger thumbnail ------
            page.wait_for_function(
                "() => { const img = document.getElementById('preview-image');"
                " return img.complete && img.naturalWidth === 1600; }")
            assert page.locator("#preview-full").is_checked() is False
            assert "3200×2400" in page.inner_text("#preview-full-size")
            page.check("#preview-full")
            page.wait_for_function(
                "() => document.getElementById('preview-image').naturalWidth === 3200")
            page.wait_for_function(
                "() => document.getElementById('preview-detail-state').hidden")
            full_viewbox = page.eval_on_selector(
                "#sidecar-overlay", "el => el.getAttribute('viewBox')")
            assert full_viewbox.split()[2] == "3200", full_viewbox
            full_natural = page.eval_on_selector(
                "#preview-image", "el => el.naturalWidth")
            page.uncheck("#preview-full")
            page.wait_for_function(
                "() => document.getElementById('preview-image').naturalWidth === 1600")

            # --- The recorded panel is still collapsed -----------------------
            assert page.eval_on_selector("#recorded-details", "el => el.open") is False

            data = measure(page)
            data.update({"state": "fixture-run", "viewport": viewport,
                         "full_detail": {"thumbnail_width": 1600,
                                         "full_width": full_natural,
                                         "overlay_viewbox": full_viewbox},
                         "screenshot": shot(page, label,
                                            f"{label}-state-run-{viewport}.png")})
            results.append(data)
            assert_common(data, f"{label}/fixture-run/{viewport}")
            print("[%s/fixture/%s] OK: 10-image gallery, stage tabs with "
                  "purpose + real output, master toggles, stable per-layer "
                  "toggles (Missed included), full detail %s -> %s px, "
                  "per-outcome styles, correct/wrong stats, two tabs, "
                  "tiling toggle" % (label, viewport, 1600, full_natural))
        finally:
            context.close()
    return results


# --- Main --------------------------------------------------------------------

def main():
    global BASE
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", required=True, help="before|after|...")
    parser.add_argument("--expect-results", action="store_true",
                        help="assert the acceptance gates")
    parser.add_argument("--theme", default="light", choices=("light", "dark"))
    parser.add_argument("--base", default=BASE)
    parser.add_argument("--real-only", action="store_true",
                        help="only capture the live page (no fixture server)")
    parser.add_argument("--fixture-only", action="store_true",
                        help="only run the controlled fixture states")
    parser.add_argument("--out", default=None,
                        help="evidence folder (default: the round-2 folder; "
                             "pass a new folder instead of overwriting it)")
    args = parser.parse_args()
    BASE = args.base.rstrip("/")
    global OUT
    if args.out:
        OUT = Path(args.out)
    OUT.mkdir(parents=True, exist_ok=True)
    results = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=chromium())
        try:
            if not args.fixture_only:
                results += capture_real(browser, args.label, BASE,
                                        args.expect_results)
            if not args.real_only:
                root = Path(tempfile.mkdtemp(prefix="experiment-results-"))
                stop = None
                try:
                    _write_run(root)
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
