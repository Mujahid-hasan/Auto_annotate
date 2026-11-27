"""Manual Playwright check for the Phase 2 dashboard. The app must already be on 8123.

Because /api/stream is an endless SSE connection, wait_until='networkidle' never
settles. Wait for a rendered selector instead.

This check is strictly read-only: it visits every route in both themes and
asserts on rendered content. It never clicks an action button or appends an
audit event.
"""

import json
import os
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

_env_chrome = os.environ.get("CHROME_EXECUTABLE_PATH")
CHROME = (_env_chrome if _env_chrome and Path(_env_chrome).is_file()
          else r"D:\software\Installed\Util\ungoogled-chromium_155.0.8059.79-1.1_windows_x64\chrome.exe")
BASE = "http://127.0.0.1:8123"

ROUTES = [
    ("/", "overview-panel", "NO"),
    ("/progress", "progress-panel", "latency p50"),
    ("/crop-verification", "crop-verification-panel", "agreement rate"),
    ("/annotation", "future-panel", "planned for a later"),
    ("/inference", "future-panel", "planned for a later"),
    ("/classifier/results", "results-panel", "PRIMARY"),
    ("/classifier/analysis", "analysis-panel", "PR CURVES"),
    ("/export", "future-panel", "planned for a later"),
    ("/logs", "logs-panel", "RUN HISTORY"),
    ("/controls", "future-panel", "planned for a later"),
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


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=CHROME)
        try:
            for theme in ("light", "dark"):
                context = browser.new_context(viewport={"width": 1440, "height": 900})
                context.add_init_script(
                    "localStorage.setItem('ls-theme', '%s');" % theme)
                page = context.new_page()
                # The browser asks for /favicon.ico on its own; the dashboard has
                # no favicon. Swallow only that browser-generated request.
                page.route("**/favicon.ico", lambda route: route.fulfill(status=204))
                for route, selector, text in ROUTES:
                    page.goto(BASE + route, wait_until="domcontentloaded")
                    page.wait_for_selector("#" + selector)
                    # Deviation from the plan: wait for the page module's async render rather
                    # than asserting on the static skeleton, compare case-insensitively
                    # because CSS uppercases KPI labels, and accept the honest unavailable
                    # placeholder when no classifier scores exist (spec §5.3).
                    expected = (("PRIMARY", "results not yet available")
                                if route == "/classifier/results" else (text,))
                    page.wait_for_function(
                        """([sel, words]) => {
                            const el = document.querySelector('#' + sel);
                            if (!el) return false;
                            const shown = (el.innerText || '').toLowerCase();
                            return words.some(w => shown.includes(w.toLowerCase()));
                        }""",
                        arg=[selector, list(expected)],
                        timeout=15000,
                    )
                    shown = page.inner_text("#" + selector).lower()
                    assert any(word.lower() in shown for word in expected)
                    assert page.locator(".rail .nav-row").count() == 10
                    assert page.locator(".legend .chip").count() == 7
                    assert page.evaluate(
                        "(sel) => !!document.querySelector(sel).closest('.canvas')",
                        "#" + selector), "%s panel is outside the shell canvas" % route
                    assert page.evaluate("document.documentElement.dataset.theme") == theme
                context.close()
            print("browser check OK: 10 routes x 2 themes")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
