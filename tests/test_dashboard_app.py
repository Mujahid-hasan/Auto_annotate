"""Hermetic tests for the FastAPI control-panel app."""

import asyncio

import pytest
from fastapi.sse import EventSourceResponse
from fastapi.testclient import TestClient

from dashboard import classifier, state
from dashboard.app import app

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
