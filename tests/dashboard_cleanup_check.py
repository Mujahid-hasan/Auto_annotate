"""Slice-8 cleanup browser evidence: every route still renders clean.

Read-only against a dashboard already running on 8123:

    python tests/dashboard_cleanup_check.py --label after

For all 12 routes at 1905x945 and 760x900 it asserts:
  * no console error and no page error,
  * no HTTP response with status >= 400 (so a deleted asset can never 404),
  * the favicon link resolves to /static/favicon.svg (and both icon URLs are 200),
  * no horizontal overflow (documentElement.scrollWidth == clientWidth).

Writes reports/figures/dashboard-cleanup/<label>/:
  * <label>-<route>-<viewport>.png   screenshots for the representative set
  * <label>-measurements.json       per route/viewport measurements
"""

import argparse
import json
import os
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8123"
VIEWPORTS = {"desktop": (1905, 945), "narrow": (760, 900)}
REPO = Path(__file__).resolve().parent.parent
OUT = REPO / "reports" / "figures" / "dashboard-cleanup"

# route -> the page panel the shell mounts; screenshots for the heavy pages.
ROUTES = (
    ("/", "overview-panel", True),
    ("/runs", "runs-panel", False),
    ("/progress", "progress-panel", True),
    ("/crop-verification", "crop-verification-panel", False),
    ("/annotation", "run-panel", True),
    ("/inference", "inference-panel", False),
    ("/classifier/results", "results-panel", True),
    ("/classifier/analysis", "analysis-panel", False),
    ("/export", "export-panel", False),
    ("/compute", "compute-panel", True),
    ("/logs", "logs-panel", True),
    ("/controls", "controls-panel", True),
)

_CANDIDATES = (
    os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH"),
    os.environ.get("CHROME_EXECUTABLE_PATH"),
    os.environ.get("CHROME_PATH"),
    r"D:\software\Installed\Util\chrlauncher\64\bin\chrome.exe",
    # The configured chrlauncher path is stale on this machine; the other
    # checks already fall back to this installed build.
    r"D:\software\Installed\Util\ungoogled-chromium_155.0.8059.79-1.1_windows_x64\chrome.exe",
)
CHROME = next((p for p in _CANDIDATES if p and Path(p).is_file()), None)


def fetch_status(url):
    try:
        with urllib.request.urlopen(url, timeout=10) as response:
            return response.status
    except Exception:
        return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", default="after")
    args = parser.parse_args()
    if not CHROME:
        raise SystemExit("no Chromium executable found")

    favicon_status = fetch_status(BASE + "/favicon.ico")
    svg_status = fetch_status(BASE + "/static/favicon.svg")
    assert favicon_status == 200, favicon_status
    assert svg_status == 200, svg_status

    out_dir = OUT / args.label
    out_dir.mkdir(parents=True, exist_ok=True)
    measurements = {"favicon_ico": favicon_status,
                    "favicon_svg": svg_status, "routes": []}

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=CHROME)
        try:
            for viewport, (width, height) in VIEWPORTS.items():
                context = browser.new_context(viewport={"width": width,
                                                        "height": height})
                context.add_init_script(
                    "localStorage.setItem('ls-theme', 'light');")
                for route, panel, shoot in ROUTES:
                    page = context.new_page()
                    page.set_default_timeout(60000)
                    page.set_default_navigation_timeout(60000)
                    errors, bad = [], []
                    page.on("console", lambda msg: errors.append(msg.text)
                            if msg.type == "error" else None)
                    page.on("pageerror", lambda exc: errors.append(str(exc)))
                    page.on("response", lambda response: bad.append(
                        (response.url, response.status))
                        if response.status >= 400 else None)
                    page.goto(BASE + route, wait_until="domcontentloaded")
                    page.wait_for_selector("#" + panel)
                    # The strip fills from an async fetch; the pages render
                    # their data after their own fetches settle.
                    page.wait_for_selector(
                        "#gpu-strip .gpu-strip-host, #gpu-strip .gpu-strip-empty")
                    page.wait_for_timeout(1500)
                    favicon_href = page.evaluate(
                        "() => { const l = document.querySelector('link[rel=\"icon\"]');"
                        " return l ? l.href : null; }")
                    assert favicon_href and favicon_href.endswith(
                        "/static/favicon.svg"), (route, favicon_href)
                    overflow = page.evaluate(
                        "() => [document.documentElement.scrollWidth,"
                        " document.documentElement.clientWidth]")
                    page_height = page.evaluate("() => document.documentElement.scrollHeight")
                    assert not errors, (route, viewport, errors)
                    assert not bad, (route, viewport, bad)
                    assert overflow[0] == overflow[1], (route, viewport, overflow)
                    measurements["routes"].append({
                        "route": route, "viewport": viewport,
                        "scrollWidth": overflow[0], "clientWidth": overflow[1],
                        "height": page_height, "console_errors": errors,
                        "bad_responses": bad, "favicon": favicon_href})
                    print(f"[{args.label}/{route}/{viewport}] overflow=False "
                          f"w={overflow[0]}/{overflow[1]} h={page_height} "
                          f"errors=0 bad=0")
                    if shoot:
                        name = route.strip("/").replace("/", "-") or "overview"
                        page.screenshot(path=str(
                            out_dir / f"{args.label}-{name}-{viewport}.png"),
                            full_page=True)
                    page.close()
                context.close()
        finally:
            browser.close()

    (out_dir / f"{args.label}-measurements.json").write_text(
        json.dumps(measurements, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {out_dir / (args.label + '-measurements.json')}")


if __name__ == "__main__":
    main()
