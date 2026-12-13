"""Classifier Results and Analysis page contracts (all-pages UX slice S7).

The views are unit-tested in test_results.py; these read the two page modules
and prove the rendering rules the spec fixes: no metric definition in the
header, one help details, the primary table named for what it is, notes
collapsed behind their count, model names linking to Analysis, and Analysis
reading its model from the URL and setting the breadcrumb.
"""

from dashboard import config

STATIC = config.DASHBOARD_DIR / "static"


def read(relative):
    return (STATIC / relative).read_text(encoding="utf-8")


def test_results_header_prints_no_metric_definition():
    js = read("js/pages/results.js")
    # The definition is rendered only inside the help details, never as a
    # header paragraph of its own.
    assert 'class="ap-help"' in js
    assert "help_summary" in js
    header = js.split('<header class="page-heading">')[1].split("</header>")[0]
    assert "view.metric_sentence" not in header
    help_block = js.split('class="ap-help"')[1].split("</details>")[0]
    assert "view.metric_sentence" in help_block


def test_results_names_the_primary_table_for_what_it_is():
    js = read("js/pages/results.js")
    assert "view.primary_title" in js
    assert "frozen production recipe" not in js


def test_results_notes_collapse_behind_their_count():
    js = read("js/pages/results.js")
    assert 'class="page-notes"' in js
    assert "Notes (${notes.length})" in js
    assert "view.note" in js
    # The notes moved into one disclosure, not printed under their sections.
    assert '<p class="chart-note">${esc(view.failed_note)}' not in js
    assert '<p class="page-note">${esc(view.note)}' not in js


def test_results_model_names_link_to_the_analysis_page():
    js = read("js/pages/results.js")
    assert 'ANALYSIS_HREF + "?model=" + encodeURIComponent(model)' in js
    assert "modelLink(row.model)" in js


def test_results_links_analysis_from_the_filter_row():
    js = read("js/pages/results.js")
    toolbar = js.split('class="rank-toolbar"')[1].split("</div>")[0]
    assert "analysis-link" in toolbar
    assert "Open the analysis view" in toolbar


def test_results_threshold_curves_collapse_with_count_and_age():
    js = read("js/pages/results.js")
    assert '<details class="results-curves" id="results-curves">' in js
    assert "charts.length" in js
    assert "block-age" in js
    # The drilldown is still inside the section.
    assert 'id="curve-all"' in js


def test_analysis_reads_the_model_from_the_url():
    js = read("js/pages/analysis.js")
    assert 'new URLSearchParams(window.location.search).get("model")' in js
    assert "syncUrl(selected)" in js


def test_analysis_sets_the_breadcrumb_back_to_results():
    js = read("js/pages/analysis.js")
    assert "setBreadcrumb([" in js
    assert '{ label: "Classifier results", href: RESULTS_HREF }' in js
