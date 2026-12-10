"""Overview (/) slice-2 browser evidence: screenshots + DOM measurements.

Read-only against a dashboard already running on 8123:

    python -m uvicorn dashboard.app:app --host 127.0.0.1 --port 8123
    python tests/dashboard_overview_check.py --label before
    python tests/dashboard_overview_check.py --label after --expect-slice2

It never clicks a dashboard action that writes server data. The controlled
states (all-empty / all-well / running) are fulfilled in the browser only, by
routing /api/operator/summary to a fixture; the real server and its files are
untouched.

Writes reports/figures/dashboard-overview/<label>/:
  * <label>-<viewport>.png           screenshots at 1905x945 and 760x900
  * <label>-measurements.json       overflow, page height, banned strings,
                                   region DOM counts and contrast ratios

--expect-slice2 turns the measurements into assertions (the acceptance gate):
no horizontal overflow, no null/not_measured/NaN/undefined text, the three
Overview regions rendered and teaching, no Compute widget on the page, the GPU
strip present with its Compute link, and readable contrast for key text.
"""

import argparse
import json
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8123"
VIEWPORTS = {"desktop": (1905, 945), "narrow": (760, 900)}
REPO = Path(__file__).resolve().parent.parent
OUT = REPO / "reports" / "figures" / "dashboard-overview"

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

# Controlled payloads for the three arrival states. Shape mirrors
# /api/operator/summary after slice 2: the existing keys plus the formatted
# `overview` view (dashboard/overview.py).
STATES = {
    "all-empty": {
        "job": {"state": "idle", "text": "Idle \u2014 no job running",
                "stats": None, "source": "runner lock + progress freshness"},
        "hosts": [],
        "attention": {"text": "No host connected \u2014 connect one to see live GPUs.",
                      "label": "Open Compute", "action": "/compute"},
        "recent_runs": [],
        "overview": {
            "attention": {
                "tone": "warning",
                "text": "No host connected \u2014 connect one to see live GPUs.",
                "detail": "",
                "action": {"label": "Open Compute", "href": "/compute"}},
            "job": {"state": "idle", "stalled": False,
                    "headline": "Idle \u2014 no job running",
                    "progress": None, "stats": []},
            "runs": [],
        },
    },
    "all-well": {
        "job": {"state": "idle", "text": "Idle \u2014 no job running",
                "stats": None, "source": "runner lock + progress freshness"},
        "hosts": [],
        "attention": None,
        "recent_runs": [
            {"ts": "2026-12-10T07:10:00+00:00", "action": "start_annotate",
             "result": "ok", "href": "/controls"},
            {"ts": "2026-12-10T07:20:00+00:00", "action": "launch_gpu",
             "result": "ok", "href": "/controls"},
            {"ts": "2026-12-10T07:30:00+00:00", "action": "cancel",
             "result": "failed", "href": "/controls"},
        ],
        "overview": {
            "attention": {
                "tone": "ok", "text": "All clear",
                "detail": "No stalled job, stale GPU telemetry or occupied GPU selection.",
                "action": None},
            "job": {"state": "idle", "stalled": False,
                    "headline": "Idle \u2014 no job running",
                    "progress": None, "stats": []},
            "runs": [
                {"when": "just now", "label": "Cancelled job",
                 "outcome": {"label": "Failed", "tone": "error"}, "href": "/controls"},
                {"when": "10 min ago", "label": "Launched GPU",
                 "outcome": {"label": "Succeeded", "tone": "ok"}, "href": "/controls"},
                {"when": "20 min ago", "label": "Started annotation",
                 "outcome": {"label": "Succeeded", "tone": "ok"}, "href": "/controls"},
            ],
        },
    },
    "running": {
        "job": {"state": "running", "text": "RUNNING", "stalled": False,
                "stats": {"frames_done": 307, "frames_planned": 680,
                          "tokens_per_s": 123.4, "eta_s": 1440.0,
                          "latency_p50": 2.1, "latency_p95": 3.4,
                          "tiles_ok": 15076, "tiles_expected": 30046,
                          "errors": 0, "last_update": "2026-12-10T07:29:00+00:00"},
                "source": "runner lock + progress freshness"},
        "hosts": [],
        "attention": None,
        "recent_runs": [],
        "overview": {
            "attention": {
                "tone": "ok", "text": "All clear",
                "detail": "No stalled job, stale GPU telemetry or occupied GPU selection.",
                "action": None},
            "job": {
                "state": "running", "stalled": False,
                "headline": "Annotating frames",
                "progress": {"done": 307, "planned": 680, "pct": 45,
                             "label": "307 / 680 frames"},
                "stats": [
                    {"key": "ETA", "value": "24 min"},
                    {"key": "Throughput", "value": "123.4 tok/s"},
                    {"key": "Errors", "value": "0", "tone": "ok"},
                    {"key": "Updated", "value": "just now"},
                ],
            },
            "runs": [],
        },
    },
}

MEASURE_JS = """
() => {
  const doc = document.documentElement;
  const text = document.body.innerText || "";
  const box = (el) => {
    if (!el) return null;
    const b = el.getBoundingClientRect();
    return {x: Math.round(b.x), y: Math.round(b.y),
            width: Math.round(b.width), height: Math.round(b.height)};
  };
  const region = (sel) => {
    const el = document.querySelector(sel);
    if (!el) return null;
    return {...box(el), text: (el.innerText || "").trim().slice(0, 500)};
  };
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
    regions: {
      attention: region("#attention-host"),
      job: region("#job-host"),
      runs: region("#runs-host"),
    },
    dom: {
      attentionLines: document.querySelectorAll("#attention-host .attention-line").length,
      jobHeadings: document.querySelectorAll("#job-host h2").length,
      jobStats: document.querySelectorAll("#job-host .job-stat").length,
      jobProgress: document.querySelectorAll("#job-host [role=progressbar]").length,
      runRows: document.querySelectorAll("#runs-host li").length,
      teachingEmptyStates: document.querySelectorAll(
        "#job-host .empty-state, #runs-host .empty-state").length,
      stopControls: document.querySelectorAll("#job-host #job-stop").length,
    },
    strip: region("#gpu-strip"),
    stripComputeLink: !!document.querySelector("#gpu-strip a[href='/compute']"),
    computeWidget: !!document.querySelector("#compute-widget"),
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

CONTRAST_SELECTORS = ["h1", ".nav-row", ".nav-group", "#gpu-strip", "body",
                      ".attention-line", "#job-host h2", ".run-list a"]


def slug(vp):
    return vp


def new_page(browser, width, height, theme="light"):
    context = browser.new_context(viewport={"width": width, "height": height})
    context.add_init_script(f"localStorage.setItem('ls-theme', '{theme}');")
    page = context.new_page()
    page.set_default_timeout(30000)
    page.set_default_navigation_timeout(60000)
    page.route("**/favicon.ico", lambda route: route.fulfill(status=204))
    return context, page


def settle(page):
    """Wait for the shell nav, the strip and the Overview fetch to render."""
    page.wait_for_selector(".rail .nav-row", timeout=30000)
    page.wait_for_selector("#gpu-strip .gpu-strip-host, #gpu-strip .gpu-strip-empty",
                           timeout=30000)
    page.wait_for_function(
        "() => { const el = document.getElementById('job-host');"
        " return el && el.innerText.trim().length > 0; }", timeout=30000)
    page.wait_for_timeout(600)


def measure(page):
    data = page.evaluate(MEASURE_JS)
    data["contrast"] = page.evaluate(CONTRAST_JS, CONTRAST_SELECTORS)
    return data


def assert_slice2(data, where):
    problems = []
    if data["overflow"]:
        problems.append("horizontal overflow %s > %s"
                        % (data["scrollWidth"], data["clientWidth"]))
    for key, value in data["banned"].items():
        if value:
            problems.append("banned string %s=%r" % (key, value))
    for name in ("attention", "job", "runs"):
        region = data["regions"][name]
        if not region or not region["text"]:
            problems.append("region #%s-host is missing or empty" % name)
    if data["computeWidget"]:
        problems.append("the full Compute widget is mounted on Overview")
    if not data["strip"] or not data["stripComputeLink"]:
        problems.append("GPU strip with its Compute link is missing")
    for sel, value in data["contrast"].items():
        if value and value["ratio"] is not None and value["ratio"] < 4.5:
            problems.append("contrast %s = %s < 4.5" % (sel, value["ratio"]))
    assert not problems, "%s: %s" % (where, "; ".join(problems))


def capture_real(browser, label, expect, results):
    for vp, (width, height) in VIEWPORTS.items():
        context, page = new_page(browser, width, height)
        try:
            page.goto(BASE + "/", wait_until="domcontentloaded")
            settle(page)
            data = measure(page)
            shot = OUT / label / f"{label}-{slug(vp)}.png"
            shot.parent.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(shot), full_page=True)
            data.update({"state": "real", "viewport": vp, "width": width,
                         "height": height, "screenshot": str(shot)})
            results.append(data)
            print("[%s/%s] real / overflow=%s w=%s/%s h=%s banned=%s "
                  "regions=%s rows=%s" % (
                      label, vp, data["overflow"], data["scrollWidth"],
                      data["clientWidth"], data["bodyHeight"], data["banned"],
                      {k: bool(v) for k, v in data["regions"].items()},
                      data["dom"]["runRows"]))
            if expect:
                assert_slice2(data, f"{label}/{vp}/real")
        finally:
            context.close()


def capture_states(browser, label, results):
    """Controlled arrival states, fulfilled in the browser only."""
    for state_name, payload in STATES.items():
        for vp, (width, height) in VIEWPORTS.items():
            context, page = new_page(browser, width, height)
            try:
                def summary_route(route, *args, body=payload):
                    route.fulfill(status=200, content_type="application/json",
                                  body=json.dumps(body))

                page.route("**/api/operator/summary", summary_route)
                page.goto(BASE + "/", wait_until="domcontentloaded")
                settle(page)
                data = measure(page)
                shot = OUT / label / f"{label}-state-{state_name}-{slug(vp)}.png"
                page.screenshot(path=str(shot), full_page=True)
                data.update({"state": state_name, "viewport": vp,
                             "width": width, "height": height,
                             "screenshot": str(shot)})
                results.append(data)
                print("[%s/%s] %s overflow=%s banned=%s rows=%s stats=%s progress=%s "
                      "teaching=%s" % (
                          label, vp, state_name, data["overflow"], data["banned"],
                          data["dom"]["runRows"], data["dom"]["jobStats"],
                          data["dom"]["jobProgress"],
                          data["dom"]["teachingEmptyStates"]))
                assert_slice2(data, f"{label}/{vp}/{state_name}")
                if state_name == "all-empty":
                    assert data["dom"]["teachingEmptyStates"] == 2, data["dom"]
                if state_name == "all-well":
                    assert data["dom"]["runRows"] == 3, data["dom"]
                    assert "All clear" in data["regions"]["attention"]["text"]
                if state_name == "running":
                    assert data["dom"]["jobProgress"] == 1, data["dom"]
                    assert data["dom"]["jobStats"] >= 3, data["dom"]
            finally:
                context.close()


def check_stop_flow(browser):
    """The run-job Stop control: preview -> confirm -> execute, fully mocked.

    No request reaches the real action gateway: both POSTs are fulfilled in the
    browser, so the check proves the UI flow without stopping anything.
    """
    seen = []

    def on_post(route, *args):
        seen.append((route.request.url.rsplit("/", 1)[-1],
                     json.loads(route.request.post_data or "{}")))
        if route.request.url.endswith("/preview"):
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps({"action": "stop_annotate",
                                           "preview_sha256": "0" * 64}))
        else:
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps({"result": "ok"}))

    context, page = new_page(browser, 1280, 900)
    try:
        page.route("**/api/operator/summary",
                   lambda route, *a: route.fulfill(
                       status=200, content_type="application/json",
                       body=json.dumps(STATES["running"])))
        page.route("**/api/actions/preview", on_post)
        page.route("**/api/actions/execute", on_post)
        page.goto(BASE + "/", wait_until="domcontentloaded")
        page.wait_for_selector("#job-stop")
        page.click("#job-stop")
        page.wait_for_selector("#job-stop-confirm")
        page.click("#job-stop-confirm")
        page.wait_for_function(
            "() => document.querySelectorAll('#job-stop-confirm').length === 0")
        assert [kind for kind, _ in seen] == ["preview", "execute"], seen
        assert seen[1][1].get("confirm") is True, seen
        assert seen[1][1].get("preview", {}).get("action") == "stop_annotate", seen
        print("stop flow OK: preview -> confirm -> execute(confirm=true), all mocked")
    finally:
        context.close()


def check_error_retry(browser):
    """A failed summary fetch teaches and offers Retry; Retry recovers."""
    calls = []

    def summary(route, *args):
        calls.append(1)
        if len(calls) == 1:
            route.fulfill(status=500, content_type="application/json",
                          body=json.dumps({"detail": "boom"}))
        else:
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps(STATES["all-well"]))

    context, page = new_page(browser, 1280, 900)
    try:
        page.route("**/api/operator/summary", summary)
        page.goto(BASE + "/", wait_until="domcontentloaded")
        page.wait_for_selector("#overview-retry")
        assert "could not load" in page.inner_text("#job-host").lower()
        page.click("#overview-retry")
        page.wait_for_selector("#attention-host .attention-line")
        assert "All clear" in page.inner_text("#attention-host")
        assert len(calls) >= 2
        print("error/retry OK: failure state teaches, Retry recovers to All clear")
    finally:
        context.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", required=True, help="before|after|...")
    parser.add_argument("--expect-slice2", action="store_true",
                        help="assert the slice-2 acceptance gates")
    parser.add_argument("--theme", default="light", choices=("light", "dark"))
    args = parser.parse_args()
    if not CHROME:
        raise RuntimeError("No existing Chromium executable in " + repr(_CANDIDATES))
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=CHROME)
        try:
            results = []
            capture_real(browser, args.label, args.expect_slice2, results)
            if args.expect_slice2:
                capture_states(browser, args.label, results)
                check_stop_flow(browser)
                check_error_retry(browser)
            path = OUT / args.label / f"{args.label}-measurements.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(results, indent=1), encoding="utf-8")
            print("wrote", path)
        finally:
            browser.close()


if __name__ == "__main__":
    sys.exit(main())
