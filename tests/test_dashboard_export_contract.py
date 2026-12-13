from dashboard import config, results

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
    assert "export-source" in JS and "export-format" in JS
    assert "confirm: true" in JS
    assert "sha256: preview.sha256" in JS
    # The first view is real: the server defaults are previewed on load.
    assert "previewExport();" in JS
    # A stale preview can never be written.
    assert "previewedKey !== keyOf(current())" in JS


def test_export_sources_match_the_server_allowlists():
    # Slice 7: the allowlists live on the server (dashboard/results.py) and the
    # page renders them; it does not duplicate them.
    assert [source["value"] for source in results.export_sources()] == [
        "classifier", "annotation", "infer", "logs"]
    assert [fmt["value"] for fmt in
            results.export_page([])["formats"]] == ["json", "csv", "md"]
    for value in ("classifier", "annotation", "infer", "logs", "json", "csv", "md"):
        assert '"%s"' % value not in JS, value


def test_verdicts_are_neutral_chips_and_failure_is_honest():
    # The outcome badge is the server's fixed tone vocabulary, never a colour
    # invented in the renderer.
    assert 'data-tone="${esc(row.tone)}"' in JS
    assert 'view.state === "error"' in JS and "view.message" in JS
    assert "--emerald" not in JS and "--rose" not in JS
    assert "future-panel" not in JS
    # The old placeholder text cannot come back.
    assert "No preview yet" not in JS and "No columns yet" not in JS


def test_export_page_has_one_write_button_and_one_destination():
    # The informed button in the preview is the only write path; the settings
    # column only previews.
    assert JS.count('id="export-write"') == 1
    assert 'id="export-run"' not in JS
    # The destination of this export is printed once, in the preview - not
    # again as the exports folder.
    assert "export-root" not in JS
    assert "Exports folder" not in JS
    assert JS.count("function destinationHtml(") == 1  # preview or written, never both
