"""Progress (/progress) slice-3 browser evidence: screenshots + DOM measurements.

Read-only against a dashboard already running on 8123:

    python -m uvicorn dashboard.app:app --host 127.0.0.1 --port 8123
    python tests/dashboard_progress_check.py --label before
    python tests/dashboard_progress_check.py --label after --expect-slice3

It never clicks a dashboard action that writes server data. The controlled
states are fulfilled in the browser only, by routing /api/progress to a
fixture; the real server and its files are untouched.

Writes reports/figures/dashboard-progress/<label>/:
  * <label>-<viewport>.png           screenshots at 1905x945 and 760x900
  * <label>-measurements.json       overflow, page height, banned strings,
                                    chart/KPI counts and contrast ratios

--expect-slice3 turns the measurements into assertions (the acceptance gate):
the five default charts in order with plain-word titles, units on axes, hover
values, the FA threshold line, Wilson bands and per-arm series, the <2-point
placeholder, the disclosure empty until opened and filtered, each filter
changing the rendered set, the 12-chart cap with Show more, no horizontal
overflow, no null/not_measured/NaN/undefined text and readable contrast.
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
OUT = REPO / "reports" / "figures" / "dashboard-progress"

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
    """Wait for the shell nav, the strip and the Progress panel to render."""
    page.wait_for_selector(".rail .nav-row", timeout=30000)
    page.wait_for_selector("#gpu-strip .gpu-strip-host, #gpu-strip .gpu-strip-empty",
                           timeout=30000)
    page.wait_for_function(
        "() => { const el = document.getElementById('progress-panel');"
        " if (!el) return false;"
        " const text = el.innerText.trim();"
        " return text.length > 0 && !/loading progress/i.test(text); }",
        timeout=30000)
    page.wait_for_timeout(600)


MEASURE_JS = """
() => {
  const doc = document.documentElement;
  const text = document.body.innerText || "";
  const nullWords = (text.match(/(?:^|[^\\w-])null(?:$|[^\\w-])/gi) || []).length;
  const charts = [...document.querySelectorAll("#progress-panel article.progress-chart")];
  const chart = (el) => ({
    id: el.getAttribute("data-chart-id") || "",
    question: (el.querySelector(".chart-question") || {}).innerText || "",
    hasSvg: !!el.querySelector("svg"),
    axisLabels: [...el.querySelectorAll("svg .chart-axis, svg .axis-name")]
      .map((n) => (n.textContent || "").trim()).filter(Boolean),
    tips: [...el.querySelectorAll("svg [data-tip]")]
      .map((n) => n.getAttribute("data-tip")).filter(Boolean),
    series: el.querySelectorAll("svg polyline.chart-line").length,
    bands: el.querySelectorAll("svg polygon.chart-band").length,
    refs: el.querySelectorAll("svg line.chart-ref").length,
    barSegments: el.querySelectorAll(".progress-bar-seg").length,
    legend: [...el.querySelectorAll(".chart-legend span")].map((n) => n.innerText.trim()),
    placeholder: (el.querySelector(".chart-empty") || {}).innerText || "",
    note: (el.querySelector(".chart-note") || {}).innerText || "",
    caption: (el.querySelector(".chart-caption") || {}).innerText || "",
  });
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
    kpis: document.querySelectorAll("#progress-panel .kpi, #progress-panel .progress-kpi").length,
    svgCount: document.querySelectorAll("#progress-panel svg").length,
    charts: charts.map(chart),
    chartIds: charts.map((c) => c.getAttribute("data-chart-id") || ""),
    provenance: (document.getElementById("progress-provenance") || {}).innerText || "",
    allMetrics: (() => {
      const details = document.getElementById("progress-all");
      if (!details) return null;
      return {
        open: details.open,
        chartCount: details.querySelectorAll("article.progress-chart").length,
        hint: (details.querySelector(".progress-all-hint") || {}).innerText || "",
        filters: [...details.querySelectorAll("select")].map((s) => s.id),
        showMore: !!details.querySelector("#progress-show-more"),
      };
    })(),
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

CONTRAST_SELECTORS = ["h1", ".nav-row", "#gpu-strip", "body", ".progress-kpi .k",
                      ".chart-question", ".chart-caption", ".chart-note"]


def measure(page):
    data = page.evaluate(MEASURE_JS)
    data["contrast"] = page.evaluate(CONTRAST_JS, CONTRAST_SELECTORS)
    return data


def capture_real(browser, label, expect, results, theme="light"):
    for vp, (width, height) in VIEWPORTS.items():
        context, page = new_page(browser, width, height, theme)
        try:
            page.goto(BASE + "/progress", wait_until="domcontentloaded")
            settle(page)
            if expect:
                page.wait_for_selector("#progress-charts article.progress-chart")
                page.wait_for_selector("#filter-metric option[value='false_accept']", state="attached")
            data = measure(page)
            shot = OUT / label / f"{label}-{vp}.png"
            shot.parent.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(shot), full_page=True)
            data.update({"state": "real", "viewport": vp, "width": width,
                         "height": height, "screenshot": str(shot)})
            results.append(data)
            print("[%s/%s] real overflow=%s w=%s/%s h=%s banned=%s kpis=%s svg=%s "
                  "charts=%s" % (
                      label, vp, data["overflow"], data["scrollWidth"],
                      data["clientWidth"], data["bodyHeight"], data["banned"],
                      data["kpis"], data["svgCount"], len(data["charts"])))
            if expect:
                assert_slice3(page, data, f"{label}/{vp}/real")
                if vp == "desktop":
                    check_disclosure(page, f"{label}/{vp}")
                    check_hover(page, f"{label}/{vp}")
        finally:
            context.close()


def assert_slice3(page, data, where):
    """Slice-3 acceptance gate on the rendered DOM."""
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

    # Exactly the five default charts, in story order: state, quality, health.
    expected = ["overall", "false-accept", "false-reject", "errors", "latency"]
    if data["chartIds"] != expected:
        problems.append("default charts %r != %r" % (data["chartIds"], expected))
    by_id = {chart["id"]: chart for chart in data["charts"]}
    machine = ("false_accept", "false_reject", "touches", "arm-", "twins-allowed",
               "strict", "|", "· 10 points")
    for chart_id, chart in by_id.items():
        question = chart["question"]
        if not question.endswith("?"):
            problems.append("%s title is not a question: %r" % (chart_id, question))
        if any(marker in question for marker in machine):
            problems.append("%s title leaks a machine ID: %r" % (chart_id, question))
        if chart["placeholder"]:
            if chart["placeholder"] != "Not enough data yet":
                problems.append("%s placeholder %r" % (chart_id, chart["placeholder"]))
            continue
        if chart_id == "overall":
            if chart["barSegments"] < 2:
                problems.append("overall bar has %s segments" % chart["barSegments"])
            if not chart["caption"]:
                problems.append("overall bar has no caption")
            continue
        if not chart["hasSvg"]:
            problems.append("%s has no chart" % chart_id)
            continue
        if not chart["axisLabels"]:
            problems.append("%s has no axis labels" % chart_id)
        if not chart["tips"]:
            problems.append("%s has no hover values" % chart_id)

    # Rate charts carry units on the y axis, a legend, a Wilson band and one
    # series per arm; the FA chart also carries the real 1% decision line.
    for chart_id in ("false-accept", "false-reject"):
        chart = by_id[chart_id]
        if not any(label.endswith("%") for label in chart["axisLabels"]):
            problems.append("%s y axis has no %% unit" % chart_id)
        if chart["series"] < 2:
            problems.append("%s has %s arm series" % (chart_id, chart["series"]))
        if chart["bands"] < 2:
            problems.append("%s has %s Wilson bands" % (chart_id, chart["bands"]))
        if len(chart["legend"]) != chart["series"]:
            problems.append("%s legend %r vs series %s"
                            % (chart_id, chart["legend"], chart["series"]))
    if by_id["false-accept"]["refs"] != 1:
        problems.append("false-accept decision line missing")
    if by_id["false-reject"]["refs"] != 0:
        problems.append("false-reject invented a threshold line")
    # The current log records no latency: the placeholder is the honest state.
    if not by_id["latency"]["placeholder"]:
        problems.append("latency drew a chart without recorded latencies")

    # Never two charts with identical plotted data.
    plotted = [tuple(chart["tips"]) for chart in data["charts"]
               if not chart["placeholder"] and chart["tips"]]
    if len(plotted) != len(set(plotted)):
        problems.append("duplicate chart data in the default set")

    # The drill-down is closed and empty until asked for.
    disclosure = data["allMetrics"]
    if disclosure is None:
        problems.append("the All metrics disclosure is missing")
    elif disclosure["open"] or disclosure["chartCount"]:
        problems.append("the drill-down drew something before being asked")

    if data["kpis"] < 1:
        problems.append("the summary strip is empty")

    assert not problems, "%s: %s" % (where, "; ".join(problems))


FILTER_PROBE_JS = """
() => {
  const details = document.getElementById("progress-all");
  const count = () => details.querySelectorAll("article.progress-chart").length;
  const set = (id, value) => {
    const el = document.getElementById(id);
    el.value = value;
    el.dispatchEvent(new Event("change", {bubbles: true}));
  };
  const hint = () => !details.querySelector(".progress-all-hint").hidden;
  const out = {closed: count()};
  details.open = true;
  out.opened = count();
  out.hintWhenOpened = hint();
  set("filter-metric", "false_accept");
  out.metric = count();
  const sigs = [...details.querySelectorAll("article.progress-chart")].map((el) =>
    [...el.querySelectorAll("polyline.chart-line")].map((l) => l.getAttribute("points")).join("|")
  ).filter(Boolean);
  out.duplicates = sigs.length - new Set(sigs).size;
  set("filter-arm", "arm-a");
  out.arm = count();
  set("filter-column", "strict");
  out.column = count();
  out.showMore = !details.querySelector("#progress-show-more").hidden;
  set("filter-arm", "all");
  set("filter-column", "all");
  out.all = count();
  out.showMoreVisible = !details.querySelector("#progress-show-more").hidden;
  details.querySelector("#progress-show-more").click();
  out.afterShowMore = count();
  set("filter-metric", "all");
  out.cleared = count();
  out.hintWhenCleared = hint();
  return out;
}
"""

# The check is fed real data, so "12" comes from the server-provided cap.
def check_disclosure(page, where):
    page.wait_for_selector("#filter-metric option[value='false_accept']", state="attached")
    probe = page.evaluate(FILTER_PROBE_JS)
    problems = []
    if probe["closed"] or probe["opened"]:
        problems.append("drill-down drew charts before a filter was picked: %r" % probe)
    if not probe["hintWhenOpened"]:
        problems.append("no hint when the empty disclosure is opened")
    if not probe["metric"]:
        problems.append("metric filter drew nothing")
    if probe["duplicates"]:
        problems.append("identical charts drawn %s times" % probe["duplicates"])
    if not (0 < probe["arm"] <= probe["metric"]):
        problems.append("arm filter did not narrow the set: %r" % probe)
    if not (0 < probe["column"] <= probe["arm"]):
        problems.append("column filter did not narrow the set: %r" % probe)
    if probe["all"] != 12:
        problems.append("the drill-down cap is not 12: %r" % probe)
    if not probe["showMoreVisible"] or probe["afterShowMore"] <= probe["all"]:
        problems.append("Show more did not add charts: %r" % probe)
    if probe["cleared"] or not probe["hintWhenCleared"]:
        problems.append("clearing filters left charts behind: %r" % probe)
    assert not problems, "%s: %s" % (where, "; ".join(problems))
    print("[%s] disclosure OK: empty until picked, filters narrow, cap 12 + Show more" % where)


def check_hover(page, where):
    """A hovered point shows its server-formatted value."""
    point = page.locator("[data-chart-id='false-accept'] circle.chart-point").first
    expected = point.get_attribute("data-tip")
    assert expected, "point has no hover value"
    point.hover()
    page.wait_for_function(
        """(text) => {
            const tip = document.querySelector("[data-chart-id='false-accept'] .chart-tip");
            return tip && !tip.hidden && tip.textContent === text;
        }""", arg=expected)
    print("[%s] hover OK: %r" % (where, expected))


def controlled_progress_payload():
    """A real server-built view over synthetic rows: latency, in-flight, ETA."""
    import sys
    sys.path.insert(0, str(REPO))  # tests/dashboard/ must not shadow the package
    from dashboard import progress as progress_mod
    rows = [{"image": f"{index}.jpg", "n_slices": 4, "prompt_tokens": 10,
             "latency_s": latency, "n_bad_status": 0, "bad_replies": []}
            for index, latency in enumerate((1.0, 2.0, 3.0, 5.0))]
    snapshot = {"done": 4, "planned": 10, "in_flight": 1, "tokens": 40,
                "tiles_ok": 16, "tiles_expected": 16, "errors": 0, "quarantine": 0,
                "latency_p50": 2.5, "latency_p95": 4.7, "tokens_per_s": 12.5,
                "eta_s": 300, "last_write": "2026-12-10T07:59:00+00:00",
                "last_frame": "d.jpg", "rate_basis": "row timestamps"}
    payload = dict(snapshot)
    payload["view"] = progress_mod.build_progress_view(
        rows, snapshot, now_ts="2026-12-10T08:00:00+00:00")
    return payload


def check_controlled_state(browser, label):
    """Latency with data, an in-flight segment and ETA, from a real-built view.

    Only the payload is controlled: dashboard/progress.py builds the view from
    synthetic rows exactly as it does from the log. The SSE stream is blocked so
    the live snapshot cannot overwrite the fixture mid-check.
    """
    payload = controlled_progress_payload()
    context, page = new_page(browser, 1905, 945)
    try:
        page.route("**/api/progress", lambda route, *a: route.fulfill(
            status=200, content_type="application/json", body=json.dumps(payload)))
        page.route("**/api/stream", lambda route, *a: route.abort())
        page.goto(BASE + "/progress", wait_until="domcontentloaded")
        settle(page)
        page.wait_for_selector("#progress-charts article.progress-chart")
        shot = OUT / label / f"{label}-state-latency-desktop.png"
        shot.parent.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(shot), full_page=True)
        overall = page.inner_text("[data-chart-id='overall']")
        assert "In flight" in overall, overall
        assert "ETA" in overall and "tok/s" in overall, overall
        latency = page.locator("[data-chart-id='latency']")
        assert latency.locator("svg").count() == 1
        assert latency.locator("polyline.chart-line").count() >= 1
        assert latency.locator("circle.chart-point").count() >= 2
        summary = page.inner_text("#progress-summary").lower()
        assert "latency p50" in summary and "latency p95" in summary and "eta" in summary
        body = page.inner_text("body")
        for banned in ("null", "not_measured", "NaN", "undefined"):
            assert banned not in body, banned
        print("[%s] controlled state OK: in-flight bar, ETA/rate caption, latency chart"
              % label)
    finally:
        context.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", required=True, help="before|after|...")
    parser.add_argument("--expect-slice3", action="store_true",
                        help="assert the slice-3 acceptance gates")
    parser.add_argument("--theme", default="light", choices=("light", "dark"))
    args = parser.parse_args()
    if not CHROME:
        raise RuntimeError("No existing Chromium executable in " + repr(_CANDIDATES))
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=CHROME)
        try:
            results = []
            capture_real(browser, args.label, args.expect_slice3, results, args.theme)
            if args.expect_slice3:
                check_controlled_state(browser, args.label)
            path = OUT / args.label / f"{args.label}-measurements.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(results, indent=1), encoding="utf-8")
            print("wrote", path)
        finally:
            browser.close()


if __name__ == "__main__":
    sys.exit(main())
