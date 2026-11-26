"""Manual Playwright check for the Phase 2 dashboard. The app must already be on 8123.

Because /api/stream is an endless SSE connection, wait_until='networkidle' never
settles. Wait for a rendered selector instead.

Previews append benign `preview` audit rows by design; the check only previews
and cancels, so it writes no `execute` records.
"""

import json
import os
import re
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

_env_chrome = os.environ.get("CHROME_EXECUTABLE_PATH")
CHROME = (_env_chrome if _env_chrome and Path(_env_chrome).is_file()
          else r"D:\software\Installed\Util\ungoogled-chromium_155.0.8059.79-1.1_windows_x64\chrome.exe")
URL = "http://127.0.0.1:8123"


def gpu_rows():
    """The authoritative GPU rows, read before the browser renders anything."""
    with urllib.request.urlopen(URL + "/api/state", timeout=5) as response:
        state = json.load(response)
    return (state.get("gpu") or {}).get("gpus") or []


def classifier_payload():
    """The authoritative classifier payload, read before the browser renders."""
    with urllib.request.urlopen(URL + "/api/classifier", timeout=5) as response:
        return json.load(response)


def main():
    rows = gpu_rows()
    classifier = classifier_payload()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=CHROME)
        try:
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
            if rows:
                assert page.locator("#gpus .gpu-tile").count() == len(rows)
            else:
                # No snapshot yet: the age paragraph must be present, not just any text.
                assert "GPU snapshot" in page.locator("#gpus .muted").inner_text()
            assert "ETA" in page.locator("#progress").inner_text()
            assert "Wilson" in page.locator("#charts").inner_text()

            page.locator('#control button[data-action="release_gpu"]').click()
            page.wait_for_selector("#confirm-modal:not([hidden])")
            # The 64-hex preview_sha256 digest is rendered into #preview-box,
            # not #confirm-detail, so assert on the digest value there.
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
            if classifier.get("progress") is not None:
                # An in-flight engine must stay visible even when results.json is absent.
                assert "IN-FLIGHT ENGINE" in cl
                assert "in-flight - not a scored result" in cl
            if "results not yet available" not in cl:
                assert "PRIMARY" in cl and "SECONDARY" in cl
                assert "for this grouped split" in cl
                # A.3 always renders this heading; lowercase "in-flight" needs progress.json.
                assert "In flight" in cl
                for title in ("PR CURVES", "CONFUSION MATRICES", "LATENCY",
                              "PEAK VRAM"):
                    assert title in cl, f"missing classifier chart title: {title}"
            else:
                # A.4: the availability placeholder is the accepted alternative,
                # but it must still render positively rather than be skipped.
                assert "Model comparison" in cl
                assert "results not yet available" in cl

            page.set_viewport_size({"width": 390, "height": 844})
            page.wait_for_timeout(300)
            overflow = page.evaluate(
                "document.documentElement.scrollWidth - document.documentElement.clientWidth")
            assert overflow <= 1, f"horizontal overflow: {overflow}px"
            shot = Path(os.environ.get("TEMP", ".")) / "dashboard_phase2_check.png"
            page.screenshot(path=str(shot), full_page=True)
            assert not errors, errors
            print(f"browser check OK; screenshot: {shot}")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
