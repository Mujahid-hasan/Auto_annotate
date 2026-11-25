import hashlib
import json
from dashboard.classifier import (STATUS, load_results, availability_message,
                                  split_rows)
from dashboard.classifier import provenance_for_row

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
