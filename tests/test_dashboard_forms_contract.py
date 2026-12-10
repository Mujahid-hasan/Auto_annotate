"""UI contracts for the three workflow forms (slice 6).

Each page renders the server view built by dashboard/forms.py and formats
nothing; the exact words, units and defaults are unit-tested in
tests/dashboard/test_forms.py.
"""

import pytest

from dashboard import config, routes

STATIC = config.DASHBOARD_DIR / "static"
PAGES = {
    "annotation": ("annotation.html", "js/pages/annotation.js", "/api/forms/annotation"),
    "crop-verification": ("crop-verification.html", "js/pages/crop-verification.js",
                          "/api/forms/crop-verification"),
    "inference": ("inference.html", "js/pages/inference.js", "/api/forms/inference"),
}
FORMAT_MARKERS = ("toFixed", "Intl.NumberFormat", "NumberFormat(", "parseFloat",
                  "Math.round", "%'", "JSON.stringify(options")


def read(relative):
    return (STATIC / relative).read_text(encoding="utf-8")


@pytest.mark.parametrize("workflow", sorted(PAGES))
def test_page_mounts_the_shared_renderer_before_its_module(workflow):
    html_file, module, _endpoint = PAGES[workflow]
    html = read(html_file)
    assert 'id="page-panels"' in html
    assert "js/shell.js" in html and "js/operator.js" in html
    assert "js/form_ui.js" in html
    assert html.index("js/shell.js") < html.index("js/operator.js") < \
        html.index("js/form_ui.js") < html.index(module)


@pytest.mark.parametrize("workflow", sorted(PAGES))
def test_page_reads_its_forms_endpoint_and_formats_nothing(workflow):
    _html, module, endpoint = PAGES[workflow]
    js = read(module)
    assert f'"{endpoint}"' in js
    for marker in FORMAT_MARKERS:
        assert marker not in js, (workflow, marker)
    assert '"null"' not in js
    assert "not_measured" not in js
    # The renderer prints the server's labels/help/units/defaults.
    assert "renderForm" in js
    assert "renderPreview" in js
    assert "renderLast" in js
    assert "renderHistory" in js


def test_shared_renderer_formats_nothing_and_never_prints_a_placeholder():
    ui = read("js/form_ui.js")
    for marker in FORMAT_MARKERS:
        assert marker not in ui, marker
    for marker in ('"null"', "not_measured", "NaN", "undefined"):
        assert marker not in ui, marker
    # It only maps payload to DOM.
    assert "field.default_text" in ui
    assert "field.unit" in ui
    assert "summary.headline" in ui
    assert "summary.facts" in ui
    assert "view.rows" in ui and "view.empty" in ui
    assert "history.rows" in ui and "last.empty" in ui
    assert "image.src" in ui and "image.note" in ui


def test_advanced_is_a_closed_disclosure_by_default():
    ui = read("js/form_ui.js")
    assert "<details class=\"form-advanced\">" in ui
    assert "<details class=\"form-advanced\" open>" not in ui
    assert 'form-advanced" open' not in ui


def test_annotation_audit_tail_moved_off_the_surface():
    js = read("js/pages/annotation.js")
    html = read("annotation.html")
    assert "run-audit" not in js and "run-audit" not in html
    assert "AUDIT TAIL" not in js.upper()
    assert '"/api/events"' not in js
    # History is a disclosure, not a table on the page.
    assert 'id="run-history"' in html
    assert 'class="form-history"' in html


def test_annotation_keeps_the_gold_tab_and_its_scripts():
    html = read("annotation.html")
    for marker in ("gold-panel", "annotation_frames.js", "annotation_gold.js",
                   "annotation_gold"):
        assert marker in html, marker
    js = read("js/pages/annotation.js")
    assert "window.DashAnnotationGold.mount()" in js


def test_crop_verification_owns_only_its_workflow_endpoints():
    js = read("js/pages/crop-verification.js")
    assert '"/api/workflows/crop-verification/preview"' in js
    assert '"/api/workflows/crop-verification/execute"' in js
    for path in ("/api/events", "/api/logs", "/api/infer", "/api/stream"):
        assert f'"{path}' not in js, path


def test_inference_owns_only_its_inference_endpoints():
    js = read("js/pages/inference.js")
    assert "/api/infer/crop" in js and "/api/infer/full" in js
    for path in ("/api/events", "/api/logs", "/api/workflows"):
        assert f'"{path}' not in js, path


def test_forms_module_owns_the_display_logic():
    source = (config.DASHBOARD_DIR / "forms.py").read_text(encoding="utf-8")
    for marker in ("def form_view", "def preview_summary", "def result_view",
                   "def inference_summary", "def inference_result_view",
                   "def last_result", "def history_view", "def page_view"):
        assert marker in source, marker


def test_the_three_forms_routes_stay_in_the_manifest():
    by_route = {page["route"]: page for page in routes.PAGES}
    for route, page in (("/annotation", "annotation"),
                        ("/crop-verification", "crop-verification"),
                        ("/inference", "inference")):
        assert by_route[route]["page"] == page
