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

