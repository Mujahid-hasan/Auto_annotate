from dashboard import config

STATIC = config.DASHBOARD_DIR / "static"
HTML = (STATIC / "export.html").read_text(encoding="utf-8")
JS = (STATIC / "js" / "pages" / "export.js").read_text(encoding="utf-8")


def test_export_page_replaces_the_placeholder():
    assert 'id="export-panel"' in HTML
    assert "future-panel" not in HTML
    assert "js/pages/export.js" in HTML
    assert "js/shell.js" in HTML


def test_export_module_owns_preview_write_and_confirm():
    assert "/api/export/preview" in JS
    assert "/api/export" in JS
    assert '"source"' in JS and '"format"' in JS
    assert "confirm: true" in JS
    assert "sha256" in JS


def test_export_sources_match_the_server_allowlists():
    for source in ("classifier", "annotation", "infer", "logs"):
        assert '"%s"' % source in JS
    for fmt in ("json", "csv", "md"):
        assert '"%s"' % fmt in JS


def test_verdicts_are_neutral_chips_and_failure_is_honest():
    assert '"verdict", "✓"' in JS and '"verdict", "✕"' in JS
    assert "EXPORT FAILED" in JS
    assert '"down", "⊘"' in JS
    assert "--emerald" not in JS and "--rose" not in JS
    assert "future-panel" not in JS
