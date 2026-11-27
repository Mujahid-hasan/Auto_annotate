# tests/test_dashboard_settings_endpoints.py
import pytest
from fastapi.testclient import TestClient

from dashboard import config, settings
from dashboard.app import app

client = TestClient(app)


@pytest.fixture
def store(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    monkeypatch.setattr(settings, "SETTINGS_PATH", path)
    return path


def test_get_classifier_keeps_its_legacy_shape(store):
    response = client.get("/api/settings/classifier")
    assert response.status_code == 200
    body = response.json()
    assert sorted(body["score_files"]) == sorted(config.SCORES_FILES)
    assert sorted(body["curve_files"]) == sorted(config.CURVE_FILES)
    assert body["metric_columns"] == ["AP_PR_AUC", "AP_delta_vs_baseline"]
    assert body["baseline_label"] == "current baseline"


@pytest.mark.parametrize("workflow", ["crop-verification", "annotation", "classifier", "inference"])
def test_get_every_workflow_is_allowlisted(store, workflow):
    assert client.get("/api/settings/" + workflow).status_code == 200


def test_unknown_workflow_is_400(store):
    assert client.get("/api/settings/nope").status_code == 400


def test_post_persists_only_allowlisted_fields(store):
    response = client.post("/api/settings/crop-verification", json={"limit": 7})
    assert response.status_code == 200
    assert response.json()["limit"] == 7
    assert client.get("/api/settings/crop-verification").json()["limit"] == 7


def test_post_unknown_field_and_traversal_are_400(store):
    assert client.post("/api/settings/crop-verification",
                       json={"settings_path": "../app.py"}).status_code == 400
    assert client.post("/api/settings/crop-verification",
                       json={"annotations": "../../app.py"}).status_code == 400


def test_query_cannot_override_the_server_side_store(store):
    response = client.get("/api/settings/classifier",
                          params={"path": "../app.py", "workflow": "nope"})
    assert response.status_code == 200
    assert response.json()["baseline_label"] == "current baseline"


def test_post_query_cannot_override_the_workflow(store):
    response = client.post("/api/settings/crop-verification?workflow=classifier",
                           json={"limit": 2})
    assert response.status_code == 200
    assert response.json()["limit"] == 2
    assert client.get("/api/settings/classifier").json()["baseline_label"] == "current baseline"
