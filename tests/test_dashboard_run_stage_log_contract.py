"""UI contract for the run page's one stage presentation and structured log.

Design 3.3.2 / 3.5 (slice S6): the strip is the only stage presentation, the
reference holds the unique content of the old cards, and the log is a
structured view of events.jsonl - local times, a level badge, a stage column,
filters, follow-tail only while running, tracebacks as details - with the raw
JSON kept in its own section.
"""

from dashboard import config

STATIC = config.DASHBOARD_DIR / "static"
RUN_MODULES = ("experiment_run.js", "experiment_run_header.js",
               "experiment_run_viewer.js", "experiment_run_stages.js",
               "experiment_run_log.js")
RUN_JS = "\n".join((STATIC / "js" / "pages" / name).read_text(encoding="utf-8")
                  for name in RUN_MODULES)
STAGES_JS = (STATIC / "js" / "pages" /
             "experiment_run_stages.js").read_text(encoding="utf-8")
LOG_JS = (STATIC / "js" / "pages" /
          "experiment_run_log.js").read_text(encoding="utf-8")
CSS = (STATIC / "css" / "experiment-run.css").read_text(encoding="utf-8")


def test_the_strip_is_the_one_stage_presentation():
    # Tabs in pipeline order, every stage kept: one count line, no per-tab
    # state word, and the active stage's purpose is the single description.
    assert "stageTabs.stages" in STAGES_JS
    assert "stage-strip-count" in STAGES_JS
    assert '" of " + stages.length + " stages recorded"' in STAGES_JS
    assert 'stage.state === "recorded" ? "●" : "○"' in STAGES_JS
    assert "stage-strip-state" not in STAGES_JS
    assert "stage.state_label" not in STAGES_JS
    assert "stage-purpose-line" in STAGES_JS
    # The output panel names the stage and keeps the honest empty sentence.
    assert '"<h4>" + esc(stage.title) + " output</h4>"' in STAGES_JS
    assert "No output was recorded for this stage in this run." in STAGES_JS
    # The old duplicate cards are not in the main flow.
    assert "stage-cards" not in RUN_JS
    assert "stageCardsHtml(" not in RUN_JS


def test_the_reference_holds_the_unique_stage_content():
    # Definitions, checker questions and the not-recorded chips, collapsed.
    assert 'id="stage-reference"' in STAGES_JS
    assert "checker-definitions" in STAGES_JS
    assert "stage-missing-chip" in STAGES_JS
    assert "definitionHtml" in STAGES_JS


def test_the_log_is_a_structured_view_of_the_events():
    assert 'id="log-header"' in LOG_JS
    assert 'id="log-level"' in LOG_JS
    assert 'id="log-stage"' in LOG_JS
    assert "Follow tail" in LOG_JS
    assert 'id="log-follow-label"' in LOG_JS
    # One row: local time, level badge, stage column, message.
    assert "clock(row.ts)" in LOG_JS
    assert 'class="log-level"' in LOG_JS
    assert "log-stage" in LOG_JS
    assert "messageHtml(row.message)" in LOG_JS
    # The timestamps are converted to the reader's local time.
    assert "getHours()" in RUN_JS


def test_a_multi_line_message_is_a_details_with_its_first_line_as_summary():
    assert 'class="log-message"' in LOG_JS
    assert "lines[0]" in LOG_JS
    assert "lines.slice(1)" in LOG_JS
    assert "split(\"\\n\")" in LOG_JS


def test_follow_tail_exists_only_while_the_run_is_running():
    assert "S.detail.status === \"running\"" in LOG_JS
    assert "label.hidden = !isRunning()" in LOG_JS
    assert "#log-follow-label[hidden]" in CSS


def test_raw_json_stays_out_of_the_log():
    log_only = LOG_JS.split("function renderRawDetails", 1)[0]
    assert "JSON.stringify" not in log_only
    assert "Raw artifacts" in LOG_JS
    assert 'id="raw-artifacts"' in LOG_JS
    # The log table keeps its sticky header and no min/avg/max summary.
    assert "position: sticky" in CSS
    assert "min/avg/max" not in LOG_JS
