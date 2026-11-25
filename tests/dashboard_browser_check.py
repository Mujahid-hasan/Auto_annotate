"""Manual Playwright check for the Phase 2 dashboard. The app must already be on 8123.

Because /api/stream is an endless SSE connection, wait_until='networkidle' never
settles. Wait for a rendered selector instead.
"""

import os
import re
from pathlib import Path

from playwright.sync_api import sync_playwright

CHROME = (os.environ.get("CHROME_EXECUTABLE_PATH") or
          r"D:\software\Installed\Util\ungoogled-chromium_155.0.8059.79-1.1_windows_x64\chrome.exe")
URL = "http://127.0.0.1:8123"


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=CHROME)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        errors = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        # The browser asks for /favicon.ico on its own; the dashboard has no favicon.
        # Swallow only that browser-generated request so 'no console errors' stays a
        # meaningful signal for real app failures.
        page.route("**/favicon.ico", lambda route: route.fulfill(status=204))
        page.goto(URL, wait_until="domcontentloaded")
        page.wait_for_selector("#statusbar .pill", timeout=15000)
        page.wait_for_selector("#progress .metric", timeout=15000)
        page.wait_for_selector("#charts svg", timeout=15000)
        page.wait_for_selector("#logs table", timeout=15000)
        page.wait_for_selector("#control button", timeout=15000)
        assert page.locator("#gpus .gpu-tile, #gpus .muted").count() > 0
        assert "ETA" in page.locator("#progress").inner_text()
        assert "Wilson" in page.locator("#charts").inner_text()

        page.locator('#control button[data-action="release_gpu"]').click()
        page.wait_for_selector("#confirm-modal:not([hidden])")
        # The modal renders the *value* of preview_sha256 (a 64-char hex digest),
        # not the literal key name, so assert on the digest itself.
        assert re.search(r"[0-9a-f]{64}", page.locator("#preview-box").inner_text())
        page.locator('#confirm-modal button[data-act="cancel"]').click()
        assert page.locator("#confirm-modal").get_attribute("hidden") is not None

        page.select_option("#class-select", "telehandler")
        page.select_option("#gate-select", "07-verdict")
        page.locator('#control button[data-action="open_gate"]').click()
        page.wait_for_selector("#confirm-modal:not([hidden])")
        assert "answers.txt" in page.locator("#confirm-detail").inner_text()
        page.locator('#confirm-modal button[data-act="cancel"]').click()

        cl = page.locator("#classifier").inner_text()
        if "results not yet available" not in cl:
            assert "PRIMARY" in cl and "SECONDARY" in cl
            assert "for this grouped split" in cl and "in-flight" in cl

        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(300)
        overflow = page.evaluate(
            "document.documentElement.scrollWidth - document.documentElement.clientWidth")
        assert overflow <= 1, f"horizontal overflow: {overflow}px"
        shot = Path(os.environ.get("TEMP", ".")) / "dashboard_phase2_check.png"
        page.screenshot(path=str(shot), full_page=True)
        print(f"browser check OK; screenshot: {shot}")
        assert not errors, errors
        browser.close()


if __name__ == "__main__":
    main()
