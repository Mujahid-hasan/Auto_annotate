# tests/test_dashboard_shell_contract.py — approved decision-first shell contract.
import pytest
from fastapi.testclient import TestClient

from dashboard import config, routes
from dashboard.app import app
from dashboard.routes import PAGE_FILES

STATIC = config.DASHBOARD_DIR / "static"
JS = (STATIC / "js" / "shell.js").read_text(encoding="utf-8")
# The shell stylesheet was split by page in slice S0; the contract reads them
# all in load order, shell first.
CSS = "\n".join((STATIC / "css" / name).read_text(encoding="utf-8")
                for name in ("shell.css", "overview.css", "runs.css", "progress.css",
                             "compute.css", "logs.css", "controls.css", "forms.css",
                             "classifier.css", "export.css"))
OPERATOR_JS = (STATIC / "js" / "operator.js").read_text(encoding="utf-8")
COMPUTE_JS = (STATIC / "js" / "pages" / "compute.js").read_text(encoding="utf-8")
COMPUTE_PY = (config.DASHBOARD_DIR / "compute.py").read_text(encoding="utf-8")
OVERVIEW_JS = (STATIC / "js" / "pages" / "overview.js").read_text(encoding="utf-8")
RUNS_JS = (STATIC / "js" / "pages" / "runs.js").read_text(encoding="utf-8")
RUNS_PY = (config.DASHBOARD_DIR / "runs.py").read_text(encoding="utf-8")


def test_one_owned_stream_and_snapshot_pubsub():
    assert JS.count('new EventSource("/api/stream")') == 1
    assert "function onSnapshot" in JS
    assert "Dash.onSnapshot" in JS


def test_sse_health_tracks_the_stream_connection_without_status_chips():
    assert "let sseState" in JS
    assert "es.onopen" in JS and "es.onerror" in JS
    assert "Operator.onUpdate(s, sseState)" in JS
    assert "statusHtml" not in JS
    assert "status-strip" not in JS


def test_shell_has_no_decorative_chips_or_legend():
    for marker in ("LEGEND", "gpuHtml", "page-chips", "footer", "READY",
                   "PLANNED", "IN-FLIGHT", "BASELINE"):
        assert marker not in JS
    assert 'class="legend"' not in JS


def test_nav_is_rendered_from_the_manifest_not_hardcoded():
    # One source of truth: the shell has no page list of its own; it renders
    # what /api/nav returns, in that order.
    assert "const PAGES" not in JS and "const GROUPS" not in JS
    assert '"/api/nav"' in JS
    assert "navHtml" in JS
    assert "NAV.groups" in JS and "NAV.pages" in JS
    # No sequence numbers are rendered: the order is meaningful by itself.
    assert '<span class="n">' not in JS


def test_collapse_is_at_the_top_of_the_rail_and_persisted():
    # The top bar is gone: the collapse toggle is the first thing in the rail,
    # above the brand, and the theme toggle sits at the bottom.
    assert 'id="collapse-toggle"' in JS
    assert "ls-collapsed" in JS
    rail = JS.split('<aside class="rail">', 1)[1].split("</aside>", 1)[0]
    assert rail.index('id="collapse-toggle"') < rail.index('<div class="brand">')
    assert rail.index('<nav id="nav"') < rail.index('id="theme-toggle"')
    assert "shell-top" not in JS and "shell-top" not in CSS


def test_narrow_viewport_starts_with_the_rail_collapsed():
    # Design 4.0: below 900 px the page content is the first screen.
    init = JS.split("function initCollapse", 1)[1].split("function themeGlyph", 1)[0]
    assert 'matchMedia("(max-width: 900px)")' in init
    assert "collapsed = true" in init


def test_page_head_has_a_breadcrumb_slot_for_detail_pages():
    head = JS.split('<header class="page-head">', 1)[1].split("</header>", 1)[0]
    assert 'id="breadcrumb"' in head
    assert 'aria-label="Breadcrumb"' in head
    assert "setBreadcrumb" in JS and "setBreadcrumb" in JS.split("window.Dash = {", 1)[1]
    assert ".breadcrumb {" in CSS and ".breadcrumb-sep" in CSS


def test_nav_renders_the_ungrouped_overview_row_before_the_groups():
    nav = JS.split("function navHtml", 1)[1].split("function loadNav", 1)[0]
    ungrouped = nav.index("page.group")
    grouped = nav.index("for (const group of NAV.groups)")
    assert ungrouped < grouped
    assert "NAV.pages" in nav and "navRow" in nav


def test_theme_is_an_icon_and_writes_only_two_storage_keys():
    assert "theme-icon" in JS
    assert "☀" in JS and "☾" in JS
    assert "dataset.theme" in JS and "localStorage.setItem" in JS
    assert "fetch(" not in JS.split("function initTheme", 1)[1].split("function mount", 1)[0]
    for key in ("ls-theme", "ls-collapsed"):
        assert f'"{key}"' in JS


def test_full_widget_lives_only_on_the_compute_page():
    compute_html = (STATIC / "compute.html").read_text(encoding="utf-8")
    assert "js/pages/compute.js" in compute_html
    # The shell only mounts the strip; the Compute page owns the detail.
    assert "Operator.mountStrip(" in JS
    assert "Operator.mount(" not in JS
    assert "Operator.mount(" not in OPERATOR_JS
    for page in routes.PAGES:
        text = routes.page_path(page).read_text(encoding="utf-8")
        if page["route"] == "/compute":
            continue
        assert "compute.js" not in text, page["page_file"]
        assert "compute-widget" not in text, page["page_file"]
    # The dense widget is gone everywhere, its page included.
    assert "compute-widget" not in compute_html


def test_collapse_uses_explicit_grid_columns_for_both_cells():
    rail = CSS.split("\n.rail {", 1)[1].split("}", 1)[0]
    canvas = CSS.split("\n.canvas {", 1)[1].split("}", 1)[0]
    assert "grid-column: 1" in rail and "grid-row: 2" in rail
    assert "grid-column: 2" in canvas and "grid-row: 2" in canvas
    assert ".shell.is-collapsed .rail > :not(.rail-top) { display: none; }" in CSS


def test_collapse_keeps_a_strip_with_the_expand_control():
    # Design 4.0: collapsed keeps « replaced by » visible in a 40 px strip.
    assert ".shell.is-collapsed { grid-template-columns: 40px minmax(0, 1fr); }" in CSS
    assert ".shell.is-collapsed .canvas { grid-column: 2; }" in CSS
    assert "grid-template-columns: 0 minmax(0, 1fr)" not in CSS
    assert ".page-head { grid-column: 1 / -1; grid-row: 1;" in CSS


def test_narrow_layout_stacks_strip_navigation_and_content():
    media = CSS.split("@media (max-width: 900px)", 1)[1]
    assert ".canvas { grid-column: 1; grid-row: 3;" in media
    assert "#page { grid-column: 1; grid-row: 2; }" in media


def test_sampling_ui_has_a_bounded_wait():
    # The sample action moved with the Compute page; the wait stays bounded.
    assert "withTimeout" in COMPUTE_JS and "75000" in COMPUTE_JS


def test_strip_is_in_the_shell_and_the_widget_is_not():
    head = JS.split('<header class="page-head">', 1)[1].split("</header>", 1)[0]
    assert "gpu-strip" not in head
    assert 'id="gpu-strip"' in JS
    assert JS.index('id="gpu-strip"') < JS.index('<main id="page">')
    # The dense widget panel is retired; the Compute page is a host-card and
    # chart layout the renderer fills from the server view.
    assert ".compute-widget" not in CSS
    assert "#page { grid-column: 1" in CSS
    assert "#compute-host" not in CSS and "compute-host" not in JS
    assert 'id="compute-panel"' in (STATIC / "compute.html").read_text(encoding="utf-8")
    assert ".compute-host {" in CSS and ".vram-bar {" in CSS


def test_shell_head_is_the_manifest_title_without_slogan_copy():
    # Owner rule: every visible string states a fact, a number or an action.
    # One brand (the rail) and one heading: no eyebrow, no second brand layer.
    head = JS.split('<header class="page-head">', 1)[1].split("</header>", 1)[0]
    assert "FOUR WORKFLOWS" not in JS and "OPERATOR CONSOLE" not in JS
    assert "eyebrow" not in JS and "eyebrow" not in CSS
    assert "shell-top-label" not in JS and "shell-top-label" not in CSS
    assert head.count("<h1>") == 1
    assert "titleFor(currentRoute())" in head


def test_detail_page_head_uses_the_manifest_title_even_when_not_in_the_rail():
    # /experiment/run is nav=False: the rail filters it out, the h1 still reads
    # its manifest title instead of the internal page key.
    payload = routes.nav_payload()
    by_route = {page["route"]: page for page in payload["pages"]}
    assert len(payload["pages"]) == len(routes.PAGES)
    assert by_route["/experiment/run"]["title"] == "Run detail"
    assert by_route["/experiment/run"]["nav"] is False
    assert "p.nav !== false" in JS


def test_experiment_nav_item_is_named_experiments():
    titles = {page["route"]: page["title"] for page in routes.PAGES}
    assert titles["/experiment"] == "Experiments"
    assert "Experiment runs" not in titles.values()


def test_gpu_strip_is_capacity_context_outside_compute():
    # Full strip on Compute; elsewhere an unreachable-host alert only, and the
    # full strip again while a run is live (the SSE snapshot says so).
    assert 'currentRoute() === "/compute"' in JS
    assert "strip.dataset.mode" in JS
    assert "isRunLive" in JS and '"held"' in JS and "last_write" in JS
    alert = CSS.split('.gpu-strip[data-mode="alert"]', 1)[1]
    assert ':has(.gpu-strip-dot[data-state="reachable"])' in alert
    assert ':has(.gpu-strip-dot[data-state="unreachable"])' in alert


def test_strip_renders_only_server_formatted_values():
    # Formatting (GiB, omissions, temperature) is dashboard/gpu_strip.py; the
    # renderer must never reintroduce a null fallback or a MiB label.
    strip_src = OPERATOR_JS.split("function renderStrip", 1)[1].split(
        "function syncPolling", 1)[0]
    assert "h.strip" in strip_src
    assert '"/compute"' in strip_src
    assert "mountStrip" in OPERATOR_JS
    assert '"null"' not in strip_src
    assert "MiB" not in strip_src


def test_gpu_charts_have_real_axes_timestamps_values_and_annotations():
    # Geometry, axis ticks and annotation placement are built in
    # dashboard/compute.py and unit-tested in tests/dashboard/test_compute.py;
    # the renderer only places what the server sent.
    for marker in ("chart-axis", "chart-annotation", "vram_points", "util_points",
                   "left_axis", "right_axis", "x_labels", "chart-label",
                   "chart-caption", "history.charts",
                   'data-series="vram"', 'data-series="util"', "compute-svg"):
        assert marker in COMPUTE_JS, marker
    # The GPU label is the heading; the question form was the page's worst copy.
    assert "chart-question" not in COMPUTE_JS
    assert "left_axis" in COMPUTE_PY and "x_labels" in COMPUTE_PY
    assert "annotations" in COMPUTE_PY
    # No chart code and no shape vocabulary survive in the strip owner.
    assert "SHAPES" not in OPERATOR_JS
    assert "chart-axis" not in OPERATOR_JS


def test_two_hosts_have_per_host_controls_and_polling():
    assert 'data-connect="${esc(host.id)}"' in COMPUTE_JS
    assert 'data-disconnect="${esc(host.id)}"' in COMPUTE_JS
    assert '"/api/operator/hosts/" + disconnect.dataset.disconnect + "/disconnect"' in COMPUTE_JS
    # The manual click is the only allow_ssh:true request; the 60 s tick is
    # HTTP-only by construction.
    assert "allow_ssh: true" in COMPUTE_JS
    assert "allow_ssh: false" in COMPUTE_JS
    assert "hosts.some((h) => h.connected)" in OPERATOR_JS
    assert "60000" in OPERATOR_JS


def test_compute_uses_only_same_origin_endpoints_and_no_browser_ssh():
    assert '"/api/operator/hosts"' in OPERATOR_JS
    for path in ("/api/operator/compute", "/api/operator/gpu/sample",
                 "/api/operator/gpu/select"):
        assert f'"{path}"' in COMPUTE_JS, path
    # History rides the server-built view; the page reads no raw sample file.
    assert '"/api/operator/gpu/history"' not in COMPUTE_JS
    for source in (OPERATOR_JS, COMPUTE_JS):
        assert "localStorage" not in source
        assert "http://" not in source and "https://" not in source
    # allow_ssh is a boolean request flag, never an SSH command, target or
    # command name chosen by the browser (the server allowlist owns those).
    code = "\n".join(line for line in COMPUTE_JS.splitlines()
                     if not line.strip().startswith("//")).lower()
    # The only "ssh" tokens are the request flag and the server-built retry
    # label; no command, host or target is ever chosen in the browser.
    assert code.replace("allow_ssh", "").replace(
        "ssh_retry_label", "").count("ssh") == 0
    assert "gpu_status" not in code
    assert "192.168." not in code
    assert "ssh" not in OPERATOR_JS.lower()
    assert "60000" in COMPUTE_JS  # page refresh while connected
    assert "setInterval" in OPERATOR_JS and "clearInterval" in OPERATOR_JS


def test_compute_charts_use_server_samples_only():
    assert "chart.vram_points" in COMPUTE_JS and "chart.util_points" in COMPUTE_JS
    assert "chart.placeholder" in COMPUTE_JS
    assert "chart.annotations" in COMPUTE_JS
    for source in (OPERATOR_JS, COMPUTE_JS):
        assert '"null"' not in source
        assert "MiB" not in source


def test_gpu_zero_and_five_have_no_client_side_block():
    for source in (OPERATOR_JS, COMPUTE_JS):
        assert "forbidden" not in source.lower()
    # Occupancy is decided by the backend; the page only offers the confirm
    # button for the server-built row.
    assert "data-confirm-gpu" in COMPUTE_JS
    assert "confirm: confirmed === true" in COMPUTE_JS
    assert "Confirm occupied GPU" in COMPUTE_PY


def test_vram_alloc_and_reserved_have_lengths_and_a_hatched_reference():
    # Slice 7: the alloc/reserved lengths are server geometry (dashboard/
    # results.py, unit-tested); the renderer only applies the percentages and
    # the hatched reserved reference stays a style.
    analysis_js = (STATIC / "js" / "pages" / "analysis.js").read_text(encoding="utf-8")
    # The Results views were split by page in slice S0; the geometry lives in
    # one of the results modules, the renderer only applies it.
    results_py = "\n".join(path.read_text(encoding="utf-8")
                           for path in sorted(config.DASHBOARD_DIR.glob("results*.py")))
    assert "vram-track" in analysis_js and "vram-alloc" in analysis_js
    assert "vram-reserved" in analysis_js
    assert "bar.alloc_pct" in analysis_js and "bar.reserved_pct" in analysis_js
    assert "peak_allocated_MiB" in results_py
    assert "repeating-linear-gradient" in CSS


def test_classifier_settings_endpoint_is_allowlisted_and_read_only():
    response = TestClient(app).get("/api/settings/classifier")
    assert response.status_code == 200
    body = response.json()
    assert sorted(body["score_files"]) == sorted(config.SCORES_FILES)
    assert sorted(body["curve_files"]) == sorted(config.CURVE_FILES)
    assert body["metric_columns"] == ["AP_PR_AUC", "AP_delta_vs_baseline"]
    assert body["baseline_label"] == "current baseline"


def test_results_page_fetches_settings_and_renders_comparison_drawer():
    # Slice 7: settings ride on the ranking payload (one read per page), and
    # the metric toggles are labelled checkboxes with help.
    results_js = (STATIC / "js" / "pages" / "results.js").read_text(encoding="utf-8")
    assert '"/api/classifier/ranking"' in results_js
    assert '"/api/settings/classifier"' not in results_js
    assert "settings-drawer" in results_js
    assert "metric-column" in results_js
    assert "metric-columns" in results_js
    assert "column.help" in results_js and "column.short" in results_js


def test_results_page_prints_the_metric_table_and_keeps_failed_models():
    # Owner feedback round 1: both sections are server-built strings; the
    # renderer only maps them to DOM and formats nothing.
    results_js = (STATIC / "js" / "pages" / "results.js").read_text(encoding="utf-8")
    assert "metrics_table" in results_js and "metric-table" in results_js
    assert "view.failed" in results_js and "failed-tag" in results_js
    assert "failed-reasons" in results_js
    for marker in ("toFixed", "Math.round", "Intl.NumberFormat", "parseFloat"):
        assert marker not in results_js, marker


def test_analysis_pr_chart_viewbox_scales_with_its_container():
    # Slice 7: the SVG uses a fixed data viewBox and CSS makes it fluid, so it
    # cannot overflow its container at any width (the old renderer measured
    # clientWidth and re-rendered on resize, and still overflowed at 760px).
    analysis_js = (STATIC / "js" / "pages" / "analysis.js").read_text(encoding="utf-8")
    assert 'viewBox="0 0 300 60"' not in analysis_js
    assert "viewBox=\"0 0 ${SVG_W} ${SVG_H}\"" in analysis_js
    assert ".analysis-svg { width: 100%; height: auto" in CSS


def test_overview_is_an_arrival_order_not_an_inventory():
    # Slice 2: the formatted arrival view is built by dashboard/overview.py;
    # the page renders it and never formats or invents a value itself.
    assert "attention-host" in OVERVIEW_JS and "job-host" in OVERVIEW_JS
    assert "runs-host" in OVERVIEW_JS
    assert "summary.overview" in OVERVIEW_JS
    assert "Nothing is running." in OVERVIEW_JS
    assert "<h2>Running now</h2>" in OVERVIEW_JS
    assert '"null"' not in OVERVIEW_JS
    assert "slice(0, 3)" in OVERVIEW_JS
    assert "/api/operator/summary" in OVERVIEW_JS
    for marker in ("kpi-band", "pulse-band", "detail-table", "sparkline",
                   "not_measured", "source-path"):
        assert marker not in OVERVIEW_JS


def test_overview_does_not_derive_running_from_task_existence():
    assert "Ready" not in OVERVIEW_JS
    assert 'job.state !== "running"' in OVERVIEW_JS
    assert "data-danger" in OVERVIEW_JS  # stop control lives on the running job


def test_hover_changes_surface_neutrally_not_with_the_accent_hue():
    hover = CSS.split(".detail-table a:hover", 1)[1].split("\n", 1)[0]
    assert "var(--accent)" not in hover
    assert "var(--raised)" in hover


def test_shell_css_has_structural_rules():
    for selector in (".shell", ".rail", ".rail-top", ".breadcrumb", ".gpu-strip",
                     ".compute-host", ".vram-bar", ".gpu-badge", ".compute-chart",
                     ".state-token", ".job-stats", ".run-list", ".settings-results",
                     "prefers-reduced-motion", "max-width: 900px"):
        assert selector in CSS


def test_mount_applies_shell_class_to_the_grid_root():
    mount_js = JS.split("function mount()", 1)[1].split("function renderStatus", 1)[0]
    root = 'document.getElementById("shell")'
    assert root in mount_js
    assert 'classList.add("shell")' in mount_js
    assert mount_js.index(root) < mount_js.index('classList.add("shell")') < mount_js.index("innerHTML")


def test_only_the_shell_owns_main_page_and_panels_are_relocated():
    assert JS.count('<main id="page">') == 1
    assert 'getElementById("page-panels")' in JS
    for page in routes.PAGES:
        text = routes.page_path(page).read_text(encoding="utf-8")
        assert 'id="page-panels"' in text, page["page_file"]
        assert '<main id="page">' not in text, page["page_file"]
        assert "js/shell.js" in text and "js/operator.js" in text, page["page_file"]


def test_every_manifest_page_file_exists_and_is_html():
    for page in routes.PAGES:
        text = routes.page_path(page).read_text(encoding="utf-8")
        assert "<!doctype html>" in text.lower(), page["page_file"]
        assert 'id="shell"' in text and 'id="page-panels"' in text, page["page_file"]
        assert "css/tokens.css" in text and "css/shell.css" in text, page["page_file"]
        assert f'data-page="{page["page"]}"' in text, page["page_file"]


def test_each_page_loads_shell_then_operator_then_its_own_module():
    for name, module in (("progress.html", "progress.js"),
                         ("runs.html", "runs.js"),
                         ("logs.html", "logs.js"),
                         ("compute.html", "compute.js"),
                         ("classifier/results.html", "results.js"),
                         ("classifier/analysis.html", "analysis.js")):
        text = (STATIC / name).read_text(encoding="utf-8")
        assert "js/shell.js" in text and module in text
        assert text.index("js/shell.js") < text.index("js/operator.js") < text.index(module)


@pytest.mark.parametrize("route, filename", sorted(PAGE_FILES.items()))
def test_page_routes_serve_their_own_html(route, filename):
    response = TestClient(app).get(route)
    assert response.status_code == 200
    assert "<!doctype html>" in response.text.lower()
    assert 'id="shell"' in response.text
    assert 'id="page-panels"' in response.text
    assert "<title>" in response.text


@pytest.mark.parametrize("override", ["../app.py", r"C:\Windows\win.ini", "js/shell.js"])
def test_page_routes_refuse_client_filename_override(override):
    response = TestClient(app).get("/progress", params={"filename": override})
    assert response.status_code == 200
    assert "<!doctype html>" in response.text.lower()
    assert 'id="shell"' in response.text
    assert "def snapshot" not in response.text
    assert "[extensions]" not in response.text


def test_progress_page_owns_only_progress_endpoints():
    js = (STATIC / "js" / "pages" / "progress.js").read_text(encoding="utf-8")
    assert '"/api/progress"' in js
    assert '"/api/progress/runs"' in js
    # The verification threshold curves are model quality: they live on Results.
    assert '"/api/progress/curves"' not in js
    for path in ("/api/metrics", "/api/curve", "/api/charts"):
        assert f'"{path}"' not in js, path
    assert "/api/logs" not in js and "/api/classifier" not in js


def test_progress_page_renders_the_server_view_and_formats_nothing():
    # Slice 3: formatting, aggregation, axis ticks and tooltip strings live in
    # dashboard/progress.py (unit-tested in tests/dashboard/test_progress.py).
    js = (STATIC / "js" / "pages" / "progress.js").read_text(encoding="utf-8")
    assert "progress.view" in js
    assert "live.summary" in js and "live.provenance" in js
    # The freshness banner, the facts and the run selector are server-built.
    assert "live.freshness" in js and "entry.facts" in js and "entry.selected" in js
    assert '"null"' not in js
    for marker in ("toFixed", "Intl.NumberFormat", "NumberFormat(", "Math.round",
                   "parseFloat", "%'"):
        assert marker not in js, marker
    # The old five-chart merge is gone: live charts and grouped attempts each
    # render their own server-built payload.
    assert "defaultCharts" not in js
    assert "detail.groups" in js and "group.attempts" in js
    assert "attempt.duration_text" in js and "attempt.started_text" in js
    assert "live.latency_note" in js


def test_progress_keeps_only_progress_charts():
    js = (STATIC / "js" / "pages" / "progress.js").read_text(encoding="utf-8")
    # The shared chart renderer is used, not re-implemented here.
    assert "window.DashCharts" in js and "renderChart" in js
    assert "function lineChart" not in js and "function barChart" not in js
    # No threshold/quality curve section and no curve drill-down on Progress.
    assert "progress-reference" not in js and "progress-all-charts" not in js
    assert "curves.charts" not in js and "curve-filter" not in js


def test_results_surface_owns_the_threshold_curves_and_drilldown():
    js = (STATIC / "js" / "pages" / "results.js").read_text(encoding="utf-8")
    assert '"/api/progress/curves"' in js
    for marker in ("curve-filter-", 'curveFilterSelect("metric"',
                   'curveFilterSelect("arm"', 'curveFilterSelect("column"',
                   "curve-show-more", "slice(0, curveShown)", "curveShown = 12",
                   "curveShown += 12", "curves.reference", "renderChart"):
        assert marker in js, marker
    assert "hint.hidden = false" in js and 'host.innerHTML = ""' in js


def test_the_chart_renderer_is_shared_by_progress_and_results():
    chart_js = (STATIC / "js" / "chart.js").read_text(encoding="utf-8")
    assert "window.DashCharts" in chart_js
    for marker in ("function lineChart", "function barChart", "function renderChart",
                   "function bindTips", "chart-band", "chart-ref", "data-tip"):
        assert marker in chart_js, marker
    for page in ("progress.html", "classifier/results.html"):
        html = (STATIC / page).read_text(encoding="utf-8")
        assert '/static/js/chart.js' in html, page


def test_logs_page_filters_and_owns_its_endpoints():
    js = (STATIC / "js" / "pages" / "logs.js").read_text(encoding="utf-8")
    assert '"/api/logs"' in js and '"/api/logs/sources"' in js
    # The audit tail moved to Controls/Runs; Logs reads only log data.
    assert '"/api/events"' not in js
    assert "log-search" in js and "log-level-filter" in js
    assert "log-source-filter" in js and "log-range" in js
    # Pause is read by the refresh path - the old module toggled a dead flag.
    assert "if (paused) return" in js
    assert "if (!paused) timer = setTimeout(refresh, REFRESH_MS)" in js
    assert "log-download" in js and "log-copy" in js
    assert '"/api/classifier"' not in js


# --- Runs (slice 5) ---------------------------------------------------------

def test_runs_page_is_in_the_manifest_with_its_own_module():
    page = next(entry for entry in routes.PAGES if entry["route"] == "/runs")
    assert page["group"] == "Monitor"
    assert page["page"] == "runs"
    html = (STATIC / page["page_file"]).read_text(encoding="utf-8")
    assert 'id="runs-panel"' in html
    assert "js/pages/runs.js" in html
    assert html.index("js/shell.js") < html.index("js/operator.js") < html.index("runs.js")


def test_runs_page_renders_the_server_view_and_formats_nothing():
    # Slice 5: derivation, ids, statuses, durations, filters and chart geometry
    # are dashboard/runs.py (unit-tested in tests/dashboard/test_runs.py).
    for marker in ("view.runs", "view.filters", "view.empty", "view.status_legend",
                   "view.run", "view.metrics", "view.charts",
                   "view.artifacts", "view.log"):
        assert marker in RUNS_JS, marker
    # Owner feedback round 1: the human run name is server-derived and the
    # renderer prints it in the list and in the report title.
    assert "run.name" in RUNS_JS
    assert '"null"' not in RUNS_JS
    for marker in ("toFixed", "Intl.NumberFormat", "NumberFormat(", "parseFloat"):
        assert marker not in RUNS_JS, marker
    for marker in ("def derive_runs", "def make_id", "def run_row",
                   "def run_report", "def duration_label", "def empty_view"):
        assert marker in RUNS_PY, marker


def test_runs_page_owns_only_its_endpoints():
    assert '"/api/runs"' in RUNS_JS
    for path in ("/api/events", "/api/logs", "/api/operator/summary",
                 "/api/progress", "/api/stream", "/api/classifier"):
        assert f'"{path}"' not in RUNS_JS, path
    # The export block comes from the server; the page never builds its options.
    assert "report.export.options" in RUNS_JS
    assert "filter_field" not in RUNS_JS


def test_runs_drilldown_is_url_addressable():
    for marker in ("history.pushState", "history.replaceState", "popstate",
                   "URLSearchParams", '["range", "workflow", "status", "q", "run"]'):
        assert marker in RUNS_JS, marker


def test_runs_links_never_leave_the_manifest():
    # The list links back into the same page with a query, and the empty-state
    # actions point at real manifest routes - never at a dead address.
    from dashboard import runs as runs_mod

    assert "location.pathname" in RUNS_JS
    view = runs_mod.runs_page([])
    hrefs = [action["href"] for action in view["empty"]["actions"]]
    assert hrefs
    known = {page["route"] for page in routes.PAGES}
    for href in hrefs:
        assert href.split("?")[0] in known, href

def test_progress_live_section_renders_the_server_view_and_formats_nothing():
    # The Now-running block, the bars, the state words and the ETA strings are
    # all built in dashboard/progress.py and unit-tested there. The renderer maps
    # them to DOM and must not do arithmetic of its own.
    js = (STATIC / "js" / "pages" / "progress.js").read_text(encoding="utf-8")
    for marker in ("progress-now", "detail.now", "now.cards", "barHtml", "entry.bar",
                   "entry.eta_text", "entry.model_text", "card.state_detail",
                   "aria-valuenow", 'data-indeterminate="true"'):
        assert marker in js, marker
    for marker in ("bar.percent /", "100 *", "eta_s", "Date.now(", "new Date(",
                   "toFixed"):
        assert marker not in js, marker
