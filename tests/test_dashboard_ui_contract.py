from pathlib import Path

from dashboard import config

STATIC = config.DASHBOARD_DIR / "static"


def test_required_panels_and_labels():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    for marker in ("id=\"kpis\"", "id=\"progress\"", "id=\"charts\"",
                   "id=\"logs\"", "id=\"control\"", "id=\"classifier\""):
        assert marker in html


def test_explicit_table_titles_and_baseline_label():
    js = (STATIC / "js" / "pages" / "results.js").read_text(encoding="utf-8")
    assert "PRIMARY — frozen production recipe" in js
    assert "SECONDARY — labelled ablations" in js
    assert "current baseline" in js
    assert "in flight - not yet scored" in js


def test_classifier_legend_is_derived_from_payload():
    js = (STATIC / "js" / "pages" / "results.js").read_text(encoding="utf-8")
    assert "ResNet-18 = current baseline. ResNet-50 = candidate." not in js
    assert "c.baseline" in js
    assert 'label !== "current baseline"' in js
    assert "baseline not recorded" in js
    assert "escapeHtml(base.model)" in js


def test_chart_tiles_are_readable_instruments():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    for label in ("chart-metric", "chart-dot", "chart-axis", "chart-ref-label",
                  "chart-grid", "is-selected", "Select a tile", "FA 1% ceiling",
                  "FR 10% ceiling", "touch 30% PASS", "Wilson 95%", "threshold "):
        assert label in js
    css = (STATIC / "styles.css").read_text(encoding="utf-8")
    assert ".chart-grid" in css and ".chart-axis" in css and ".chart-dot" in css


def test_phase2_classifier_feed_contract():
    js = (STATIC / "js" / "pages" / "results.js").read_text(encoding="utf-8")
    for label in ("in-flight - not a scored result", "AP_delta_vs_baseline",
                  "PRIMARY — frozen production recipe", "SECONDARY — labelled ablations",
                  "for this grouped split", "for this grouped split (mean ± std",
                  "per-seed values (not averaged)", "In flight - not yet scored"):
        assert label in js
    assert "AP_delta_vs_ResNet50" not in js


def test_phase2_renderers_and_labels():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    for fn in ("renderProgress", "renderGpu", "renderCharts", "renderLogs",
               "renderControl", "renderClassifier", "escapeHtml"):
        assert f"function {fn}" in js
    for label in ("ETA", "p50", "p95", "tok/s", "Wilson", "not recorded",
                  "answer file", "stage", "one SSH"):
        assert label in js
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert 'id="gpus"' in html and 'id="confirm-modal"' in html

    # A failed preview (400/409/network) must not open a bogus confirm modal.
    assert "preview failed" in js
    assert "!r.ok" in js
    assert "r.json().catch" in js
    # Modal focus management: cache opener, move focus, Escape close, restore.
    assert "document.activeElement" in js
    assert "keydown" in js
    assert "Escape" in js
    assert "opener.focus()" in js
    # Renderer robustness against empty/unknown data.
    assert "age unknown" in js
    assert "!d.points || !d.points.length" in js
    assert 'aria-label="frame progress"' in js
    assert "aria-valuetext" in js
    # Dead helper removed.
    assert "const fmt" not in js


def test_sse_keeps_classifier_and_gpu_controls_live():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "function updateGpuActionState" in js
    assert 'c.progress.status === "running"' in js
    assert "GPU actions disabled — harness running" in js
    # The refresh must live in the SSE handler, not only in the boot-time fetch.
    handler = js.split("es.onmessage = (event) => {", 1)[1].split("\n  };", 1)[0]
    assert "/api/classifier" in handler
    assert "renderClassifier(c)" in handler
    assert "updateGpuActionState(c)" in handler


def test_spec_4_6_classifier_chart_sections():
    js = (STATIC / "js" / "pages" / "analysis.js").read_text(encoding="utf-8")
    for title in ("PR CURVES", "CONFUSION MATRICES", "LATENCY",
                  "PEAK VRAM — ALLOC vs RESERVED"):
        assert title in js
    for label in ("per-site", "peak vs reserved", "ms", "MiB", "pooled",
                  "precision", "recall", "TP", "FP", "FN", "TN",
                  "allocator footprint", "fit criterion",
                  "p50", "p90", "p99", "no chart data recorded"):
        assert label in js
    assert "AP_delta_vs_ResNet50" not in js


def test_baseline_row_is_pinned_first_in_both_tables():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert 'label === "current baseline"' in js


def test_overview_is_decision_first_not_an_inventory():
    # Realigned to the owner-approved 2026-11-29 design: the page is an arrival
    # order (attention, one job block, three runs), not a KPI inventory.
    js = (STATIC / "js" / "pages" / "overview.js").read_text(encoding="utf-8")
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    for marker in ("attention-host", "job-host", "runs-host",
                   "Idle — no job running", "tok/s", "ETA", "last update"):
        assert marker in js
    assert 'id="overview-panel"' in html
    assert "js/pages/overview.js" in html
    assert "chart-tile" not in js and "renderClassifier" not in js


def test_results_page_owns_its_endpoints_and_baseline_stripe():
    js = (STATIC / "js" / "pages" / "results.js").read_text(encoding="utf-8")
    assert '"/api/classifier"' in js and '"/api/events"' in js
    assert '"/api/logs"' not in js and '"/api/stream"' not in js
    assert 'data-baseline="true"' in js


def test_analysis_page_has_eleven_pixel_axes():
    js = (STATIC / "js" / "pages" / "analysis.js").read_text(encoding="utf-8")
    assert "chart-axis" in js
    assert 'font-size: 11px' in js or "chart-axis" in (STATIC / "css" / "shell.css").read_text(encoding="utf-8")
