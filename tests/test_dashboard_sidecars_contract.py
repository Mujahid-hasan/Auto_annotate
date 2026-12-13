"""UI contract for the P2 frame viewer (dashboard side, current split).

The renderer maps the server views to SVG rectangles and DOM controls and
formats nothing: every string it prints is built by dashboard/outcomes.py,
dashboard/sidecars.py or dashboard/experiment_view.py and served by the
allowlisted read endpoints. The run page's render is split into four modules
registered by experiment_run.js, so the page-wide assertions read all five
and the recorded-view assertions are scoped to the recorded-view section of
experiment_run_viewer.js; the viewport gestures (zoom/pan/fit) are client-side
view state and the rest of the page legitimately does its own chart geometry.
"""

from dashboard import config

STATIC = config.DASHBOARD_DIR / "static"
RUN_MODULES = ("experiment_run.js", "experiment_run_header.js",
               "experiment_run_viewer.js", "experiment_run_stages.js",
               "experiment_run_log.js")
JS = "\n".join((STATIC / "js" / "pages" / name).read_text(encoding="utf-8")
               for name in RUN_MODULES)
VIEWER_JS = (STATIC / "js" / "pages" /
             "experiment_run_viewer.js").read_text(encoding="utf-8")
# The run page's styles are split out of the shared experiment.css.
CSS = "\n".join((STATIC / "css" / name).read_text(encoding="utf-8")
               for name in ("experiment.css", "experiment-run.css"))
SHELL_CSS = (STATIC / "css" / "shell.css").read_text(encoding="utf-8")
SIDECARS_PY = (config.DASHBOARD_DIR / "sidecars.py").read_text(encoding="utf-8")
OUTCOMES_PY = (config.DASHBOARD_DIR / "outcomes.py").read_text(encoding="utf-8")
VIEW_PY = (config.DASHBOARD_DIR / "experiment_view.py").read_text(encoding="utf-8")


def recorded_section() -> str:
    return VIEWER_JS.split(
        "// --- Recorded view: tabs, toggles, summary and boxes", 1)[1].split(
        "// --- Keyboard map", 1)[0]


def test_the_page_owns_only_the_experiment_read_endpoints():
    section = recorded_section()
    assert '"/sidecars/"' in JS
    assert '"/outcomes/"' in JS
    for raw_file in ("tiles.jsonl", "verify_boxes.jsonl",
                     "gold_annotation.json", "gold_manifest.json"):
        assert raw_file not in JS, raw_file
    for other in ('"/api/stream"', '"/api/experiment/compare"',
                  '"/api/experiment/definitions"'):
        assert other not in section, other


def test_the_renderer_prints_the_server_view():
    section = recorded_section()
    for marker in ("matchView.tabs", "tab.summary", "tab.toggles",
                   # The legend list is gone: each toggle prints its server
                   # swatch style instead.
                   "swatchHtml(master)", "swatchHtml(toggle)",
                   "matchView.ground_truth",
                   "matchView.result", "matchView.missed", "entry.rect",
                   "entry.title", "entry.category", "entry.decision",
                   "view.canvas", "view.image.servable", "view.image.url",
                   "view.tiling", "view.verify", "view.filters", "view.notes",
                   "tiling.windows", "esc(tiling.meta)", "verify.rows",
                   "row.summary", "row.reply_display", "row.box_text",
                   "filters.classes", "filters.reasons",
                   "filters.clear_visible", "verify.counts"):
        assert marker in section, marker


def test_the_renderer_formats_nothing():
    section = recorded_section()
    for formatter in ("toFixed", "Intl.NumberFormat", "NumberFormat(",
                      "parseFloat", "Math.round", "Math.min", "Math.max"):
        assert formatter not in section, formatter
    assert '"null"' not in section
    assert "not_measured" not in section


def test_untrusted_strings_are_escaped():
    section = recorded_section()
    for marker in ("esc(tiling.meta)", "esc(row.summary)",
                   "esc(row.reply_display)", "esc(row.box_text)",
                   "esc(option.label)", "esc(note)",
                   "esc(row.outcome_label)", "esc(verify.reason)",
                   "esc(tab.label)", "esc(toggle.label)", "esc(entry.title"):
        assert marker in section, marker


def test_overlay_svg_is_drawn_in_the_frame_coordinate_space():
    section = recorded_section()
    assert 'overlay.setAttribute("viewBox"' in section
    assert 'preserveAspectRatio", "none"' in section
    assert 'class="match-box"' in section
    assert 'data-category="' in section
    assert 'data-decision="' in section
    assert 'data-style="' in section


def test_styles_are_scoped_to_the_experiment_stylesheet():
    for selector in (".exp-overlay", ".match-box", ".exp-preview-frame",
                     ".sidecar-row", ".sidecar-notes", ".exp-tabs",
                     ".overlay-toggle", ".stage-missing-chip", ".experiment-group",
                     ".exp-recorded"):
        assert selector in CSS, selector
        assert selector not in SHELL_CSS, selector


def test_the_python_side_owns_the_parsing_and_keeps_the_contract():
    for marker in ("def _read_sidecar", "def validate_verify_row",
                   "def validate_tile_row", "def map_box", "def map_window",
                   "def resolve_canvas", "def filter_verify_rows",
                   "def build_frame_view"):
        assert marker in SIDECARS_PY, marker
    assert "from scripts" not in SIDECARS_PY
    assert "import scripts" not in SIDECARS_PY
    assert "REPLY_MAX_CHARS = 200" in SIDECARS_PY
    # Malformed rows are counted, never raised on.
    assert "skipped" in SIDECARS_PY and "first_problem" in SIDECARS_PY
    # Outcomes: the gold files are read-only inputs, never written.
    for marker in ("def iou", "def normalize_box", "def gold_from_payloads",
                   "def build_outcome_view", "IOU_THRESHOLD = 0.5",
                   "POSITION_FLOOR = 0.1", "def classify_predictions",
                   "def match_summary", "def build_match_view",
                   "MATCH_LEGEND"):
        assert marker in OUTCOMES_PY, marker
    assert "write_text" not in OUTCOMES_PY
    assert "open(" not in OUTCOMES_PY
    # The experiment identity, time labels and staged narrative are pure too.
    for marker in ("STAGE_ORDER", "STAGE_INFO", "STAGE_DEFINITIONS",
                   "def time_label", "def experiment_key", "def group_runs",
                   "def build_stage_view", "def summarize_tiles",
                   "def summarize_verify", "def purpose_line"):
        assert marker in VIEW_PY, marker
    assert "Path(" not in VIEW_PY
    assert "open(" not in VIEW_PY
