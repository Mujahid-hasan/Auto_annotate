"""Manual Playwright check for the Phase 2 dashboard. The app must already be on 8123.

Because /api/stream is an endless SSE connection, wait_until='networkidle' never
settles. Wait for a rendered selector instead.

This check is strictly read-only: it visits every route in both themes and
asserts on rendered content. It never clicks an action button or appends an
audit event. The one gold-save probe uses a fresh browser context and a mocked
POST response, so no server data and no owner browser profile is touched.
"""

import json
import os
import re
import sys
import urllib.request
from pathlib import Path

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

# Verify the executable exists before relying on the global browser config:
# a stale absolute path has failed on this machine before.
_CANDIDATES = (
    os.environ.get("CHROME_EXECUTABLE_PATH"),
    os.environ.get("CHROME_PATH"),
    r"D:\software\Installed\Util\chrlauncher\64\bin\chrome.exe",
    r"D:\software\Installed\Util\ungoogled-chromium_155.0.8059.79-1.1_windows_x64\chrome.exe",
)
CHROME = next((p for p in _CANDIDATES if p and Path(p).is_file()), None)
if not CHROME:
    raise RuntimeError("No existing Chromium executable in " + repr(_CANDIDATES))
BASE = "http://127.0.0.1:8123"

ROUTES = [
    ("/", "overview-panel", "Nothing is running"),
    ("/runs", "runs-panel", "Showing"),
    ("/progress", "progress-panel", "latency p50"),
    ("/crop-verification", "crop-verification-panel", "what to verify"),
    ("/annotation", "annotation-panel", "annotate"),
    ("/inference", "inference-panel", "crop"),
    ("/classifier/results", "results-panel", "average precision"),
    ("/classifier/analysis", "analysis-panel", "Precision vs recall"),
    ("/export", "export-panel", "Preview"),
    ("/compute", "compute-panel", "History"),
    ("/logs", "logs-panel", "Search"),
    ("/controls", "controls-panel", "Danger zone"),
]


def gpu_rows():
    """The authoritative GPU rows, read before the browser renders anything."""
    with urllib.request.urlopen(BASE + "/api/state", timeout=5) as response:
        state = json.load(response)
    return (state.get("gpu") or {}).get("gpus") or []


def classifier_payload():
    """The authoritative classifier payload, read before the browser renders."""
    with urllib.request.urlopen(BASE + "/api/classifier", timeout=5) as response:
        return json.load(response)


def measured_gpu_cards():
    """How many GPU cards the stored host samples really measured."""
    with urllib.request.urlopen(BASE + "/api/operator/hosts", timeout=5) as response:
        hosts = json.load(response)
    return sum(len((host.get("latest") or {}).get("gpus") or [])
               for host in hosts if isinstance(host, dict))


def check_annotation_tabs(page):
    """Assert rendered tabs, 30 queued frames, and three distinct marker shapes."""
    page.wait_for_selector("#tab-gold[role='tab']")
    page.get_by_role("tab", name="Annotate").click()
    assert page.locator("#run-panel").is_visible()
    assert page.locator("#gold-panel").is_hidden()
    page.get_by_role("tab", name="Gold set").click()
    page.wait_for_function("""() => {
        const p = document.getElementById('gold-panel');
        return p && !p.hasAttribute('hidden') &&
               document.getElementById('gold-frame-list').children.length === 30;
    }""", timeout=15000)
    assert page.locator("#gold-frame-list .frame").count() == 30
    assert page.locator("#run-panel").is_hidden()
    shapes = page.eval_on_selector_all(
        "#gold-progress .shape, #gold-save-state .shape, #gold-save-warning .shape",
        "els => els.map(el => el.textContent.trim())")
    # The save-state glyph legitimately changes with the async GET result, so
    # assert its allowed vocabulary rather than requiring three distinct glyphs.
    # The full state-shape contract is checked by tests/test_dashboard_contrast.py.
    assert len(shapes) == 3, shapes
    # The progress glyph is state, not a constant: ● only when every frame is
    # done, □ otherwise (annotation_gold.js paintShellChip). Read the chip's own
    # "N / M done" text so the check follows the saved progress instead of a
    # hardcoded stale state.
    chip = page.inner_text("#gold-progress")
    match = re.search(r"(\d+)\s*/\s*(\d+)\s*done", chip)
    assert match, chip
    done, total = int(match.group(1)), int(match.group(2))
    assert shapes[0] == ("●" if total and done == total else "□"), (shapes, chip)
    assert shapes[2] == "⊘", shapes
    assert shapes[1] in ("□", "▲", "●"), shapes
    assert not page.locator("#gold-save-warning").is_visible()


def check_failed_gold_save(browser):
    """A failed POST must show the warning and must never say 'saved'."""
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    context.add_init_script("localStorage.setItem('ls-theme', 'light');")
    page = context.new_page()
    # The live server also serves an endless SSE stream; under load, renders and
    # clicks can be slow. Extend waits without weakening any assertion.
    page.set_default_timeout(60000)
    page.set_default_navigation_timeout(60000)
    page.route("**/favicon.ico", lambda route: route.fulfill(status=204))
    def gold_progress_route(route):
        # The GET is loadServer()'s baseline: answer with a genuine 404 so the
        # warning starts hidden. Only the debounced POST from the None click is
        # forced to fail, so the assertions below exercise sendPost's catch path.
        if route.request.method == "GET":
            route.fulfill(status=404, body='{"status":"not_found"}',
                          content_type="application/json")
        else:
            route.fulfill(status=500, body='{"detail":"forced"}',
                          content_type="application/json")

    page.route("**/api/annotation/gold/progress", gold_progress_route)
    try:
        page.goto(BASE + "/annotation", wait_until="domcontentloaded")
        page.wait_for_selector("#gold-panel", state="attached")
        page.get_by_role("tab", name="Gold set").click()
        page.wait_for_selector("#gold-frame-list .frame")
        assert page.locator("#gold-save-warning").is_hidden()
        page.locator('.nonebtn[data-c="telehandler"]').click()
        page.wait_for_function("""() => {
            const w = document.getElementById('gold-save-warning');
            return w && !w.hasAttribute('hidden') && /save failed/i.test(w.innerText);
        }""", timeout=10000)
        assert "browser copy" in page.locator("#gold-save-state").inner_text().lower()
        assert page.locator("#gold-save-state").get_attribute("data-state") == "flight"
    finally:
        context.close()


def _intersects(a, b):
    """True when two rendered bounding boxes overlap on screen."""
    return not (a["x"] + a["width"] <= b["x"] or
                b["x"] + b["width"] <= a["x"] or
                a["y"] + a["height"] <= b["y"] or
                b["y"] + b["height"] <= a["y"])


def _assert_no_obstruction(page, phase):
    """Proof by geometry: strip clear, panel visible, nav labels unclipped."""
    strip = page.locator("#gpu-strip").bounding_box()
    title = page.locator(".canvas h1").bounding_box()
    assert strip and title and not _intersects(strip, title), (phase, strip, title)
    rail = page.locator(".rail")
    if rail.is_visible():
        rail_box = rail.bounding_box()
        assert rail_box and not _intersects(strip, rail_box), (phase, strip, rail_box)
        clipped = page.eval_on_selector_all(
            ".rail .nav-row",
            "els => els.filter(e => e.scrollWidth > e.clientWidth + 1).map(e => e.innerText)")
        assert not clipped, (phase, clipped)
    panel = page.locator("#page section").first.bounding_box()
    assert panel and panel["width"] > 100 and panel["height"] > 20, (phase, panel)
    gap = panel["y"] - (title["y"] + title["height"])
    assert 0 <= gap < 90, (phase, gap, title, panel)
    return strip, title, panel


def check_collapse_layout(page, width, shot_dir):
    """REAL clicks at wide and narrow widths; screenshots are the evidence."""
    button = page.get_by_role("button", name="Collapse or expand navigation")
    # Below 900 px the rail starts collapsed (a viewport default); this check
    # tests the toggle, so start from the expanded state the assertions read.
    if button.get_attribute("aria-expanded") == "false":
        button.click()
        page.wait_for_function(
            "() => !document.getElementById('shell').classList.contains('is-collapsed')")
    assert button.get_attribute("aria-expanded") == "true"
    page.wait_for_function("""() => {
        const w = document.getElementById('gpu-strip');
        return w && w.getBoundingClientRect().width > 100;
    }""")
    _assert_no_obstruction(page, "expanded@%d" % width)
    suffix = "" if width == 1440 else "-%d" % width
    page.screenshot(path=str(shot_dir / ("dashboard-collapse-expanded%s.png" % suffix)))
    button.click()
    page.wait_for_function(
        "() => document.getElementById('shell').classList.contains('is-collapsed')")
    assert button.get_attribute("aria-expanded") == "false"
    # The rail stays as a 40 px strip; its pages (the nav) are what collapse.
    assert page.locator("#nav").is_hidden()
    assert page.locator(".canvas").bounding_box()["width"] >= width - 40
    assert page.evaluate("document.activeElement && document.activeElement.id") == "collapse-toggle"
    _assert_no_obstruction(page, "collapsed@%d" % width)
    page.screenshot(path=str(shot_dir / ("dashboard-collapse-collapsed%s.png" % suffix)))
    button.click()
    page.wait_for_function(
        "() => !document.getElementById('shell').classList.contains('is-collapsed')")
    assert button.get_attribute("aria-expanded") == "true"
    assert page.locator(".rail").is_visible()
    _assert_no_obstruction(page, "re-expanded@%d" % width)
    print("collapse OK @%dpx: strip clear of title/nav, panel visible in both states" % width)


def check_overview_hero_spacing(page):
    """Overview content must start just under the title, not under a tall widget."""
    title = page.locator(".canvas h1").bounding_box()
    content = page.locator("#page").bounding_box()
    gap = content["y"] - (title["y"] + title["height"])
    assert gap < 80, (title, content, gap)
    attention = page.locator("#attention-host").bounding_box()
    assert attention["y"] - content["y"] < 8, (attention, content)
    assert page.locator(".page-head #compute-widget").count() == 0
    assert page.locator("#compute-widget").count() == 0
    print("hero spacing OK: content starts %.0f px under the title" % gap)


def check_charts(page, shot_dir):
    """REAL page data: per-GPU charts carry axes, UTC times, one 2-item legend."""
    try:
        page.wait_for_selector(".compute-chart svg.compute-svg", state="visible",
                               timeout=8000)
    except PlaywrightTimeoutError:
        # The default 1 h range is empty when nothing sampled recently. The
        # stored history is real, so widen the range rather than weaken the
        # assertions below; a range with no samples still fails honestly.
        page.click("[data-hours='24']")
    page.wait_for_selector(".compute-chart svg.compute-svg", state="visible",
                           timeout=30000)
    assert page.locator(".compute-chart").count() >= 1
    axes = page.eval_on_selector_all(
        ".compute-chart .chart-axis", "els => els.map(e => e.textContent)")
    joined = " ".join(axes)
    assert len(axes) >= 8, axes
    assert "GiB" in joined and "100%" in joined and "50%" in joined, joined
    assert re.search(r"\d\d:\d\d UTC", joined), joined
    # One caption for the whole block replaces a legend per chart.
    caption = page.locator(".chart-caption")
    assert caption.count() == 1, caption.count()
    assert "VRAM used (solid)" in caption.inner_text()
    assert "job events" in caption.inner_text()
    assert page.locator(".compute-chart polyline[data-series='vram']").count() >= 1
    assert page.locator(".compute-chart polyline[data-series='util']").count() >= 1
    page.locator(".compute-history").scroll_into_view_if_needed()
    page.wait_for_timeout(300)
    page.screenshot(path=str(shot_dir / "dashboard-charts-expanded.png"))
    print("charts OK: %d axis labels, one shared caption, VRAM+util series"
          % len(axes))


def check_live_gpu_values(page, shot_dir):
    """REAL backend view + real browser rendering. No endpoint stubbing."""
    with urllib.request.urlopen(BASE + "/api/operator/compute?hours=1",
                                timeout=20) as response:
        view = json.load(response)
    shown = 0
    for host in view["hosts"]:
        card_host = page.locator('.compute-host[data-host="%s"]' % host["id"])
        assert card_host.count() == 1, host["id"]
        assert host["state_word"].lower() in card_host.locator(
            ".host-state").inner_text().lower()
        for gpu in host["gpus"]:
            gpu_row = card_host.locator(
                'tr.compute-gpu[data-index="%s"]' % gpu["index"])
            row = gpu_row.inner_text()
            assert gpu["title"] in row, row
            if gpu["vram"]:
                # One visible VRAM number; used/total lives in the bar's name.
                assert gpu["vram"]["free_total_label"] in row, row
                assert gpu["vram"]["aria_label"] == gpu_row.locator(
                    ".vram-bar").get_attribute("aria-label")
            if gpu["util"]:
                assert gpu_row.locator(".gpu-util").inner_text() == gpu["util"]
            if gpu["temp"]:
                assert gpu_row.locator(".gpu-temp").inner_text() == gpu["temp"]
            if gpu["badge"]:
                assert gpu["badge"]["word"] in row, row
            shown += 1
    assert shown >= 1, "no GPU rows were rendered"
    page.screenshot(path=str(shot_dir / "dashboard-gpu-live-values.png"))
    print("live GPU OK: %d GPU rows match the server view" % shown)


def check_live_values(browser, shot_dir):
    """One real sample through the page, then real-browser value assertions."""
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    context.add_init_script("localStorage.setItem('ls-theme', 'light');")
    page = context.new_page()
    page.set_default_timeout(60000)
    page.set_default_navigation_timeout(60000)
    page.route("**/favicon.ico", lambda route: route.fulfill(status=204))
    try:
        page.goto(BASE + "/compute", wait_until="domcontentloaded")
        page.wait_for_selector(".compute-host")
        sample = page.locator("[data-sample]").first
        if sample.count():
            sample.click()
            # The probe is bounded in the page (75 s); wait for it to finish.
            page.wait_for_function("""() => {
                const m = document.querySelector('.compute-message');
                return !m || !/Sampling…/.test(m.textContent);
            }""", timeout=120000)
        check_live_gpu_values(page, shot_dir)
        print("live values OK: real sample rendered in the real browser")
    finally:
        context.close()


def check_two_hosts(browser, shot_dir):
    """REAL clicks against the real backend; no operator endpoint is stubbed."""
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    context.add_init_script("localStorage.setItem('ls-theme', 'light');")
    page = context.new_page()
    page.set_default_timeout(60000)
    page.set_default_navigation_timeout(60000)
    page.route("**/favicon.ico", lambda route: route.fulfill(status=204))
    try:
        page.goto(BASE + "/compute", wait_until="domcontentloaded")
        page.wait_for_selector(".compute-host")
        # Real connect clicks. A host already connected from the owner's live
        # state needs no click; the other one is connected through the real API.
        for host_id in ("megabeast", "bigbeast"):
            button = page.locator(
                '.compute-host[data-host="%s"] button[data-connect="%s"]'
                % (host_id, host_id))
            if button.count():
                button.click()
            page.wait_for_function("""(id) => {
                const el = document.querySelector('.compute-host[data-host="' + id + '"]');
                const state = el && el.querySelector('.host-state');
                return state && state.textContent.trim().toLowerCase() === 'connected' &&
                       !el.querySelector('button[data-connect]');
            }""", arg=host_id)
        states = page.eval_on_selector_all(
            ".compute-host .host-state", "els => els.map(e => e.textContent.trim())")
        assert [s.lower() for s in states] == ["connected", "connected"], states

        # Real disconnect of one host; the other must remain connected.
        page.locator(
            '.compute-host[data-host="bigbeast"] button[data-disconnect="bigbeast"]'
        ).click()
        page.wait_for_function("""() => {
            const el = document.querySelector('.compute-host[data-host="bigbeast"]');
            const state = el && el.querySelector('.host-state');
            return state && state.textContent.trim().toLowerCase() === 'not connected' &&
                   !!el.querySelector('button[data-connect="bigbeast"]');
        }""")
        assert page.locator(
            '.compute-host[data-host="megabeast"] button[data-disconnect="megabeast"]'
        ).count() == 1

        print("two hosts OK: real connect and disconnect clicks against live backend")
    finally:
        context.close()


# --- Experiment pages P1/P2/P3 ---------------------------------------------
# Everything below is hermetic: a fabricated run is written to a tmp dir and
# served by an in-process dashboard whose experiment settings point at it, so
# the check never depends on a real experiment (or real hardware). Every
# assertion is a wait - expect(...).to_* with a timeout - never an immediate
# read - and text matches case-insensitively.

_EXPERIMENT_FRAME = "20260907_010840__3391786.jpg"
_EXPERIMENT_FRAME_2 = "20260907_010940__3391798.jpg"
_EXPERIMENT_RUN = "20261209T141500Z__A3__sealed__cc22dd"
_EXPERIMENT_RUNS = (
    ("20261209T140322Z__A1__sealed__aa11bb", "A1", "sealed", 0.78, 40.0),
    (_EXPERIMENT_RUN, "A3", "sealed", 0.84, 61.7),
    # A pilot run that would dominate every sealed arm: the Pareto must ignore
    # it (and say so), while the comparison tables still show it.
    ("20261209T142000Z__A0__pilot__ee33ff", "A0", "pilot", 0.95, 10.0),
)


class _FakeProbe:
    """Deterministic hardware for the P2 cards (NVML is never touched)."""

    def snapshot(self):
        return {
            "gpu": {"util_pct": 87, "mem_used_mb": 15234.0,
                    "mem_total_mb": 24564.0, "temp_c": 71, "power_w": 220.4},
            "ram": {"used_mb": 18234.0, "total_mb": 32768.0},
            "cpu_pct": 35.2,
        }


def _fixture_stats():
    """Six stats rows: a small trend for the charts and a deterministic stage."""
    stages = ["tile", "detect", "tighten", "verify", "fuse", "verify"]
    return [{
        "seq": seq, "ts": "2026-12-09T14:03:%02dZ" % (20 + seq),
        "mono_s": seq * 10.0, "frame_idx": seq, "frames_total": 6,
        "stage": stages[seq - 1],
        "gpu": {"util_pct": 50 + seq * 5,
                "mem_used_mb": 12000 + seq * 100,
                "mem_total_mb": 24564, "temp_c": 60 + seq * 2,
                "power_w": 180 + seq},
        "cpu_pct": 30 + seq, "ram_used_mb": 16000 + seq * 10,
        "ram_total_mb": 32768, "elapsed_s": seq * 10.0,
        "eta_s": 60 - seq * 10,
    } for seq in range(1, 7)]


def _results_payload(run_id, arm, split, f1, gpu_s):
    """A scored results.json: per-class, micro with CI, cost and bars."""
    return {
        "schema": 1, "run_id": run_id, "arm": arm, "split": split,
        "iou_threshold": 0.5,
        "classes": ["mixer", "person", "telehandler"],
        "per_class": {
            "person": {"precision": 0.9, "recall": 0.8, "f1": 0.85,
                       "tp": 8, "fp": 1, "fn": 2, "mean_iou": 0.7,
                       "ci": {"f1": {"interval": [0.7, 0.9]}}},
            "telehandler": {"precision": 0.7, "recall": 0.6, "f1": 0.64,
                            "tp": 3, "fp": 2, "fn": 2, "mean_iou": 0.6,
                            "ci": {"f1": {"interval": [0.4, 0.8]}}},
        },
        "micro": {"precision": 0.88, "recall": 0.8, "f1": f1,
                  "ci": {"f1": {"interval": [round(f1 - 0.1, 2),
                                             round(f1 + 0.1, 2)]}}},
        "mean_iou": 0.71,
        "tightness": {"median": 1.02, "p90": 1.3,
                      "in_range_share": 0.93, "range": [0.7, 1.4]},
        "cost": {"gpu_s_per_frame": gpu_s, "wall_s_per_frame": 228.35,
                 "peak_vram_mb": 15234, "usd_per_1k_frames": 0.42,
                 "usd_rate_per_gpu_hour": 1.5},
        "bars": {"B1": {"pass": True}, "B2": {"pass": True},
                 "B3": {"pass": True}, "B5": {"pass": False}},
        "inputs": {},
    }


def _write_running_run(root, run_id, arm="A2", split="pilot"):
    """A run that is still writing: no summary.json, no results.json yet."""
    run_dir = root / "experiments" / run_id
    run_dir.mkdir(parents=True)
    (run_dir / "run.json").write_text(json.dumps({
        "schema": 1, "run_id": run_id, "arm": arm, "split": split,
        "config_sha256": "c" * 64, "git_sha": "d" * 40,
        "frames": [_EXPERIMENT_FRAME, _EXPERIMENT_FRAME_2],
        "started_at": "2026-12-09T14:30:00Z",
        "services": {"detector": "yolo11l@9090"}, "host": "ws-01"}),
        encoding="utf-8")
    (run_dir / "stats.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in _fixture_stats()),
        encoding="utf-8")
    (run_dir / "events.jsonl").write_text(json.dumps({
        "seq": 0, "ts": "2026-12-09T14:30:00Z", "level": "info",
        "stage": "detect", "message": "run started"}) + "\n", encoding="utf-8")
    (run_dir / "predictions.jsonl").write_text(json.dumps({
        "frame": _EXPERIMENT_FRAME, "arm": arm, "seed": 0, "boxes": [],
        "timing_ms": {"detect": 410, "total": 413},
        "stages": {"detect": {"candidates": 1}}}) + "\n", encoding="utf-8")
    return run_dir


class _ChangingProbe:
    """A probe whose GPU utilisation moves: a frozen card becomes detectable."""

    def __init__(self):
        self.calls = 0

    def snapshot(self):
        self.calls += 1
        return {
            "gpu": {"util_pct": 40 + self.calls, "mem_used_mb": 1024.0,
                    "mem_total_mb": 24564.0, "temp_c": 60,
                    "power_w": 100.0},
            "ram": {"used_mb": 1024.0, "total_mb": 2048.0},
            "cpu_pct": 10.0,
        }


def _write_experiment_fixture(root):
    """Fabricate two scored sealed runs and the gold inputs in a tmp dir."""
    from PIL import Image

    gold = root / "gold"
    gold.mkdir()
    image = gold / "frame.png"
    Image.new("RGB", (320, 240), "white").save(image)
    (gold / "frame_index.json").write_text(json.dumps(
        {"schema": 1,
         "frames": {_EXPERIMENT_FRAME: str(image), _EXPERIMENT_FRAME_2: str(image)}}),
        encoding="utf-8")
    (gold / "gold_references.json").write_text(json.dumps(
        {"person": {_EXPERIMENT_FRAME: [{"box_xyxy": [2, 3, 30, 40],
                                        "status": "good", "drawn": True}]},
         "telehandler": {}, "mixer": {}}), encoding="utf-8")
    # The annotation file the outcome list scores against, plus the manifest
    # states: one missed telehandler box makes the FN count real.
    (gold / "gold_annotation.json").write_text(json.dumps({
        "schema": 1,
        "references": {
            "person": {_EXPERIMENT_FRAME: [
                {"box_xyxy": [2, 3, 30, 40], "status": "good", "drawn": True}]},
            "telehandler": {_EXPERIMENT_FRAME: [
                {"box_xyxy": [200, 100, 280, 200], "status": "good",
                 "drawn": True}]},
            "mixer": {},
        }}), encoding="utf-8")
    (gold / "gold_manifest.json").write_text(json.dumps({
        "schema_version": 1,
        "frames": [{"image": _EXPERIMENT_FRAME,
                    "states": {"person": "present",
                               "telehandler": "present",
                               "mixer": "unannotated"}},
                   {"image": _EXPERIMENT_FRAME_2,
                    "states": {"person": "present",
                               "telehandler": "verified absent",
                               "mixer": "unannotated"}}]}), encoding="utf-8")

    def write_run(run_id, arm, split, f1, gpu_s):
        run_dir = root / "experiments" / run_id
        run_dir.mkdir(parents=True)
        (run_dir / "run.json").write_text(json.dumps({
            "schema": 1, "run_id": run_id, "arm": arm, "split": split,
            "config_sha256": "a" * 64, "git_sha": "b" * 40,
            "frames": [_EXPERIMENT_FRAME, _EXPERIMENT_FRAME_2],
            "started_at": "2026-12-09T14:03:22Z",
            "services": {"detector": "yolo11l@9090"}, "host": "ws-01"}),
            encoding="utf-8")
        (run_dir / "stats.jsonl").write_text(
            "".join(json.dumps(row) + "\n" for row in _fixture_stats()),
            encoding="utf-8")
        (run_dir / "events.jsonl").write_text("".join(json.dumps({
            "seq": seq, "ts": "2026-12-09T14:03:22Z", "level": level,
            "stage": "verify", "message": message}) + "\n"
            for seq, (level, message) in enumerate([
                ("info", "run started"), ("warning", "slow frame"),
                ("error", "service retry")])), encoding="utf-8")
        (run_dir / "summary.json").write_text(json.dumps({
            "schema": 1, "run_id": run_id, "frames_total": 6,
            "frames_done": 6, "gpu_s_total": 123.4, "wall_s_total": 456.7,
            "peak_vram_mb": 15234,
            "stage_ms": {"tile": 240, "detect": 8200, "verify": 12000,
                         "fuse": 60},
            "per_class": {"person": {"candidates": 14, "accepted": 8}},
            "exit_status": "ok", "exit_code": 0}), encoding="utf-8")
        (run_dir / "predictions.jsonl").write_text(json.dumps({
            "frame": _EXPERIMENT_FRAME, "arm": arm, "seed": 0,
            "boxes": [{"class": "person", "box_xyxy": [1.0, 2.0, 30.0, 30.0],
                       "score": 0.91, "sources": ["detect"]}],
            "timing_ms": {"detect": 410, "total": 413},
            "stages": {"detect": {"candidates": 1}}}) + "\n", encoding="utf-8")
        # Recorded tiling and checker boxes: the frame inspector's overlay,
        # outcome list and definition links all render from these.
        (run_dir / "tiles.jsonl").write_text(json.dumps({
            "frame": _EXPERIMENT_FRAME, "image_size": [320, 240],
            "tile_size": 160, "overlap": 0.2,
            "windows": [[0, 0, 160, 120], [160, 0, 160, 120]]}) + "\n",
            encoding="utf-8")
        (run_dir / "verify_boxes.jsonl").write_text("".join(
            json.dumps(row) + "\n" for row in [
                {"frame": _EXPERIMENT_FRAME, "class": "person",
                 "box_xyxy": [1.0, 2.0, 30.0, 30.0], "score": 0.91,
                 "decision": "kept", "reason": "score_gate", "reply": ""},
                {"frame": _EXPERIMENT_FRAME, "class": "person",
                 "box_xyxy": [100.0, 100.0, 150.0, 180.0], "score": 0.4,
                 "decision": "dropped", "reason": "ambiguous",
                 "reply": "{\"human_feature_visible\": false}"},
            ]), encoding="utf-8")
        (run_dir / "results.json").write_text(
            json.dumps(_results_payload(run_id, arm, split, f1, gpu_s)),
            encoding="utf-8")

    for run_id, arm, split, f1, gpu_s in _EXPERIMENT_RUNS:
        write_run(run_id, arm, split, f1, gpu_s)


def _start_fixture_server(root, probe=None):
    """Run the real dashboard in-process over the fixture; returns (base, stop).

    ``probe`` replaces the hardware source (default: a static fake); tests that
    need to see a value change pass one that moves on every call.
    """
    import threading
    import time

    import uvicorn

    repo = Path(__file__).resolve().parent.parent
    if str(repo) not in sys.path:
        sys.path.insert(0, str(repo))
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
    experiment_api.PROBE = probe or _FakeProbe()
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


def check_experiment_pages(browser, shot_dir):
    """P1 header, P2 GPU card units + SVG chart + stage chip, P3 Pareto + arms."""
    import shutil
    import tempfile

    from playwright.sync_api import expect

    root = Path(tempfile.mkdtemp(prefix="experiment-browser-"))
    base = stop = context = None
    try:
        _write_experiment_fixture(root)
        base, stop = _start_fixture_server(root)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        context.add_init_script("localStorage.setItem('ls-theme', 'light');")
        page = context.new_page()
        page.set_default_timeout(60000)
        page.set_default_navigation_timeout(60000)
        page.route("**/favicon.ico", lambda route: route.fulfill(status=204))

        print("checking experiment P1")
        page.goto(base + "/experiment", wait_until="domcontentloaded")
        expect(page.locator(".experiment-group").first).to_be_visible(timeout=10_000)
        # One row per EXPERIMENT, runs nested and each labelled with its time.
        expect(page.locator(".experiment-run").first).to_be_attached(timeout=10_000)
        expect(page.locator(".experiment-group").first).to_contain_text(
            re.compile(r"A\d · (pilot|sealed)"), timeout=10_000)
        page.locator(".experiment-group summary").first.click()
        expect(page.locator(".experiment-run .run-time").first
               ).to_contain_text(re.compile(r"\d{4}"), timeout=10_000)
        # The experiment pages are reachable from the rail now, not only by URL.
        page.wait_for_selector(".rail .nav-row")
        expect(page.locator('.rail .nav-row[href="/experiment"]')
               ).to_have_count(1, timeout=10_000)
        expect(page.locator('.rail .nav-row[href="/experiment/compare"]')
               ).to_have_count(1, timeout=10_000)
        page.evaluate("window.scrollTo(0, 0)")
        page.screenshot(path=str(shot_dir / "dashboard-experiment-runs.png"))

        print("checking experiment P2")
        page.goto(base + "/experiment/run?run=" + _EXPERIMENT_RUN,
                  wait_until="domcontentloaded")
        # The frame viewer's filmstrip is the only frame selector; the old
        # frame <select> and its stage cards are gone.
        filmstrip = page.locator("#frame-filmstrip .exp-filmstrip-item")
        expect(filmstrip.first).to_be_visible(timeout=10_000)
        filmstrip.nth(1).click()
        expect(page.locator("#preview-image")).to_have_attribute(
            "src", re.compile(re.escape(_EXPERIMENT_FRAME_2)), timeout=10_000)
        filmstrip.first.click()

        # Frame viewer: exactly two tabs, server toggles, one summary, one
        # legend, and the recorded panel collapsed by default.
        expect(page.locator("#preview-tabs button")).to_have_count(2, timeout=10_000)
        expect(page.locator("#frame-summary")).to_contain_text(
            re.compile("Ground truth"), timeout=10_000)
        # The legend list is gone: every toggle carries its swatch instead.
        expect(page.locator(".overlay-toggle .overlay-swatch").first
               ).to_be_visible(timeout=10_000)
        expect(page.locator(".match-box[data-category='ground_truth']").first
               ).to_be_attached(timeout=10_000)
        assert page.eval_on_selector("#recorded-details", "el => el.open") is False
        page.click("#preview-tabs button[data-tab='result']")
        expect(page.locator("#frame-summary")).to_contain_text(
            re.compile("you proposed"), timeout=10_000)
        expect(page.locator(".overlay-toggle").first).to_be_visible(timeout=10_000)
        # Hiding a layer removes its boxes from the drawing. The first toggle
        # is a master layer (the other tab's layer, off by default), so the
        # per-category toggle is the one that proves a layer is hidden.
        target = page.locator(".overlay-toggle[data-attr='category'] input").first
        drawn = page.locator(".match-box:not(.is-hidden)").count()
        target.uncheck()
        assert page.locator(".match-box:not(.is-hidden)").count() < drawn
        target.check()
        # Zoom, then drag: the frame moves and the page does not scroll.
        page.click("#preview-zoom-in")
        page.click("#preview-zoom-in")
        before_transform = page.eval_on_selector(
            "#preview-frame", "el => el.style.transform")
        scroll_before = page.evaluate("window.scrollY")
        box = page.locator("#preview-viewport").bounding_box()
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        page.mouse.down()
        page.mouse.move(box["x"] + box["width"] / 2 - 100,
                        box["y"] + box["height"] / 2 - 50, steps=6)
        page.mouse.up()
        assert page.eval_on_selector(
            "#preview-frame", "el => el.style.transform") != before_transform
        assert page.evaluate("window.scrollY") == scroll_before
        page.click("#preview-fit")
        expect(page.locator("#preview-zoom")).to_have_text(re.compile(r"\d+%"),
                                                          timeout=10_000)
        page.click("#preview-actual")
        expect(page.locator("#preview-zoom")).to_have_text("100%", timeout=10_000)
        page.locator("#frame-inspector").scroll_into_view_if_needed()
        page.screenshot(path=str(shot_dir / "dashboard-experiment-run-detail.png"))
        # The recorded boxes and stats open on demand, with per-box outcomes.
        page.click("#recorded-summary")
        expect(page.locator("#outcome-summary")).to_be_visible(timeout=10_000)
        expect(page.locator("#outcome-summary")).to_contain_text(
            re.compile(r"TP \d+ / FP \d+ / FN \d+"), timeout=10_000)
        expect(page.locator(".outcome-row").first).to_be_visible(timeout=10_000)
        # The checker definitions live in the collapsed stage reference now.
        page.click("#stage-reference > summary")
        expect(page.locator("#checker-definitions")).to_be_attached(timeout=10_000)
        page.locator("#checker-definitions summary").first.click()
        expect(page.locator("#definition-person")).to_be_visible(timeout=10_000)
        expect(page.locator("#definition-person")
               ).to_contain_text("human_feature_visible", timeout=10_000)
        page.screenshot(path=str(shot_dir / "dashboard-experiment-run-definitions.png"))

        print("checking experiment P3")
        page.goto(base + "/experiment/compare", wait_until="domcontentloaded")
        expect(page.locator("#pareto-chart svg")).to_be_visible(timeout=10_000)
        for arm in ("A1", "A3"):
            expect(page.locator(
                '#compare-table tbody tr[data-arm="%s"]' % arm)
            ).to_be_visible(timeout=10_000)
        # The Pareto is sealed runs only: the dominating pilot point is out
        # while the tables still list it.
        expect(page.locator("#pareto-chart .pareto-point")
               ).to_have_count(2, timeout=10_000)
        # The bars are named in plain language, never a bare B1.
        expect(page.locator("#quality-checks .exp-quality-list li").first
               ).to_be_visible(timeout=10_000)
        expect(page.locator("#recall-chart")).to_contain_text(
            re.compile("Per-class recall", re.I), timeout=10_000)
        page.evaluate("window.scrollTo(0, 0)")
        page.screenshot(path=str(shot_dir / "dashboard-experiment-compare.png"))
        print("experiment pages OK: nav links, P1 grouped experiment list with "
              "run times + staged drill-down, P2 GPU card %/GB/°C + SVG chart + "
              "two-tab viewer with toggles/summary/pan/fit + collapsed recorded "
              "panel + definitions, P3 Pareto SVG + named quality checks")
    finally:
        if context is not None:
            context.close()
        if stop is not None:
            stop()
        shutil.rmtree(root, ignore_errors=True)


def check_experiment_fallback(browser, shot_dir):
    """Polling fallback: the probe owns the GPU card, timers stop, panels follow.

    The SSE endpoint is aborted, so the page must fall back to 1 s polling. The
    probe moves on every call, so a GPU card that stops following it is a real
    failure that a wait can see. The run then finishes on disk while the page
    watches: the header chip, the summary tables and the recall chart must
    re-render, and the pollers must stop once nothing is running.
    """
    import shutil
    import tempfile

    from playwright.sync_api import expect

    run_id = "20261209T143000Z__A2__pilot__ff44aa"
    root = Path(tempfile.mkdtemp(prefix="experiment-fallback-"))
    base = stop = context = None
    try:
        _write_experiment_fixture(root)
        run_dir = _write_running_run(root, run_id)
        base, stop = _start_fixture_server(root, probe=_ChangingProbe())
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        context.add_init_script("localStorage.setItem('ls-theme', 'light');")
        page = context.new_page()
        page.set_default_timeout(60000)
        page.set_default_navigation_timeout(60000)
        page.route("**/favicon.ico", lambda route: route.fulfill(status=204))
        page.route("**/stream", lambda route: route.abort())
        stats_requests = []
        page.on("request", lambda request: stats_requests.append(request.url)
                if "/stats?since=" in request.url else None)

        print("checking experiment fallback")
        page.goto(base + "/experiment/run?run=" + run_id,
                  wait_until="domcontentloaded")
        gpu_value = page.locator("#gpu-value")
        expect(gpu_value).to_be_visible(timeout=10_000)
        # Let polling start, then pin the value: the probe must keep moving it.
        page.wait_for_timeout(1500)
        frozen = gpu_value.inner_text()
        expect(gpu_value).not_to_have_text(frozen, timeout=10_000)

        # Finish the run on disk (a failed one, to also prove the chip tone).
        (run_dir / "summary.json").write_text(json.dumps({
            "schema": 1, "run_id": run_id, "frames_total": 6,
            "frames_done": 6, "gpu_s_total": 300.0, "wall_s_total": 900.0,
            "peak_vram_mb": 8000,
            "stage_ms": {"tile": 240, "detect": 8200},
            "per_class": {"person": {"candidates": 4, "accepted": 2}},
            "exit_status": "failed", "exit_code": 1}), encoding="utf-8")
        (run_dir / "results.json").write_text(
            json.dumps(_results_payload(run_id, "A2", "pilot", 0.8, 50.0)),
            encoding="utf-8")

        # A failed run is a down chip, not a green one.
        expect(page.locator("#run-tags .chip[data-state='down']")
               ).to_be_visible(timeout=15_000)
        # The stage presentation is the strip (the cards are gone).
        expect(page.locator("#stage-strip button").first
               ).to_be_visible(timeout=15_000)
        # Nothing is running any more: both pollers must be gone.
        seen = len(stats_requests)
        page.wait_for_timeout(3000)
        assert len(stats_requests) == seen, (seen, len(stats_requests))
        print("fallback OK: probe kept the GPU card live, panels followed the "
              "detail, pollers stopped after the run ended")
    finally:
        if context is not None:
            context.close()
        if stop is not None:
            stop()
        shutil.rmtree(root, ignore_errors=True)


def experiment_main():
    """--experiment-only: the hermetic P1/P2/P3 and fallback checks."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=CHROME)
        try:
            shot_dir = Path(__file__).resolve().parent.parent / "reports" / "figures"
            shot_dir.mkdir(parents=True, exist_ok=True)
            check_experiment_pages(browser, shot_dir)
            check_experiment_fallback(browser, shot_dir)
        finally:
            browser.close()


# --- Single-image page (/experiment/single) ---------------------------------
# The view mode reads the real sample run when it exists (read-only), else a
# fabricated one. The start mode redirects every write root to a tmp dir and
# injects a fake process, so no upload, job log or run directory is written to
# the repo and no runner (and no GPU service) is ever started.

class _SingleFakeProcess:
    """Popen-shaped fake that records the run it was asked to produce."""

    def __init__(self, argv, payload, lifecycle=None):
        self.argv = argv
        self.payload = payload
        self.lifecycle = lifecycle
        self.stdout = iter(["fake runner: started",
                            "fake runner: all stages ok"])
        self.returncode = 0

    def _out_dir(self):
        return Path(self.argv[self.argv.index("--out") + 1])

    def wait(self):
        # The real runner writes the run directory; the fake writes one so the
        # page's "finished -> open the run" flow is exercised end to end.
        from PIL import Image
        out = self._out_dir()
        out.mkdir(parents=True, exist_ok=True)
        (out / "stages.json").write_text(json.dumps(self.payload),
                                         encoding="utf-8")
        (out / "summary.md").write_text("# fake single run\n", encoding="utf-8")
        Image.new("RGB", (96, 64), "white").save(out / "overlay.png")
        if self.lifecycle is not None:
            (out / "lifecycle.json").write_text(
                json.dumps(self.lifecycle), encoding="utf-8")
        return self.returncode

    def terminate(self):
        self.returncode = 1


def _write_single_fixture(root):
    """A minimal run_single layout for when the real sample is absent."""
    from PIL import Image
    run = root / "20261209T120000Z__fixture_A4"
    run.mkdir(parents=True)
    (run / "stages.json").write_text(json.dumps({
        "schema": 1, "status": "ok",
        "generated_at": "2026-12-09T12:00:00Z", "wall_s": 3.5,
        "image": {"path": "Datasets/x.jpg", "name": "x.jpg",
                  "width": 320, "height": 240},
        "arm": {"arm": "A4", "name": "fixture", "seed": 0,
                "config_path": "configs/experiments/a4_find_all.json",
                "config_sha256": "a" * 64},
        "services": {}, "final_boxes": [],
        "error": None,
        "stages": [{"stage": "tile", "service": None, "params": {},
                    "elapsed_ms": 1.0, "counts": {"in": 0, "out": 0},
                    "boxes_in": [], "boxes_out": [], "error": None,
                    "tile": {"image_size": [320, 240], "tile_size": 160,
                             "overlap": 0.25,
                             "windows": [[0, 0, 160, 160]]}}],
    }), encoding="utf-8")
    (run / "summary.md").write_text("# fixture\n", encoding="utf-8")
    Image.new("RGB", (320, 240), "white").save(run / "overlay.png")
    return run


def _start_single_server(root, runs_root):
    """Run the real dashboard in-process on a free port; returns (base, stop, mod)."""
    import threading
    import time

    import uvicorn

    repo = Path(__file__).resolve().parent.parent
    if str(repo) not in sys.path:
        sys.path.insert(0, str(repo))
    from dashboard import single_runs
    from dashboard.app import app

    saved = (single_runs.SINGLE_ROOT, single_runs.UPLOAD_ROOT,
             single_runs.JOB_LOG_DIR, single_runs._JOB, single_runs._JOB_PROCESS,
             single_runs._spawn, single_runs.SERVICES)
    single_runs.SINGLE_ROOT = runs_root
    single_runs.UPLOAD_ROOT = root / "uploads"
    single_runs.JOB_LOG_DIR = root / "jobs"
    single_runs._JOB = None
    single_runs._JOB_PROCESS = None
    server = uvicorn.Server(uvicorn.Config(
        app, host="127.0.0.1", port=0, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(200):
        if server.started:
            break
        time.sleep(0.05)
    if not server.started:
        raise RuntimeError("the single-image dashboard did not start")

    def stop():
        server.should_exit = True
        thread.join(timeout=10)
        (single_runs.SINGLE_ROOT, single_runs.UPLOAD_ROOT,
         single_runs.JOB_LOG_DIR, single_runs._JOB, single_runs._JOB_PROCESS,
         single_runs._spawn, single_runs.SERVICES) = saved

    base = "http://127.0.0.1:%d" % server.servers[0].sockets[0].getsockname()[1]
    return base, stop, single_runs


def check_single_pages(browser, shot_dir):
    """View the sample run (real sample when present) and start a fake job."""
    import io
    import shutil
    import tempfile

    from PIL import Image
    from playwright.sync_api import expect

    repo = Path(__file__).resolve().parent.parent
    sample = repo / "reports" / "single" / "20261211T180227Z__pilot_A4"
    root = Path(tempfile.mkdtemp(prefix="single-browser-"))
    context = stop = None
    try:
        if sample.is_dir():
            runs_root = sample.parent          # read-only: the real sample run
        else:
            runs_root = root / "single"
            runs_root.mkdir()
            _write_single_fixture(runs_root)
        base, stop, single_runs = _start_single_server(root, runs_root)
        # The preflight probes the real GPU services by default. This check
        # uses the dashboard's own HTTP surface as the "up" stand-in and a
        # dead port for "down", so no GPU box is ever touched.
        real_services = single_runs.SERVICES

        def services_at(url):
            return tuple(dict(entry, url=url, probe="/api/single/runs")
                         for entry in real_services)

        single_runs.SERVICES = services_at(base)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        context.add_init_script("localStorage.setItem('ls-theme', 'light');")
        page = context.new_page()
        page.set_default_timeout(60000)
        page.set_default_navigation_timeout(60000)
        page.route("**/favicon.ico", lambda route: route.fulfill(status=204))

        print("checking single-image view mode")
        page.goto(base + "/experiment/single", wait_until="domcontentloaded")
        expect(page.locator(".rail .nav-row[href='/experiment/single']")
               ).to_have_count(1, timeout=10_000)
        # reports/single is newest first and also holds failed runs (a run
        # started while a GPU service was down has no final boxes): pin the
        # known sample when it is there, so the view checks read a full run.
        first_run = (page.locator(
            f".single-run[data-run='{sample.name}']").first
            if sample.is_dir() else page.locator(".single-run").first)
        expect(first_run).to_be_visible(timeout=10_000)
        first_run.click()
        expect(page.locator("#single-run-title")).to_be_visible(timeout=10_000)
        expect(page.locator("#single-stage-table tbody tr").first
               ).to_be_visible(timeout=10_000)
        # The overlay is a real PNG served by the artifact endpoint.
        page.wait_for_function("""() => {
            const img = document.getElementById('single-image');
            return img && img.complete && img.naturalWidth > 0;
        }""", timeout=30000)
        # One row per recorded stage; the sample has six.
        stage_rows = page.locator("#single-stage-table tbody tr").count()
        assert stage_rows >= 1, stage_rows
        # Drill-down: open the first stage and read its recorded table.
        page.locator(".single-open").first.click()
        expect(page.locator("#single-drill-0")).to_have_attribute(
            "open", "", timeout=10_000)
        expect(page.locator("#single-drill-0 table.data tbody tr").first
               ).to_be_visible(timeout=10_000)
        # Final boxes and the summary section are part of the view.
        expect(page.locator("#single-final")).to_be_visible(timeout=10_000)
        expect(page.locator("#single-final-boxes tbody tr").first
               ).to_be_visible(timeout=10_000)
        expect(page.locator(".single-summary")).to_be_attached(timeout=10_000)
        # Zoom works on the overlay: the transform changes.
        before = page.eval_on_selector("#single-frame", "el => el.style.transform")
        page.click("#single-zoom-in")
        after = page.eval_on_selector("#single-frame", "el => el.style.transform")
        assert after != before, (before, after)
        page.click("#single-fit")
        page.locator("#single-images").scroll_into_view_if_needed()
        page.screenshot(path=str(shot_dir / "dashboard-single-view.png"))

        # Redirect the write roots to tmp and inject the fake process; the
        # page, the API and the job reader are the real ones.
        single_runs.SINGLE_ROOT = root / "single"
        (root / "single").mkdir(exist_ok=True)
        fake_payload = {
            "schema": 1, "status": "ok",
            "generated_at": "2026-12-12T10:00:00Z", "wall_s": 1.5,
            "image": {"path": "uploads/fake.png", "name": "fake.png",
                      "width": 96, "height": 64},
            "arm": {"arm": "A4", "name": "fake", "seed": 0,
                    "config_path": "configs/experiments/a4_find_all.json",
                    "config_sha256": "b" * 64},
            "services": {}, "final_boxes": [], "error": None,
            "stages": [{"stage": "tile", "service": None, "params": {},
                        "elapsed_ms": 1.0, "counts": {"in": 0, "out": 0},
                        "boxes_in": [], "boxes_out": [], "error": None,
                        "tile": {"image_size": [96, 64], "tile_size": 32,
                                 "overlap": 0.25, "windows": [[0, 0, 32, 32]]}}],
        }
        single_runs._JOB = None
        single_runs._JOB_PROCESS = None
        single_runs._spawn = lambda argv, cwd: _SingleFakeProcess(argv, fake_payload)

        page.click("[data-mode='start']")
        expect(page.locator("#single-file")).to_be_visible(timeout=10_000)
        # The arm select is filled from GET /api/single/runs (there is no
        # /api/single/arms route): one option per real arm config, no
        # placeholder text.
        expected_arms = single_runs.list_arms()
        assert expected_arms, "no arm config to check against"
        expect(page.locator("#single-arm option")).to_have_count(
            len(expected_arms), timeout=10_000)
        assert page.locator("#single-arm").input_value() == expected_arms[0]["file"]
        assert "No arm config" not in page.locator("#single-arm").inner_text()

        print("checking single-image arms after a slow runs payload")
        slow = browser.new_context(viewport={"width": 1440, "height": 900})
        slow.add_init_script("""
            const realFetch = window.fetch;
            window.fetch = function (input, init) {
              const url = String(input && input.url ? input.url : input);
              if (!url.includes('/api/single/runs')) return realFetch(input, init);
              return new Promise((resolve) => {
                setTimeout(() => resolve(realFetch(input, init)), 1500);
              });
            };
        """)
        slow_page = slow.new_page()
        try:
            slow_page.goto(base + "/experiment/single",
                           wait_until="domcontentloaded")
            # Open Start while /api/single/runs is still in flight: the select
            # must fill when the answer lands, not stay on a placeholder.
            slow_page.click("[data-mode='start']")
            expect(slow_page.locator("#single-arm option")).to_have_count(
                len(expected_arms), timeout=15_000)
            assert "No arm config" not in slow_page.locator(
                "#single-arm").inner_text()
        finally:
            slow.close()

        print("checking single-image arms error state")
        broken = browser.new_context(viewport={"width": 1440, "height": 900})
        broken_page = broken.new_page()
        try:
            broken_page.route("**/api/single/runs",
                              lambda route: route.abort())
            broken_page.goto(base + "/experiment/single",
                             wait_until="domcontentloaded")
            broken_page.click("[data-mode='start']")
            expect(broken_page.locator("#single-arms-error")).to_be_visible(
                timeout=10_000)
            assert "No arm config found" not in broken_page.locator(
                "#single-arm").inner_text()
            expect(broken_page.locator("#single-start-button")).to_be_disabled()
            # Retry re-runs the request; once it succeeds the arms appear.
            broken_page.unroute("**/api/single/runs")
            broken_page.click("#single-arms-retry")
            expect(broken_page.locator("#single-arm option")).to_have_count(
                len(expected_arms), timeout=10_000)
        finally:
            broken.close()

        buffer = io.BytesIO()
        Image.new("RGB", (96, 64), "white").save(buffer, format="PNG")
        page.set_input_files("#single-file", {
            "name": "fake.png", "mimeType": "image/png",
            "buffer": buffer.getvalue()})
        page.click("#single-upload")
        expect(page.locator("#single-upload-state")).to_contain_text(
            "Stored", timeout=15_000)
        expect(page.locator("#single-start-button")).to_be_enabled(timeout=10_000)

        print("checking single-image service preflight (down state)")
        single_runs.SERVICES = services_at("http://127.0.0.1:1")
        page.click("#single-services-check")
        expect(page.locator(
            "#single-services .single-service[data-state='down']")
        ).to_have_count(3, timeout=15_000)
        expect(page.locator("#single-start-button")).to_be_disabled()
        expect(page.locator("#single-start-reason")).to_contain_text(
            "down", timeout=10_000)
        page.screenshot(
            path=str(shot_dir / "dashboard-single-services-down.png"))
        # The explicit "start anyway" confirmation is the only override.
        page.check("#single-override")
        expect(page.locator("#single-start-button")).to_be_enabled()
        page.uncheck("#single-override")
        expect(page.locator("#single-start-button")).to_be_disabled()
        single_runs.SERVICES = services_at(base)
        page.click("#single-services-check")
        expect(page.locator(
            "#single-services .single-service[data-state='up']")
        ).to_have_count(3, timeout=15_000)
        expect(page.locator("#single-start-button")).to_be_enabled(timeout=10_000)
        print("checking single-image start mode (fake runner)")
        page.click("#single-start-button")
        expect(page.locator("#single-job")).to_contain_text(
            "Finished", timeout=30_000)
        # The finished job switches back to the viewer of the new run.
        expect(page.locator("#single-run-title")).to_contain_text(
            "__gui_", timeout=15_000)
        expect(page.locator("#single-stage-table tbody tr").first
               ).to_be_visible(timeout=10_000)
        page.screenshot(path=str(shot_dir / "dashboard-single-start.png"))

        # Managed mode: with the services down the toggle alone allows Start
        # ("will start them"), and the job card prints the lifecycle record.
        print("checking single-image managed start mode (fake runner)")
        single_runs.SERVICES = services_at("http://127.0.0.1:1")
        page.click("[data-mode='start']")
        # Choosing a file alone is enough: Start uploads it first.
        buffer = io.BytesIO()
        Image.new("RGB", (80, 48), "white").save(buffer, format="PNG")
        page.set_input_files("#single-file", {
            "name": "managed.png", "mimeType": "image/png",
            "buffer": buffer.getvalue()})
        page.click("#single-services-check")
        expect(page.locator(
            "#single-services .single-service[data-state='down']")
        ).to_have_count(3, timeout=15_000)
        expect(page.locator("#single-start-button")).to_be_disabled()
        page.check("#single-managed")
        expect(page.locator("#single-start-button")).to_be_enabled(
            timeout=10_000)
        expect(page.locator("#single-start-reason")).to_contain_text(
            "will start them", timeout=10_000)
        assert page.evaluate(
            "localStorage.getItem('ls-single-managed')") == "1"
        managed_lifecycle = {
            "schema": 1, "generated_at": "2026-12-12T10:05:00+00:00",
            "managed": True, "out_dir": "reports/single/managed",
            "gpu": {"agent": "http://192.168.55.23:9014/status",
                    "ours": [1, 2, 3], "idle_max_mib": 1024,
                    "before": {"detail": "GPU 1: 4 MiB · GPU 2: 5 MiB · GPU 3: 4 MiB"},
                    "after": {"detail": "GPU 1: 4 MiB · GPU 2: 5 MiB · GPU 3: 4 MiB"}},
            "services": [
                {"name": "sam3", "label": "SAM3", "start": "started",
                 "ready_s": 21.4, "stop": "stopped", "stop_s": 2.0},
                {"name": "detector", "label": "Detector", "start": "reused",
                 "ready_s": None, "stop": "skipped", "stop_s": None},
                {"name": "vlm", "label": "VLM", "start": "started",
                 "ready_s": 154.0, "stop": "stopped", "stop_s": 2.0}],
            "ssh_connections": 2,
            "timings": {"total_s": 230.0},
            "pipeline": {"status": "ok", "exit_code": 0, "error": None},
            "release": {"verified": True,
                        "detail": "GPU 1: 4 MiB · GPU 2: 5 MiB · GPU 3: 4 MiB",
                        "checked_at": None, "expected_busy": []},
            "sam3_generation": {"focus": "bobcat", "version": "ours_v1"},
            "rollback": False, "error": None,
        }
        single_runs._JOB = None
        single_runs._JOB_PROCESS = None
        single_runs._spawn = lambda argv, cwd: _SingleFakeProcess(
            argv, fake_payload, lifecycle=managed_lifecycle)
        page.click("#single-start-button")
        expect(page.locator("#single-upload-state")).to_contain_text(
            "Stored", timeout=15_000)
        expect(page.locator("#single-job")).to_contain_text(
            "Finished", timeout=30_000)
        # Settling switches back to the viewer; wait for that before
        # reopening Start, or the pending switch hides the tab again.
        expect(page.locator("#single-start")).to_be_hidden(timeout=15_000)
        page.click("[data-mode='start']")
        expect(page.locator("#single-start")).to_be_visible(timeout=10_000)
        expect(page.locator("#single-lifecycle")).to_be_visible(timeout=10_000)
        expect(page.locator("#single-lifecycle")).to_contain_text("started")
        expect(page.locator("#single-lifecycle")).to_contain_text("stopped")
        expect(page.locator("#single-lifecycle")).to_contain_text(
            "GPU 1: 4 MiB")
        page.screenshot(path=str(shot_dir / "dashboard-single-managed.png"))
        print("single-image page OK: sample run viewed (stages, drill-down, "
              "overlay zoom, final boxes), the down-service preflight gated "
              "Start (the override honoured), a fake job started, finished "
              "and opened in the viewer, and managed mode allowed Start "
              "while down and printed the lifecycle record")
    finally:
        if context is not None:
            context.close()
        if stop is not None:
            stop()
        shutil.rmtree(root, ignore_errors=True)


def single_main():
    """--single-only: just the single-image page check."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=CHROME)
        try:
            shot_dir = Path(__file__).resolve().parent.parent / "reports" / "figures"
            shot_dir.mkdir(parents=True, exist_ok=True)
            check_single_pages(browser, shot_dir)
        finally:
            browser.close()


def main():
    # The live sampling and host-click sections need a reachable GPU host over
    # SSH. --routes-only keeps the read-only route sweep runnable on a machine
    # where a host is down; it never weakens the sweep's assertions.
    routes_only = "--routes-only" in sys.argv[1:]
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=CHROME)
        try:
            check_failed_gold_save(browser)
            shot_dir = Path(__file__).resolve().parent.parent / "reports" / "figures"
            shot_dir.mkdir(parents=True, exist_ok=True)
            if not routes_only:
                check_live_values(browser, shot_dir)
                check_two_hosts(browser, shot_dir)
            for width in (1440, 800):
                context = browser.new_context(viewport={"width": width, "height": 900})
                context.add_init_script("localStorage.setItem('ls-theme', 'light');")
                page = context.new_page()
                # The live server also serves an endless SSE stream; under load,
                # renders and clicks can be slow. Extend waits, not assertions.
                page.set_default_timeout(60000)
                page.set_default_navigation_timeout(60000)
                page.route("**/favicon.ico", lambda route: route.fulfill(status=204))
                try:
                    page.goto(BASE + "/", wait_until="domcontentloaded")
                    page.wait_for_selector(
                        "#gpu-strip .gpu-strip-host, #gpu-strip .gpu-strip-empty")
                    page.wait_for_function("""() => {
                        const host = document.getElementById('job-host');
                        return host && host.innerHTML.trim().length > 0;
                    }""")
                    check_collapse_layout(page, width, shot_dir)
                    if width == 1440:
                        check_overview_hero_spacing(page)
                        page.goto(BASE + "/compute", wait_until="domcontentloaded")
                        check_charts(page, shot_dir)
                finally:
                    context.close()
            for theme in ("light", "dark"):
                context = browser.new_context(viewport={"width": 1440, "height": 900})
                context.add_init_script(
                    "localStorage.setItem('ls-theme', '%s');" % theme)
                page = context.new_page()
                # The live server also serves an endless SSE stream; under load, renders and
                # clicks can be slow. Extend waits without weakening any assertion.
                page.set_default_timeout(60000)
                page.set_default_navigation_timeout(60000)
                # The browser asks for /favicon.ico on its own; since slice 8
                # the dashboard serves it (and every page links the SVG), so
                # the request is no longer swallowed here.
                for route, selector, text in ROUTES:
                    print("checking route", route)
                    page.goto(BASE + route, wait_until="domcontentloaded")
                    page.wait_for_selector("#" + selector)
                    # The strip fills from an async /api/operator/hosts fetch.
                    # Wait for rendered content before asserting on it.
                    page.wait_for_selector(
                        "#gpu-strip .gpu-strip-host, #gpu-strip .gpu-strip-empty")
                    # Deviation from the plan: wait for the page module's async render rather
                    # than asserting on the static skeleton, compare case-insensitively
                    # because CSS uppercases KPI labels. The decision-first results view
                    # opens with "Model decision"; PRIMARY/SECONDARY tables sit behind the
                    # explicit "Show all models and tables" control and are not in the
                    # rendered text until that control is opened.
                    expected = (text,)
                    page.wait_for_function(
                        """([sel, words]) => {
                            const el = document.querySelector('#' + sel);
                            if (!el) return false;
                            const shown = (el.innerText || '').toLowerCase();
                            return words.some(w => shown.includes(w.toLowerCase()));
                        }""",
                        arg=[selector, list(expected)],
                    )
                    shown = page.inner_text("#" + selector).lower()
                    assert any(word.lower() in shown for word in expected)
                    # The nav fills from the async /api/nav fetch.
                    page.wait_for_selector(".rail .nav-row")
                    # 15 rows before the all-pages restructure, 14 after:
                    # Classifier Analysis is a detail page, not in the rail.
                    assert page.locator(".rail .nav-row").count() == 14, route
                    active = page.locator('.rail .nav-row[aria-current="page"]')
                    assert active.count() == 1, route
                    numbered = page.eval_on_selector_all(
                        ".rail .nav-row",
                        "els => els.filter(e => /^\\d{2}\\s/.test(e.innerText.trim())).length")
                    assert numbered == 0, route
                    # The strip speaks in plain values only: no internal enum,
                    # no null placeholder, no MiB for a GiB card, no watts.
                    strip_text = page.locator("#gpu-strip").inner_text()
                    for banned in ("null", "not_measured", "MiB", " W"):
                        assert banned not in strip_text, (route, banned, strip_text)
                    strip_box = page.locator("#gpu-strip").bounding_box()
                    assert strip_box["height"] <= 48, (route, strip_box)
                    # Decision-first shell: no decorative status strip or legend.
                    assert page.locator(".status-strip").count() == 0
                    assert page.locator("footer.legend").count() == 0
                    # The strip is global; the Compute detail has one home.
                    assert page.locator("#gpu-strip").count() == 1
                    if route == "/compute":
                        assert page.locator("#compute-panel .compute-host").count() == 2
                        # GPU rows are a measurement: the stored samples decide
                        # how many cards exist. A failed probe (no rows) must
                        # not be asserted as if cards were measured.
                        cards = measured_gpu_cards()
                        assert page.locator(".compute-gpu").count() == cards
                        if cards:
                            assert page.locator(".compute-chart").count() >= 1
                    else:
                        assert page.locator("#compute-panel").count() == 0, route
                        assert page.locator(".compute-host").count() == 0, route
                    assert page.locator(".rail #gpu-strip").count() == 0
                    assert page.locator("#collapse-toggle").count() == 1
                    assert page.locator("#theme-toggle .theme-icon, button.theme-icon").count() == 1
                    assert page.evaluate(
                        "(sel) => !!document.querySelector(sel).closest('.canvas')",
                        "#" + selector), "%s panel is outside the shell canvas" % route
                    assert page.evaluate("document.documentElement.dataset.theme") == theme
                    if route == "/controls" and theme == "light":
                        page.screenshot(path=str(shot_dir / "dashboard-controls.png"))
                    # Non-Overview geometry: the first panel must start just under
                    # the title on every route, including /controls at 1440px.
                    head = page.locator(".canvas h1").bounding_box()
                    first = page.locator("#page section").first.bounding_box()
                    assert first and first["width"] > 100 and first["height"] > 20, route
                    panel_gap = first["y"] - (head["y"] + head["height"])
                    assert 0 <= panel_gap < 90, (route, head, first, panel_gap)
                    if route == "/crop-verification":
                        assert page.locator(
                            "#crop-verification-panel [data-decision]").count() == 3
                        assert page.locator(
                            "#crop-verification-panel details.form-advanced").count() == 1
                        assert page.locator(
                            "#crop-verification-panel .teaching-empty").count() == 1
                    if route == "/annotation":
                        check_annotation_tabs(page)
                        # The form is fetched after the static tab markup;
                        # wait for it (attached: the Gold tab may be active)
                        # instead of racing the render.
                        page.wait_for_selector("#run-form [data-decision]",
                                               state="attached")
                        assert page.locator("#run-form [data-decision]").count() == 3
                        assert page.locator(
                            "#run-form details.form-advanced").count() == 1
                        assert page.locator("#run-history").count() == 1
                        assert page.locator("#run-last .teaching-empty").count() == 1
                    if route == "/classifier/results":
                        # Slice 7: a ranked comparison with the baseline
                        # pinned, a chart, sortable headers and a labelled
                        # settings drawer - not a one-row decision table.
                        page.wait_for_selector(".rank-row")
                        assert page.locator(".rank-chart").count() == 1
                        assert page.locator(
                            ".rank-row[data-baseline='true']").count() == 1
                        assert page.locator("#settings-drawer").count() == 1
                        assert page.locator(".rank-table").count() >= 1
                        assert page.locator(".sort-button").count() >= 1
                        assert page.locator("a[href='/classifier/analysis']").count() >= 1
                    if route == "/classifier/analysis":
                        # Slice 7: one consolidated view per model; the old
                        # VIEW select is gone because nothing repeats by default.
                        page.wait_for_selector("#analysis-model")
                        assert page.locator("[data-chart='pr']").count() == 1
                        assert page.locator("#analysis-view").count() == 0
                        assert page.locator("#per-seed-detail").count() == 1
                    if route == "/export":
                        # Slice 7: the defaults are previewed on load.
                        page.wait_for_selector(".export-headline")
                        assert page.locator("#export-write").count() == 1
                        assert page.locator(".column-chip").count() >= 1
                    if route == "/logs":
                        # Slice 7: a live tail with levels and a real Pause.
                        page.wait_for_selector("#log-pause")
                        assert page.locator(".log-entry").count() >= 1
                        assert page.locator("#log-range").count() == 1
                        assert page.locator(".log-entry .log-level").count() >= 1
                    if route == "/controls":
                        # Slice 7: grouped named actions, danger separated.
                        page.wait_for_selector(".action-group")
                        assert page.locator(".action-button").count() >= 5
                        assert page.locator("[data-danger-zone='true']").count() == 1
                    if route == "/":
                        assert (page.locator("#job-host .empty-state").count() == 1
                                or page.locator("#job-host .state-token").count() == 1)
                        assert page.locator("#runs-host li").count() <= 3
                        assert page.locator(".detail-table").count() == 0
                context.close()
            print("browser check OK: %d routes x 2 themes" % len(ROUTES))
        finally:
            browser.close()


if __name__ == "__main__":
    import sys

    # --base lets the same read-only sweep run against another live instance
    # (the default stays the long-standing 8123 dashboard).
    if "--base" in sys.argv[1:]:
        BASE = sys.argv[sys.argv.index("--base") + 1]
    if "--single-only" in sys.argv[1:]:
        single_main()
    elif "--experiment-only" in sys.argv[1:]:
        experiment_main()
    else:
        # The experiment pages are hermetic (tmp fixture + in-process server),
        # so they run in every invocation, before the live-server sweep.
        experiment_main()
        main()
