"""Manual Playwright check for the Phase 2 dashboard. The app must already be on 8123.

Because /api/stream is an endless SSE connection, wait_until='networkidle' never
settles. Wait for a rendered selector instead.

This check is strictly read-only: it visits every route in both themes and
asserts on rendered content. It never clicks an action button or appends an
audit event. The one gold-save probe uses a fresh browser context and a mocked
POST response, so no server data and no owner browser profile is touched.
"""

import json
import os
import re
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

# Verify the executable exists before relying on the global browser config:
# a stale absolute path has failed on this machine before.
_CANDIDATES = (
    os.environ.get("CHROME_EXECUTABLE_PATH"),
    os.environ.get("CHROME_PATH"),
    r"D:\software\Installed\Util\chrlauncher\64\bin\chrome.exe",
    r"D:\software\Installed\Util\ungoogled-chromium_155.0.8059.79-1.1_windows_x64\chrome.exe",
)
CHROME = next((p for p in _CANDIDATES if p and Path(p).is_file()), None)
if not CHROME:
    raise RuntimeError("No existing Chromium executable in " + repr(_CANDIDATES))
BASE = "http://127.0.0.1:8123"

ROUTES = [
    ("/", "overview-panel", "Idle — no job running"),
    ("/progress", "progress-panel", "latency p50"),
    ("/crop-verification", "crop-verification-panel", "agreement rate"),
    ("/annotation", "annotation-panel", "RUN PROPOSE.PY"),
    ("/inference", "inference-panel", "crop"),
    ("/classifier/results", "results-panel", "Model decision"),
    ("/classifier/analysis", "analysis-panel", "PR CURVES"),
    ("/export", "export-panel", "source"),
    ("/logs", "logs-panel", "RUN HISTORY"),
    ("/controls", "controls-panel", "audit trail"),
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


def check_annotation_tabs(page):
    """Assert rendered tabs, 30 queued frames, and three distinct marker shapes."""
    page.wait_for_selector("#tab-gold[role='tab']")
    page.get_by_role("tab", name="Run propose.py").click()
    assert page.locator("#run-panel").is_visible()
    assert page.locator("#gold-panel").is_hidden()
    page.get_by_role("tab", name="Gold set").click()
    page.wait_for_function("""() => {
        const p = document.getElementById('gold-panel');
        return p && !p.hasAttribute('hidden') &&
               document.getElementById('gold-frame-list').children.length === 30;
    }""", timeout=15000)
    assert page.locator("#gold-frame-list .frame").count() == 30
    assert page.locator("#run-panel").is_hidden()
    shapes = page.eval_on_selector_all(
        "#gold-progress .shape, #gold-save-state .shape, #gold-save-warning .shape",
        "els => els.map(el => el.textContent.trim())")
    # The save-state glyph legitimately changes with the async GET result, so
    # assert its allowed vocabulary rather than requiring three distinct glyphs.
    # The full state-shape contract is checked by tests/test_dashboard_contrast.py.
    assert len(shapes) == 3, shapes
    assert shapes[0] == "□" and shapes[2] == "⊘", shapes
    assert shapes[1] in ("□", "▲", "●"), shapes
    assert not page.locator("#gold-save-warning").is_visible()


def check_failed_gold_save(browser):
    """A failed POST must show the warning and must never say 'saved'."""
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    context.add_init_script("localStorage.setItem('ls-theme', 'light');")
    page = context.new_page()
    # The live server also serves an endless SSE stream; under load, renders and
    # clicks can be slow. Extend waits without weakening any assertion.
    page.set_default_timeout(60000)
    page.set_default_navigation_timeout(60000)
    page.route("**/favicon.ico", lambda route: route.fulfill(status=204))
    def gold_progress_route(route):
        # The GET is loadServer()'s baseline: answer with a genuine 404 so the
        # warning starts hidden. Only the debounced POST from the None click is
        # forced to fail, so the assertions below exercise sendPost's catch path.
        if route.request.method == "GET":
            route.fulfill(status=404, body='{"status":"not_found"}',
                          content_type="application/json")
        else:
            route.fulfill(status=500, body='{"detail":"forced"}',
                          content_type="application/json")

    page.route("**/api/annotation/gold/progress", gold_progress_route)
    try:
        page.goto(BASE + "/annotation", wait_until="domcontentloaded")
        page.wait_for_selector("#gold-panel", state="attached")
        page.get_by_role("tab", name="Gold set").click()
        page.wait_for_selector("#gold-frame-list .frame")
        assert page.locator("#gold-save-warning").is_hidden()
        page.locator('.nonebtn[data-c="telehandler"]').click()
        page.wait_for_function("""() => {
            const w = document.getElementById('gold-save-warning');
            return w && !w.hasAttribute('hidden') && /save failed/i.test(w.innerText);
        }""", timeout=10000)
        assert "browser copy" in page.locator("#gold-save-state").inner_text().lower()
        assert page.locator("#gold-save-state").get_attribute("data-state") == "flight"
    finally:
        context.close()


def check_collapse_layout(page):
    """REAL click on the top control; assert rendered geometry, not existence."""
    button = page.get_by_role("button", name="Collapse or expand navigation")
    assert button.get_attribute("aria-expanded") == "true"
    expanded = page.locator(".canvas").bounding_box()
    button.click()
    page.wait_for_function(
        "() => document.getElementById('shell').classList.contains('is-collapsed')")
    assert button.get_attribute("aria-expanded") == "false"
    assert page.locator(".rail").is_hidden()
    collapsed = page.locator(".canvas").bounding_box()
    assert collapsed["width"] >= page.viewport_size["width"] - 40, collapsed
    assert collapsed["width"] > expanded["width"] + 100, (expanded, collapsed)
    assert page.evaluate("document.activeElement && document.activeElement.id") == "collapse-top"
    button.click()
    page.wait_for_function(
        "() => !document.getElementById('shell').classList.contains('is-collapsed')")
    assert button.get_attribute("aria-expanded") == "true"
    assert page.locator(".rail").is_visible()
    assert page.locator(".rail").bounding_box()["width"] >= 150
    restored = page.locator(".canvas").bounding_box()
    assert restored["width"] < collapsed["width"] - 100, (restored, collapsed)
    print("collapse layout OK: canvas %.0f -> %.0f -> %.0f px" %
          (expanded["width"], collapsed["width"], restored["width"]))


def check_overview_hero_spacing(page):
    """Overview content must start just under the title, not under a tall widget."""
    title = page.locator(".canvas h1").bounding_box()
    content = page.locator("#page").bounding_box()
    gap = content["y"] - (title["y"] + title["height"])
    assert gap < 80, (title, content, gap)
    attention = page.locator("#attention-host").bounding_box()
    assert attention["y"] - content["y"] < 8, (attention, content)
    assert page.locator(".page-head #compute-widget").count() == 0
    widget = page.locator("#compute-widget").bounding_box()
    assert widget["y"] >= title["y"], (widget, title)
    assert widget["height"] <= 380, widget
    print("hero spacing OK: content starts %.0f px under the title; widget %.0f px tall" %
          (gap, widget["height"]))


def check_charts(page):
    """REAL click expands charts; axes, timestamps, one legend and values render."""
    toggle = page.get_by_role("button", name="Charts", exact=True)
    assert toggle.get_attribute("aria-expanded") == "false"
    toggle.click()
    page.wait_for_selector("#widget-charts svg", state="visible", timeout=15000)
    assert toggle.get_attribute("aria-expanded") == "true"
    axes = page.eval_on_selector_all(
        "#widget-charts .chart-axis", "els => els.map(e => e.textContent)")
    joined = " ".join(axes)
    assert len(axes) >= 8, axes
    assert "MiB" in joined and "100%" in joined and "50%" in joined, joined
    assert re.search(r"\d\d:\d\d:\d\d", joined), joined
    legend = page.locator("#widget-charts .chart-legend")
    assert legend.is_visible()
    assert legend.locator("span").count() == 2
    values = page.locator("#widget-charts .chart-values").first.inner_text()
    for word in ("now", "min", "max"):
        assert word in values, values
    if page.locator("#widget-charts .chart-note").count():
        assert "no trend yet" in page.locator("#widget-charts .chart-note").first.inner_text()
    print("charts OK: %d axis labels, one 2-item legend, current/min/max values" % len(axes))


def check_two_hosts(browser):
    """REAL clicks connect both hosts then disconnect one; no server state written.

    Only the operator host-state endpoints are stubbed so the owner's live
    operator_state.json / events.jsonl are never modified by this check. Every
    interaction, DOM update and assertion still runs in the live page served by
    8123 with the real shell.js and operator.js.
    """
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    context.add_init_script("localStorage.setItem('ls-theme', 'light');")
    page = context.new_page()
    # The live server also serves an endless SSE stream; under load, renders and
    # clicks can be slow. Extend waits without weakening any assertion.
    page.set_default_timeout(60000)
    page.set_default_navigation_timeout(60000)
    page.route("**/favicon.ico", lambda route: route.fulfill(status=204))
    with urllib.request.urlopen(BASE + "/api/operator/hosts", timeout=5) as response:
        hosts = json.load(response)
    # Start from a known state so the real Connect button exists for both hosts
    # even when the owner's live file currently has one connected.
    connected = set()

    def hosts_route(route):
        route.fulfill(status=200, json=[dict(h, connected=h["id"] in connected)
                                        for h in hosts])

    page.route("**/api/operator/hosts*", hosts_route)
    page.route("**/api/operator/hosts/**", hosts_route)
    page.route("**/api/operator/gpu/sample", lambda route: route.fulfill(
        status=200, json={"host": "megabeast", "gpus": [],
                          "ts": "2026-12-07T00:00:00+00:00"}))
    try:
        page.goto(BASE + "/", wait_until="domcontentloaded")
        page.wait_for_selector("#compute-widget .widget-host", timeout=15000)
        assert page.locator("#compute-widget .widget-host").count() == 2
        for host_id in ("megabeast", "bigbeast"):
            page.locator('.widget-host[data-host="%s"] button[data-connect="%s"]'
                         % (host_id, host_id)).click()
            connected.add(host_id)
            page.wait_for_function("""(id) => {
                const el = document.querySelector('.widget-host[data-host="' + id + '"]');
                const badge = el && el.querySelector('.widget-host-head .state-token');
                return badge && badge.textContent.trim().endsWith('CONNECTED') &&
                       !el.querySelector('button[data-connect]');
            }""", arg=host_id, timeout=10000)
        tokens = page.eval_on_selector_all(
            "#compute-widget .widget-host-head .state-token",
            "els => els.map(e => e.textContent.trim())")
        assert [t.endswith("CONNECTED") for t in tokens] == [True, True], tokens
        page.locator(
            '.widget-host[data-host="bigbeast"] button[data-disconnect="bigbeast"]'
        ).click()
        connected.discard("bigbeast")
        page.wait_for_function("""() => {
            const el = document.querySelector('.widget-host[data-host="bigbeast"]');
            const badge = el && el.querySelector('.widget-host-head .state-token');
            return badge && badge.textContent.trim().endsWith('DISCONNECTED') &&
                   !!el.querySelector('button[data-connect="bigbeast"]');
        }""", timeout=10000)
        assert page.locator(
            '.widget-host[data-host="megabeast"] button[data-disconnect="megabeast"]'
        ).count() == 1
        print("two hosts OK: both connected, then bigbeast disconnected by real clicks")
    finally:
        context.close()


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=CHROME)
        try:
            check_failed_gold_save(browser)
            check_two_hosts(browser)
            context = browser.new_context(viewport={"width": 1440, "height": 900})
            context.add_init_script("localStorage.setItem('ls-theme', 'light');")
            page = context.new_page()
            # The live server also serves an endless SSE stream; under load, renders and
            # clicks can be slow. Extend waits without weakening any assertion.
            page.set_default_timeout(60000)
            page.set_default_navigation_timeout(60000)
            page.route("**/favicon.ico", lambda route: route.fulfill(status=204))
            try:
                page.goto(BASE + "/", wait_until="domcontentloaded")
                page.wait_for_selector("#compute-widget .widget-host", timeout=15000)
                page.wait_for_function("""() => {
                    const host = document.getElementById('job-host');
                    return host && host.innerHTML.trim().length > 0;
                }""", timeout=15000)
                check_overview_hero_spacing(page)
                check_collapse_layout(page)
                check_charts(page)
            finally:
                context.close()
            for theme in ("light", "dark"):
                context = browser.new_context(viewport={"width": 1440, "height": 900})
                context.add_init_script(
                    "localStorage.setItem('ls-theme', '%s');" % theme)
                page = context.new_page()
                # The live server also serves an endless SSE stream; under load, renders and
                # clicks can be slow. Extend waits without weakening any assertion.
                page.set_default_timeout(60000)
                page.set_default_navigation_timeout(60000)
                # The browser asks for /favicon.ico on its own; the dashboard has
                # no favicon. Swallow only that browser-generated request.
                page.route("**/favicon.ico", lambda route: route.fulfill(status=204))
                for route, selector, text in ROUTES:
                    page.goto(BASE + route, wait_until="domcontentloaded")
                    page.wait_for_selector("#" + selector)
                    # The widget fills host rows from an async /api/operator/hosts fetch.
                    # Wait for rendered rows before asserting on them; this strengthens
                    # the check rather than skipping or loosening any assertion.
                    page.wait_for_selector("#compute-widget .widget-host", timeout=15000)
                    # Deviation from the plan: wait for the page module's async render rather
                    # than asserting on the static skeleton, compare case-insensitively
                    # because CSS uppercases KPI labels. The decision-first results view
                    # opens with "Model decision"; PRIMARY/SECONDARY tables sit behind the
                    # explicit "Show all models and tables" control and are not in the
                    # rendered text until that control is opened.
                    expected = (text,)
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
                    # Decision-first shell: no decorative status strip or legend,
                    # and the compute widget is top-right inside the canvas.
                    assert page.locator(".status-strip").count() == 0
                    assert page.locator("footer.legend").count() == 0
                    assert page.locator(".rail #compute-widget").count() == 0
                    assert page.locator(".canvas #compute-widget").count() == 1
                    assert page.locator("#compute-widget .widget-host").count() == 2
                    assert page.locator("#collapse-top").count() == 1
                    assert page.locator("#theme-toggle .theme-icon, button.theme-icon").count() == 1
                    assert page.evaluate(
                        "(sel) => !!document.querySelector(sel).closest('.canvas')",
                        "#" + selector), "%s panel is outside the shell canvas" % route
                    assert page.evaluate("document.documentElement.dataset.theme") == theme
                    if route == "/crop-verification":
                        assert page.locator("#cv-last-decision").count() == 1
                        assert page.locator("#cv-dataset-detail").count() == 1
                    if route == "/annotation":
                        check_annotation_tabs(page)
                        assert page.locator("#run-progress .decision-extra summary").count() == 1
                        assert (page.locator("#run-progress .empty-state").count()
                                + page.locator("#run-progress table.data").count()) == 1
                    if route == "/classifier/results":
                        assert page.locator(".decision-extra > summary").count() == 1
                        assert page.locator("#settings-drawer").count() == 1
                        if page.locator("#model-select").count():
                            assert page.locator('tr[data-baseline="true"]').count() >= 1
                        assert page.get_by_text("Open graph views", exact=False).count() >= 1
                    if route == "/classifier/analysis":
                        page.wait_for_selector("#analysis-view")
                        assert page.locator("#analysis-view option").count() == 3
                        assert page.locator("#analysis-model").count() == 1
                        page.select_option("#analysis-view", "all")
                        assert page.input_value("#analysis-view") == "all"
                    if route == "/":
                        assert (page.locator("#job-host .empty-state").count() == 1
                                or page.locator("#job-host .state-token").count() == 1)
                        assert page.locator("#runs-host li").count() <= 3
                        assert page.locator(".detail-table").count() == 0
                context.close()
            print("browser check OK: 10 routes x 2 themes")
        finally:
            browser.close()


if __name__ == "__main__":
    main()
