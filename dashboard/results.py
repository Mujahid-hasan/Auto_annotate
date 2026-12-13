"""Formatted views for the Results and System pages - the stable import.

The views were split by page in slice S0 and live in
``results_classifier`` (Classifier Results and Analysis),
``results_export`` (Export), ``results_logs`` (Logs) and
``results_controls`` (Controls), on the shared helpers in
``results_shared``. This module re-exports the same names the endpoints and
the tests have always imported, so nothing outside had to change.
"""

from dashboard.results_shared import (
    number, score, signed, mean, spread, spread_text, percent, delta_view,
    prune, formatted, _unique, _clock, _age)
from dashboard.results_classifier import (
    AP_SENTENCE, RESULT_TABLE_NOTE, _seed_ap, _seed_values, _summary,
    EXTRA_METRICS, _confusion_counts, _accuracy, _metric_value,
    _format_metric, model_metrics, metrics_table, gate_failures,
    failed_models, _plain_label, rank_models, _ranking_row, ap_scale,
    ranking_chart, metric_columns, _baseline_entry, results_page,
    _generated_at, _estimator_text, _progress_line, SERIES_TONES,
    analysis_models, curve_points, _model_entries, _matrix_counts,
    _zero_matrix, _add_matrix, _matrix_view, confusion_summary,
    _metric_summary, LATENCY_KEYS, VRAM_KEYS, _axis, _vram_bar, analysis_page,
    _seed_line, classifier_settings)
from dashboard.results_export import (
    SOURCE_META, FILTER_LABELS, VALUE_LABELS, FORMAT_LABELS, export_sources,
    export_filters, export_defaults, _outcome, recent_exports, export_page,
    export_preview_view, export_written_view)
from dashboard.results_logs import (
    RANGE_OPTIONS, SEVERITY_WORDS, log_row, _history_view, logs_page,
    sources_page)
from dashboard.results_controls import (
    ACTION_META, GROUP_META, action_meta, action_view, action_groups,
    CHECK_LABELS, _check_value, _bounded_output, control_preview_view,
    control_result_view, controls_page)
