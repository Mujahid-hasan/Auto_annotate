"""Compute (/compute) S4 browser evidence: screenshots + DOM measurements.

Read-only against a dashboard already running (default port 8143):

    python -m uvicorn dashboard.app:app --host 127.0.0.1 --port 8143
    python tests/dashboard_compute_check.py --label after-S4 --expect-s4
    python tests/dashboard_compute_check.py --label after-S4-dark --theme dark --expect-s4

It never clicks a dashboard action that writes server data. Connect/sample/
select POSTs are mocked in the browser only; the occupied-GPU flow is driven
against those mocks, so nothing reaches the action gateway or the operator
state on disk. Controlled payloads are built by the real dashboard/compute.py
from synthetic snapshots, exactly as the server builds them from the log.

Writes reports/figures/dashboard-allpages-ux-audit/after-S4/:
  * <label>-<theme>-<viewport>.png       screenshots at 1905x945 and 760x900
  * <label>-measurements.json           body chars (the 9.3 budget), overflow,
                                       banned strings, element counts, contrast

--expect-s4 turns the measurements into assertions (the acceptance gate):
one status line, host summaries, GPU table rows with one Select button and a
merged VRAM cell, no question heading, exactly one shared caption, one full
chart plus small multiples, the selected GPU's full chart first, the
selection note only when a GPU is selected, body text <= 2,200 chars, no
horizontal overflow and contrast >= 4.5:1.
"""

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8143"
VIEWPORTS = {"desktop": (1905, 945), "narrow": (760, 900)}
REPO = Path(__file__).resolve().parent.parent
OUT = REPO / "reports" / "figures" / "dashboard-allpages-ux-audit" / "after-S4"
BODY_BUDGET = 2200
CAPTION = ("VRAM used (solid) and utilisation (dashed); "
           "the amber marks are job events.")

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
    # The rail starts collapsed below 900 px, so the rows are attached but hidden.
    page.wait_for_selector(".rail .nav-row", state="attached", timeout=30000)
    page.wait_for_selector("#gpu-strip", state="attached", timeout=30000)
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
  const attr = (sel, name) => q(sel).map((n) => n.getAttribute(name) || "");
  const note = document.getElementById("selection-note");
  return {
    title: document.title,
    scrollWidth: doc.scrollWidth,
    clientWidth: doc.clientWidth,
    overflow: doc.scrollWidth > doc.clientWidth + 1,
    bodyHeight: document.body.scrollHeight,
    bodyChars: text.length,
    panelChars: panelText.length,
    banned: {
      null: nullWords,
      not_measured: text.includes("not_measured"),
      NaN: text.includes("NaN"),
      undefined: text.includes("undefined"),
      MiB: (panelText.match(/MiB/g) || []).length,
    },
    status: qt(".compute-status"),
    hostCards: q(".compute-host").length,
    hostNames: qt(".compute-host-name"),
    hostStates: qt(".host-state"),
    hostAges: qt(".host-age"),
    hostSummaries: qt(".host-summary"),
    hostMeta: qt(".host-meta"),
    connectButtons: q("[data-connect]").length,
    disconnectButtons: q("[data-disconnect]").length,
    sampleButtons: q("[data-sample]").length,
    gpuRows: q("tr.compute-gpu").length,
    gpuTitles: qt(".gpu-title"),
    gpuBadges: q(".gpu-badge").length,
    gpuBadgeWords: qt(".gpu-badge"),
    vramBars: q(".vram-bar").length,
    vramWidths: q(".vram-bar .vram-used").map((n) => n.style.width),
    vramFreeTotal: qt(".vram-free-total"),
    vramNames: attr(".vram-bar", "aria-label"),
    gpuUtils: qt(".gpu-util"),
    gpuTemps: qt(".gpu-temp"),
    sparklines: q("svg.gpu-spark").length,
    sparkValues: qt(".spark-values"),
    selectButtons: q(".gpu-select").length,
    selectLabels: qt(".gpu-select"),
    selectionNote: note ? (note.innerText || "").trim() : null,
    confirmButtons: q("[data-confirm-gpu]").length,
    rangeButtons: [...document.querySelectorAll("[data-hours]")].length,
    rangePressed: [...document.querySelectorAll("[data-hours][aria-pressed=true]")]
      .map((n) => n.dataset.hours),
    historyTitle: (document.querySelector(".compute-history-title") || {}).innerText || "",
    captions: qt(".chart-caption"),
    charts: q(".compute-chart").length,
    chartFull: q(".compute-chart.is-full").length,
    chartLabels: qt(".compute-chart .chart-label"),
    chartQuestions: q(".chart-question").length,
    chartSvgs: q(".compute-chart svg.compute-svg").length,
    chartPlaceholders: qt(".compute-chart .chart-empty"),
    chartAnnotations: q(".compute-chart .chart-annotation").length,
    firstChartKey: (document.querySelector(".compute-chart") || {}).dataset
      ? document.querySelector(".compute-chart").dataset.chart : null,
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
    "h1", ".nav-row", "#gpu-strip", "body", ".compute-status",
    ".compute-host-name", ".host-state", ".host-age", ".host-summary",
    ".host-meta", ".gpu-title", ".gpu-badge", ".vram-free-total",
    ".compute-history-title", ".chart-label", ".chart-caption",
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
            shot = OUT / f"{label}-{theme}-{vp}.png"
            shot.parent.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(shot), full_page=True)
            data.update({"state": "real", "theme": theme, "viewport": vp,
                         "width": width, "height": height,
                         "screenshot": str(shot)})
            results.append(data)
            print("[%s/%s/%s] real chars=%s (budget %s) overflow=%s h=%s "
                  "hosts=%s gpuRows=%s charts=%s questions=%s" % (
                      label, theme, vp, data["bodyChars"], BODY_BUDGET,
                      data["overflow"], data["bodyHeight"], data["hostCards"],
                      data["gpuRows"], data["charts"], data["chartQuestions"]))
            if expect:
                assert_page(page, data, f"{label}/{theme}/{vp}/real")
                if vp == "desktop":
                    check_range_switch(page, requests, label)
        finally:
            context.close()


def assert_page(page, data, where):
    """S4 acceptance gate on the rendered DOM."""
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
    if data["bodyChars"] > BODY_BUDGET:
        problems.append("body text %s > budget %s"
                        % (data["bodyChars"], BODY_BUDGET))

    # One status line, built server-side.
    if len(data["status"]) != 1:
        problems.append("expected one status line, got %r" % data["status"])
    elif not data["status"][0].startswith(("1 host", "2 hosts")):
        problems.append("status line does not count hosts: %r" % data["status"])

    # Host section: name, state word, age, summary, address and an action.
    if data["hostCards"] < 2:
        problems.append("expected a section per registry host, got %s"
                        % data["hostCards"])
    for state in data["hostStates"]:
        if state.lower() not in ("connected", "not connected"):
            problems.append("host state is not a plain word: %r" % state)
    if not data["hostAges"]:
        problems.append("host sections show no sample age")
    if len(data["hostSummaries"]) != data["hostCards"]:
        problems.append("host summaries missing: %r" % data["hostSummaries"])
    for summary in data["hostSummaries"]:
        if "GPU" not in summary or "free" not in summary:
            problems.append("host summary is not a GPU count: %r" % summary)
    if not data["hostMeta"] or not any(
            "192.168." in m for m in data["hostMeta"]):
        problems.append("host meta line missing the address: %r" % data["hostMeta"])
    if data["connectButtons"] + data["disconnectButtons"] < 2:
        problems.append("host sections miss their connect/disconnect action")

    # GPU table: one row per card, one Select button per row, merged VRAM cell.
    if data["gpuRows"] < 2:
        problems.append("expected GPU rows, got %s" % data["gpuRows"])
    for title in data["gpuTitles"]:
        if not title.startswith("GPU "):
            problems.append("GPU title is not index-first: %r" % title)
    if data["vramBars"] != data["gpuRows"]:
        problems.append("expected one VRAM bar per GPU row, got %s/%s"
                        % (data["vramBars"], data["gpuRows"]))
    for width in data["vramWidths"]:
        if not width.endswith("%"):
            problems.append("VRAM bar has no measured width: %r" % width)
    for value in data["vramFreeTotal"]:
        if " / " not in value or not value.endswith("GiB"):
            problems.append("VRAM cell is not free/total GiB: %r" % value)
    for name in data["vramNames"]:
        if not name.startswith("VRAM ") or "GiB used" not in name:
            problems.append("VRAM bar accessible name is not used/total: %r" % name)
    for util in data["gpuUtils"]:
        if not util.endswith("%"):
            problems.append("util is not a percentage: %r" % util)
    for temp in data["gpuTemps"]:
        if not temp.endswith("°C"):
            problems.append("temp is not °C: %r" % temp)
    if not data["gpuBadgeWords"]:
        problems.append("no state badge rendered")
    for word in data["gpuBadgeWords"]:
        if word not in ("FREE", "BUSY", "SELECTED"):
            problems.append("badge is not FREE/BUSY/SELECTED: %r" % word)
    if data["selectButtons"] != data["gpuRows"]:
        problems.append("expected exactly one Select per row, got %s/%s"
                        % (data["selectButtons"], data["gpuRows"]))
    for word in data["selectLabels"]:
        if word not in ("Select", "Selected"):
            problems.append("select label is not Select/Selected: %r" % word)

    # Selection note only when a GPU is selected.
    if data["selectionNote"] is not None:
        if "is selected." not in data["selectionNote"] or \
                "Launch a job from Controls." not in data["selectionNote"]:
            problems.append("selection note is not the one sentence: %r"
                            % data["selectionNote"])

    # Range selector: three options, exactly one pressed.
    if data["rangeButtons"] != 3:
        problems.append("expected 3 range options, got %s" % data["rangeButtons"])
    if len(data["rangePressed"]) != 1:
        problems.append("range selector pressed state: %r" % data["rangePressed"])

    # History: no question headings, one caption, one full chart, the rest small.
    if data["chartQuestions"]:
        problems.append("%s repeated question heading(s)"
                        % data["chartQuestions"])
    if len(data["captions"]) != 1 or data["captions"][0] != CAPTION:
        problems.append("expected one shared caption, got %r" % data["captions"])
    if data["charts"] >= 2 and data["chartFull"] != 1:
        problems.append("expected exactly one full chart, got %s"
                        % data["chartFull"])
    for chart_label in data["chartLabels"]:
        if "?" in chart_label:
            problems.append("chart heading is a question: %r" % chart_label)
    if data["chartSvgs"] + len(data["chartPlaceholders"]) < data["charts"]:
        problems.append("a chart is neither drawn nor honestly empty")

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
        # The server payload owns the wording: the history subtitle follows.
        word = "the last hour" if hours == "1" else f"the last {hours} hours"
        page.wait_for_function(
            "(word) => { const el = document.querySelector('.compute-history-title');"
            " return el && el.textContent.includes(word); }", arg=word)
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


def check_controlled(browser, label, theme="light"):
    """Selection, badges, job annotations and chart roles from a real fixture."""
    payload = controlled_payload()
    context, page = new_page(browser, 1905, 945, theme)
    try:
        page.route("**/api/operator/compute*", lambda route, *a: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(payload)))
        page.route("**/api/stream", lambda route, *a: route.abort())
        page.goto(BASE + "/compute", wait_until="domcontentloaded")
        settle(page)
        shot = OUT / f"{label}-{theme}-state-controlled-desktop.png"
        shot.parent.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(shot), full_page=True)

        note = page.inner_text("#selection-note")
        assert "GPU 1 on bigbeast is selected." in note, note
        assert "Launch a job from Controls." in note, note
        selected = page.locator(
            ".compute-host[data-host='bigbeast'] tr.compute-gpu[data-index='1']")
        assert selected.get_attribute("data-selected") == "true", "selected row"
        assert selected.locator(".gpu-badge").inner_text() == "SELECTED"
        assert selected.locator(".gpu-select").inner_text() == "Selected"
        busy = page.locator(
            ".compute-host[data-host='bigbeast'] tr.compute-gpu[data-index='0']")
        assert busy.locator(".gpu-badge").inner_text() == "BUSY"
        charts = page.locator(".compute-chart")
        assert charts.count() >= 2
        assert charts.first.get_attribute("class").find("is-full") >= 0
        assert charts.first.get_attribute("data-chart") == "bigbeast:1"
        assert page.locator(".chart-question").count() == 0
        assert page.locator(".chart-caption").count() == 1
        assert page.locator(".compute-chart .chart-annotation").count() >= 2, \
            "job annotations missing from the full chart"
        annotations = page.locator(
            ".compute-chart .chart-annotation").all_text_contents()
        assert any("started" in (text or "").lower() for text in annotations), annotations
        body = page.inner_text("body")
        for banned in ("null", "not_measured", "NaN", "undefined", "MiB"):
            assert banned not in body, banned
        print("[%s/%s] controlled state OK: SELECTED/BUSY badges, one-sentence "
              "selection note, selected GPU full chart first, one caption, "
              "started/stopped annotations" % (label, theme))
    finally:
        context.close()


def check_occupied_confirm(browser, label, theme="light"):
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

    context, page = new_page(browser, 1905, 945, theme)
    try:
        page.route("**/api/operator/compute*", compute_route)
        page.route("**/api/operator/gpu/select", select_route)
        page.route("**/api/stream", lambda route, *a: route.abort())
        page.goto(BASE + "/compute", wait_until="domcontentloaded")
        settle(page)
        page.click(".compute-host[data-host='bigbeast'] "
                   ".gpu-select[data-index='0']")
        page.wait_for_selector("[data-confirm-gpu]")
        detail = page.inner_text(".selection-confirm-note")
        assert "occupied" in detail.lower() and "Confirm occupied GPU 0" in detail, detail
        page.click("[data-confirm-gpu]")
        # The 200 clears the confirm block and reloads the server view.
        page.wait_for_selector("[data-confirm-gpu]", state="detached")
        assert len(compute_gets) >= 2, compute_gets
        assert seen and seen[0].get("confirm") is False, seen
        assert len(seen) >= 2 and seen[1].get("confirm") is True, seen
        assert seen[1]["host"] == "bigbeast" and str(seen[1]["index"]) == "0", seen
        print("[%s/%s] occupied flow OK: 409 -> confirm -> POST confirm=true, "
              "all mocked" % (label, theme))
    finally:
        context.close()


def main():
    global BASE
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", required=True, help="after-S4|after-S4-dark|...")
    parser.add_argument("--base", default=BASE, help="dashboard origin")
    parser.add_argument("--expect-s4", action="store_true",
                        help="assert the S4 acceptance gates")
    parser.add_argument("--theme", default="light", choices=("light", "dark"))
    args = parser.parse_args()
    BASE = args.base.rstrip("/")
    if not CHROME:
        raise RuntimeError("No existing Chromium executable in " + repr(_CANDIDATES))
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=CHROME)
        try:
            results = []
            capture_real(browser, args.label, args.expect_s4, results, args.theme)
            if args.expect_s4:
                check_controlled(browser, args.label, args.theme)
                check_occupied_confirm(browser, args.label, args.theme)
            path = OUT / f"{args.label}-measurements.json"
            path.write_text(json.dumps(results, indent=1), encoding="utf-8")
            print("wrote", path)
        finally:
            browser.close()


if __name__ == "__main__":
    sys.exit(main())
