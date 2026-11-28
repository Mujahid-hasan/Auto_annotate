from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dashboard import config, exporters
from dashboard.app import app
from dashboard.events import read_events

client = TestClient(app)


@pytest.fixture
def hermetic(tmp_path, monkeypatch):
    monkeypatch.setattr(exporters, "EXPORT_ROOT", tmp_path / "exports")
    monkeypatch.setattr(config, "EVENTS_PATH", tmp_path / "events.jsonl")
    monkeypatch.setattr(exporters, "ADAPTERS", {
        "infer": lambda: ([{"ts": "t", "target": "crop", "status": "ok",
                            "model": "qwen3-vl-verification", "endpoint": "http://x/v1",
                            "prompt_sha256": "a" * 64, "rows": 1}], exporters.INFER_COLUMNS),
        "logs": lambda: ([{"ts": "t", "source": "x", "severity": "error", "detail": "boom"}],
                         exporters.LOG_COLUMNS),
        "classifier": lambda: ([], exporters.CLASSIFIER_COLUMNS),
        "annotation": lambda: ([], exporters.ANNOTATION_COLUMNS),
    })
    return tmp_path


def _body(fmt="json", **overrides):
    options = {"source": "infer", "filter_field": None, "filter_value": None, "format": fmt}
    options.update(overrides)
    return options


def test_preview_writes_nothing_and_returns_contract(hermetic):
    response = client.post("/api/export/preview", json=_body())
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok" and body["warning"] is None
    assert body["columns"] == list(exporters.INFER_COLUMNS)
    assert body["row_count"] == 1 and len(body["sha256"]) == 64
    assert body["destination"].endswith(body["sha256"][:12] + ".json")
    assert not (hermetic / "exports").exists()
    assert read_events(config.EVENTS_PATH) == []


def test_write_requires_hash_and_confirm(hermetic):
    preview = client.post("/api/export/preview", json=_body()).json()
    assert client.post("/api/export", json=dict(_body(), sha256="0" * 64, confirm=True)).status_code == 400
    assert client.post("/api/export", json=dict(_body(), sha256=preview["sha256"], confirm=False)).status_code == 400
    ok = client.post("/api/export", json=dict(_body(), sha256=preview["sha256"], confirm=True))
    assert ok.status_code == 200
    assert ok.json()["destination"] == preview["destination"]
    assert Path(ok.json()["destination"]).is_file()


def test_query_params_cannot_override_body(hermetic):
    preview = client.post("/api/export/preview", json=_body()).json()
    denied = client.post("/api/export?confirm=true&source=logs&sha256=" + preview["sha256"],
                         json=dict(_body(), sha256=preview["sha256"], confirm=False))
    assert denied.status_code == 400
    ok = client.post("/api/export?source=logs", json=dict(_body(), sha256=preview["sha256"], confirm=True))
    assert ok.status_code == 200
    assert ok.json()["destination"].startswith(str(exporters.EXPORT_ROOT))


def test_unknown_source_format_and_filter_are_refused_and_audited(hermetic):
    for body in (_body(source="evil"), _body(format="exe"),
                 _body(filter_field="target", filter_value="evil"),
                 dict(_body(), nope=1)):
        assert client.post("/api/export/preview", json=body).status_code == 400
    rows = read_events(config.EVENTS_PATH)
    assert len(rows) == 4
    assert all(row["result"] == "refused" for row in rows)


def test_exactly_one_event_per_write(hermetic):
    preview = client.post("/api/export/preview", json=_body()).json()
    client.post("/api/export", json=dict(_body(), sha256=preview["sha256"], confirm=True))
    rows = read_events(config.EVENTS_PATH)
    assert len(rows) == 1
    assert rows[0]["action"] == "export" and rows[0]["status"] == "ok"
    assert rows[0]["sha256"] == preview["sha256"]


def test_write_failure_is_honest(hermetic, monkeypatch):
    def boom(*args, **kwargs):
        raise OSError("disk down")

    monkeypatch.setattr(exporters, "_write_file", boom)
    preview = client.post("/api/export/preview", json=_body()).json()
    response = client.post("/api/export", json=dict(_body(), sha256=preview["sha256"], confirm=True))
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "export_error" and "disk down" in body["warning"]
    assert body["destination"] is None
    rows = read_events(config.EVENTS_PATH)
    assert rows[-1]["action"] == "export" and rows[-1]["status"] == "error"


def test_empty_source_exports_zero_rows(hermetic):
    preview = client.post("/api/export/preview", json=_body(source="annotation")).json()
    assert preview["row_count"] == 0
    response = client.post(
        "/api/export",
        json=dict(_body(source="annotation"), sha256=preview["sha256"], confirm=True))
    assert response.status_code == 200
    assert response.json()["row_count"] == 0
    assert Path(response.json()["destination"]).is_file()
