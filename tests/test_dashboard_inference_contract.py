from dashboard import config

STATIC = config.DASHBOARD_DIR / "static"
HTML = (STATIC / "inference.html").read_text(encoding="utf-8")
JS = (STATIC / "js" / "pages" / "inference.js").read_text(encoding="utf-8")


def test_inference_page_replaces_the_placeholder():
    assert 'id="inference-panel"' in HTML
    assert "future-panel" not in HTML
    assert "js/pages/inference.js" in HTML
    assert "js/shell.js" in HTML


def test_inference_module_owns_two_tabs_and_both_endpoints():
    assert "/api/infer/crop" in JS
    assert "/api/infer/full" in JS
    assert 'id="tab-crop"' in JS and 'id="tab-full"' in JS
    assert "confirm: true" in JS


def test_verdicts_are_neutral_chips_and_failure_is_honest():
    assert '"verdict", "✓"' in JS and '"verdict", "✕"' in JS
    assert "not_measured" in JS
    assert "INFER FAILED" in JS
    assert "--emerald" not in JS and "--rose" not in JS
