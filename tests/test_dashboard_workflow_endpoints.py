import inspect
import json
import sys

import pytest
from fastapi.testclient import TestClient

from dashboard import actions, classifier, config, settings, workflows
from dashboard import app as app_module
from dashboard.app import app

client = TestClient(app)


@pytest.fixture
def hermetic(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "SETTINGS_PATH", tmp_path / "settings.json")
    monkeypatch.setattr(config, "EVENTS_PATH", tmp_path / "events.jsonl")
    monkeypatch.setattr(actions.subprocess, "run",
                        lambda argv, **kw: type("R", (), {
                            "returncode": 0, "stdout": "", "stderr": ""})())
    return tmp_path


def test_preview_endpoint_echoes_argv_and_hash(hermetic):
    response = client.post("/api/workflows/crop-verification/preview",
                           json={"action": "verify_crops", "options": {"limit": 3}})
    assert response.status_code == 200
    body = response.json()
    assert body["argv"][:2] == [sys.executable, "scripts/verify_crops.py"]
    assert body["argv"][body["argv"].index("--limit") + 1] == "3"
    assert len(body["preview_sha256"]) == 64


def test_unknown_workflow_and_action_are_400(hermetic):
    assert client.post("/api/workflows/nope/preview",
                       json={"action": "verify_crops"}).status_code == 400
    assert client.post("/api/workflows/crop-verification/preview",
                       json={"action": "launch_gpu"}).status_code == 400


def test_execute_requires_confirm_and_hash(hermetic):
    preview = client.post("/api/workflows/crop-verification/preview",
                          json={"action": "verify_crops"}).json()
    denied = client.post("/api/workflows/crop-verification/execute",
                         json={"preview": preview, "confirm": False})
    assert denied.status_code == 400
    tampered = dict(preview)
    tampered["argv"] = ["powershell", "-Command", "Write-Host tampered"]
    denied = client.post("/api/workflows/crop-verification/execute",
                         json={"preview": tampered, "confirm": True})
    assert denied.status_code == 400


def test_gpu_guard_is_reused(hermetic, monkeypatch):
    monkeypatch.setattr(classifier, "any_progress_running", lambda: True)
    preview = client.post("/api/workflows/controls/preview",
                          json={"action": "launch_gpu"}).json()
    response = client.post("/api/workflows/controls/execute",
                           json={"preview": preview, "confirm": True})
    assert response.status_code == 409
    assert "GPU launch/release disabled" in response.json()["detail"]


def test_query_params_cannot_override_the_action(hermetic):
    body = client.post("/api/workflows/controls/preview?action=launch_gpu",
                       json={"action": "gpu_status"}).json()
    assert body["action"] == "gpu_status"


def test_execute_query_cannot_override_the_action(hermetic):
    preview = client.post("/api/workflows/crop-verification/preview",
                          json={"action": "verify_crops"}).json()
    response = client.post("/api/workflows/crop-verification/execute?action=launch_gpu",
                           json={"preview": preview, "confirm": True})
    assert response.status_code == 200
    assert response.json()["target"] == "verify_crops"


def test_execute_endpoint_is_async_and_uses_to_thread(hermetic, monkeypatch):
    assert inspect.iscoroutinefunction(app_module.api_workflow_execute)
    seen = []
    real_to_thread = app_module.asyncio.to_thread

    def spy(func, *args, **kwargs):
        seen.append(func)
        return real_to_thread(func, *args, **kwargs)

    monkeypatch.setattr(app_module.asyncio, "to_thread", spy)
    preview = client.post("/api/workflows/crop-verification/preview",
                          json={"action": "verify_crops"}).json()
    response = client.post("/api/workflows/crop-verification/execute",
                           json={"preview": preview, "confirm": True})
    assert response.status_code == 200
    assert seen and seen[0] is workflows.execute


def test_refusals_are_audited_without_touching_the_real_log(hermetic):
    preview = client.post("/api/workflows/crop-verification/preview",
                          json={"action": "verify_crops"}).json()
    response = client.post("/api/workflows/crop-verification/execute",
                           json={"preview": preview, "confirm": False})
    assert response.status_code == 400
    rows = [json.loads(line)
            for line in (hermetic / "events.jsonl").read_text(encoding="utf-8").splitlines()]
    assert any(row.get("result") == "refused" for row in rows)
    assert not (hermetic / "events.jsonl.tmp").exists()
