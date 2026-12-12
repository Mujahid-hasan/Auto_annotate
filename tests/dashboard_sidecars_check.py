"""Playwright evidence for the P2 frame viewer's recorded sidecar detail.

Two halves, both read-only:

* **Real page** - against a dashboard already running (default
  ``http://127.0.0.1:8124``), captures the experiment run page at 1905x945 and
  760x900. Real runs in this checkout may predate the sidecars, so this half
  only measures (overflow, banned strings, counts); the notes it records are
  the honest real state.
* **Controlled fixtures** - a fabricated run directory served by an in-process
  dashboard whose experiment settings point at it (`_start_fixture_server`,
  the same pattern as tests/dashboard_browser_check.py). The fixture sidecars
  are parsed by the real ``dashboard/sidecars.py`` and every acceptance gate is
  asserted in a real browser: the two tabs, the classified boxes with distinct
  kept/dropped styles, class and reason filters over the recorded rows, hover
  text and the expanded reply, reply escaping and the 200-character bound, a
  missing sidecar teaching, malformed rows counted, an unservable image still
  drawn on the recorded size, and frame switching updating preview and panel.

Usage::

    python tests/dashboard_sidecars_check.py --label after --expect-sidecars
    python tests/dashboard_sidecars_check.py --label before --real-only

--expect-sidecars turns the captured measurements into assertions (both
viewports: no horizontal overflow, no banned strings, key-text contrast
>= 4.5:1). The chrlauncher Chromium path in the global environment is stale on
this machine, so the same ungoogled-chromium fallback as
tests/dashboard_browser_check.py is used.

Writes reports/figures/dashboard-sidecars/<label>/.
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
OUT = REPO / "reports" / "figures" / "dashboard-sidecars"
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
FRAME_C = "20260907_011040__3391810.jpg"
RUN = "20261211T020000Z__A3__pilot__5e1dec"
OLD_RUN = "20261210T090000Z__A1__pilot__0ld5ec"

CONTRAST_SELECTORS = [
    "h1", ".nav-row", ".exp-frame-pick", ".sidecar-section h4",
    ".sidecar-meta", ".sidecar-note", ".sidecar-row summary",
    ".sidecar-detail", ".sidecar-filters label",
]


def chromium() -> str:
    if not CHROME:
        raise RuntimeError("No existing Chromium executable in " + repr(_CANDIDATES))
    return CHROME


# --- Fixture -----------------------------------------------------------------

class FakeProbe:
    def snapshot(self):
        return {"gpu": None, "ram": {}, "cpu_pct": None}


def _run_meta(run_id, frames):
    return {"schema": 1, "run_id": run_id, "arm": "A3", "split": "pilot",
            "config_sha256": "a" * 64, "git_sha": "b" * 40, "frames": frames,
            "benchmark_lock_sha256": "c" * 64,
            "services": {"detector": "yolo11l@9090"},
            "started_at": "2026-12-11T02:00:00Z", "host": "ws-01"}


def _write_run(root, run_id, frames):
    run_dir = root / "experiments" / run_id
    run_dir.mkdir(parents=True)
    (run_dir / "run.json").write_text(json.dumps(_run_meta(run_id, frames)),
                                     encoding="utf-8")
    for name in ("stats.jsonl", "events.jsonl", "predictions.jsonl"):
        (run_dir / name).write_text("", encoding="utf-8")
    return run_dir


def _append(path, *rows):
    with open(path, "a", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(row if isinstance(row, str) else json.dumps(row))
            handle.write("\n")


def write_fixture(root):
    """Two runs: one with controlled sidecars, one old run without any."""
    from PIL import Image

    gold = root / "gold"
    gold.mkdir()
    sizes = {FRAME_A: (640, 480), FRAME_B: (400, 300), FRAME_C: (640, 480)}
    index = {}
    for frame, size in sizes.items():
        image = gold / (frame + ".png")
        Image.new("RGB", size, "white").save(image)
        index[frame] = str(image)
    # FRAME_C is deliberately absent from the index: its tiling row is the only
    # source of its frame size.
    index.pop(FRAME_C)
    (gold / "frame_index.json").write_text(
        json.dumps({"schema": 1, "frames": index}), encoding="utf-8")
    (gold / "gold_references.json").write_text("{}", encoding="utf-8")

    run_dir = _write_run(root, RUN, [FRAME_A, FRAME_B, FRAME_C])
    _write_run(root, OLD_RUN, [FRAME_A])

    _append(run_dir / "tiles.jsonl", {
        "frame": FRAME_A, "image_size": [640, 480], "tile_size": 320,
        "overlap": 0.2,
        "windows": [[0, 0, 320, 480], [320, 0, 320, 480],
                    [0, 0, 640, 240], [0, 240, 640, 240]]})
    # FRAME_C: a real recorded size, but no servable image for it.
    _append(run_dir / "tiles.jsonl", {
        "frame": FRAME_C, "image_size": [1280, 960], "tile_size": 640,
        "overlap": 0.1, "windows": [[0, 0, 1280, 960]]})

    def verify(frame, cls, xyxy, score, decision, reason, reply):
        return {"frame": frame, "class": cls, "box_xyxy": xyxy,
                "score": score, "decision": decision, "reason": reason,
                "reply": reply}

    _append(
        run_dir / "verify_boxes.jsonl",
        verify(FRAME_A, "telehandler", [40, 60, 300, 400], 0.42, "kept",
               "yes", '{"tip": "forks"}'),
        verify(FRAME_A, "telehandler", [350, 100, 600, 380], 0.31, "dropped",
               "clear_negative", '{"drum_visible": false}'),
        verify(FRAME_A, "person", [10, 10, 90, 200], 0.91, "kept",
               "score_gate", ""),
        verify(FRAME_A, "person", [200, 200, 260, 300], 0.55, "dropped",
               "ambiguous", '<script>alert("x")</script>'),
        "{broken",
        verify(FRAME_B, "mixer", [10, 20, 100, 120], 0.7, "kept",
               "future_reason", "z" * 300),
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
  const overlay = document.getElementById("sidecar-overlay");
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
    sidecar: {
      panel: count("#sidecar-panel"),
      sections: count("#sidecar-panel .sidecar-section"),
      matchBoxes: count(".exp-overlay .match-box"),
      groundTruth: count(".exp-overlay .match-box[data-category='ground_truth']"),
      kept: count(".exp-overlay .match-box[data-decision='kept']"),
      dropped: count(".exp-overlay .match-box[data-decision='dropped']"),
      tileWindows: count(".exp-overlay .tile-window"),
      rows: count(".sidecar-row"),
      notes: [...document.querySelectorAll(".sidecar-notes li")]
        .map((n) => n.innerText.trim()),
      tilingNote: inner("#sidecar-tiling .sidecar-note"),
      tilingMeta: inner("#sidecar-tiling .sidecar-meta"),
      verifyNote: inner("#sidecar-verify .sidecar-note"),
      verifyCounts: inner("#sidecar-verify .sidecar-meta"),
      imageNote: inner("#frame-image-note"),
      viewBox: overlay ? overlay.getAttribute("viewBox") : null,
      tabs: [...document.querySelectorAll("#preview-tabs button")]
        .map((b) => b.textContent.trim()),
      summary: inner("#frame-summary"),
      recordedOpen: (document.getElementById("recorded-details") || {}).open,
      filters: count(".sidecar-filters select"),
      clear: count("#sidecar-clear"),
      activeClass: (document.getElementById("sidecar-class") || {}).value || "",
      activeReason: (document.getElementById("sidecar-reason") || {}).value || "",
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


def settle_run_page(page):
    page.wait_for_selector(".rail .nav-row")
    page.wait_for_selector("#gpu-strip .gpu-strip-host, #gpu-strip .gpu-strip-empty")
    page.wait_for_selector("#preview-image")
    page.wait_for_selector("#frame-select")
    page.wait_for_selector("#sidecar-panel .sidecar-section", state="attached")
    page.wait_for_timeout(300)


# --- Real page ---------------------------------------------------------------

def real_run_id(base):
    import urllib.request

    with urllib.request.urlopen(base + "/api/experiment/runs", timeout=10) as response:
        rows = json.load(response)
    return rows[0]["run_id"] if rows else None


def capture_real(browser, label, base, expect_sidecars):
    run_id = real_run_id(base)
    if run_id is None:
        print("[%s] real: no experiment run on this server - skipped" % label)
        return []
    results = []
    for viewport, (width, height) in VIEWPORTS.items():
        context, page = new_page(browser, width, height)
        try:
            page.goto(base + "/experiment/run?run=" + run_id,
                      wait_until="domcontentloaded")
            page.wait_for_selector("#preview-image")
            page.wait_for_function(
                "() => { const i = document.getElementById('preview-image');"
                " return i && i.complete && i.naturalWidth > 0; }")
            page.wait_for_selector("#frame-select")
            # Open the recorded panel: its rows are rendered either way, but
            # innerText (the meta/notes read below) is empty while collapsed.
            if not page.eval_on_selector("#recorded-details", "el => el.open"):
                page.click("#recorded-summary")
            page.wait_for_timeout(500)
            data = measure(page)
            data.update({"state": "real", "run_id": run_id,
                         "viewport": viewport, "width": width, "height": height,
                         "screenshot": shot(page, label,
                                            f"{label}-real-run-{viewport}.png")})
            results.append(data)
            print("[%s/real/%s] overflow=%s w=%s/%s h=%s sidecar=%s banned=%s"
                  % (label, viewport, data["overflow"], data["scrollWidth"],
                     data["clientWidth"], data["bodyHeight"],
                     data["sidecar"], data["banned"]))
            if expect_sidecars:
                assert_common(data, f"{label}/real/{viewport}")
                sidecar = data["sidecar"]
                assert sidecar["panel"] == 1, sidecar
                # A sidecar may be recorded (the newest A4 run has both) or
                # absent (older runs): either way the page must say something
                # real. Tiling is a toggleable layer, off by default.
                assert ("not recorded" in sidecar["tilingNote"]
                        or sidecar["tilingMeta"]
                        or sidecar["tileWindows"] > 0), sidecar
                assert ("not recorded" in sidecar["verifyNote"]
                        or sidecar["rows"] > 0), sidecar
        finally:
            context.close()
    return results


# --- Controlled fixture states ----------------------------------------------

def read_stroke(page, selector):
    return page.eval_on_selector(selector, """(el) => {
        const cs = getComputedStyle(el);
        return {stroke: cs.stroke, dash: cs.strokeDasharray};
    }""")


def expect_rect_inside_viewbox(page):
    box = page.eval_on_selector("#sidecar-overlay", """(svg) => {
        const vb = svg.getAttribute('viewBox').split(/\\s+/).map(Number);
        return {w: vb[2], h: vb[3]};
    }""")
    rects = page.eval_on_selector_all(".exp-overlay .match-box",
                                     """(els) => els.map((el) => ({
        x: +el.getAttribute('x'), y: +el.getAttribute('y'),
        w: +el.getAttribute('width'), h: +el.getAttribute('height')}))""")
    assert rects
    for rect in rects:
        assert 0 <= rect["x"] <= box["w"], rect
        assert 0 <= rect["y"] <= box["h"], rect
        assert rect["x"] + rect["w"] <= box["w"] + 0.01, rect
        assert rect["y"] + rect["h"] <= box["h"] + 0.01, rect


def check_fixture_states(browser, label, base):
    results = []
    for viewport, (width, height) in VIEWPORTS.items():
        context, page = new_page(browser, width, height)
        try:
            page.goto(base + "/experiment/run?run=" + RUN,
                      wait_until="domcontentloaded")
            settle_run_page(page)
            data = measure(page)
            where = f"{label}/fixture/{viewport}"

            # The viewer opens on Ground truth; the two tabs are the server's.
            assert [tab.lower() for tab in data["sidecar"]["tabs"]] == [
                "ground truth", "experiment result"], data["sidecar"]
            assert data["sidecar"]["recordedOpen"] is False, data["sidecar"]

            # Result tab: one box per verify row (this fixture has no final
            # predictions), kept and dropped styled differently.
            page.click("#preview-tabs button[data-tab='result']")
            expect(page.locator(".exp-overlay .match-box")).to_have_count(4)
            kept = read_stroke(page, ".match-box[data-decision='kept']")
            dropped = read_stroke(page, ".match-box[data-decision='dropped']")
            assert kept["dash"] in ("none", ""), kept
            assert dropped["dash"] not in ("none", ""), dropped
            # Slicing windows are no longer drawn on the image (owner item 7).
            expect(page.locator(".exp-overlay .tile-window")).to_have_count(0)
            expect_rect_inside_viewbox(page)

            # The recorded panel is collapsed: open it to read its rows.
            page.click("#recorded-summary")
            data = measure(page)
            assert data["sidecar"]["tilingMeta"] == "tile 320 px · overlap 20% · 4 windows"
            assert "4 boxes recorded · 2 kept · 2 dropped" in \
                data["sidecar"]["verifyCounts"]
            assert data["sidecar"]["rows"] == 4
            assert any("malformed row was skipped" in note
                       for note in data["sidecar"]["notes"]), data["sidecar"]["notes"]

            # Hover text and the expanded row carry score, reason and reply.
            title = page.eval_on_selector(
                ".match-box[data-decision='kept'] title",
                "el => el.textContent")
            assert "0.42" in title and "yes" in title, title
            page.locator(".sidecar-row").first.locator("summary").click()
            reply = page.inner_text(".sidecar-row[open] .sidecar-reply")
            assert '{"tip": "forks"}' in reply, reply

            # The reply is escaped: the raw text shows, no script element runs.
            dropped_row = page.locator(".sidecar-row", has_text="ambiguous").first
            dropped_row.locator("summary").click()
            raw = dropped_row.locator(".sidecar-reply").inner_text()
            assert '<script>alert("x")</script>' in raw, raw
            assert page.locator("#sidecar-panel script").count() == 0

            # Class filter narrows the recorded rows (the image layers are the
            # toggles' job, so the drawn boxes do not change here).
            page.select_option("#sidecar-class", "person")
            expect(page.locator(".sidecar-row")).to_have_count(2)
            expect(page.locator(".exp-overlay .match-box")).to_have_count(4)
            assert page.locator("#sidecar-clear").is_visible()
            # Reason filter stacks on the class filter.
            page.select_option("#sidecar-reason", "score_gate")
            expect(page.locator(".sidecar-row")).to_have_count(1)
            shot(page, label, f"{label}-state-filtered-{viewport}.png")
            # Clear resets both filters.
            page.click("#sidecar-clear")
            expect(page.locator(".sidecar-row")).to_have_count(4)
            assert page.eval_on_selector("#sidecar-class", "el => el.value") == ""
            assert page.eval_on_selector("#sidecar-reason", "el => el.value") == ""

            # Frame B: preview and panel follow the selector; one box, an
            # undocumented reason and a reply bounded to 200 characters.
            page.select_option("#frame-select", FRAME_B)
            expect(page.locator("#preview-image")).to_have_attribute(
                "src", re.compile(re.escape(FRAME_B)))
            expect(page.locator(".exp-overlay .match-box")).to_have_count(1)
            expect(page.locator("#sidecar-tiling .sidecar-note")).to_contain_text(
                "No tiling row")
            page.locator(".sidecar-row").first.locator("summary").click()
            bounded = page.inner_text(".sidecar-row[open] .sidecar-reply")
            assert len(bounded) == 200, len(bounded)
            notes = " ".join(page.eval_on_selector_all(
                ".sidecar-notes li", "els => els.map((n) => n.innerText)"))
            assert "outside the documented set" in notes, notes
            assert "shown truncated" in notes, notes

            # Frame C: no servable image, geometry from the recorded size.
            page.select_option("#frame-select", FRAME_C)
            expect(page.locator("#sidecar-overlay")).to_have_attribute(
                "viewBox", "0 0 1280 960")
            expect(page.locator(".exp-overlay .match-box")).to_have_count(0)
            expect(page.locator("#preview-frame.is-unserved")).to_have_count(1)
            assert page.locator("#preview-image").is_hidden()
            expect(page.locator("#frame-image-note")).to_contain_text("1280×960")
            shot(page, label, f"{label}-state-unserved-image-{viewport}.png")

            # An old run with no sidecars teaches instead of drawing nothing.
            page.goto(base + "/experiment/run?run=" + OLD_RUN,
                      wait_until="domcontentloaded")
            settle_run_page(page)
            expect(page.locator("#sidecar-tiling .sidecar-note")).to_contain_text(
                "not recorded")
            expect(page.locator("#sidecar-verify .sidecar-note")).to_contain_text(
                "not recorded")
            page.click("#recorded-summary")
            old = measure(page)
            assert old["sidecar"]["matchBoxes"] == 0, old["sidecar"]
            assert "not recorded" in old["sidecar"]["tilingNote"], old["sidecar"]
            assert "not recorded" in old["sidecar"]["verifyNote"], old["sidecar"]
            assert old["sidecar"]["rows"] == 0
            shot(page, label, f"{label}-state-missing-sidecar-{viewport}.png")

            assert_common(data, where)
            assert_common(old, where + "/old-run")
            data.update({"state": "fixture", "viewport": viewport,
                         "width": width, "height": height,
                         "screenshot": shot(page, label,
                                            f"{label}-state-overlay-{viewport}.png")})
            results.append(data)
            print("[%s/fixture/%s] OK: two tabs, one legend, classified boxes, "
                  "verify styles, filters, reply, missing sidecar, unserved image, "
                  "frame switch" % (label, viewport))
        finally:
            context.close()
    return results


# --- Main --------------------------------------------------------------------

def main():
    global BASE
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", required=True, help="before|after|...")
    parser.add_argument("--expect-sidecars", action="store_true",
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
                                        args.expect_sidecars)
            if not args.real_only:
                root = Path(tempfile.mkdtemp(prefix="sidecar-browser-"))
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
