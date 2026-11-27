import json

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from dashboard import config, inference, settings
from dashboard.app import app

client = TestClient(app)


class _FakeCompletions:
    def create(self, **kwargs):
        message = type("M", (), {})()
        message.content = json.dumps({
            "validity": "good", "predicted_class": "telehandler",
            "confidence": 0.9, "reason": "valid machine",
        })
        choice = type("C", (), {})()
        choice.message = message
        response = type("R", (), {})()
        response.choices = [choice]
        return response


class _FakeClient:
    def __init__(self, *args, **kwargs):
        self.chat = type("Chat", (), {"completions": _FakeCompletions()})()


@pytest.fixture
def hermetic(tmp_path, monkeypatch):
    image = tmp_path / "crop.jpg"
    Image.new("RGB", (40, 40), "white").save(image)
    monkeypatch.setattr(config, "EVENTS_PATH", tmp_path / "events.jsonl")
    monkeypatch.setattr(settings, "SETTINGS_PATH", tmp_path / "settings.json")
    monkeypatch.setattr(settings, "resolve_path", lambda value: image)
    monkeypatch.setattr(inference, "OpenAI", _FakeClient)
    return tmp_path


def _crop_body(**overrides):
    options = {"image": "reports/crop.jpg", "model": "qwen3-vl-verification",
               "classes": ["telehandler"], "prompt_mode": "strict",
               "max_tokens": 128}
    options.update(overrides)
    return {"options": options, "confirm": True}


def _events(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_crop_returns_provenance_and_appends_one_event(hermetic):
    response = client.post("/api/infer/crop", json=_crop_body())
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok" and body["warning"] is None
    row = body["rows"][0]
    assert row["validity"] == "good" and row["status"] == "measured"
    assert len(row["prompt_sha256"]) == 64
    assert row["model"] == "qwen3-vl-verification"
    assert row["endpoint"].startswith("http://")
    rows = _events(hermetic / "events.jsonl")
    assert len(rows) == 1 and rows[0]["action"] == "infer" and rows[0]["status"] == "ok"


def test_confirm_is_required(hermetic):
    body = _crop_body()
    body["confirm"] = False
    assert client.post("/api/infer/crop", json=body).status_code == 400


def test_unknown_option_is_refused_and_audited(hermetic):
    body = _crop_body()
    body["options"]["nope"] = 1
    assert client.post("/api/infer/crop", json=body).status_code == 400
    rows = _events(hermetic / "events.jsonl")
    assert rows[0]["result"] == "refused"


def test_query_params_cannot_override_the_body(hermetic):
    body = _crop_body()
    body["confirm"] = False
    denied = client.post("/api/infer/crop?confirm=true", json=body)
    assert denied.status_code == 400
    ok = client.post("/api/infer/crop?model=evil-model", json=_crop_body())
    assert ok.json()["rows"][0]["model"] == "qwen3-vl-verification"


def test_crop_rejects_file_prompt_mode_and_multiple_classes(hermetic):
    assert client.post("/api/infer/crop",
                       json=_crop_body(prompt_mode="file")).status_code == 400
    assert client.post("/api/infer/crop",
                       json=_crop_body(classes=["telehandler", "concrete_mixer_truck"])).status_code == 400


def test_backend_failure_returns_not_measured_and_a_chip(hermetic, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("backend down")

    monkeypatch.setattr(inference, "call", boom)
    response = client.post("/api/infer/crop", json=_crop_body())
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "backend_error" and "backend down" in body["warning"]
    row = body["rows"][0]
    assert row["validity"] is None and row["status"] == "not_measured"
    assert len(row["prompt_sha256"]) == 64


def test_full_returns_boxes_with_provenance(hermetic, monkeypatch):
    class FullCompletions(_FakeCompletions):
        def create(self, **kwargs):
            message = type("M", (), {})()
            message.content = json.dumps({"boxes": [
                {"bbox_2d": [1, 2, 30, 30], "label": "telehandler"}]})
            choice = type("C", (), {})()
            choice.message = message
            response = type("R", (), {})()
            response.choices = [choice]
            return response

    class FullClient(_FakeClient):
        def __init__(self, *args, **kwargs):
            self.chat = type("Chat", (), {"completions": FullCompletions()})()

    monkeypatch.setattr(inference, "OpenAI", FullClient)
    body = {"options": {"image": "reports/full.jpg", "model": "qwen3-vl-verification",
                        "classes": ["telehandler", "concrete_mixer_truck"],
                        "box_rule": "whole", "discriminators": "sharpened",
                        "max_tokens": 256}, "confirm": True}
    response = client.post("/api/infer/full", json=body)
    assert response.status_code == 200
    row = response.json()["rows"][0]
    assert row["bbox_2d"] == [1, 2, 30, 30] and row["status"] == "measured"
    assert len(row["prompt_sha256"]) == 64


def test_full_can_save_crops_inside_the_repo(hermetic, tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    (repo / "reports").mkdir(parents=True)
    monkeypatch.setattr(config, "REPO", repo)

    class FullCompletions(_FakeCompletions):
        def create(self, **kwargs):
            message = type("M", (), {})()
            message.content = json.dumps({"boxes": [
                {"bbox_2d": [1, 2, 30, 30], "label": "telehandler"}]})
            choice = type("C", (), {})()
            choice.message = message
            response = type("R", (), {})()
            response.choices = [choice]
            return response

    class FullClient(_FakeClient):
        def __init__(self, *args, **kwargs):
            self.chat = type("Chat", (), {"completions": FullCompletions()})()

    monkeypatch.setattr(inference, "OpenAI", FullClient)
    body = {"options": {"image": "reports/full.jpg", "model": "qwen3-vl-verification",
                        "classes": ["telehandler"], "box_rule": "whole",
                        "discriminators": "current", "max_tokens": 256,
                        "save_crops": True}, "confirm": True}
    response = client.post("/api/infer/full", json=body)
    assert response.status_code == 200
    saved = response.json()["rows"][0]["crop_path"]
    assert saved.startswith("reports/annotation/inference_crops/")
    assert (repo / saved).is_file()
