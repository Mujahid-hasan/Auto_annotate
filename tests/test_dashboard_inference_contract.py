"""Inference page contract (slice 6): the form renders the server view.

Equivalent-or-stronger replacement of the pre-slice-6 contract: the page still
owns both inference endpoints and both tabs, but it no longer formats verdicts
or prints placeholder enums - dashboard/forms.py builds every word.
"""

from dashboard import config

STATIC = config.DASHBOARD_DIR / "static"
HTML = (STATIC / "inference.html").read_text(encoding="utf-8")
JS = (STATIC / "js" / "pages" / "inference.js").read_text(encoding="utf-8")
UI = (STATIC / "js" / "form_ui.js").read_text(encoding="utf-8")


def test_inference_page_replaces_the_placeholder():
    assert 'id="inference-panel"' in HTML
    assert "future-panel" not in HTML
    assert "js/pages/inference.js" in HTML
    assert "js/shell.js" in HTML
    # The shared renderer comes before the page module.
    assert HTML.index("js/form_ui.js") < HTML.index("js/pages/inference.js")


def test_inference_module_owns_two_tabs_and_both_endpoints():
    assert "/api/infer/crop" in JS
    assert "/api/infer/full" in JS
    assert 'id="tab-crop"' in JS and 'id="tab-full"' in JS
    assert "confirm: true" in JS
    # The preview is a dry run: same endpoint family, no model call.
    assert '"/preview"' in JS or "+ \"/preview\"" in JS


def test_verdicts_are_words_with_server_tones_not_placeholder_enums():
    # The old contract pinned hardcoded verdict chips; the new page prints the
    # server's cells and never names an enum itself.
    assert "not_measured" not in JS
    assert '"null"' not in JS
    assert "INFER FAILED" not in JS
    assert "--emerald" not in JS and "--rose" not in JS
    # A failed request is explained, not decorated: the reason and the teaching
    # empty state come from the server view.
    assert "view.reason" in UI or "view.reason" in JS
    assert "teaching-empty" in UI
    assert "cell.tone" in UI


def test_inference_history_is_clickable_and_server_built():
    assert "renderHistory" in JS
    assert ", true)" in JS  # expandable history rows
    assert "history-toggle" in UI
    assert '"/api/events"' not in JS  # history moved to /api/forms/inference
