# tests/test_dashboard_shell_contract.py
import pytest
from fastapi.testclient import TestClient

from dashboard import config
from dashboard.app import PAGE_FILES, app

STATIC = config.DASHBOARD_DIR / "static"
JS = (STATIC / "js" / "shell.js").read_text(encoding="utf-8")
CSS = (STATIC / "css" / "shell.css").read_text(encoding="utf-8")


def test_one_owned_stream_and_snapshot_pubsub():
    assert JS.count('new EventSource("/api/stream")') == 1
    assert "function onSnapshot" in JS
    assert "Dash.onSnapshot" in JS


def test_nav_has_ten_grouped_rows_and_legend_states():
    for n in ("01", "02", "03", "04", "05", "06", "07", "08", "09", "10"):
        assert f'n: "{n}"' in JS
    for group in ("Monitor", "Workflows", "Results", "System"):
        assert f'["{group}"' in JS
    for word in ("UP", "IN-FLIGHT", "DOWN", "LIVE", "LOCKED", "BASELINE",
                 "GOOD / BAD"):
        assert f'"{word}"' in JS


def test_theme_toggle_writes_only_data_theme_and_localstorage():
    assert "dataset.theme" in JS
    assert "localStorage.setItem" in JS
    assert "fetch(" not in JS.split("function initTheme", 1)[1].split("function mount", 1)[0]


def test_shell_css_has_structural_rules():
    for selector in (".shell", ".rail", ".kpi-band", ".pulse-band",
                     ".detail-table", ".legend", ".settings-results",
                     "prefers-reduced-motion", "max-width: 900px"):
        assert selector in CSS


def test_all_ten_page_files_exist_and_are_html():
    pages = ["index.html", "progress.html", "crop-verification.html",
             "annotation.html", "inference.html", "logs.html", "export.html",
             "controls.html", "classifier/results.html", "classifier/analysis.html"]
    for name in pages:
        text = (STATIC / name).read_text(encoding="utf-8")
        assert "<!doctype html>" in text.lower()
        assert 'id="shell"' in text and 'id="page"' in text
        assert "css/tokens.css" in text and "css/shell.css" in text
        if name != "index.html":
            assert 'data-page="' in text


def test_each_page_loads_shell_then_its_own_module():
    for name, module in (("progress.html", "progress.js"),
                         ("logs.html", "logs.js"),
                         ("classifier/results.html", "results.js"),
                         ("classifier/analysis.html", "analysis.js")):
        text = (STATIC / name).read_text(encoding="utf-8")
        assert "js/shell.js" in text and module in text


@pytest.mark.parametrize("route, filename", sorted(PAGE_FILES.items()))
def test_page_routes_serve_their_own_html(route, filename):
    response = TestClient(app).get(route)
    assert response.status_code == 200
    assert "<!doctype html>" in response.text.lower()
    assert 'id="shell"' in response.text
    assert 'id="page"' in response.text
    assert "<title>" in response.text


@pytest.mark.parametrize("override", ["../app.py", r"C:\Windows\win.ini", "static/app.js"])
def test_page_routes_refuse_client_filename_override(override):
    response = TestClient(app).get("/progress", params={"filename": override})
    assert response.status_code == 200
    assert "<!doctype html>" in response.text.lower()
    assert 'id="shell"' in response.text
    assert "def snapshot" not in response.text
    assert "[extensions]" not in response.text


def test_progress_page_owns_only_progress_endpoints():
    js = (STATIC / "js" / "pages" / "progress.js").read_text(encoding="utf-8")
    for path in ("/api/progress", "/api/metrics", "/api/curve", "/api/charts"):
        assert f'"{path}"' in js
    assert "/api/logs" not in js and "/api/classifier" not in js
    assert "Wilson 95%" in js and "chart-axis" in js


def test_logs_page_filters_and_owns_its_endpoints():
    js = (STATIC / "js" / "pages" / "logs.js").read_text(encoding="utf-8")
    assert '"/api/logs"' in js and '"/api/events"' in js
    assert "log-filter" in js and "log-severity" in js
    assert "RUN HISTORY" in js and "sha256" in js
    assert '"/api/classifier"' not in js
