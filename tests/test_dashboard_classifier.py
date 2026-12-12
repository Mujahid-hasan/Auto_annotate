import hashlib
import json
import statistics

from dashboard import classifier
from dashboard.classifier import (STATUS, load_results, availability_message,
                                  split_rows)
from dashboard.classifier import provenance_for_row
from dashboard.classifier import (DISPLAY_METRICS, FORBIDDEN_METRICS,
                                  PROGRESS_LABEL, aggregate_seeds, chart_key,
                                  classifier_payload, load_progress)

def _write(root, payload):
    root.mkdir(parents=True, exist_ok=True)
    path = root / "excavator" / "results.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return root

def test_status_enum():
    assert STATUS == ("running", "complete", "failed")

def test_partial_rows_never_scored(tmp_path):
    root = _write(tmp_path, {
        "class": "excavator", "status": "running", "generated_at": "2026-11-25T00:00:00+00:00",
        "rows": [
            {"model": "resnet18", "table": "primary", "seed": 1, "metrics": {"f1": 0.7},
             "in_flight": False, "provenance": {}},
            {"model": "resnet50", "table": "primary", "seed": 2, "metrics": {},
             "in_flight": True, "provenance": {}},
        ],
        "baseline": {"model": "resnet18"}, "pr_curves": {}, "confusion_matrices": {},
        "latency": {}, "vram": {},
    })
    result = load_results(root)
    assert result["status"] == "running"
    scored, in_flight = split_rows(result)
    assert len(scored) == 0
    assert len(in_flight) == 1
    assert availability_message(result) == "in flight - not yet scored"

def test_complete_rows_and_baseline_label(tmp_path):
    root = _write(tmp_path, {
        "class": "excavator", "status": "complete", "generated_at": "2026-11-25T00:00:00+00:00",
        "rows": [
            {"model": "resnet18", "table": "primary", "seed": 1, "metrics": {"f1": 0.7},
             "in_flight": False, "label": None, "provenance": {}},
            {"model": "resnet50", "table": "primary", "seed": 1, "metrics": {"f1": 0.72},
             "in_flight": False, "label": None, "provenance": {}},
        ],
        "baseline": {"model": "resnet18"}, "pr_curves": {}, "confusion_matrices": {},
        "latency": {}, "vram": {},
    })
    result = load_results(root)
    scored, _ = split_rows(result)
    assert len(scored) == 2
    by_model = {r["model"]: r for r in scored}
    assert by_model["resnet18"]["label"] == "current baseline"
    assert by_model["resnet50"]["label"] == "candidate"
    assert availability_message(result) == "complete"

def test_unknown_status_fails_closed(tmp_path):
    root = _write(tmp_path, {"class": "excavator", "status": "bogus", "rows": []})
    assert load_results(root)["status"] == "failed"

def test_missing_file(tmp_path):
    assert load_results(tmp_path / "empty") is None


def _write_raw(root, text, class_name="excavator"):
    root.mkdir(parents=True, exist_ok=True)
    path = root / class_name / "results.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return root, path


def _write_progress(root, payload=None, raw=None, class_name="excavator"):
    root.mkdir(parents=True, exist_ok=True)
    path = root / class_name / "progress.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(raw if raw is not None else json.dumps(payload), encoding="utf-8")
    return path


def test_non_object_json_fails_closed(tmp_path):
    for i, payload in enumerate(([], "str", None, 42)):
        root, _ = _write_raw(tmp_path / f"case{i}", json.dumps(payload))
        result = load_results(root)
        assert result["status"] == "failed"
        assert result["rows"] == []
        assert result["primary"] == []
        assert result["secondary"] == []


def test_malformed_file_provenance_schema(tmp_path):
    root, path = _write_raw(tmp_path, "{not json")
    expected_sha = hashlib.sha256(b"{not json").hexdigest()
    result = load_results(root)
    assert result["status"] == "failed"
    assert result["source_path"] == str(path)
    assert result["source_sha256"] == expected_sha
    assert result["rows"] == []
    assert result["primary"] == []
    assert result["secondary"] == []


def test_non_dict_rows_skipped(tmp_path):
    root = _write(tmp_path, {
        "class": "excavator", "status": "complete",
        "rows": [42, "garbage", {"model": "resnet18", "table": "primary",
                                "in_flight": False}, None],
        "baseline": {"model": "resnet18"},
    })
    result = load_results(root)
    assert result["status"] == "complete"
    assert len(result["rows"]) == 1
    assert result["rows"][0]["label"] == "current baseline"
    assert len(result["primary"]) == 1
    assert result["secondary"] == []
    scored, _ = split_rows(result)
    assert len(scored) == 1


def test_dict_rows_yield_no_garbage(tmp_path):
    root = _write(tmp_path, {"class": "excavator", "status": "complete",
                             "rows": {"model": "resnet18"}})
    result = load_results(root)
    assert result["rows"] == []
    assert result["primary"] == []
    assert result["secondary"] == []


def test_class_name_selects_subdirectory(tmp_path):
    for cls in ("excavator", "truck"):
        path = tmp_path / cls / "results.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"class": cls, "status": "complete",
                                    "rows": [], "baseline": {"model": "resnet18"}}),
                        encoding="utf-8")
    result = load_results(tmp_path, class_name="truck")
    assert result["source_path"] == str(tmp_path / "truck" / "results.json")


def test_running_status_tables_empty_but_in_flight_reported(tmp_path):
    root = _write(tmp_path, {
        "class": "excavator", "status": "running", "generated_at": "2026-11-25T00:00:00+00:00",
        "rows": [
            {"model": "resnet18", "table": "primary", "seed": 1, "metrics": {"f1": 0.7},
             "in_flight": False, "provenance": {}},
            {"model": "resnet50", "table": "primary", "seed": 2, "metrics": {},
             "in_flight": True, "provenance": {}},
        ],
        "baseline": {"model": "resnet18"}, "pr_curves": {}, "confusion_matrices": {},
        "latency": {}, "vram": {},
    })
    result = load_results(root)
    assert result["primary"] == []
    assert result["secondary"] == []
    scored, in_flight = split_rows(result)
    assert scored == []
    assert len(in_flight) == 1
    assert in_flight[0]["model"] == "resnet50"


def test_complete_status_tables_exclude_in_flight_rows(tmp_path):
    root = _write(tmp_path, {
        "class": "excavator", "status": "complete", "generated_at": "2026-11-25T00:00:00+00:00",
        "rows": [
            {"model": "resnet18", "table": "primary", "seed": 1, "metrics": {"f1": 0.7},
             "in_flight": False, "provenance": {}},
            {"model": "resnet50", "table": "secondary", "seed": 2, "metrics": {"f1": 0.72},
             "in_flight": True, "provenance": {}},
        ],
        "baseline": {"model": "resnet18"}, "pr_curves": {}, "confusion_matrices": {},
        "latency": {}, "vram": {},
    })
    result = load_results(root)
    assert [r["model"] for r in result["primary"]] == ["resnet18"]
    assert result["secondary"] == []
    scored, in_flight = split_rows(result)
    assert len(scored) == 1
    assert len(in_flight) == 1
    assert in_flight[0]["model"] == "resnet50"


def test_provenance_aliases_and_fail_closed_display(tmp_path):
    root = _write(tmp_path, {
        "class": "excavator", "status": "complete", "split_id": "split-42",
        "rows": [
            {"model": "resnet18", "table": "primary", "in_flight": False,
             "provenance": {"checkpoint_hash": "abc123",
                            "library_versions": {"torch": "2.6"},
                            "split_id": "split-42", "source_json": "local/one.json",
                            "source_json_sha256": "d" * 64}},
            {"model": "resnet50", "table": "primary", "in_flight": False,
             "provenance": {}},
        ], "baseline": {"model": "resnet18"},
    })
    result = load_results(root)
    first = provenance_for_row(result["rows"][0], result)
    assert first["checkpoint_sha256"] == "abc123"
    assert first["library_versions"] == {"torch": "2.6"}
    assert first["split_id"] == "split-42"
    assert first["source_path"] == "local/one.json"
    assert first["source_sha256"] == "d" * 64
    second = provenance_for_row(result["rows"][1], result)
    assert all(v == "not recorded" for v in second.values())
    assert result["rows"][0]["provenance_view"] == first


def test_load_progress_reads_only_progress_file(tmp_path):
    root = _write(tmp_path, {"class": "excavator", "status": "complete",
                             "rows": [{"model": "resnet18", "table": "primary",
                                       "seed": 1, "in_flight": False,
                                       "metrics": {"AP": 0.7}}],
                             "baseline": {"model": "resnet18"}})
    path = _write_progress(root, {"class": "excavator", "status": "running",
                                  "done": 7, "AP": 0.99})
    progress = load_progress(root)
    assert progress["status"] == "running"
    assert progress["provisional"] is True
    assert progress["label"] == PROGRESS_LABEL
    assert progress["source_path"] == str(path)
    assert progress["source_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert progress["done"] == 7
    # Nothing from results.json is copied into the progress view.
    assert "rows" not in progress and "scored" not in progress
    assert load_progress(root, class_name="excavator")["source_path"] == str(path)

    bad = tmp_path / "bad"
    _write_progress(bad, {"status": "bogus"})
    assert load_progress(bad)["status"] == "failed"
    assert load_progress(tmp_path / "missing") is None


def test_malformed_progress_fails_closed_without_scored_fallback(tmp_path):
    root = _write(tmp_path, {"class": "excavator", "status": "complete",
                             "rows": [{"model": "resnet18", "table": "primary",
                                       "seed": 1, "in_flight": False,
                                       "metrics": {"AP": 0.7}}],
                             "baseline": {"model": "resnet18"}})
    _write_progress(root, raw="{not json")
    progress = load_progress(root)
    assert progress["status"] == "failed"
    assert progress["provisional"] is True
    assert progress["label"] == PROGRESS_LABEL
    assert progress["errors"] == ["malformed progress file"]
    assert progress["source_sha256"] == hashlib.sha256(b"{not json").hexdigest()

    payload = classifier_payload(root)
    assert payload["progress"]["status"] == "failed"
    assert len(payload["scored"]) == 1
    assert payload["scored"][0]["metrics"]["AP"] == 0.7
    assert "AP" not in payload["progress"]


def test_progress_values_never_appear_as_scored_results(tmp_path):
    root = _write(tmp_path, {"class": "excavator", "status": "complete",
                             "rows": [
                                 {"model": "resnet18", "table": "primary", "seed": 1,
                                  "in_flight": False, "metrics": {"AP": 0.7}},
                                 {"model": "resnet50", "table": "secondary", "seed": 1,
                                  "in_flight": False, "metrics": {"AP": 0.6}},
                             ], "baseline": {"model": "resnet18"}})
    _write_progress(root, {"status": "running", "rows": [
        {"model": "progress-only", "table": "primary", "seed": 9,
         "in_flight": False, "metrics": {"AP": 0.999}}], "AP": 0.999})
    payload = classifier_payload(root)
    visible = payload["primary"] + payload["secondary"] + payload["scored"]
    assert all(r["model"] != "progress-only" for r in visible)
    assert all(r.get("metrics", {}).get("AP") != 0.999 for r in visible)
    assert payload["progress"]["status"] == "running"
    assert payload["in_flight"] == []


def test_forbidden_metric_removed_and_baseline_delta_present(tmp_path):
    root = _write(tmp_path, {"class": "excavator", "status": "complete",
                             "rows": [
                                 {"model": "resnet18", "table": "primary", "seed": 1,
                                  "in_flight": False,
                                  "metrics": {"AP": 0.7, "AP_delta_vs_ResNet50": 0.05}},
                                 {"model": "resnet50", "table": "primary", "seed": 1,
                                  "in_flight": True,
                                  "metrics": {"AP": 0.6, "AP_delta_vs_ResNet50": -0.05}},
                             ], "baseline": {"model": "resnet18"}})
    payload = classifier_payload(root)
    for row in payload["primary"] + payload["scored"] + payload["in_flight"]:
        assert FORBIDDEN_METRICS[0] not in row["metrics"]
        assert "AP_delta_vs_baseline" in row["metrics"]


def test_progress_current_metrics_strip_forbidden_metric(tmp_path):
    """Amendment A.0: no AP_delta_vs_ResNet50 in in-flight progress either."""
    root = tmp_path / "results"
    _write_progress(root, {"status": "running", "current_metrics": {
        "AP_delta_vs_ResNet50": 0.7, "AP": 0.5,
    }})
    progress = load_progress(root)
    assert progress["status"] == "running"
    assert FORBIDDEN_METRICS[0] not in progress["current_metrics"]
    assert progress["current_metrics"]["AP"] == 0.5

    payload = classifier_payload(root)
    assert "AP_delta_vs_ResNet50" not in json.dumps(payload)
    assert payload["progress"]["current_metrics"]["AP"] == 0.5


def test_aggregate_seeds_uses_sample_stddev(tmp_path):
    values = (0.60, 0.70, 0.80)
    root = _write(tmp_path, {"class": "excavator", "status": "complete",
                             "rows": [
                                 {"model": "resnet18", "table": "primary", "seed": seed,
                                  "in_flight": False, "metrics": {"AP": value}}
                                 for seed, value in zip((1, 2, 3), values)
                             ], "baseline": {"model": "resnet18"}})
    payload = classifier_payload(root)
    agg = payload["primary_aggregate"]
    assert len(agg) == 1
    entry = agg[0]
    assert entry["seeds"] == [1, 2, 3]
    assert sorted(entry["chart_keys"]) == [
        "resnet18|primary|1", "resnet18|primary|2", "resnet18|primary|3"]
    stats = entry["metrics"]["AP"]
    assert stats["values"] == [0.6, 0.7, 0.8]
    assert stats["mean"] == round(statistics.mean(values), 6)
    assert stats["std"] == round(statistics.stdev(values), 6)
    assert stats["std"] != round(statistics.pstdev(values), 6)


def test_chart_key_ignores_rank_and_uses_model_table_seed():
    assert chart_key({"model": "resnet18", "table": "primary", "seed": 2,
                      "rank": 99}) == "resnet18|primary|2"
    assert chart_key({}) == "?|?|?"


def test_payload_materialises_metrics_for_missing_and_empty_dicts(tmp_path):
    root = _write(tmp_path, {
        "class": "excavator", "status": "complete",
        "rows": [
            {"model": "resnet18", "table": "primary", "seed": 1, "in_flight": False,
             "metrics": {"AP": 0.7, "AP_delta_vs_ResNet50": 0.01}},
            {"model": "resnet50", "table": "secondary", "seed": 1, "in_flight": False},
            {"model": "resnet101", "table": "secondary", "seed": 1,
             "in_flight": False, "metrics": {}},
            {"model": "resnet152", "table": "primary", "seed": 1, "in_flight": True,
             "metrics": {"AP_delta_vs_ResNet50": 0.02}},
        ], "baseline": {"model": "resnet18"},
    })
    payload = classifier_payload(root)
    for row in payload["scored"] + payload["in_flight"]:
        assert row["metrics"]["AP_delta_vs_baseline"] == "not recorded"
        assert "AP_delta_vs_ResNet50" not in row["metrics"]
    assert payload["scored"][0]["metrics"]["AP"] == 0.7


def test_payload_does_not_mutate_parsed_metrics_dict(monkeypatch, tmp_path):
    original = {"AP": 0.7, "AP_delta_vs_ResNet50": 0.01}
    row = {"model": "resnet18", "table": "primary", "seed": 1,
           "in_flight": False, "metrics": original}
    monkeypatch.setattr(classifier, "load_results", lambda *a, **k: {
        "status": "complete", "rows": [row], "primary": [], "secondary": [],
        "baseline": {"model": "resnet18"},
    })
    payload = classifier_payload(tmp_path)
    assert original == {"AP": 0.7, "AP_delta_vs_ResNet50": 0.01}
    assert payload["scored"][0]["metrics"]["AP_delta_vs_baseline"] == "not recorded"
    assert "AP_delta_vs_ResNet50" not in payload["scored"][0]["metrics"]


def test_thresholds_and_seeds_are_not_averaged(tmp_path):
    root = _write(tmp_path, {
        "class": "excavator", "status": "complete",
        "rows": [
            {"model": "resnet18", "table": "primary", "seed": seed,
             "in_flight": False,
             "metrics": {"AP": ap, "threshold": threshold, "seed": seed}}
            for seed, ap, threshold in ((1, 0.6, 0.10), (2, 0.7, 0.20), (3, 0.8, 0.30))
        ], "baseline": {"model": "resnet18"},
    })
    entry = classifier_payload(root)["primary_aggregate"][0]
    threshold = entry["metrics"]["threshold"]
    assert threshold["values"] == [0.1, 0.2, 0.3]
    assert "mean" not in threshold and "std" not in threshold
    seed = entry["metrics"]["seed"]
    assert seed["values"] == [1.0, 2.0, 3.0]
    assert "mean" not in seed and "std" not in seed
    ap = entry["metrics"]["AP"]
    assert ap["mean"] == 0.7 and "std" in ap


def test_non_dict_progress_json_fails_closed(tmp_path):
    for i, payload in enumerate(([], "x", 42)):
        root = tmp_path / f"case{i}"
        path = _write_progress(root, payload)
        progress = load_progress(root)
        assert progress["status"] == "failed"
        assert progress["errors"] == ["malformed progress file"]
        assert progress["label"] == PROGRESS_LABEL
        assert progress["source_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()


# --- Spec 4.6 chart payloads -------------------------------------------------

CHART_FIELDS = ("pr_curves", "confusion_matrices", "latency", "vram")
CHART_KEY = "resnet18|primary|1"


def _chart_results():
    """Synthetic results.json carrying all four spec 4.6 chart fields."""
    return {
        "class": "excavator", "status": "complete",
        "generated_at": "2026-11-25T00:00:00+00:00",
        "rows": [
            {"model": "resnet18", "table": "primary", "seed": 1,
             "in_flight": False, "metrics": {"AP": 0.7}, "provenance": {}},
        ],
        "baseline": {"model": "resnet18"},
        "pr_curves": {
            CHART_KEY: {"points": [
                {"recall": 0.0, "precision": 1.0},
                {"recall": 0.5, "precision": 0.8},
                {"recall": 1.0, "precision": 0.4},
            ]},
        },
        "confusion_matrices": {
            CHART_KEY: {
                "pooled": {"TP": 12, "FP": 3, "FN": 4, "TN": 30},
                "per_site": {
                    "site-a": {"TP": 7, "FP": 1, "FN": 2, "TN": 10},
                    "site-b": {"tp": 5, "fp": 2, "fn": 2, "tn": 20},
                },
            },
        },
        "latency": {CHART_KEY: {"p50": 11.5, "p90": 18.0, "p99": 23.25}},
        "vram": {CHART_KEY: {"alloc": 1520, "reserved": 2048}},
    }


def test_chart_fields_flow_into_payload_keyed_by_model_table_seed(tmp_path):
    payload = classifier_payload(_write(tmp_path, _chart_results()))
    for field in CHART_FIELDS:
        assert isinstance(payload[field], list)
        assert [entry["key"] for entry in payload[field]] == [CHART_KEY]
    assert payload["pr_curves"][0]["payload"]["points"] == [
        {"recall": 0.0, "precision": 1.0},
        {"recall": 0.5, "precision": 0.8},
        {"recall": 1.0, "precision": 0.4},
    ]
    confusion = payload["confusion_matrices"][0]["payload"]
    assert confusion["pooled"] == {"TP": 12, "FP": 3, "FN": 4, "TN": 30}
    assert confusion["per_site"]["site-a"] == {"TP": 7, "FP": 1, "FN": 2, "TN": 10}
    # Lowercase aliases survive verbatim; aliasing is the view layer's job.
    assert confusion["per_site"]["site-b"] == {"tp": 5, "fp": 2, "fn": 2, "tn": 20}
    assert payload["latency"][0]["payload"] == {"p50": 11.5, "p90": 18.0, "p99": 23.25}
    assert payload["vram"][0]["payload"] == {"alloc": 1520, "reserved": 2048}


def test_chart_fields_accept_list_shaped_rows(tmp_path):
    data = _chart_results()
    data["pr_curves"] = [
        {"model": "resnet18", "table": "primary", "seed": 1,
         "points": [[0.0, 1.0], [0.5, 0.8]]},
        {"model": "resnet50", "table": "primary", "seed": 2,
         "points": [[0.0, 0.9]]},
    ]
    data["latency"] = [
        {"model": "resnet18", "table": "primary", "seed": 1,
         "p50": 11.5, "p90": 18.0, "p99": 23.25},
    ]
    payload = classifier_payload(_write(tmp_path, data))
    assert [entry["key"] for entry in payload["pr_curves"]] == [
        "resnet18|primary|1", "resnet50|primary|2"]
    assert payload["pr_curves"][0]["payload"]["points"] == [[0.0, 1.0], [0.5, 0.8]]
    assert payload["pr_curves"][1]["payload"]["points"] == [[0.0, 0.9]]
    assert [entry["key"] for entry in payload["latency"]] == [CHART_KEY]
    assert payload["latency"][0]["payload"]["p99"] == 23.25


def test_empty_chart_fixtures_normalise_to_empty_lists(tmp_path):
    data = _chart_results()
    for field in CHART_FIELDS:
        data[field] = {}
    payload = classifier_payload(_write(tmp_path, data))
    assert all(payload[field] == [] for field in CHART_FIELDS)


def test_malformed_chart_rows_are_not_materialised(tmp_path):
    data = _chart_results()
    data["pr_curves"] = [
        42, None, {"model": "resnet18"},
        {"model": "resnet18", "table": "primary", "seed": 1,
         "points": "not-a-list"},
    ]
    payload = classifier_payload(_write(tmp_path, data))
    assert len(payload["pr_curves"]) == 1
    assert payload["pr_curves"][0]["key"] == CHART_KEY
    assert payload["pr_curves"][0]["payload"]["points"] == "not-a-list"


def test_chart_payloads_never_carry_progress_or_forbidden_metric(tmp_path):
    data = _chart_results()
    data["pr_curves"][CHART_KEY]["AP_delta_vs_ResNet50"] = 0.05
    root = _write(tmp_path, data)
    _write_progress(root, {
        "status": "running",
        "current_metrics": {"AP": 0.999, "AP_delta_vs_ResNet50": 0.999},
        "pr_curves": {"progress-only|primary|9": {"points": [[0, 1]]}},
        "latency": {"progress-only|primary|9": {"p50": 999}},
    })
    payload = classifier_payload(root)
    assert "AP_delta_vs_ResNet50" not in json.dumps(payload)
    # Progress keeps its own values under "progress" (labelled in-flight);
    # what must never happen is those values leaking into the scored charts.
    chart_blob = json.dumps({field: payload[field] for field in CHART_FIELDS})
    assert "progress-only" not in chart_blob
    assert "999" not in chart_blob
    assert all(entry["key"] == CHART_KEY
               for field in CHART_FIELDS for entry in payload[field])
    # Chart normalisation leaves the scored rows and in-flight split untouched.
    assert len(payload["scored"]) == 1
    assert payload["in_flight"] == []
    assert payload["scored"][0]["metrics"]["AP"] == 0.7


def test_compact_curve_payload_normalises_real_list_shape():
    payload = [
        {"precision": 0.0, "recall": 0.0, "threshold": 0.9},
        {"precision": 0.8, "recall": 0.5, "threshold": 0.4},
    ]
    assert classifier._compact_curve_payload(payload) == {
        "points": [[0.0, 0.0], [0.8, 0.5]]
    }


def test_compact_curve_payload_preserves_canonical_dict_shape():
    payload = {"points": [[0.0, 1.0], [0.5, 0.8]], "note": "keep"}
    assert classifier._compact_curve_payload(payload) == payload
    assert classifier._compact_curve_payload(payload) is payload


def test_compact_curve_payload_caps_at_200_and_keeps_endpoints():
    points = [[i / 999, 1 - i / 999] for i in range(1000)]
    result = classifier._compact_curve_payload(points)["points"]
    assert len(result) == 200
    assert result[0] == [0.0, 1.0]
    assert result[-1] == [1.0, 0.0]
    assert result == [points[round(i * 999 / 199)] for i in range(200)]


def test_compact_curve_payload_skips_malformed_points():
    payload = [
        {"precision": 0.2, "recall": 0.3},
        {"precision": "bad", "recall": 0.1},
        None,
        [0.6],
        [0.7, 0.8],
    ]
    assert classifier._compact_curve_payload(payload) == {
        "points": [[0.2, 0.3], [0.7, 0.8]]
    }


def test_compact_curve_payload_preserves_unusable_payloads():
    assert classifier._compact_curve_payload("not-a-list") == "not-a-list"


def test_classifier_payload_compacts_real_pr_curve_shape_only(tmp_path):
    data = _chart_results()
    data["pr_curves"] = {
        CHART_KEY: [
            {"precision": 0.0, "recall": 0.0},
            {"precision": 0.5, "recall": 0.6},
        ],
    }
    payload = classifier_payload(_write(tmp_path, data))
    curve = payload["pr_curves"][0]
    assert curve["key"] == CHART_KEY
    assert curve["payload"] == {"points": [[0.0, 0.0], [0.5, 0.6]]}
    assert payload["confusion_matrices"][0]["payload"]["pooled"] == {
        "TP": 12, "FP": 3, "FN": 4, "TN": 30,
    }
    assert payload["scored"][0]["model"] == "resnet18"


def test_compact_curve_payload_skips_oversized_integer_points():
    payload = [{"precision": 10 ** 1000, "recall": 0.5},
               {"precision": 0.2, "recall": 0.3}]
    assert classifier._compact_curve_payload(payload) == {
        "points": [[0.2, 0.3]]
    }



def test_all_progress_lists_every_class_folder_separately(tmp_path):
    for name, status in (("excavator", "running"), ("telehandler", "complete")):
        folder = tmp_path / name
        folder.mkdir(parents=True)
        (folder / "progress.json").write_text(
            json.dumps({"status": status, "current_epoch": 1, "epochs_total": 2}),
            encoding="utf-8")
    entries = classifier.all_progress(tmp_path)
    # Newest first is the view's order; every class is still listed separately.
    assert sorted((entry["class"], entry["status"]) for entry in entries) == [
        ("excavator", "running"), ("telehandler", "complete")]
    assert classifier.all_progress(tmp_path / "missing") == []

# --- run discovery: every out-dir layout below every root --------------------

def _write_run_progress(directory, payload):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "progress.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_run_attempts_reads_a_nested_out_dir_and_its_hardware(tmp_path):
    run = tmp_path / "excavator" / "real-run" / "excavator" / "runs" / "run-a"
    _write_run_progress(run, {"class": "excavator", "run_id": "id-a",
                          "status": "running", "current_epoch": 2, "epochs_total": 8})
    (run / "hardware.jsonl").write_text(
        json.dumps({"ts": 1797017131.1,
                    "gpus": [{"index": 0, "mem_used_mib": 900,
                              "mem_total_mib": 20475, "util_pct": 40}],
                    "ram_used_mib": 8192, "ram_total_mib": 65536}) + "\n"
        + "{half written\n", encoding="utf-8")
    attempts = classifier.run_attempts([tmp_path])
    assert len(attempts) == 1
    attempt = attempts[0]
    assert attempt["class"] == "excavator"
    assert attempt["run_id"] == "id-a"
    assert attempt["progress"]["status"] == "running"
    # The sampler's hardware schema is normalised to the dashboard's shape.
    sample = attempt["hardware"][0]
    assert sample["gpus"][0]["used_mib"] == 900
    assert sample["gpus"][0]["total_mib"] == 20475
    assert sample["ram_used_mb"] == 8192 and sample["ram_total_mb"] == 65536
    assert sample["ts"].startswith("2026-")


def test_run_attempts_merges_copies_of_one_run_by_run_id(tmp_path):
    payload = {"class": "excavator", "run_id": "same-run", "status": "complete"}
    _write_run_progress(tmp_path / "excavator", payload)
    _write_run_progress(tmp_path / "excavator" / "real-run" / "excavator", payload)
    attempts = classifier.run_attempts([tmp_path])
    assert len(attempts) == 1
    assert len(attempts[0]["sources"]) == 2
    assert attempts[0]["flat"] is True


def test_run_attempts_keeps_an_active_attempt_with_no_progress(tmp_path):
    run = tmp_path / "excavator" / "real-run" / "excavator" / "runs" / "run-b"
    run.mkdir(parents=True)
    (run / "sampler.pid").write_text(
        json.dumps({"remote_pid": 1, "transport_pid": 2}), encoding="utf-8")
    attempts = classifier.run_attempts([tmp_path])
    assert attempts[0]["run_id"] == "run-b"  # named after its runs/ directory
    assert attempts[0]["sampler"]["remote_pid"] == 1
    assert attempts[0]["progress"] is None
    (run / "release_proof.json").write_text(json.dumps({"released": True}),
                                            encoding="utf-8")
    released = classifier.run_attempts([tmp_path])[0]
    assert released["release"] == {"released": True}


def test_run_attempts_degrades_on_a_half_written_progress_file(tmp_path):
    run = tmp_path / "excavator" / "runs" / "run-c"
    run.mkdir(parents=True)
    (run / "progress.json").write_text('{"status": "run', encoding="utf-8")
    attempts = classifier.run_attempts([tmp_path])
    assert attempts[0]["progress"]["status"] == "failed"
    assert attempts[0]["progress"]["malformed"] is True
    assert "still being written" in attempts[0]["progress"]["errors"][0]


def test_run_attempts_reads_every_configured_root(tmp_path):
    for name in ("root-a", "root-b"):
        _write_run_progress(tmp_path / name / "excavator",
                        {"class": "excavator", "run_id": name,
                         "status": "complete"})
    attempts = classifier.run_attempts([tmp_path / "root-a", tmp_path / "root-b"])
    assert {attempt["run_id"] for attempt in attempts} == {"root-a", "root-b"}
    assert classifier.run_attempts([tmp_path / "missing"]) == []


def test_all_progress_wraps_every_discovered_run(tmp_path):
    _write_run_progress(tmp_path / "excavator" / "runs" / "run-d",
                    {"class": "excavator", "run_id": "run-d", "status": "complete"})
    entries = classifier.all_progress(tmp_path)
    assert [entry["class"] for entry in entries] == ["excavator"]
    assert entries[0]["attempt"]["run_id"] == "run-d"


def test_normalise_hardware_sample_accepts_both_schema_styles():
    sample = classifier.normalise_hardware_sample({
        "ts": 1797017131.1,
        "gpus": [{"index": 0, "mem_used_mib": 5, "mem_total_mib": 10, "util_pct": 1}],
        "ram_used_mib": 1, "ram_total_mib": 2})
    assert sample["gpus"][0] == {"index": 0, "name": None, "used_mib": 5,
                                 "total_mib": 10, "util_pct": 1,
                                 "util_mem_pct": None, "temp_c": None,
                                 "power_w": None}
    assert sample["ram_used_mb"] == 1 and sample["ram_total_mb"] == 2
    # No timestamp -> unusable, never a sample dated "now".
    assert classifier.normalise_hardware_sample({"gpus": []}) is None

def test_run_attempts_never_merge_two_snapshots_that_reuse_a_run_id(tmp_path):
    # r7 and r8 genuinely share a run_id in this checkout; their progress
    # snapshots differ, so they are two runs, not one merged entry.
    for name, updated in (("r7", "2026-12-11T14:45:44Z"),
                          ("r8", "2026-12-11T20:27:58Z")):
        directory = tmp_path / "excavator" / "runs" / name
        directory.mkdir(parents=True)
        (directory / "progress.json").write_text(json.dumps(
            {"class": "excavator", "run_id": "same", "status": "running",
             "updated_at": updated}), encoding="utf-8")
    attempts = classifier.run_attempts([tmp_path])
    assert len(attempts) == 2
    assert {attempt["progress"]["updated_at"] for attempt in attempts} == {
        "2026-12-11T14:45:44Z", "2026-12-11T20:27:58Z"}
