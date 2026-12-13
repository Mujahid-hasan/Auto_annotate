"""UI contract for the experiment viewer (P1 list, P2 frame viewer, sidebar).

These assert the current architecture: the list is EXPERIMENTS with runs
nested and timed, the frame viewer has exactly two server-defined tabs and one
legend, the recorded panel is collapsed, and the Experiment sidebar entry
comes from the one route manifest (never a second list in shell.js).
"""

from dashboard import config, routes

STATIC = config.DASHBOARD_DIR / "static"
LIST_JS = (STATIC / "js" / "pages" / "experiment.js").read_text(encoding="utf-8")
# The run page's render is split into four modules registered by
# experiment_run.js; the contract is read across all five files.
RUN_JS_FILES = ("experiment_run.js", "experiment_run_header.js",
                "experiment_run_viewer.js", "experiment_run_stages.js",
                "experiment_run_log.js")
RUN_JS = "\n".join((STATIC / "js" / "pages" / name).read_text(encoding="utf-8")
                  for name in RUN_JS_FILES)
SHARED_JS = (STATIC / "js" / "experiment.js").read_text(encoding="utf-8")
SHELL_JS = (STATIC / "js" / "shell.js").read_text(encoding="utf-8")
# The run page's styles are split out of the shared experiment.css.
CSS = "\n".join((STATIC / "css" / name).read_text(encoding="utf-8")
               for name in ("experiment.css", "experiment-run.css"))


# --- Sidebar -----------------------------------------------------------------

def test_the_experiment_entry_is_in_the_one_manifest():
    nav = {page["route"]: page for page in routes.NAV_PAGES}
    assert "/experiment" in nav
    assert nav["/experiment"]["group"] == "Experiment"
    assert "/experiment/compare" in nav
    # The run detail needs a run id: routed but not in the nav.
    assert "/experiment/run" in routes.PAGE_FILES
    assert "/experiment/run" not in nav


def test_the_shell_does_not_hardcode_the_navigation():
    """The rail renders /api/nav: adding a page is one manifest edit."""
    assert "NAV.pages" in SHELL_JS
    assert '"/experiment"' not in SHELL_JS


def test_the_run_page_loads_the_split_modules_and_its_stylesheet():
    html = (config.DASHBOARD_DIR / "experiment_pages" /
            "experiment_run.html").read_text(encoding="utf-8")
    for name in RUN_JS_FILES:
        assert f"js/pages/{name}" in html, name
    assert "css/experiment-run.css" in html
    # The orchestrator that defines the shared surface loads before the
    # modules that register on it.
    assert html.index("js/pages/experiment_run.js") < html.index(
        "js/pages/experiment_run_header.js")


# --- P1: experiments, not runs ----------------------------------------------

def test_the_list_reads_the_experiment_tree():
    assert '"/api/experiment/experiments"' in LIST_JS
    assert "experiment-group" in LIST_JS
    assert "experiment-run" in LIST_JS
    assert "run.display" in LIST_JS or "run.display ||" in LIST_JS
    # The owner's item 1: every run shows its name AND its time.
    assert "Ex.shortRunId(run.run_id)" in LIST_JS
    assert "d.started_at" in LIST_JS
    assert "experiment.latest_time" in LIST_JS
    # Experiment -> arm tabs -> version sub-tabs, only when there is a choice.
    assert "arm-tabs" in LIST_JS
    assert "version-tabs" in LIST_JS
    assert "show_versions" in LIST_JS
    # The old flat table and its duplicate filters are gone.
    assert "runs-table" not in LIST_JS
    assert "arm-filter" not in LIST_JS
    assert "split-filter" not in LIST_JS


def test_the_list_is_url_addressable():
    assert "new URLSearchParams(location.search)" in LIST_JS
    assert 'params.get("experiment")' in LIST_JS
    assert "history.replaceState" in LIST_JS
    assert 'searchParams.set("experiment"' in LIST_JS


# --- P2: the frame viewer ----------------------------------------------------

def test_exactly_two_tabs_come_from_the_server():
    assert "matchView.tabs" in RUN_JS
    assert "viewerTab" in RUN_JS
    # No third tab is invented on the page: the tab list is the server's.
    assert 'data-tab="ground_truth"' not in RUN_JS
    assert 'data-tab="result"' not in RUN_JS


def test_one_legend_vocabulary_and_no_legend_list():
    # One legend vocabulary: colour = outcome, line style = source/decision.
    assert "matchLegendHtml" in SHARED_JS
    assert "legend-style" in SHARED_JS
    # The run page prints no separate legend list: each toggle carries its
    # swatch instead.
    assert "matchLegendHtml" not in RUN_JS
    assert 'id="match-legend"' not in RUN_JS
    assert "overlay-swatch" in RUN_JS
    # Slicing windows are no longer drawn on the image.
    assert "tile-window" not in RUN_JS
    assert "tile-window" not in CSS
    # The old second (decision colour) legend is gone.
    assert "legend-swatch" not in RUN_JS
    assert "legend-kept" not in RUN_JS


def test_every_outcome_has_its_own_style_from_the_server():
    # The style vocabulary is Python's (outcomes.MATCH_LEGEND); the page only
    # copies data-style from the payload.
    assert "entry.style" in RUN_JS
    assert "data-style=" in RUN_JS
    for style in ("accurate", "position", "class", "extra", "missed",
                  "unjudged", "kept", "dropped", "gold"):
        assert '[data-style="%s"]' % style in CSS, style
    # Thin, non-scaling outlines only.
    assert "vector-effect: non-scaling-stroke" in CSS
    assert "stroke-width: 1.6" in CSS
    assert "fill: none" in CSS


def test_the_filmstrip_shows_every_frame():
    assert "filmstripHtml(S.detail.gallery)" in RUN_JS
    assert "frame-filmstrip" in RUN_JS
    assert "gallery.items" in RUN_JS
    assert "aria-pressed" in RUN_JS
    assert "max=320" in RUN_JS
    assert ".exp-filmstrip" in CSS
    # The filmstrip is the only frame selector: the old select is gone.
    assert 'id="frame-select"' not in RUN_JS
    assert "exp-frame-pick" not in RUN_JS
    # The gallery is the plain preview: no second box layer, no legend.
    assert RUN_JS.count("?plain=1") >= 2


def test_the_viewer_keyboard_map_is_the_documented_one():
    # Design 3.6: frame steps, run steps, view, tabs, tiling, shortcut list.
    for key in ('"ArrowLeft"', '"ArrowRight"', '"Home"', '"End"', '"[":',
                '"]":', '"f": case "F"', '"1":', '"+": case "="',
                '"g": case "G"', '"r": case "R"', '"t": case "T"', '"?"'):
        assert key in RUN_JS, key
    # Ignored while focus is in a field or on a summary.
    assert 'target.closest("input, select, textarea, summary' in RUN_JS
    # The shortcut list is the one place the map is printed.
    assert "Keyboard shortcuts" in RUN_JS


def test_the_stage_strip_lists_the_pipeline_above_the_image():
    assert 'id="stage-strip"' in RUN_JS
    assert 'id="stage-purpose-line"' in RUN_JS
    assert 'id="stage-output"' in RUN_JS
    assert "stageTabs.stages" in RUN_JS
    assert "selectStage" in RUN_JS
    # The strip is rendered before the preview figure in the page source.
    assert RUN_JS.index('id="stage-strip"') < RUN_JS.index('class="exp-preview"')
    assert ".stage-strip button" in CSS


def test_truth_and_output_are_master_toggles():
    assert "masterState" in RUN_JS
    assert "master-toggle" in RUN_JS
    assert "tab.masters" in RUN_JS
    assert 'data-master=' in RUN_JS
    assert ".master-toggle" in CSS


def test_zero_count_toggles_stay_in_the_row_disabled():
    # A category with count 0 keeps its tick box, disabled, instead of
    # disappearing (the owner asked where the boxes went).
    assert "toggle.disabled" in RUN_JS
    assert "disabled" in RUN_JS
    assert "is-empty" in RUN_JS
    assert ".overlay-toggle.is-empty" in CSS


def test_full_detail_is_an_explicit_viewer_mode():
    assert 'id="preview-full"' in RUN_JS
    assert "full=1" in RUN_JS
    assert "detailPending" in RUN_JS
    assert 'id="preview-detail-state"' in RUN_JS
    # Full detail never reaches the gallery: its tiles stay small.
    assert "max=320" in RUN_JS
    assert ".exp-detail-toggle" in CSS
    assert ".exp-detail-state" in CSS


def test_per_image_stats_are_rendered_from_the_server():
    assert 'id="frame-stats"' in RUN_JS
    assert "matchView.stats" in RUN_JS
    assert "frame-stat" in RUN_JS
    assert ".exp-frame-stats" in CSS


def test_the_list_has_no_stage_narrative():
    # The per-experiment narrative endpoint is removed: stages and the scored
    # result live on the run page, so the list never fetches or prints them.
    assert "EXPERIMENTS_PATH +" not in LIST_JS
    assert "stageCardsHtml" not in LIST_JS
    assert "payload.result" not in LIST_JS


def test_the_recorded_panel_is_collapsed_by_default():
    assert 'id="recorded-details"' in RUN_JS
    assert 'id="recorded-details" open' not in RUN_JS
    assert "<details class=\"exp-recorded\" id=\"recorded-details\">" in RUN_JS
    assert ".exp-recorded" in CSS


def test_the_viewer_uses_the_plain_preview_and_its_own_svg():
    assert '?plain=1' in RUN_JS
    # The slicing/tile rectangles and the PNG legend are not re-added.
    assert "tilingRects" not in RUN_JS
    assert "verifyRects" not in RUN_JS


def test_no_empty_chart_or_unrelated_hardware_card_is_left():
    # The recall chart had no data source and the disk card describes the
    # dashboard's drive, not the run.
    assert "chart-recall" not in RUN_JS
    assert "renderRecall" not in RUN_JS
    assert 'hwCard("disk"' not in RUN_JS


def test_the_definitions_come_with_the_run_payload():
    assert '"/api/experiment/definitions"' not in RUN_JS
    assert "loadDefinitions" not in RUN_JS
