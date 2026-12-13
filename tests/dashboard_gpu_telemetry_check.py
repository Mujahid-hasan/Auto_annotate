"""Slice 6b browser evidence: GPU telemetry without SSH on the Compute page.

Read-only against a dashboard already running on :8124 (this session's own
instance; :8123 belongs to another session and is never touched):

    python -m uvicorn dashboard.app:app --host 127.0.0.1 --port 8124
    python tests/dashboard_gpu_telemetry_check.py --label after

It writes reports/figures/dashboard-gpu-telemetry/<label>/:
  * <label>-real-<viewport>.png         the live page, GET only
  * <label>-agent-up-<viewport>.png     controlled: fresh HTTP measurement
  * <label>-agent-down-<viewport>.png   controlled: failed probe + SSH cooldown
  * <label>-measurements.json          overflow, banned strings, DOM facts and
                                      contrast ratios

Controlled states are built by the real dashboard formatters
(dashboard.compute / dashboard.gpu_strip) from synthetic host snapshots and
served to the browser by request mocking: no real host, sample store or
operator state is written. The assertions are the slice-6b acceptance gates:

* agent up: GPU rows, reachable strip, enabled "Sample now" button, no retry note;
* agent down: the last real measurement is kept, its age is shown, the probe
  note names the SSH retry, and the manual button is disabled with that time;
* the 60 s tick POSTs allow_ssh false; the manual click POSTs allow_ssh true;
* no horizontal overflow at 1905x945 or 760x900, contrast >= 4.5:1, no banned
  strings (null / not_measured / NaN / undefined / MiB).
"""

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8124"
DEFAULT_BASE = BASE
VIEWPORTS = {"desktop": (1905, 945), "narrow": (760, 900)}
REPO = Path(__file__).resolve().parent.parent
OUT = REPO / "reports" / "figures" / "dashboard-gpu-telemetry"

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


def new_page(browser, width, height):
    context = browser.new_context(viewport={"width": width, "height": height})
    context.add_init_script("localStorage.setItem('ls-theme', 'light');")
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
    page.wait_for_timeout(500)


MEASURE_JS = """
() => {
  const doc = document.documentElement;
  const text = document.body.innerText || "";
  const panel = document.getElementById("compute-panel") || document.body;
  const q = (sel) => [...panel.querySelectorAll(sel)];
  const qt = (sel) => q(sel).map((n) => (n.innerText || "").trim()).filter(Boolean);
  return {
    scrollWidth: doc.scrollWidth,
    clientWidth: doc.clientWidth,
    overflow: doc.scrollWidth > doc.clientWidth + 1,
    banned: {
      null: (text.match(/(?:^|[^\\w-])null(?:$|[^\\w-])/gi) || []).length,
      not_measured: text.includes("not_measured"),
      NaN: text.includes("NaN"),
      undefined: text.includes("undefined"),
      MiB: (text.match(/MiB/g) || []).length,
    },
    strip: [...document.querySelectorAll("#gpu-strip .gpu-strip-host")].map((n) => ({
      name: ((n.querySelector(".gpu-strip-name") || {}).innerText || "").trim(),
      state: ((n.querySelector(".gpu-strip-state") || {}).innerText || "").trim(),
      detail: ((n.querySelector(".gpu-strip-detail") || {}).innerText || "").trim(),
    })),
    hostCards: q(".compute-host").length,
    hostAges: qt(".host-age"),
    probeNotes: qt(".host-probe"),
    sampleButtons: q("[data-sample]").map((n) => ({
      text: (n.innerText || "").trim(), disabled: n.disabled === true })),
    gpuTitles: qt(".gpu-title"),
    gpuBadges: qt(".gpu-badge"),
    vramBars: q(".vram-bar").length,
    emptyTexts: qt(".compute-empty"),
    charts: q(".compute-chart").length,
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
    "h1", "#gpu-strip", ".gpu-strip-host", ".host-state", ".host-age", ".host-meta",
    ".host-probe", ".gpu-title", ".gpu-badge", ".vram-free-label", ".gpu-secondary",
    ".selection-text", ".compute-history-title",
]


def measure(page):
    data = page.evaluate(MEASURE_JS)
    data["contrast"] = page.evaluate(CONTRAST_JS, CONTRAST_SELECTORS)
    return data


def assert_clean(data, where):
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


# --- controlled payloads, built by the real server formatters ----------------

def controlled(up):
    """(hosts payload, compute view) for one agent state, built by real code."""
    sys.path.insert(0, str(REPO))  # tests/ must not shadow the dashboard package
    from dashboard import compute, gpu_strip

    now = datetime.now(timezone.utc).replace(microsecond=0)

    def card(index, used, util, temp):
        return {"index": index, "name": "NVIDIA RTX A5000", "total_mib": 24564,
                "used_mib": used, "mib": used, "util_pct": util,
                "util_mem_pct": round(used / 245.64, 1),
                "power_w": 145.6 if util else 20.4, "temp_c": temp}

    def row(minutes_ago, gpus, error=None):
        entry = {"ts": (now - timedelta(minutes=minutes_ago)).isoformat(),
                 "host": "megabeast", "gpus": gpus}
        if error:
            entry["error"] = error
        return entry

    measured_cards = [card(0, 1, 0, 32), card(1, 22446, 100, 71)]
    rows = [row(30, [card(0, 1024, 10, 40), card(1, 20480, 90, 68)]),
            row(20, [card(0, 512, 5, 36), card(1, 22446, 100, 70)]),
            row(10, [card(0, 1, 0, 33), card(1, 22000, 98, 70)])]
    latest_cards = row(2, measured_cards)
    rows.append(latest_cards)

    retry_at = (now + timedelta(minutes=10)).isoformat()
    if up:
        latest, measured = latest_cards, latest_cards
        age, probe_age = 120.0, 120.0
        error, retry, allowed = None, None, True
    else:
        latest = row(0.2, [], error=f"agent unreachable; SSH retry at 14:05 UTC")
        latest["retry_at"] = retry_at
        measured = latest_cards
        age, probe_age = 120.0, 12.0
        error, retry, allowed = latest["error"], retry_at, False
    hosts = [
        {"id": "megabeast", "name": "megabeast", "address": "192.168.55.23",
         "user": "muja", "gpu_indices": (0, 1, 2, 3, 4, 5),
         "inventory_source": "controlled fixture", "status_action": "gpu_status_megabeast",
         "connected": True, "selected": None,
         "latest": latest, "last_measurement": measured,
         "sample_age_s": age, "probe_age_s": probe_age,
         "probe_error": error, "probe_failed": error is not None,
         "ssh_allowed": allowed, "ssh_retry_at": retry,
         "stale": age > 600},
        {"id": "bigbeast", "name": "bigbeast", "address": "192.168.55.22",
         "user": "miraz", "gpu_indices": (0, 1), "inventory_source": "controlled",
         "status_action": "gpu_status_bigbeast",
         "connected": False, "selected": None,
         "latest": None, "last_measurement": None, "sample_age_s": None,
         "probe_age_s": None, "probe_error": None, "probe_failed": False,
         "ssh_allowed": True, "ssh_retry_at": None, "stale": True},
    ]
    view = compute.compute_view(hosts, rows, [], hours=1, now_ts=now.isoformat())
    return gpu_strip.decorate(hosts), view


def mock_compute(page, hosts, view, posts=None, sample_reply=None):
    page.route("**/api/operator/hosts", lambda route: route.fulfill(
        status=200, content_type="application/json", body=json.dumps(hosts)))
    page.route("**/api/operator/compute*", lambda route: route.fulfill(
        status=200, content_type="application/json", body=json.dumps(view)))
    page.route("**/api/stream", lambda route: route.abort())

    def sample_route(route):
        if posts is not None:
            posts.append(json.loads(route.request.post_data or "{}"))
        route.fulfill(status=200, content_type="application/json",
                      body=json.dumps(sample_reply or {}))

    page.route("**/api/operator/gpu/sample", sample_route)


# --- checks -----------------------------------------------------------------

def capture_real(browser, label, results):
    for vp, (width, height) in VIEWPORTS.items():
        context, page = new_page(browser, width, height)
        try:
            page.goto(BASE + "/compute", wait_until="domcontentloaded")
            settle(page)
            data = measure(page)
            shot = OUT / label / f"{label}-real-{vp}.png"
            shot.parent.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(shot), full_page=True)
            data.update({"state": "real", "viewport": vp, "screenshot": str(shot)})
            results.append(data)
            assert_clean(data, f"{label}/{vp}/real")
            print("[%s/%s] real overflow=%s strip=%r" % (
                label, vp, data["overflow"], data["strip"]))
        finally:
            context.close()


def open_controlled(browser, width, height, up):
    hosts, view = controlled(up)
    context, page = new_page(browser, width, height)
    mock_compute(page, hosts, view)
    page.goto(BASE + "/compute", wait_until="domcontentloaded")
    settle(page)
    return context, page


def check_agent_up(browser, label, results):
    for vp, (width, height) in VIEWPORTS.items():
        context, page = open_controlled(browser, width, height, up=True)
        try:
            data = measure(page)
            shot = OUT / label / f"{label}-agent-up-{vp}.png"
            shot.parent.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(shot), full_page=True)
            data.update({"state": "agent-up", "viewport": vp,
                         "screenshot": str(shot)})
            results.append(data)
            assert_clean(data, f"{label}/{vp}/agent-up")
            assert [row["state"] for row in data["strip"]] == ["reachable"], data["strip"]
            assert "last " not in data["strip"][0]["detail"], data["strip"]
            assert len(data["gpuTitles"]) == 2, data["gpuTitles"]
            assert data["vramBars"] == 2, data["vramBars"]
            assert data["probeNotes"] == [], data["probeNotes"]
            assert data["sampleButtons"] == [{"text": "Sample now",
                                              "disabled": False}], data["sampleButtons"]
            print("[%s/%s] agent up OK: strip reachable, %s GPU rows, sample enabled"
                  % (label, vp, len(data["gpuTitles"])))
        finally:
            context.close()


def check_agent_down(browser, label, results):
    for vp, (width, height) in VIEWPORTS.items():
        context, page = open_controlled(browser, width, height, up=False)
        try:
            data = measure(page)
            shot = OUT / label / f"{label}-agent-down-{vp}.png"
            shot.parent.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(shot), full_page=True)
            data.update({"state": "agent-down", "viewport": vp,
                         "screenshot": str(shot)})
            results.append(data)
            assert_clean(data, f"{label}/{vp}/agent-down")
            strip = data["strip"][0]
            assert strip["state"] == "unreachable", strip
            assert "last GPU" in strip["detail"], strip
            # The failed probe must not erase the last real measurement.
            assert len(data["gpuTitles"]) == 2, data["gpuTitles"]
            assert data["vramBars"] == 2, data["vramBars"]
            assert len(data["probeNotes"]) == 1, data["probeNotes"]
            assert data["probeNotes"][0].startswith("Agent unreachable"), data["probeNotes"]
            assert "SSH retry at" in data["probeNotes"][0], data["probeNotes"]
            assert data["hostAges"] and data["hostAges"][0].startswith("last sample"), \
                data["hostAges"]
            assert data["sampleButtons"] == [
                {"text": data["sampleButtons"][0]["text"], "disabled": True}], \
                data["sampleButtons"]
            assert data["sampleButtons"][0]["text"].startswith("SSH retry "), \
                data["sampleButtons"]
            print("[%s/%s] agent down OK: %r, %r, %r"
                  % (label, vp, strip, data["probeNotes"], data["sampleButtons"]))
        finally:
            context.close()


ACCELERATE_JS = """
(() => {
  const real = window.setInterval;
  window.setInterval = (fn, ms, ...args) => real(fn, ms === 60000 ? 400 : ms, ...args);
})();
"""


def check_auto_tick_is_http_only(browser, label):
    hosts, view = controlled(up=True)
    posts = []
    context, page = new_page(browser, 1905, 945)
    page.add_init_script(ACCELERATE_JS)
    mock_compute(page, hosts, view, posts=posts,
                 sample_reply={"ts": "2026-12-10T00:00:00+00:00",
                               "host": "megabeast", "gpus": []})
    try:
        page.goto(BASE + "/compute", wait_until="domcontentloaded")
        settle(page)
        page.wait_for_timeout(1200)
        assert posts, "the 60 s tick never fired (accelerated)"
        assert all(body.get("allow_ssh") is False for body in posts), posts
        assert all(body.get("host") == "megabeast" for body in posts), posts
        print("[%s] auto tick OK: %r" % (label, posts[:2]))
    finally:
        context.close()


def check_manual_click_allows_ssh(browser, label):
    hosts, view = controlled(up=True)
    posts = []
    context, page = new_page(browser, 1905, 945)
    mock_compute(page, hosts, view, posts=posts,
                 sample_reply={"ts": "2026-12-10T00:00:00+00:00",
                               "host": "megabeast", "gpus": []})
    try:
        page.goto(BASE + "/compute", wait_until="domcontentloaded")
        settle(page)
        page.click("[data-sample='megabeast']")
        page.wait_for_function(
            "() => document.querySelector('.compute-message') === null"
            " || !/Sampling/.test(document.querySelector('.compute-message').innerText)",
            timeout=15000)
        assert posts and posts[-1] == {"host": "megabeast", "allow_ssh": True}, posts
        print("[%s] manual click OK: %r" % (label, posts[-1]))
    finally:
        context.close()


def route_sweep(browser, label):
    """Every manifest route loads with no page error and no horizontal overflow."""
    sys.path.insert(0, str(REPO))
    from dashboard import routes

    context, page = new_page(browser, 1905, 945)
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    try:
        for entry in routes.PAGES:
            page.goto(BASE + entry["route"], wait_until="domcontentloaded")
            page.wait_for_selector("#page-panels", timeout=30000)
            page.wait_for_timeout(300)
            overflow = page.evaluate(
                "() => document.documentElement.scrollWidth >"
                " document.documentElement.clientWidth + 1")
            assert not overflow, entry["route"]
        assert not errors, errors
        print("[%s] route sweep OK: %s routes, no page error, no overflow"
              % (label, len(routes.PAGES)))
    finally:
        context.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", default="after", help="evidence folder label")
    parser.add_argument("--base", default=DEFAULT_BASE)
    args = parser.parse_args()
    global BASE
    BASE = args.base
    if not CHROME:
        raise RuntimeError("No existing Chromium executable in " + repr(_CANDIDATES))
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=CHROME)
        try:
            results = []
            capture_real(browser, args.label, results)
            check_agent_up(browser, args.label, results)
            check_agent_down(browser, args.label, results)
            check_auto_tick_is_http_only(browser, args.label)
            check_manual_click_allows_ssh(browser, args.label)
            route_sweep(browser, args.label)
            path = OUT / args.label / f"{args.label}-measurements.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(results, indent=1), encoding="utf-8")
            print("wrote", path)
        finally:
            browser.close()


if __name__ == "__main__":
    sys.exit(main())
