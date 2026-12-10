"""Compute (/compute) slice-4 browser evidence: screenshots + DOM measurements.

Read-only against a dashboard already running on 8123:

    python -m uvicorn dashboard.app:app --host 127.0.0.1 --port 8123
    python tests/dashboard_compute_check.py --label before
    python tests/dashboard_compute_check.py --label after --expect-slice4

It never clicks a dashboard action that writes server data. Connect/sample/
select POSTs are mocked in the browser only; the occupied-GPU flow is driven
against those mocks, so nothing reaches the action gateway or the operator
state on disk. Controlled payloads are built by the real dashboard/compute.py
from synthetic snapshots, exactly as the server builds them from the log.

Writes reports/figures/dashboard-compute/<label>/:
  * <label>-<viewport>.png           screenshots at 1905x945 and 760x900
  * <label>-measurements.json       overflow, page height, banned strings,
                                    element counts and contrast ratios

--expect-slice4 turns the measurements into assertions (the acceptance gate):
host-card fields, per-GPU bar/values/badge/sparkline, the selection note and
its consequence, range switching, real-shaped job annotations, the occupied
confirm flow, the raw table/shape legend gone, no banned strings, no horizontal
overflow and contrast >= 4.5:1.
"""

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8123"
VIEWPORTS = {"desktop": (1905, 945), "narrow": (760, 900)}
REPO = Path(__file__).resolve().parent.parent
OUT = REPO / "reports" / "figures" / "dashboard-compute"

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
    """Wait for the shell nav, the strip and the Compute panel to render."""
    page.wait_for_selector(".rail .nav-row", timeout=30000)
    page.wait_for_selector("#gpu-strip .gpu-strip-host, #gpu-strip .gpu-strip-empty",
                           timeout=30000)
    page.wait_for_function(
        "() => { const el = document.getElementById('compute-panel');"
        " if (!el) return false;"
        " const text = el.innerText.trim();"
        " return text.length > 0 && !/loading compute/i.test(text); }",
        timeout=30000)
    page.wait_for_timeout(600)


MEASURE_JS = """
() => {
  const doc = document.documentElement;
  const text = document.body.innerText || "";
  const panel = document.getElementById("compute-panel") || document.body;
  const panelText = panel.innerText || "";
  const nullWords = (text.match(/(?:^|[^\\w-])null(?:$|[^\\w-])/gi) || []).length;
  const q = (sel) => [...panel.querySelectorAll(sel)];
  const qt = (sel) => q(sel).map((n) => (n.innerText || "").trim()).filter(Boolean);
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
      MiB: (panelText.match(/MiB/g) || []).length,
    },
    // The old widget hid its chart + table behind a closed disclosure, so the
    // DOM (not innerText) is the honest before-measure for those surfaces.
    mibDom: ((panel.textContent || "").match(/MiB/g) || []).length,
    contradiction: ((panelText.match(/no timestamped samples yet/g) || []).length
      && (panelText.match(/updated /g) || []).length),
    hostCards: q(".compute-host, .widget-host").length,
    hostNames: qt(".compute-host-name, .widget-host-head strong"),
    hostStates: qt(".host-state"),
    hostAges: qt(".host-age"),
    hostMeta: qt(".host-meta"),
    connectButtons: q("[data-connect]").length,
    disconnectButtons: q("[data-disconnect]").length,
    sampleButtons: q("[data-sample]").length,
    gpuRows: q(".compute-gpu, .gpu-row").length,
    gpuTitles: qt(".gpu-title"),
    gpuBadges: q(".gpu-badge").length,
    gpuBadgeWords: qt(".gpu-badge"),
    vramBars: q(".vram-bar").length,
    vramWidths: q(".vram-bar .vram-used").map((n) => n.style.width),
    vramFreeLabels: qt(".vram-free-label"),
    vramValues: qt(".vram-values"),
    gpuUtils: qt(".gpu-util"),
    gpuSecondary: qt(".gpu-secondary"),
    sparklines: q("svg.gpu-spark").length,
    sparkPoints: q("svg.gpu-spark polyline").map((n) => n.getAttribute("points") || ""),
    emptyStates: qt(".compute-empty"),
    rangeButtons: q("[data-hours]").length,
    rangePressed: q("[data-hours][aria-pressed=true]").map((n) => n.dataset.hours),
    selectionNote: (() => {
      const el = document.getElementById("selection-note");
      if (!el) return null;
      return {
        text: (el.querySelector(".selection-text") || {}).innerText || "",
        consequence: (el.querySelector(".selection-consequence") || {}).innerText || "",
      };
    })(),
    charts: q(".compute-chart, .gpu-chart").length,
    chartIds: q(".compute-chart").map((n) => n.dataset.chart),
    chartQuestions: qt(".compute-chart .chart-question"),
    chartContexts: qt(".compute-chart .chart-context"),
    chartSvgs: q(".compute-chart svg.compute-svg, .gpu-chart svg").length,
    chartPlaceholders: qt(".compute-chart .chart-empty"),
    chartAnnotations: q(".compute-chart .chart-annotation").length,
    chartLegend: qt(".compute-chart .chart-legend span"),
    rawTableRows: q("table.data tbody tr, table tbody tr").length,
    shapeLegend: q(".state-legend, .state-token .shape, .shape").length,
    confirmButtons: q("[data-confirm-gpu]").length,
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
    "h1", ".nav-row", "#gpu-strip", "body", ".lede", ".compute-host-name",
    ".host-state", ".host-age", ".host-meta", ".gpu-title", ".gpu-badge",
    ".vram-free-label", ".vram-values", ".gpu-secondary",
    ".selection-text", ".selection-consequence", ".chart-question",
    ".chart-context",
]


def measure(page):
    data = page.evaluate(MEASURE_JS)
    data["contrast"] = page.evaluate(CONTRAST_JS, CONTRAST_SELECTORS)
    return data


def capture_real(browser, label, expect, results, theme="light"):
    for vp, (width, height) in VIEWPORTS.items():
        context, page = new_page(browser, width, height, theme)
        requests = []
        page.on("request", lambda request: requests.append(request.url)
                if "/api/operator/compute" in request.url else None)
        try:
            page.goto(BASE + "/compute", wait_until="domcontentloaded")
            settle(page)
            data = measure(page)
            shot = OUT / label / f"{label}-{vp}.png"
            shot.parent.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(shot), full_page=True)
            data.update({"state": "real", "viewport": vp, "width": width,
                         "height": height, "screenshot": str(shot)})
            results.append(data)
            print("[%s/%s] real overflow=%s w=%s/%s h=%s banned=%s mibDom=%s "
                  "contradiction=%s hosts=%s gpuRows=%s charts=%s" % (
                      label, vp, data["overflow"], data["scrollWidth"],
                      data["clientWidth"], data["bodyHeight"], data["banned"],
                      data["mibDom"], data["contradiction"], data["hostCards"],
                      data["gpuRows"], data["charts"]))
            if expect:
                assert_slice4(page, data, f"{label}/{vp}/real")
                if vp == "desktop":
                    check_range_switch(page, requests, label)
        finally:
            context.close()


def assert_slice4(page, data, where):
    """Slice-4 acceptance gate on the rendered DOM."""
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

    # Host card: name, connect state as a word, sample age in words, address
    # and user in the meta line, and the Connect/Disconnect action.
    if data["hostCards"] < 2:
        problems.append("expected a card per registry host, got %s"
                        % data["hostCards"])
    for state in data["hostStates"]:
        if state.lower() not in ("connected", "not connected"):
            problems.append("host state is not a plain word: %r" % state)
    if not data["hostAges"]:
        problems.append("host cards show no sample age")
    if not data["hostMeta"] or not all("192.168." in m for m in data["hostMeta"]):
        problems.append("host meta line missing the address: %r" % data["hostMeta"])
    if data["connectButtons"] + data["disconnectButtons"] < 2:
        problems.append("host cards miss their connect/disconnect action")

    # Per-GPU row: title, VRAM bar with a width and a free label, values in
    # GiB, util, secondary temp/power, badge word, sparkline.
    if data["gpuRows"] < 2:
        problems.append("expected the two bigbeast GPU rows, got %s"
                        % data["gpuRows"])
    for title in data["gpuTitles"]:
        if not title.startswith("GPU "):
            problems.append("GPU title is not index-first: %r" % title)
    if data["vramBars"] < 2:
        problems.append("GPU rows have no VRAM bars")
    for width in data["vramWidths"]:
        if not width.endswith("%"):
            problems.append("VRAM bar has no measured width: %r" % width)
    for label in data["vramFreeLabels"]:
        if not label.endswith("GiB free"):
            problems.append("free label is not GiB: %r" % label)
    for value in data["vramValues"]:
        if " / " not in value or not value.endswith("GiB"):
            problems.append("VRAM values are not used/total GiB: %r" % value)
    for util in data["gpuUtils"]:
        if not util.endswith("%"):
            problems.append("util is not a percentage: %r" % util)
    for secondary in data["gpuSecondary"]:
        if " C" in secondary or " W" in secondary.replace("W", "") and not secondary:
            problems.append("secondary line has a bare unit: %r" % secondary)
        if "null" in secondary.lower():
            problems.append("secondary line leaked null: %r" % secondary)
    if not data["gpuBadgeWords"]:
        problems.append("no state badge rendered")
    for word in data["gpuBadgeWords"]:
        if word not in ("FREE", "BUSY", "SELECTED"):
            problems.append("badge is not FREE/BUSY/SELECTED: %r" % word)
    if data["sparklines"] < 1:
        problems.append("no last-hour sparkline rendered")
    for points in data["sparkPoints"]:
        if points and len(points.split()) < 2:
            problems.append("sparkline has fewer than two points: %r" % points)

    # Selection note with an explained consequence.
    note = data["selectionNote"]
    if note is None:
        problems.append("no selection note")
    else:
        if not note["text"]:
            problems.append("selection note has no text")
        if not note["consequence"]:
            problems.append("selection has no explained consequence")

    # Range selector: three options, exactly one pressed.
    if data["rangeButtons"] != 3:
        problems.append("expected 3 range options, got %s" % data["rangeButtons"])
    if len(data["rangePressed"]) != 1:
        problems.append("range selector pressed state: %r" % data["rangePressed"])

    # History charts: one per sampled GPU, each with a question, a context
    # line and either an SVG or an honest placeholder.
    if data["charts"] < 2:
        problems.append("expected a chart per bigbeast GPU, got %s"
                        % data["charts"])
    if len(data["chartIds"]) != len(set(data["chartIds"])):
        problems.append("duplicate chart ids: %r" % data["chartIds"])
    for question in data["chartQuestions"]:
        if not question.endswith("?"):
            problems.append("chart title is not a question: %r" % question)
    if data["chartSvgs"] + len(data["chartPlaceholders"]) < data["charts"]:
        problems.append("a chart is neither drawn nor honestly empty")
    for placeholder in data["chartPlaceholders"]:
        if "Not enough data yet" not in placeholder:
            problems.append("placeholder does not say why: %r" % placeholder)

    # Removed surfaces.
    if data["rawTableRows"]:
        problems.append("the raw sample table is still on the page (%s rows)"
                        % data["rawTableRows"])
    if data["shapeLegend"]:
        problems.append("the shape-only legend is still on the page (%s)"
                        % data["shapeLegend"])

    assert not problems, "%s: %s" % (where, "; ".join(problems))


def check_range_switch(page, requests, label):
    """Clicking each range asks the server for that range and re-renders."""
    buttons = page.locator("[data-hours]")
    assert buttons.count() == 3, buttons.count()
    for hours in ("6", "24", "1"):
        before = len(requests)
        page.click(f"[data-hours='{hours}']")
        page.wait_for_function(
            "(hours) => document.querySelector(\"[data-hours][aria-pressed='true']\")"
            ".dataset.hours === hours", arg=hours)
        page.wait_for_timeout(500)
        assert len(requests) > before, (hours, requests)
        assert any(f"hours={hours}" in url for url in requests[before:]), \
            (hours, requests[before:])
        # The server payload owns the wording: the chart titles follow the range.
        word = "hour" if hours == "1" else f"{hours} hours"
        page.wait_for_function(
            "(word) => [...document.querySelectorAll('.chart-question')]"
            ".some((el) => el.textContent.includes(word))", arg=word)
    print("[%s] range switch OK: 6 h / 24 h / 1 h each requested, pressed and "
          "re-titled" % label)


def controlled_payload():
    """A real server-built Compute view over synthetic snapshots.

    dashboard/compute.py builds it exactly as it builds the live payload; only
    the inputs are controlled. No real file or host is touched.
    """
    sys.path.insert(0, str(REPO))  # tests/ must not shadow the dashboard package
    from dashboard import compute

    now = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)
    now_ts = now.isoformat()
    def sample(minutes_ago, used0, util0, used1=1, util1=0):
        return {
            "ts": (now - timedelta(minutes=minutes_ago)).isoformat(),
            "host": "bigbeast",
            "gpus": [
                {"index": 0, "name": "NVIDIA RTX A5000", "total_mib": 24564,
                 "used_mib": used0, "mib": used0, "util_pct": util0,
                 "util_mem_pct": round(used0 / 245.64, 1),
                 "power_w": 145.6 if util0 else 20.4, "temp_c": 71 if util0 else 36},
                {"index": 1, "name": "NVIDIA RTX A5000", "total_mib": 24564,
                 "used_mib": used1, "mib": used1, "util_pct": util1,
                 "util_mem_pct": 0, "power_w": 7.7, "temp_c": 34},
            ],
        }
    rows = [sample(minutes, 40 if minutes < 40 else 22446,
                   100 if minutes < 40 else 0)
            for minutes in (60, 50, 40, 30, 20, 10, 1)]
    hosts = [
        {"id": "bigbeast", "name": "bigbeast", "address": "192.168.55.22",
         "user": "miraz", "gpu_indices": (0, 1), "connected": True,
         "selected": {"host": "bigbeast", "index": 1},
         "latest": rows[-1], "sample_age_s": 60.0, "stale": False},
        {"id": "megabeast", "name": "megabeast", "address": "192.168.55.23",
         "user": "muja", "gpu_indices": (0, 1, 2), "connected": False,
         "selected": None, "latest": None, "sample_age_s": None, "stale": True},
    ]
    events = [
        {"ts": (now - timedelta(minutes=40)).isoformat(), "action": "execute",
         "target": "start_annotate", "result": "ok"},
        {"ts": (now - timedelta(minutes=20)).isoformat(),
         "action": "stop_annotate", "result": "ok"},
        {"ts": (now - timedelta(hours=3)).isoformat(), "action": "execute",
         "target": "launch_gpu", "result": "ok"},
    ]
    return compute.compute_view(hosts, rows, events, hours=1, now_ts=now_ts)


def check_controlled(browser, label):
    """Selection, badges and job annotations from a real-built fixture."""
    payload = controlled_payload()
    context, page = new_page(browser, 1905, 945)
    try:
        page.route("**/api/operator/compute*", lambda route, *a: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(payload)))
        page.route("**/api/stream", lambda route, *a: route.abort())
        page.goto(BASE + "/compute", wait_until="domcontentloaded")
        settle(page)
        shot = OUT / label / f"{label}-state-controlled-desktop.png"
        shot.parent.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(shot), full_page=True)

        note = page.inner_text("#selection-note")
        assert "GPU 1 on bigbeast is selected for the next launch" in note, note
        assert "occupied" in note.lower() or "audit" in note.lower(), note
        selected = page.locator(".compute-gpu[data-index='1']")
        assert selected.get_attribute("aria-pressed") == "true", "selected row"
        assert selected.locator(".gpu-badge").inner_text() == "SELECTED"
        busy = page.locator(".compute-gpu[data-index='0']")
        assert busy.locator(".gpu-badge").inner_text() == "BUSY"
        assert page.locator(".compute-chart .chart-annotation").count() >= 2, \
            "job annotations missing from the history chart"
        annotations = page.locator(
            ".compute-chart .chart-annotation").all_text_contents()
        assert any("started" in (text or "").lower() for text in annotations), annotations
        body = page.inner_text("body")
        for banned in ("null", "not_measured", "NaN", "undefined", "MiB"):
            assert banned not in body, banned
        print("[%s] controlled state OK: SELECTED/BUSY badges, selection note, "
              "started/stopped annotations" % label)
    finally:
        context.close()


def check_occupied_confirm(browser, label):
    """409 -> explicit confirm -> confirm:true POST. Both POSTs are mocked."""
    payload = controlled_payload()
    seen = []
    compute_gets = []

    def select_route(route):
        body = json.loads(route.request.post_data or "{}")
        seen.append(body)
        if body.get("confirm") is True:
            route.fulfill(status=200, content_type="application/json",
                          body=json.dumps({"host": body["host"],
                                           "index": body["index"],
                                           "occupied": True}))
        else:
            route.fulfill(status=409, content_type="application/json",
                          body=json.dumps({"detail":
                              "GPU 0 on bigbeast is occupied (22446 MiB, 100% util). "
                              "Confirm required before selection."}))

    def compute_route(route):
        compute_gets.append(route.request.url)
        route.fulfill(status=200, content_type="application/json",
                      body=json.dumps(payload))

    context, page = new_page(browser, 1905, 945)
    try:
        page.route("**/api/operator/compute*", compute_route)
        page.route("**/api/operator/gpu/select", select_route)
        page.route("**/api/stream", lambda route, *a: route.abort())
        page.goto(BASE + "/compute", wait_until="domcontentloaded")
        settle(page)
        page.click(".compute-gpu[data-index='0']")
        page.wait_for_selector("[data-confirm-gpu]")
        detail = page.inner_text("#selection-note")
        assert "occupied" in detail.lower() and "Confirm occupied GPU 0" in detail, detail
        page.click("[data-confirm-gpu]")
        # The 200 clears the confirm block and reloads the server view.
        page.wait_for_selector("[data-confirm-gpu]", state="detached")
        assert len(compute_gets) >= 2, compute_gets
        assert seen and seen[0].get("confirm") is False, seen
        assert len(seen) >= 2 and seen[1].get("confirm") is True, seen
        assert seen[1]["host"] == "bigbeast" and str(seen[1]["index"]) == "0", seen
        print("[%s] occupied flow OK: 409 -> confirm -> POST confirm=true, all mocked"
              % label)
    finally:
        context.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", required=True, help="before|after|...")
    parser.add_argument("--expect-slice4", action="store_true",
                        help="assert the slice-4 acceptance gates")
    parser.add_argument("--theme", default="light", choices=("light", "dark"))
    args = parser.parse_args()
    if not CHROME:
        raise RuntimeError("No existing Chromium executable in " + repr(_CANDIDATES))
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=CHROME)
        try:
            results = []
            capture_real(browser, args.label, args.expect_slice4, results, args.theme)
            if args.expect_slice4:
                check_controlled(browser, args.label)
                check_occupied_confirm(browser, args.label)
            path = OUT / args.label / f"{args.label}-measurements.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(results, indent=1), encoding="utf-8")
            print("wrote", path)
        finally:
            browser.close()


if __name__ == "__main__":
    sys.exit(main())
