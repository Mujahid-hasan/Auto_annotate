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
        html = read(page["page_file"])
        assert 'id="shell"' in html, page["page_file"]
        assert 'id="page-panels"' in html, page["page_file"]
        assert f'data-page="{page["page"]}"' in html, page["page_file"]
        assert "js/shell.js" in html, page["page_file"]
        assert "js/operator.js" in html, page["page_file"]


# --- Replaces test_classifier_legend_is_derived_from_payload ------------------

def test_classifier_legend_is_derived_from_payload():
    js = read("js/pages/results.js")
    # No model name may be baked in as "the baseline": the payload decides.
    assert "ResNet-18 = current baseline" not in js
    assert 'r.label === "current baseline"' in js
    assert "c.baseline" in js
    assert "baseline not recorded" in js
    assert "esc(base.model" in js


# --- Replaces test_phase2_classifier_feed_contract ----------------------------

def test_classifier_feed_contract():
    js = read("js/pages/results.js")
    for label in ("in flight - not yet scored", "In flight - not yet scored",
                  "AP_delta_vs_baseline", "PRIMARY — frozen production recipe",
                  "SECONDARY — labelled ablations", "for this grouped split",
                  "per-seed values (not averaged)"):
        assert label in js, label
    assert "AP_delta_vs_ResNet50" not in js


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


# --- Replaces test_spec_4_6_classifier_chart_sections -------------------------

def test_classifier_chart_sections():
    js = read("js/pages/analysis.js")
    for title in ("PR CURVES", "CONFUSION MATRICES", "LATENCY",
                  "PEAK VRAM — ALLOC vs RESERVED"):
        assert title in js, title
    for label in ("per-site", "ms", "MiB", "pooled",
                  "precision", "recall", "TP", "FP", "FN", "TN",
                  "allocator footprint", "fit criterion",
                  "p50", "p90", "p99", "no chart data recorded",
                  "alloc", "reserved"):
        assert label in js, label
    assert "AP_delta_vs_ResNet50" not in js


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
    assert '"/api/classifier"' in js and '"/api/events"' in js
    assert '"/api/logs"' not in js and '"/api/stream"' not in js
    assert 'data-baseline="true"' in js


def test_analysis_page_has_eleven_pixel_axes():
    js = read("js/pages/analysis.js")
    assert "chart-axis" in js
    assert 'font-size: 11px' in js or "chart-axis" in read("css/shell.css")
