"""Hermetic tests for the FastAPI control-panel app."""

import asyncio
import json

import pytest
from fastapi.sse import EventSourceResponse
from fastapi.testclient import TestClient

from dashboard import classifier, state
from dashboard.app import app
from dashboard.classifier import load_results as real_load_results

client = TestClient(app)


@pytest.fixture(autouse=True)
def hermetic_dashboard(monkeypatch, tmp_path):
    """Replace every live adapter with a local fake; keep audit writes in tmp_path.

    snapshot() would otherwise issue an HTTP GET to the remote server and run
    schtasks via subprocess. The classifier reader and action gateway would
    otherwise read/writes files inside the repository.
    """
    monkeypatch.setattr(
        state, "server_snapshot",
        lambda *a, **k: {"url": "http://testserver:9013", "healthy": True, "port": 9013},
    )
    monkeypatch.setattr(
        state, "task_snapshot",
        lambda *a, **k: {"annotate_full": {"state": "Absent"},
                         "annotate_verify150": {"state": "Absent"}},
    )
    monkeypatch.setattr(state, "lock_snapshot",
                        lambda *a, **k: {"state": "free", "owner": None})
    monkeypatch.setattr(state, "gpu_snapshot",
                        lambda *a, **k: {"ts": None, "gpus": [], "age_s": None})
    monkeypatch.setattr(state, "write_gpu_snapshot", lambda *a, **k: {
        "ts": "2026-11-25T00:00:00+00:00", "nvidia_smi": "1, 4 MiB\n2, 4 MiB"})
    monkeypatch.setattr(state, "progress_from_file", lambda *a, **k: {
        "done": 2, "planned": k.get("planned", 4), "tokens": 330, "tokens_per_s": 5.5,
        "eta_s": 60.0, "latency_p50": 2.0, "latency_p95": 2.9, "latency_max": 3.0,
        "stalled": False, "source": "fake://progress.jsonl",
        "rate_basis": "row timestamps", "last_write": "2026-11-25T00:01:00+00:00",
    })

    row = {"table": "primary", "label": "candidate", "in_flight": False}
    monkeypatch.setattr(classifier, "load_results", lambda *a, **k: {
        "status": "complete", "rows": [row], "primary": [row], "secondary": [],
        "source_path": "fake://results.json", "source_sha256": "0" * 64,
    })

    monkeypatch.setattr("dashboard.app.config.EVENTS_PATH", tmp_path / "events.jsonl")


def test_health_and_static():
    assert client.get("/api/status").json()["ok"] is True
    assert client.get("/").status_code == 200

def test_state_and_metrics_endpoints():
    state = client.get("/api/state").json()
    assert "lock" in state and "server" in state and "gpu" in state
    metrics = client.get("/api/metrics").json()
    assert "crop-verification/telehandler" in metrics

def test_classifier_endpoint():
    data = client.get("/api/classifier").json()
    assert data["status"] in ("running", "complete", "failed", "unavailable")


def test_progress_endpoint():
    data = client.get("/api/progress").json()
    assert data["done"] == 2 and data["eta_s"] == 60.0
    assert "lock" in client.get("/api/state").json()
    assert client.get("/api/progress", params={"planned": 0}).status_code == 422
    assert client.get("/api/progress", params={"planned": 100001}).status_code == 422
    assert client.get("/api/progress", params={"planned": 7}).json()["planned"] == 7

def test_preview_and_confirm_refusal():
    p = client.post("/api/actions/preview", json={"action": "release_gpu"}).json()
    assert len(p["preview_sha256"]) == 64
    r = client.post("/api/actions/execute", json={"preview": p, "confirm": False})
    assert r.status_code == 400


def test_stream_first_event():
    # The endpoint's generator loops forever, so do not run it through
    # client.stream(): pulling one item and closing it directly is bounded.
    route = next(r for r in app.routes if getattr(r, "path", None) == "/api/stream")
    assert route.response_class is EventSourceResponse

    async def first_event():
        gen = route.endpoint()
        try:
            return await gen.__anext__()
        finally:
            await gen.aclose()

    payload = asyncio.run(first_event())
    assert "lock" in payload and "server" in payload and "gpu" in payload
    assert "progress" in payload


def test_preview_rejects_missing_and_invalid_action():
    assert client.post("/api/actions/preview", json={}).status_code == 400
    assert client.post("/api/actions/preview", json={"action": "rm_rf"}).status_code == 400
    # Unhashable input must not escape the allowlist check as a 500/TypeError.
    assert client.post("/api/actions/preview", json={"action": ["release_gpu"]}).status_code == 400


def test_execute_rejects_missing_preview():
    r = client.post("/api/actions/execute", json={})
    assert r.status_code == 400
    assert "preview" in r.json()["detail"]


def test_unknown_curve_key_is_bad_request():
    r = client.get("/api/curve", params={"key": "not-a-curve"})
    assert r.status_code == 400


def test_events_tail_is_bounded():
    assert client.get("/api/events", params={"tail": 0}).status_code == 422
    assert client.get("/api/events", params={"tail": 1001}).status_code == 422
    assert client.get("/api/events", params={"tail": 1000}).status_code == 200


def test_logs_endpoint_separate_from_events():
    data = client.get("/api/logs").json()
    assert set(data) == {"logs", "history"}
    assert client.get("/api/events").status_code == 200


def test_classifier_endpoint_excludes_in_flight_from_tables(monkeypatch, tmp_path):
    # Build the running-shaped result through the real adapter so that
    # primary/secondary are whatever the adapter derives, then serve it.
    payload = {
        "class": "excavator", "status": "running",
        "generated_at": "2026-11-25T00:00:00+00:00",
        "rows": [
            {"model": "resnet18", "table": "primary", "seed": 1, "metrics": {"f1": 0.7},
             "in_flight": False, "provenance": {}},
            {"model": "resnet50", "table": "primary", "seed": 2, "metrics": {},
             "in_flight": True, "provenance": {}},
        ],
        "baseline": {"model": "resnet18"}, "pr_curves": {}, "confusion_matrices": {},
        "latency": {}, "vram": {},
    }
    root = tmp_path / "results"
    path = root / "excavator" / "results.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    adapter_result = real_load_results(root)
    monkeypatch.setattr(classifier, "load_results", lambda *a, **k: adapter_result)

    data = client.get("/api/classifier").json()
    assert data["status"] == "running"
    assert data["primary"] == []
    assert data["secondary"] == []
    assert len(data["in_flight"]) == 1
    assert data["in_flight"][0]["model"] == "resnet50"


def test_charts_endpoint_returns_real_dials():
    data = client.get("/api/charts").json()
    assert "dials" in data and "multiples" in data
    assert all("band" in d for d in data["dials"])
    assert len(data["dials"]) > 0
    assert data["dials"][0]["points"] and data["dials"][0]["band"][3]
    assert data["progress"]["done"] == 2


def test_preview_open_gate_and_rejects_bad_stage():
    p = client.post("/api/actions/preview", json={
        "action": "open_gate", "options": {"class": "telehandler", "gate": "07-verdict"},
    }).json()
    assert p["answer_file"].endswith("answers.txt")
    assert p["argv"] is None
    assert client.post("/api/actions/preview", json={
        "action": "start_annotate", "options": {"stage": "drop-tables"},
    }).status_code == 400
    r = client.post("/api/actions/preview", json={"action": "resume_last_frame"})
    assert r.json()["checks"]["done"] == 2
