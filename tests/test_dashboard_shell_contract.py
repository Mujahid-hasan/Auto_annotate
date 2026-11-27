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


def test_sse_health_chip_tracks_the_stream_connection():
    # The status chip must reflect the SSE connection, not the arrival of any snapshot.
    assert "let sseState" in JS
    assert "es.onopen" in JS and "es.onerror" in JS
    assert "statusHtml(s, sseState)" in JS
    assert 'chip("SSE LIVE"' not in JS  # no unconditional live chip


def test_down_and_gpu_chips_carry_distinct_shape_cues():
    assert '"DOWN", "down", "⊘"' in JS
    gpu_js = JS.split("function gpuHtml", 1)[1].split("function renderStatus", 1)[0]
    assert "chip(`GPU" in gpu_js  # GPU chips go through the shape-aware chip builder


def test_gpu_tenancy_uses_the_neutral_locked_marker():
    gpu_js = JS.split("function gpuHtml", 1)[1].split("function renderStatus", 1)[0]
    assert 'ours ? "up"' not in gpu_js
    assert 'const state = "locked"' in gpu_js


def test_status_strip_does_not_invent_gpu_topology():
    # GPU tenancy chips come from the real /api/state gpu payload via gpuHtml.
    assert "GPU 0,5" not in JS
    assert "card.index" in JS


def test_in_flight_comes_from_the_runner_lock_not_a_task_state():
    # Backend task states are Ready/Absent/Unknown; "running" can never occur.
    assert 'task.state === "running"' not in JS
    assert 'lock.state === "held"' in JS
    assert "String(task && task.state" in JS  # render the backend's real word
    assert 'chip("IN-FLIGHT"' in JS  # driven by the lock, not fabricated per task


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


def test_vram_alloc_and_reserved_have_lengths_and_a_hatched_reference():
    analysis_js = (STATIC / "js" / "pages" / "analysis.js").read_text(encoding="utf-8")
    assert "vram-track" in analysis_js and "vram-alloc" in analysis_js
    assert "vram-reserved" in analysis_js
    assert "peak_allocated_MiB" in analysis_js
    assert "repeating-linear-gradient" in CSS  # hatched reserved reference


def test_classifier_settings_endpoint_is_allowlisted_and_read_only():
    response = TestClient(app).get("/api/settings/classifier")
    assert response.status_code == 200
    body = response.json()
    assert sorted(body["score_files"]) == sorted(config.SCORES_FILES)
    assert sorted(body["curve_files"]) == sorted(config.CURVE_FILES)
    assert body["metric_columns"] == ["AP_PR_AUC", "AP_delta_vs_baseline"]
    assert body["baseline_label"] == "current baseline"


def test_results_page_fetches_settings_and_renders_comparison_drawer():
    results_js = (STATIC / "js" / "pages" / "results.js").read_text(encoding="utf-8")
    assert '"/api/settings/classifier"' in results_js
    assert "settings-drawer" in results_js
    assert "metric-column" in results_js


def test_analysis_pr_chart_viewbox_tracks_its_container():
    analysis_js = (STATIC / "js" / "pages" / "analysis.js").read_text(encoding="utf-8")
    assert 'viewBox="0 0 300 60"' not in analysis_js
    assert "clientWidth" in analysis_js
    assert 'addEventListener("resize"' in analysis_js


def test_overview_names_the_violet_baseline_and_points_to_results():
    overview_js = (STATIC / "js" / "pages" / "overview.js").read_text(encoding="utf-8")
    assert "violet" in overview_js.lower()
    assert "/classifier/results" in overview_js
    assert "pinned baseline" in overview_js


def test_overview_state_comes_from_the_page_map_not_the_page_number():
    overview_js = (STATIC / "js" / "pages" / "overview.js").read_text(encoding="utf-8")
    assert 'p.n <= "05"' not in overview_js
    assert "p.state" in overview_js
    assert 'state: "READY"' in JS and 'state: "PLANNED"' in JS


def test_hover_changes_surface_neutrally_not_with_the_accent_hue():
    hover = CSS.split(".detail-table a:hover", 1)[1].split("\n", 1)[0]
    assert "var(--accent)" not in hover
    assert "var(--raised)" in hover  # neutral surface change


def test_shell_css_has_structural_rules():
    for selector in (".shell", ".rail", ".kpi-band", ".pulse-band",
                     ".detail-table", ".legend", ".settings-results",
                     "prefers-reduced-motion", "max-width: 900px"):
        assert selector in CSS


def test_mount_applies_shell_class_to_the_grid_root():
    # shell.css activates its two-column grid only on `.shell`. mount() must add
    # that class to #shell before filling it, or the sticky .rail overlays the
    # .canvas and intercepts real pointer events (e.g. Playwright tab clicks).
    mount_js = JS.split("function mount()", 1)[1].split("function renderStatus", 1)[0]
    root = 'document.getElementById("shell")'
    assert root in mount_js
    assert 'classList.add("shell")' in mount_js
    # the class goes on #shell itself, before its innerHTML is replaced
    assert mount_js.index(root) < mount_js.index('classList.add("shell")') < mount_js.index("innerHTML")


def test_only_the_shell_owns_main_page_and_panels_are_relocated_into_canvas():
    assert JS.count('<main id="page">') == 1
    assert 'getElementById("page-panels")' in JS
    for name in ("index.html", "progress.html", "crop-verification.html",
                 "annotation.html", "inference.html", "logs.html", "export.html",
                 "controls.html", "classifier/results.html", "classifier/analysis.html"):
        text = (STATIC / name).read_text(encoding="utf-8")
        assert 'id="page-panels"' in text
        assert '<main id="page">' not in text


def test_all_ten_page_files_exist_and_are_html():
    pages = ["index.html", "progress.html", "crop-verification.html",
             "annotation.html", "inference.html", "logs.html", "export.html",
             "controls.html", "classifier/results.html", "classifier/analysis.html"]
    for name in pages:
        text = (STATIC / name).read_text(encoding="utf-8")
        assert "<!doctype html>" in text.lower()
        assert 'id="shell"' in text and 'id="page-panels"' in text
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
    assert 'id="page-panels"' in response.text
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
