"""Unit tests for the five Results/System page views (dashboard/results.py).

Every pure formatter, aggregation rule and state is proven here; the browser
check only proves the rendering. The banned-string guard asserts the stronger
property the pages rely on: the payload itself never contains a placeholder, so
a renderer cannot print one.
"""

import json
from datetime import datetime, timezone

import pytest

from dashboard import results, runs

NOW = "2026-12-10T08:00:00+00:00"
BANNED = ("null", "not_measured", "NaN", "undefined")


def assert_clean(view):
    text = json.dumps(view)
    for word in BANNED:
        assert word not in text, (word, text[:400])


def classifier_row(model, table="primary", seed=1337, ap=None, label=None,
                   in_flight=False, **metrics):
    row = {"model": model, "table": table, "seed": seed, "in_flight": in_flight,
           "label": label, "metrics": dict(metrics)}
    if ap is not None:
        row["metrics"]["AP_PR_AUC"] = ap
    return row


def result_payload(rows, chart=None, baseline=None):
    payload = {
        "status": "complete",
        "rows": rows,
        "baseline": baseline or {"model": "resnet18", "label": "current baseline"},
        "split_id": "8c545820d0e0270288c00a076c2515aa0180b2e6fb48386e5c0bf5751e9c7723",
        "generated_at": "2026-11-27T07:02:12Z",
        "source_path": r"G:\repo\reports\model_comparison\excavator\results.json",
        "metric_estimators": {"AP": {"name": "pinned step-AP v1",
                                     "sklearn_equivalent": "average_precision_score"}},
    }
    for field, value in (chart or {}).items():
        payload[field] = value
    return payload


def chart_entry(payload):
    return {"key": "x", "payload": payload}


# --- shared helpers ----------------------------------------------------------

def test_number_only_accepts_finite_reals():
    assert results.number(3) == 3.0
    assert results.number(1.5) == 1.5
    for bad in (True, "3", None, float("nan"), float("inf")):
        assert results.number(bad) is None


def test_score_and_signed_format_fixed_width():
    assert results.score(0.274161) == "0.274"
    assert results.score(None) is None
    assert results.signed(0.3904) == "+0.390"
    assert results.signed(-0.0251) == "-0.025"
    assert results.signed(0.0001) == "0.000"
    assert results.signed(None) is None


def test_spread_text_is_never_a_fake_range():
    assert results.spread_text(0.5, 0.4, 0.6) == "0.500 (0.400-0.600)"
    assert results.spread_text(0.5, 0.5, 0.5) == "0.500"
    assert results.spread_text(0.5, None, None) == "0.500"
    assert results.spread_text(None, 0.1, 0.2) is None


def test_percent_maps_onto_the_fixed_domain_and_clamps():
    assert results.percent(0.25) == 25.0
    assert results.percent(2.0) == 100.0
    assert results.percent(-1.0) == 0.0
    assert results.percent(None) is None
    assert results.percent(0.5, 0.5, 0.5) is None


def test_delta_view_names_better_and_worse():
    assert results.delta_view(0.25) == {"text": "+0.250", "word": "better", "tone": "ok"}
    assert results.delta_view(-0.25) == {"text": "-0.250", "word": "worse", "tone": "error"}
    assert results.delta_view(0.0)["word"] == "same"
    assert results.delta_view(0.25, higher_is_better=False)["word"] == "worse"
    assert results.delta_view(None) is None


def test_prune_drops_unknown_values_but_keeps_zero_and_false():
    assert results.prune({"a": None, "b": 0, "c": False, "d": "x"}) == {
        "b": 0, "c": False, "d": "x"}
    assert results.prune({"a": {"b": None, "c": [1, None]}}) == {"a": {"c": [1]}}


# --- Classifier Results ------------------------------------------------------

def test_rank_models_groups_by_model_and_table_over_seeds():
    rows = [
        classifier_row("a", seed=1, ap=0.4),
        classifier_row("a", seed=2, ap=0.6),
        classifier_row("b", seed=1, ap=0.5),
        classifier_row("a", "secondary", seed=1, ap=0.9, label="secondary: tuned a"),
        classifier_row("c", seed=1),  # no AP: never ranked as zero
    ]
    ranked = results.rank_models(rows, baseline_model="b")
    assert [(entry["model"], entry["table"]) for entry in ranked] == [
        ("a", "secondary"), ("a", "primary"), ("b", "primary")]
    primary_a = next(e for e in ranked if e["model"] == "a" and e["table"] == "primary")
    assert primary_a["ap_mean"] == pytest.approx(0.5)
    assert primary_a["ap_min"] == 0.4 and primary_a["ap_max"] == 0.6
    assert primary_a["seed_count"] == 2
    baseline = next(e for e in ranked if e["model"] == "b")
    assert baseline["is_baseline"] is True


def test_rank_models_keeps_spread_and_seed_rows():
    ranked = results.rank_models([
        classifier_row("a", seed=1337, ap=0.2),
        classifier_row("a", seed=1338, ap=0.4),
    ], baseline_model="a")
    entry = ranked[0]
    assert [row["seed"] for row in entry["seed_rows"]] == ["1337", "1338"]
    assert entry["seed_rows_text"] == "1337: 0.200 · 1338: 0.400"
    assert entry["ap_min"] == pytest.approx(0.2)
    assert entry["ap_max"] == pytest.approx(0.4)


def test_results_page_ranks_the_primary_table_and_pins_the_baseline():
    rows = [classifier_row("best", seed=s, ap=0.9) for s in (1, 2, 3)] + \
           [classifier_row("resnet18", seed=s, ap=0.3) for s in (1, 2, 3)] + \
           [classifier_row("mid", seed=1, ap=0.5)]
    view = results.results_page(result_payload(rows), settings={}, now=NOW)
    assert view["state"] == "data"
    assert view["ranking"][0]["model"] == "best"
    assert view["chart"]["rows"][0]["model"] == "resnet18"
    assert view["chart"]["rows"][0]["is_baseline"] is True
    assert view["chart"]["rows"][0]["rank_label"] == "baseline"
    baseline = next(row for row in view["ranking"] if row["is_baseline"])
    assert baseline["delta_word"] == "reference"
    top = view["ranking"][0]
    assert top["delta_word"] == "better" and top["delta_tone"] == "ok"
    assert top["delta_text"] == "+0.600"
    assert top["seed_dots"][0]["left_pct"] == 90.0
    assert_clean(view)


def test_results_header_states_the_subject_and_keeps_the_definition_in_help():
    view = results.results_page(result_payload([classifier_row("a", ap=0.5)]),
                                now=NOW)
    assert view["subline"] == "Mean AP over seeds · higher is better"
    assert view["help_summary"] == "AP definition"
    assert view["metric_sentence"].startswith("AP (average precision)")
    # The long definition is no longer part of the header line.
    assert "area under" not in view["subline"]
    assert "seeds each model ran" not in view["subline"]


def test_results_names_the_primary_table_for_what_it_is():
    view = results.results_page(result_payload([classifier_row("a", ap=0.5)]),
                                now=NOW)
    assert view["primary_title"] == "Primary ranking"
    assert "frozen" not in view["primary_title"].lower()


def test_results_filter_count_names_its_unit_and_keeps_the_note():
    view = results.results_page(result_payload([classifier_row("a", ap=0.5)]),
                                now=NOW)
    assert view["filter"]["count_template"] == "{shown} of {total} models"
    assert view["note"]  # the note still exists; the page collapses it


def test_results_page_separates_the_secondary_ablations():
    rows = [classifier_row("a", seed=1, ap=0.5),
            classifier_row("a", "secondary", seed=1, ap=0.5,
                           label="secondary: tuned a, 2-layer head")]
    view = results.results_page(result_payload(rows), now=NOW)
    assert [row["model"] for row in view["ranking"]] == ["a"]
    assert [row["model"] for row in view["secondary"]] == ["a"]
    assert view["secondary"][0]["label"].startswith("Tuned a")


def test_results_page_empty_state_teaches_when_no_result_exists():
    for payload in (None, result_payload([]),
                    dict(result_payload([classifier_row("a", ap=0.5)]),
                         status="failed")):
        view = results.results_page(payload, now=NOW)
        assert view["state"] == "empty"
        assert "No scored model results" in view["empty"]["title"]
        assert view["empty"]["what"] and view["empty"]["why"]
        assert view["empty"]["actions"]
        assert_clean(view)


def test_results_page_progress_status_is_fixed_vocabulary_only():
    payload = result_payload([classifier_row("a", ap=0.5)])
    view = results.results_page(payload, progress={"status": "complete"}, now=NOW)
    assert view["progress"]["text"] == "The comparison finished"
    view = results.results_page(payload, progress={"status": "weird"}, now=NOW)
    assert "progress" not in view


def test_results_page_running_state_and_in_flight_rows():
    rows = [classifier_row("a", ap=0.5),
            classifier_row("b", in_flight=True)]
    payload = dict(result_payload(rows), status="running")
    view = results.results_page(payload, now=NOW)
    assert view["state"] == "running"
    assert view["running_note"]
    assert view["in_flight"] == [{"model": "b", "state": "in flight - not yet scored"}]


def test_ranking_chart_caps_rows_and_keeps_the_baseline():
    rows = [classifier_row(f"m{i}", seed=1, ap=i / 40) for i in range(20)]
    payload = result_payload(rows, baseline={"model": "m0",
                                             "label": "current baseline"})
    view = results.results_page(payload, now=NOW)
    chart = view["chart"]
    assert chart["cap"] == 15
    assert len(chart["rows"]) == 16  # baseline + 15
    assert chart["hidden"] == 4
    assert chart["show_more_label"] == "Show all 20 models"
    assert chart["rows"][0]["is_baseline"] is True


def test_ap_scale_is_the_metrics_real_domain():
    scale = results.ap_scale()
    assert [tick["label"] for tick in scale["ticks"]] == [
        "0.00", "0.25", "0.50", "0.75", "1.00"]
    assert scale["ticks"][1]["left_pct"] == 25.0


def test_metric_columns_are_named_and_explained():
    columns = results.metric_columns({"metric_columns": ["AP_PR_AUC",
                                                         "AP_delta_vs_baseline",
                                                         "unknown_metric"]})
    assert columns[0]["short"] == "AP (PR-AUC)"
    assert columns[0]["label"].startswith("The ranking score")
    assert columns[1]["short"] == "Delta AP vs baseline"
    assert all(column["help"] for column in columns)
    assert columns[2]["short"] == "unknown_metric"
    assert columns[2]["label"] == "unknown metric"


# --- Classifier Analysis -----------------------------------------------------

def test_analysis_models_prefers_primary_rows_and_ranks_by_mean_ap():
    rows = [
        classifier_row("a", seed=1, ap=0.2),
        classifier_row("a", "secondary", seed=1, ap=0.9),
        classifier_row("b", seed=1, ap=0.5),
        classifier_row("c", seed=1),  # no AP: not listed
    ]
    models = results.analysis_models(rows, baseline_model="b")
    assert [entry["model"] for entry in models] == ["b", "a"]
    assert models[0]["rank_text"] == "Rank 1 of 2 by mean AP"
    assert models[0]["is_baseline"] is True
    assert models[1]["table"] == "primary"
    assert models[1]["ap_mean"] == pytest.approx(0.2)


def test_curve_points_reads_both_shapes_skips_bad_and_clamps():
    assert results.curve_points([{"precision": 0.5, "recall": 0.25}]) == [[0.25, 0.5]]
    assert results.curve_points([[0.5, 0.75]]) == [[0.5, 0.75]]
    assert results.curve_points([{"precision": "x", "recall": 1}, None, [1]]) == []
    assert results.curve_points([[-1, 2]]) == [[0.0, 1.0]]
    assert results.curve_points({"points": [[0.1, 0.2]]}) == [[0.1, 0.2]]
    assert results.curve_points("nope") == []


def test_curve_points_caps_deterministically_keeping_the_ends():
    points = [{"precision": i / 999, "recall": i / 999} for i in range(1000)]
    capped = results.curve_points(points, cap=10)
    assert len(capped) == 10
    assert capped[0] == [0.0, 0.0]
    assert capped[-1] == [1.0, 1.0]
    assert capped == results.curve_points(points, cap=10)


def test_confusion_summary_sums_seeds_and_keeps_per_seed():
    entries = [
        ("m|primary|1337", {"pooled": {"TP": 1, "FP": 2, "FN": 3, "TN": 4},
                            "per_site": {"s1": {"TP": 1, "FP": 0, "FN": 0, "TN": 0}}}),
        ("m|primary|1338", {"pooled": {"TP": 10, "FP": 20, "FN": 30, "TN": 40},
                            "per_site": {"s1": {"TP": 2, "FP": 0, "FN": 0, "TN": 0},
                                         "s2": {"TP": 3, "FP": 0, "FN": 0, "TN": 0}}}),
    ]
    view = results.confusion_summary(entries)
    names = [block["name"] for block in view["blocks"]]
    assert names == ["Pooled over seeds", "s1", "s2"]
    pooled = view["blocks"][0]
    counts = {cell["key"]: cell["count"] for cell in pooled["cells"]}
    assert counts == {"TP": "11", "FP": "22", "FN": "33", "TN": "44"}
    assert pooled["cells"][0]["share"] == "10.0%"
    s1 = next(block for block in view["blocks"] if block["name"] == "s1")
    assert {cell["key"]: cell["count"] for cell in s1["cells"]}["TP"] == "3"
    assert [row["seed"] for row in view["per_seed"]] == ["1337", "1338"]
    assert view["seed_count"] == 2


def test_confusion_summary_omits_nothing_measured():
    view = results.confusion_summary([("m|primary|1337", {})])
    assert view["blocks"] == [] and view["per_seed"] == []


def test_metric_summary_means_and_omits_unknown():
    entries = [("m|primary|1", {"p50_ms": 10.0, "p90_ms": None}),
               ("m|primary|2", {"p50_ms": 20.0})]
    rows = results._metric_summary(entries, results.LATENCY_KEYS)
    p50 = next(row for row in rows if row["id"] == "p50")
    assert p50["value_text"] == "15.00 (10.00-20.00) ms"
    assert p50["mean"] == 15.0
    assert not any(row["id"] == "p90" for row in rows)


def _analysis_payload(rows=None, seed_values=(0.2, 0.4, 0.6)):
    rows = rows or [classifier_row("model_a", seed=s, ap=ap)
                    for s, ap in zip((1337, 1338, 1339), seed_values)] + \
        [classifier_row("resnet18", seed=1337, ap=0.1)]
    chart = {
        "pr_curves": {f"model_a|primary|{s}": [
            {"precision": 0.5, "recall": 0.5}] for s in (1337, 1338, 1339)},
        "confusion_matrices": {
            "model_a|primary|1337": {"pooled": {"TP": 1, "FP": 2, "FN": 3, "TN": 4}},
            "model_a|primary|1338": {"pooled": {"TP": 10, "FP": 20, "FN": 30, "TN": 40}},
            "model_a|primary|1339": {"pooled": {"TP": 100, "FP": 200, "FN": 300, "TN": 400}},
        },
        "latency": {f"model_a|primary|{s}": {"p50_ms": value}
                    for s, value in ((1337, 5.0), (1338, 7.0), (1339, 9.0))},
        "vram": {f"model_a|primary|{s}": {"peak_allocated_MiB": value,
                                          "peak_reserved_MiB": value * 2}
                 for s, value in ((1337, 100.0), (1338, 300.0), (1339, 500.0))},
    }
    return result_payload(rows, chart=chart)


def test_analysis_page_consolidates_one_model_across_seeds():
    view = results.analysis_page(_analysis_payload(), now=NOW)
    assert view["state"] == "data"
    assert view["header"]["model"] == "model_a"
    assert view["header"]["ap_text"] == "0.400"
    assert view["header"]["spread_text"] == "0.400 (0.200-0.600)"
    assert view["why"] == ("Mean AP 0.400 - 0.300 above the baseline (0.100).")
    assert [series["label"] for series in view["pr"]["series"]] == [
        "Seed 1337", "Seed 1338", "Seed 1339"]
    assert len(view["confusion"]["blocks"]) == 1
    assert {cell["key"]: cell["count"] for cell in view["confusion"]["blocks"][0]["cells"]} == {
        "TP": "111", "FP": "222", "FN": "333", "TN": "444"}
    p50 = next(row for row in view["latency"]["rows"] if row["id"] == "p50")
    assert p50["value_text"] == "7.00 (5.00-9.00) ms"
    alloc = next(row for row in view["vram"]["rows"] if row["id"] == "alloc")
    assert alloc["value_text"] == "300.00 (100.00-500.00) MiB"
    assert len(view["per_seed"]["rows"]) == 3
    assert view["per_seed"]["rows"][0]["matrix"]["cells"][0]["count"] == "1"
    assert_clean(view)


def test_analysis_page_has_no_machine_ids_in_its_titles():
    view = results.analysis_page(_analysis_payload(), now=NOW)
    titles = [view["pr"]["title"], view["confusion"]["title"],
              view["latency"]["title"], view["vram"]["title"]]
    for title in titles:
        assert "|" not in title, title
        assert "primary" not in title, title
    assert all("|" not in option["label"] for option in view["model_select"]["options"])


def test_analysis_page_selects_a_requested_model_and_falls_back():
    rows = [classifier_row("a", seed=1, ap=0.9),
            classifier_row("b", seed=1, ap=0.2),
            classifier_row("resnet18", seed=1, ap=0.9)]
    payload = result_payload(rows)
    view = results.analysis_page(payload, model="b", now=NOW)
    assert view["header"]["model"] == "b"
    assert view["why"] == "Mean AP 0.200 - 0.700 below the baseline (0.900)."
    view = results.analysis_page(payload, model="does-not-exist", now=NOW)
    assert view["header"]["model"] == "a"


def test_analysis_page_empty_state_teaches():
    view = results.analysis_page(None, now=NOW)
    assert view["state"] == "empty"
    assert view["empty"]["what"] and view["empty"]["why"]
    assert view["empty"]["actions"]
    assert_clean(view)


# --- Export ------------------------------------------------------------------

def test_export_sources_are_the_page_allowlist():
    sources = results.export_sources()
    values = [source["value"] for source in sources]
    assert values == ["classifier", "annotation", "infer", "logs"]
    assert all(source["label"] and source["description"] for source in sources)


def test_export_filters_are_labelled_server_allowlists():
    filters = results.export_filters()
    assert [field["value"] for field in filters["infer"]] == ["target", "status"]
    target = filters["infer"][0]
    assert target["label"] == "Inference target"
    assert {"value": "crop", "label": "Crop"} in target["values"]
    status = filters["infer"][1]
    assert {"value": "backend_error", "label": "Backend error"} in status["values"]


def test_recent_exports_are_newest_first_labelled_and_capped():
    events = [
        {"ts": "2026-12-10T07:00:00+00:00", "action": "export", "status": "ok",
         "source": "logs", "format": "csv", "rows": 12,
         "destination": "reports/exports/logs-a.csv"},
        {"ts": "2026-12-10T07:30:00+00:00", "action": "infer", "status": "ok"},
        {"ts": "2026-12-10T07:40:00+00:00", "action": "export", "result": "refused",
         "source": "classifier"},
    ]
    rows = results.recent_exports(events, now=NOW)
    assert len(rows) == 2
    assert rows[0]["outcome"] == "Refused" and rows[0]["tone"] == "warning"
    assert rows[0]["source"] == "Classifier results"
    assert rows[1]["format"] == "CSV" and rows[1]["rows"] == "12"
    assert rows[1]["destination"].endswith("logs-a.csv")
    assert rows[1]["when"] == "1 h ago"


def test_export_page_offers_defaults_and_teaches_an_empty_history():
    view = results.export_page([], [], now=NOW)
    assert view["defaults"]["source"] == "logs"
    assert view["defaults"]["format"] == "json"
    assert view["recent"] == []
    assert view["recent_empty"] == "No export has been recorded yet."
    # One line about the write path, and no second destination.
    assert view["notes"] == ["Nothing is written until you confirm the preview."]
    assert "destination_root" not in view
    assert_clean(view)


def test_export_preview_view_states_rows_columns_size_and_destination():
    preview = {"status": "ok", "columns": ["ts", "source"], "row_count": 200,
               "size_label": "40.7 KB", "size_bytes": 41677,
               "destination": r"G:\repo\reports\exports\logs-abc.json",
               "sha256": "a" * 64, "warning": None}
    view = results.export_preview_view(preview, {"source": "logs", "format": "json",
                                                 "filter_field": "severity",
                                                 "filter_value": "error"})
    assert view["state"] == "ready"
    assert view["headline"] == "200 rows · 2 columns · 40.7 KB"
    assert view["destination"].endswith("logs-abc.json")
    assert view["columns"]["count"] == 2
    assert view["columns"]["label"] == "(2)"
    assert {"key": "Format", "value": "JSON"} in view["facts"]
    assert {"key": "Filter", "value": "Severity = Error"} in view["facts"]
    assert view["hash"] == "a" * 64
    assert view["write_label"] == "Write 200 rows"
    assert_clean(view)


def test_export_preview_view_handles_zero_rows_and_failures():
    preview = {"status": "ok", "columns": ["a"], "row_count": 0,
               "destination": "x.json", "sha256": "b" * 64}
    view = results.export_preview_view(preview, {"source": "annotation"})
    assert view["state"] == "empty"
    assert view["empty_note"]
    failed = results.export_preview_view({"status": "export_error",
                                          "warning": "disk down"})
    assert failed["state"] == "error" and failed["message"] == "disk down"
    assert_clean(view)
    assert_clean(failed)


def test_export_written_view_reports_success_and_failure():
    view = results.export_written_view({"status": "ok", "row_count": 200,
                                        "destination": "a.json"})
    assert view["state"] == "written"
    assert view["headline"] == "Wrote 200 rows"
    failed = results.export_written_view({"status": "export_error",
                                          "warning": "disk down"})
    assert failed["state"] == "error" and failed["message"] == "disk down"


# --- Logs --------------------------------------------------------------------

def log_row(**fields):
    row = {"ts": "2026-12-10T07:59:00+00:00", "source": "discovery.jsonl",
           "crop": "c1", "arm": "arm-a", "verdict": "good", "severity": "info",
           "detail": "processed"}
    row.update(fields)
    return row


def test_log_row_maps_severity_to_a_fixed_word_and_tone():
    assert results.log_row(log_row(severity="info"))["level"] == "Info"
    assert results.log_row(log_row(severity="warning"))["tone"] == "warning"
    assert results.log_row(log_row(severity="error"))["level"] == "Error"
    assert results.log_row(log_row(severity="weird")).get("level") is None
    assert results.log_row(log_row(severity="weird")).get("tone") is None


def test_log_row_omits_missing_fields_and_never_prints_null():
    row = results.log_row(log_row(ts=None, crop=None, arm=None, verdict=None,
                                  source=None, detail=None))
    assert row.get("clock") is None and row.get("age") is None
    assert all(value is not None for value in row.values())
    assert "null" not in json.dumps(row)


def test_logs_page_counts_sources_ranges_and_undated_rows():
    payload = {"logs": [log_row(severity="info"),
                        log_row(severity="error", ts=None, source="console.log"),
                        log_row(severity="warning")],
               "undated": 1, "history": []}
    view = results.logs_page(payload, "1h", now=NOW)
    assert view["state"] == "data"
    assert view["count_text"] == "3 entries · 1 info · 1 warning · 1 error"
    assert view["sources"] == ["discovery.jsonl", "console.log"]
    assert [option["value"] for option in view["range"]["options"]] == [
        "all", "1h", "24h", "7d"]
    assert view["range"]["value"] == "1h"
    assert any("hides 1 console line" in note for note in view["notes"])
    assert_clean(view)


def test_logs_page_empty_and_stale_states():
    empty = results.logs_page({"logs": [], "history": []}, now=NOW)
    assert empty["state"] == "empty"
    assert empty["empty"]["what"] and empty["empty"]["actions"]
    stale = results.logs_page({"logs": [log_row()], "history": []}, now=NOW,
                              refresh_error="boom")
    assert stale["state"] == "stale"
    assert any("last refresh failed" in note for note in stale["notes"])


def test_sources_page_formats_real_history_rows():
    view = results.sources_page([
        {"path": r"G:\Project\Insite\Auto_annotate\reports\phase0\telehandler\discovery.jsonl",
         "sha256": "ff" * 32, "bytes": 818227, "rows": 823,
         "last_ts": "2026-11-25T00:00:00+00:00"},
        {"path": r"C:\elsewhere\other.log", "sha256": "aa" * 32, "bytes": 10,
         "rows": 2, "last_ts": None},
    ])
    assert view["state"] == "data"
    assert view["rows"][0]["path"] == "reports/phase0/telehandler/discovery.jsonl"
    assert view["rows"][0]["size"] == "799.0 KB"
    assert view["rows"][0]["sha"] == "ff" * 6
    assert view["rows"][1]["path"] == "other.log"
    assert view["rows"][1].get("last") is None
    assert_clean(view)


def test_sources_page_empty_state():
    view = results.sources_page([])
    assert view["state"] == "empty"
    assert view["empty"]["why"]


# --- Controls ----------------------------------------------------------------

def controls_events():
    return [
        {"ts": "2026-12-10T07:00:00+00:00", "action": "execute",
         "target": "start_annotate", "result": "ok"},
        {"ts": "2026-12-10T07:30:00+00:00", "action": "execute",
         "target": "stop_annotate", "result": "ok"},
        {"ts": "2026-12-10T07:45:00+00:00", "action": "execute",
         "target": "gpu_status_bigbeast", "result": "ok"},
    ]


COMMANDS = ("launch_gpu", "release_gpu", "gpu_status", "gpu_status_megabeast",
            "gpu_status_bigbeast", "start_annotate", "stop_annotate", "cancel",
            "resume_last_frame")
DISPLAY_ONLY = ("open_gate",)


def test_action_groups_show_every_allowlisted_action_exactly_once():
    groups = results.action_groups(COMMANDS, DISPLAY_ONLY, ("telehandler",),
                                   ("07-verdict",))
    ids = [action["id"] for group in groups for action in group["actions"]]
    assert sorted(ids) == sorted(list(COMMANDS) + list(DISPLAY_ONLY))
    assert len(ids) == len(set(ids))
    names = {action["name"] for group in groups for action in group["actions"]}
    assert "Stop annotation" in names and "Launch GPU" in names
    assert "Refresh GPU status" in names
    danger = next(group for group in groups if group["danger"])
    assert {action["id"] for action in danger["actions"]} == {
        "release_gpu", "stop_annotate", "cancel"}
    assert "Other" not in [group["name"] for group in groups]


def test_action_groups_keep_an_unknown_allowlisted_action_visible():
    groups = results.action_groups(("brand_new_action",), ())
    other = next(group for group in groups if group["id"] == "other")
    assert other["actions"][0]["name"] == "Brand new action"
    assert other["actions"][0]["consequence"]


def test_open_gate_carries_the_only_real_option_fields():
    groups = results.action_groups(COMMANDS, DISPLAY_ONLY, ("telehandler",),
                                   ("07-verdict",))
    actions = {action["id"]: action for group in groups for action in group["actions"]}
    gate = actions["open_gate"]
    assert [need["field"] for need in gate["needs"]] == ["class", "gate"]
    assert gate["read_only"] is True and gate["display_only"] is True
    assert all(not action["needs"] for action in actions.values()
               if action["id"] != "open_gate")


def test_control_preview_view_speaks_in_words():
    preview = {"action": "launch_gpu",
               "argv": ["powershell", "-NoProfile", "-File", "scripts/launch_gpu.ps1"],
               "checks": {"gpus": ["1", "2"], "port": 9013, "display_only": False,
                          "nested": {"a": 1}},
               "preview_sha256": "a" * 64, "answer_file": None}
    view = results.control_preview_view(preview)
    assert view["headline"] == "Will run: Launch GPU"
    assert view["argv_text"].startswith("powershell")
    assert {"key": "GPUs the launcher may use", "value": "1, 2"} in view["checks"]
    assert {"key": "Model server port", "value": "9013"} in view["checks"]
    assert all(check["key"] != "nested" for check in view["checks"])
    assert view["sha256"] == "a" * 64
    assert view["read_only"] is False
    assert "answer_file" not in view
    assert_clean(view)


def test_control_preview_view_marks_danger_and_display_only():
    danger = results.control_preview_view({"action": "stop_annotate",
                                           "preview_sha256": "b" * 64})
    assert danger["danger"] is True
    assert danger["confirm_label"] == "Confirm: Stop annotation"
    gate = results.control_preview_view({"action": "open_gate",
                                         "answer_file": "reports/x/answers.txt",
                                         "preview_sha256": "c" * 64})
    assert gate["read_only"] is True
    assert gate["answer_file"]["path"].endswith("answers.txt")
    assert gate["argv_text"] == "No command runs - the path is only displayed"


def test_control_result_view_is_a_plain_outcome():
    assert results.control_result_view(
        {"target": "cancel", "result": "ok", "stdout": "stopped"})["line"] == "Cancel finished."
    failed = results.control_result_view(
        {"target": "release_gpu", "result": "failed", "stderr": "access denied"})
    assert failed["tone"] == "error"
    assert failed["output"] == "access denied"
    shown = results.control_result_view({"target": "open_gate", "result": "displayed"})
    assert shown["word"] == "Shown"
    assert "nothing was written" in shown["line"]


def test_controls_page_summarizes_history_and_links_the_reports():
    run_list = runs.build_runs(controls_events(), now_ts=NOW)
    view = results.controls_page(run_list, NOW, COMMANDS, DISPLAY_ONLY,
                                 ("telehandler",), ("07-verdict",))
    assert view["state"] == "ready"
    assert len(view["history"]["rows"]) == len(run_list)
    row = view["history"]["rows"][0]
    assert row["id"].startswith("AN-")
    assert row["href"].startswith("/runs?")
    assert row["status"] in ("Running", "Succeeded", "Failed", "Cancelled", "Stale")
    assert view["history"]["link"]["href"] == "/runs"
    assert_clean(view)


def test_controls_page_teaches_an_empty_history():
    view = results.controls_page([], NOW, COMMANDS, DISPLAY_ONLY)
    assert view["history"]["rows"] == []
    assert view["history"]["empty"] == {"title": "No actions recorded yet."}
    assert "note" not in view["history"]
    assert_clean(view)


def test_controls_groups_keep_one_intro_and_cap_history_at_five(monkeypatch):
    groups = results.action_groups(COMMANDS, DISPLAY_ONLY)
    intros = [group["intro"] for group in groups if group["intro"]]
    assert len(intros) == 1 and "preview" in intros[0]
    danger = next(group for group in groups if group["danger"])
    assert danger["intro"] == intros[0]
    assert all(not group["intro"] for group in groups if not group["danger"])

    fake = [{"id": f"AN-{i}", "href": f"/runs?run=AN-{i}",
             "action_label": "Started annotation", "workflow_label": "Annotation",
             "status_label": "Succeeded", "status_tone": "ok",
             "when_label": "1 h ago"} for i in range(7)]
    monkeypatch.setattr(runs, "run_row", lambda run, now: run)
    view = results.controls_page(fake, NOW, COMMANDS, DISPLAY_ONLY)
    assert len(view["history"]["rows"]) == 5
    # The page's own heading and lede are gone: the shell's h1 says Controls.
    assert "title" not in view and "lead" not in view


# --- extra per-model metrics ------------------------------------------------

def test_model_metrics_averages_over_seeds_and_omits_unrecorded_ones():
    rows = [classifier_row("a", seed=1, ap=0.4, F1=0.4, MCC=None),
            classifier_row("a", seed=2, ap=0.6, F1=0.6, MCC=None)]
    metrics = {metric["id"]: metric for metric in results.model_metrics(rows)}
    assert metrics["F1"]["text"] == "0.500"
    # MCC was never measured: absent, never 0.000.
    assert "MCC" not in metrics


def test_accuracy_is_computed_from_the_confusion_counts():
    row = classifier_row("a", ap=0.5, confusion_matrix={
        "pooled": {"TP": 8, "FP": 2, "FN": 1, "TN": 9}})
    assert results._accuracy(row) == pytest.approx(0.85)
    metrics = {metric["id"]: metric for metric in results.model_metrics([row])}
    assert metrics["accuracy"]["text"] == "0.850"
    # Sites are summed only when the pooled block is absent.
    sites = classifier_row("b", ap=0.5, confusion_matrix={
        "per_site": {"s1": {"TP": 1, "FP": 0, "FN": 0, "TN": 1},
                     "s2": {"TP": 2, "FP": 1, "FN": 0, "TN": 1}}})
    assert results._accuracy(sites) == pytest.approx(5 / 6)
    assert results._accuracy(classifier_row("c", ap=0.5)) is None


def test_metrics_table_lists_only_columns_some_model_records():
    ranked = results.rank_models([
        classifier_row("a", ap=0.6, F1=0.5, MCC=0.2),
        classifier_row("b", ap=0.4, F1=0.3, MCC=None),
    ], baseline_model="b")
    rows = [results._ranking_row(entry, None) for entry in ranked]
    table = results.metrics_table(rows)
    ids = [column["id"] for column in table["columns"]]
    assert ids == ["F1", "MCC"]  # ordered by the declared reading order
    assert [row["model"] for row in table["rows"]] == ["a", "b"]
    assert table["rows"][1]["values"] == {"F1": "0.300"}
    assert "lower" in table["note"].lower()


# --- gate-failed models stay visible ---------------------------------------

def gate_row(model, passed, failures=None, seed=1337, ap=0.5, table="primary"):
    row = classifier_row(model, table=table, seed=seed, ap=ap)
    row["gate"] = {"passed": passed, "version": "gate-v1"}
    if failures is not None:
        row["gate"]["failures"] = failures
    return row


def test_gate_failures_reads_the_verdict_never_invents_one():
    assert results.gate_failures(gate_row("a", True)) is None
    assert results.gate_failures(gate_row("a", False, ["AP below chance"])) == [
        "AP below chance"]
    assert results.gate_failures(gate_row("a", False)) == [
        "The gate failed without a recorded reason."]
    assert results.gate_failures({"model": "a"}) is None


def test_rank_models_never_ranks_a_gate_failed_row():
    rows = [gate_row("bad", False, ["below floor"]), gate_row("good", True)]
    ranked = results.rank_models(rows)
    assert [entry["model"] for entry in ranked] == ["good"]


def test_failed_models_keeps_the_tag_and_every_reason():
    rows = [gate_row("bad", False, ["AP below chance", "site floor"], seed=1),
            gate_row("bad", False, ["AP below chance"], seed=2),
            gate_row("good", True)]
    failed = results.failed_models(rows)
    assert len(failed) == 1
    entry = failed[0]
    assert entry["model"] == "bad" and entry["tag"] == "Failed"
    assert entry["reasons"] == ["AP below chance", "site floor"]
    assert entry["seeds_text"] == "2 seeds"


def test_results_page_keeps_a_gate_failed_model_visible_with_reasons():
    payload = result_payload([
        gate_row("bad", False, ["AP below chance"]),
        classifier_row("good", ap=0.6),
        classifier_row("resnet18", ap=0.3),
    ])
    view = results.results_page(payload)
    assert [row["model"] for row in view["ranking"]] == ["good", "resnet18"]
    assert [entry["model"] for entry in view["failed"]] == ["bad"]
    assert view["failed"][0]["reasons"] == ["AP below chance"]
    assert view["failed"][0]["tag"] == "Failed"
    assert view["failed_title"] == "Failed the adequacy gate"
    assert "bad" not in [row["model"] for row in view["chart"]["rows"]]
    assert_clean(view)


def test_results_page_has_no_failed_section_without_gate_verdicts():
    view = results.results_page(result_payload([
        classifier_row("good", ap=0.6, F1=0.5),
        classifier_row("resnet18", ap=0.3, F1=0.4)]))
    assert view["failed"] == []
    assert view["metrics_table"]["columns"]


def test_results_page_says_when_no_model_passed_the_gate():
    view = results.results_page(result_payload([
        gate_row("bad", False, ["below floor"]),
        gate_row("worse", False, ["below floor", "nan"])]))
    assert view["headline"] == "No model passed the adequacy gate"
    assert len(view["failed"]) == 2
