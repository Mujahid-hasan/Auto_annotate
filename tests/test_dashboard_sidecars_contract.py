"""UI contract for the P2 frame inspector (dashboard side, current split).

The renderer maps the server views (the tiling/verify overlay and the box
outcomes) to SVG rectangles and DOM rows and formats nothing: every string it
prints is built by dashboard/sidecars.py or dashboard/outcomes.py and served by
the allowlisted read endpoints. These assertions are scoped to that section of
experiment_run.js, because the rest of the page legitimately does its own
chart geometry.
"""

from dashboard import config

STATIC = config.DASHBOARD_DIR / "static"
JS = (STATIC / "js" / "pages" / "experiment_run.js").read_text(encoding="utf-8")
CSS = (STATIC / "css" / "experiment.css").read_text(encoding="utf-8")
SHELL_CSS = (STATIC / "css" / "shell.css").read_text(encoding="utf-8")
SIDECARS_PY = (config.DASHBOARD_DIR / "sidecars.py").read_text(encoding="utf-8")
OUTCOMES_PY = (config.DASHBOARD_DIR / "outcomes.py").read_text(encoding="utf-8")


def sidecar_section() -> str:
    return JS.split("// --- Frame overlay, outcomes and checker definitions", 1)[1].split(
        "// --- Log ---", 1)[0]


def test_the_page_owns_only_the_experiment_read_endpoints():
    section = sidecar_section()
    assert '"/sidecars/"' in section
    assert '"/outcomes/"' in section
    for raw_file in ("tiles.jsonl", "verify_boxes.jsonl",
                     "gold_annotation.json", "gold_manifest.json"):
        assert raw_file not in JS, raw_file
    for other in ('"/api/stream"', '"/api/experiment/compare"'):
        assert other not in section, other


def test_the_renderer_prints_the_server_view():
    section = sidecar_section()
    for marker in ("view.canvas", "view.image.servable", "view.image.url",
                   "view.tiling", "view.verify", "view.filters", "view.notes",
                   "tiling.windows", "window.label", "verify.rows",
                   "row.summary", "row.reply_display", "row.box_text",
                   "filters.classes", "filters.reasons",
                   "filters.clear_visible", "verify.counts"):
        assert marker in section, marker


def test_the_renderer_formats_nothing():
    section = sidecar_section()
    for formatter in ("toFixed", "Intl.NumberFormat", "NumberFormat(",
                      "parseFloat", "Math.round", "Math.min", "Math.max"):
        assert formatter not in section, formatter
    assert '"null"' not in section
    assert "not_measured" not in section


def test_untrusted_strings_are_escaped():
    section = sidecar_section()
    for marker in ("esc(window.label)", "esc(row.summary)",
                   "esc(row.reply_display)", "esc(row.box_text)",
                   "esc(option.label)", "esc(note)",
                   "esc(row.outcome_label)", "esc(verify.reason)",
                   "esc(entry.feature_question"):
        assert marker in section, marker


def test_overlay_svg_is_drawn_in_the_frame_coordinate_space():
    section = sidecar_section()
    assert 'overlay.setAttribute("viewBox"' in section
    assert 'preserveAspectRatio", "none"' in section
    assert 'class="tile-window"' in section
    assert 'class="verify-box"' in section
    assert 'data-decision="' in section


def test_styles_are_scoped_to_the_experiment_stylesheet():
    for selector in (".exp-overlay", ".tile-window", ".verify-box",
                     ".exp-preview-frame", ".sidecar-row", ".sidecar-notes"):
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
                   "def build_outcome_view", "IOU_THRESHOLD = 0.5"):
        assert marker in OUTCOMES_PY, marker
    assert "write_text" not in OUTCOMES_PY
    assert "open(" not in OUTCOMES_PY
