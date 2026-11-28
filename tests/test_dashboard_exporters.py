import json
from pathlib import Path

import pytest
from fastapi import HTTPException

from dashboard import config, exporters
from dashboard.events import read_events


@pytest.fixture
def hermetic(tmp_path, monkeypatch):
    monkeypatch.setattr(exporters, "EXPORT_ROOT", tmp_path / "exports")
    monkeypatch.setattr(config, "EVENTS_PATH", tmp_path / "events.jsonl")
    monkeypatch.setattr(exporters.classifier, "classifier_payload", lambda: {
        "scored": [
            {"model": "resnet18", "table": "primary", "seed": 1,
             "label": "current baseline",
             "metrics": {"AP_PR_AUC": 0.9, "AP_delta_vs_baseline": 0.0}},
            {"model": "resnet50", "table": "secondary", "seed": 2,
             "label": "candidate", "metrics": {"AP_PR_AUC": 0.7}},
        ],
        "metric_columns": ["AP_PR_AUC", "AP_delta_vs_baseline"],
        "source_sha256": "a" * 64,
    })
    monkeypatch.setattr(exporters.state, "progress_from_file", lambda: {
        "done": 3, "planned": 10, "stalled": True, "last_frame": "a.jpg",
    })
    monkeypatch.setattr(exporters, "read_events", lambda path, tail=100: [
        {"action": "infer", "target": "crop", "status": "ok",
         "model": "qwen3-vl-verification", "endpoint": "http://x/v1",
         "prompt_sha256": "b" * 64, "rows": 1},
        {"action": "infer", "target": "full", "result": "refused", "reason": "bad"},
        {"action": "other", "target": "crop", "status": "ok"},
    ])
    monkeypatch.setattr(exporters.logs, "logs_payload", lambda tail=50: {"logs": [
        {"ts": "t", "source": "x", "severity": "error", "detail": "a,b\nc|d"},
        {"ts": "t", "source": "y", "severity": "info", "detail": "ok"},
    ]})
    return tmp_path


def _options(source="infer", fmt="json", field=None, value=None):
    return {"source": source, "filter_field": field, "filter_value": value, "format": fmt}


def test_preview_returns_columns_count_destination_and_hash(hermetic):
    result = exporters.preview(_options())
    assert result["status"] == "ok"
    assert result["columns"] == list(exporters.INFER_COLUMNS)
    assert result["row_count"] == 2
    assert len(result["sha256"]) == 64
    assert result["destination"].endswith("infer-%s.json" % result["sha256"][:12])
    assert result["warning"] is None
    assert not (hermetic / "exports").exists()


def test_hash_is_deterministic_and_sensitive_to_options(hermetic):
    a = exporters.preview(_options())["sha256"]
    b = exporters.preview(_options())["sha256"]
    assert a == b
    assert exporters.preview(_options(fmt="csv"))["sha256"] != a
    assert exporters.preview(_options(source="logs"))["sha256"] != a


def test_filter_applies_exact_allowlisted_value(hermetic):
    result = exporters.preview(_options(field="target", value="crop"))
    assert result["row_count"] == 1
    assert exporters.preview(_options(field="target", value="full"))["row_count"] == 1


def test_unknown_filter_value_is_refused_and_audited(hermetic):
    with pytest.raises(HTTPException) as exc:
        exporters.preview(_options(field="target", value="evil"))
    assert exc.value.status_code == 400
    rows = read_events(config.EVENTS_PATH)
    assert len(rows) == 1 and rows[0]["result"] == "refused"


def test_write_requires_matching_hash_and_confirm(hermetic):
    preview = exporters.preview(_options())
    with pytest.raises(HTTPException):
        exporters.write(dict(_options(), sha256="0" * 64, confirm=True))
    with pytest.raises(HTTPException):
        exporters.write(dict(_options(), sha256=preview["sha256"], confirm=False))
    result = exporters.write(dict(_options(), sha256=preview["sha256"], confirm=True))
    assert result["status"] == "ok"
    assert result["destination"] == preview["destination"]
    assert Path(preview["destination"]).is_file()


def test_exactly_one_event_per_write(hermetic):
    preview = exporters.preview(_options())
    exporters.write(dict(_options(), sha256=preview["sha256"], confirm=True))
    rows = read_events(config.EVENTS_PATH)
    assert len(rows) == 1
    assert rows[0]["action"] == "export" and rows[0]["status"] == "ok"
    assert rows[0]["sha256"] == preview["sha256"]


def test_all_three_formats_render_without_inventing_values(hermetic):
    for fmt, needle in (("json", '"target"'), ("csv", "target"), ("md", "| target |")):
        options = _options(source="infer", fmt=fmt)
        preview = exporters.preview(options)
        exporters.write(dict(options, sha256=preview["sha256"], confirm=True))
        text = Path(preview["destination"]).read_text(encoding="utf-8")
        assert needle in text
        assert "evil" not in text


def test_separators_are_escaped_in_csv_and_markdown(hermetic):
    for fmt, needle in (("csv", "c|d"), ("md", "c\\|d")):
        options = _options(source="logs", fmt=fmt)
        preview = exporters.preview(options)
        exporters.write(dict(options, sha256=preview["sha256"], confirm=True))
        text = Path(preview["destination"]).read_text(encoding="utf-8")
        assert needle in text


def test_classifier_adapter_uses_scored_rows_only(hermetic):
    rows, columns = exporters._classifier()
    assert len(rows) == 2
    assert columns == exporters.CLASSIFIER_COLUMNS + ("AP_PR_AUC", "AP_delta_vs_baseline")
    assert rows[0]["source_sha256"] == "a" * 64
    assert rows[1]["AP_delta_vs_baseline"] is None


def test_annotation_adapter_stringifies_stalled(hermetic):
    rows, columns = exporters._annotation()
    assert rows[0]["stalled"] == "true"
    assert "latency_p50" in columns


def test_infer_adapter_normalises_refusal_status_and_ignores_other_actions(hermetic):
    rows, _ = exporters._infer()
    assert len(rows) == 2
    assert rows[1]["status"] == "refused"


def test_unhashable_filter_field_is_refused_and_audited(hermetic):
    for field in (["target"], {"target": 1}):
        with pytest.raises(HTTPException) as exc:
            exporters.preview(_options(field=field, value="crop"))
        assert exc.value.status_code == 400
    with pytest.raises(HTTPException) as exc:
        exporters.preview({1: "x"})
    assert exc.value.status_code == 400
    rows = read_events(config.EVENTS_PATH)
    assert len(rows) == 3 and all(r["result"] == "refused" for r in rows)


def test_containment_guard_rejects_escaping_destination(hermetic):
    with pytest.raises(ValueError):
        exporters._destination({"source": "../evil", "format": "json"}, "0" * 64)
