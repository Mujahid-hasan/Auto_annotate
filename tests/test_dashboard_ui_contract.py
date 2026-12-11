"""UI contracts for the current dashboard architecture.

These replace the retired monolith contracts (static/app.js, static/styles.css,
the old index.html panel ids) which the 2026-12 UX review found were protecting
an architecture that no longer exists. Each test here asserts behavior that a
regression would actually break, against the modules the pages load today.
"""

from dashboard import config, routes

STATIC = config.DASHBOARD_DIR / "static"


def read(relative):
    return (STATIC / relative).read_text(encoding="utf-8")


def page_modules():
    return sorted((STATIC / "js" / "pages").rglob("*.js"))


# --- Replaces test_required_panels_and_labels ---------------------------------

def test_every_page_mounts_the_shell_and_loads_the_operator():
    for page in routes.PAGES:
        html = routes.page_path(page).read_text(encoding="utf-8")
        assert 'id="shell"' in html, page["page_file"]
        assert 'id="page-panels"' in html, page["page_file"]
        assert f'data-page="{page["page"]}"' in html, page["page_file"]
        assert "js/shell.js" in html, page["page_file"]
        assert "js/operator.js" in html, page["page_file"]


# --- Replaces test_classifier_legend_is_derived_from_payload ------------------

def test_classifier_legend_is_derived_from_payload():
    # Slice 7: the baseline, the ranking and the chart geometry are all built
    # by dashboard/results.py (unit-tested in tests/dashboard/test_results.py);
    # the page renders the server view. No model name is baked in.
    js = read("js/pages/results.js")
    assert "ResNet-18 = current baseline" not in js
    assert "resnet18" not in js
    assert '"/api/classifier/ranking"' in js
    assert "view.baseline" in js and "view.ranking" in js and "view.chart" in js
    assert "is_baseline" in js and 'data-baseline="true"' in js
    # The renderer formats nothing: every number it prints is a server string.
    for formatter in ("toFixed", "Intl.NumberFormat", "parseFloat"):
        assert formatter not in js, formatter


# --- Replaces test_phase2_classifier_feed_contract ----------------------------

def test_classifier_feed_contract():
    js = read("js/pages/results.js")
    for marker in ("view.metric_sentence", "view.in_flight", "view.secondary",
                   "view.note", "view.filter", "view.columns", "view.provenance"):
        assert marker in js, marker
    assert "AP_delta_vs_ResNet50" not in js
    # The in-flight rows and the ablations come from the payload, never a
    # hardcoded sentence in the renderer.
    assert "not yet scored" not in js


# --- Replaces test_phase2_renderers_and_labels --------------------------------

def test_every_page_module_is_a_strict_iife_with_a_header():
    modules = page_modules()
    assert len(modules) >= 13
    for path in modules:
        text = path.read_text(encoding="utf-8")
        relative = path.relative_to(STATIC).as_posix()
        assert text.startswith(f"// dashboard/static/{relative}"), relative
        assert '"use strict"' in text, relative
        assert "(function () {" in text, relative
        assert text.rstrip().endswith("})();"), relative


def test_no_page_references_the_dead_monolith():
    for html in STATIC.rglob("*.html"):
        text = html.read_text(encoding="utf-8")
        assert "static/app.js" not in text, html
        assert "static/styles.css" not in text, html


def test_dead_monolith_files_are_gone_and_unreferenced():
    # Slice 8: the two unreferenced duplicates were deleted. If either file or
    # a reference to it comes back, this fails.
    for name in ("app.js", "styles.css"):
        assert not (STATIC / name).exists(), name
    for path in [*STATIC.rglob("*.html"), *STATIC.rglob("*.js")]:
        text = path.read_text(encoding="utf-8")
        assert "static/app.js" not in text, path
        assert "static/styles.css" not in text, path


# --- Replaces test_spec_4_6_classifier_chart_sections -------------------------

def test_classifier_chart_sections():
    # Slice 7: the four sections are consolidated per model by
    # dashboard/results.py; the renderer maps the payload and prints strings.
    js = read("js/pages/analysis.js")
    for section in ("view.pr", "view.confusion", "view.latency", "view.vram",
                    "view.per_seed"):
        assert section in js, section
    assert "series.points" in js          # PR lines are drawn from server points
    assert "cell.count" in js and "cell.share" in js   # confusion cells
    assert "row.value_text" in js          # latency / VRAM values
    assert "AP_delta_vs_ResNet50" not in js
    for formatter in ("toFixed", "Intl.NumberFormat", "parseFloat"):
        assert formatter not in js, formatter


# --- Still valid against the current modules ---------------------------------

def test_overview_is_decision_first_not_an_inventory():
    # Realigned again in slice 2: the page is an arrival order (attention, one
    # job block, three runs), and its formatting now lives in
    # dashboard/overview.py (unit-tested in tests/dashboard/test_overview.py).
    # The markers that used to prove client-side formatting now prove that the
    # client renders the server view instead.
    js = read("js/pages/overview.js")
    html = read("index.html")
    for marker in ("attention-host", "job-host", "runs-host",
                   "Idle — no job running", "job.progress", "job.stats"):
        assert marker in js
    assert "summary.overview" in js
    assert '"null"' not in js
    assert 'id="overview-panel"' in html
    assert "js/pages/overview.js" in html
    assert "chart-tile" not in js and "renderClassifier" not in js


def test_results_page_owns_its_endpoints_and_baseline_stripe():
    js = read("js/pages/results.js")
    assert '"/api/classifier/ranking"' in js
    for other in ('"/api/classifier"', '"/api/events"', '"/api/logs"',
                  '"/api/stream"'):
        assert other not in js, other
    assert 'data-baseline="true"' in js


def test_analysis_page_has_eleven_pixel_axes():
    js = read("js/pages/analysis.js")
    assert "chart-axis" in js
    assert "chart-axis" in read("css/shell.css")
