from pathlib import Path

from dashboard import config

STATIC = config.DASHBOARD_DIR / "static"


def test_required_panels_and_labels():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    for marker in ("id=\"kpis\"", "id=\"progress\"", "id=\"charts\"",
                   "id=\"logs\"", "id=\"control\"", "id=\"classifier\""):
        assert marker in html


def test_explicit_table_titles_and_baseline_label():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "Primary results - frozen production recipe" in js
    assert "Secondary results - labelled ablations" in js
    assert "current baseline" in js
    assert "in flight - not yet scored" in js
    assert "ResNet-50" in js
