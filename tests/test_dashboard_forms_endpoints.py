"""API contracts for the workflow-form endpoints (slice 6).

The pages read /api/forms/{workflow}, the existing preview/execute endpoints
(which now carry display-only views) and the inference preview/execute pair.
The invariant that matters most: adding the summary to a preview payload must
not break the confirmed hash, so a preview taken from the endpoint still
executes.
"""

import json
import sys
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from dashboard import actions, config, inference, settings
from dashboard import app as app_module
from dashboard.app import app

client = TestClient(app)


@pytest.fixture
def hermetic(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "SETTINGS_PATH", tmp_path / "settings.json")
    monkeypatch.setattr(config, "EVENTS_PATH", tmp_path / "events.jsonl")
    monkeypatch.setattr(app_module, "_job_running", lambda: False)
    monkeypatch.setattr(actions.subprocess, "run",
                        lambda argv, **kw: SimpleNamespace(returncode=0,
                                                          stdout="", stderr=""))
    return tmp_path


def _events(path):
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


# --- /api/forms/{workflow} ---------------------------------------------------

def test_forms_endpoint_serves_one_workflow(hermetic):
    response = client.get("/api/forms/annotation")
    assert response.status_code == 200
    body = response.json()
    assert body["title"] == "Annotate images"
    assert len(body["forms"]) == 1
    assert 1 <= len(body["forms"][0]["decisions"]) <= 3
    assert body["forms"][0]["advanced"]["groups"]
    assert body["last"]["empty"]["title"] == "No result yet"
    assert body["history"]["empty"]


def test_forms_endpoint_serves_both_inference_modes(hermetic):
    body = client.get("/api/forms/inference").json()
    assert [form["target"] for form in body["forms"]] == ["crop", "full"]
    assert [form["tab"] for form in body["forms"]] == ["Crop", "Full image"]


def test_forms_endpoint_refuses_an_unknown_workflow(hermetic):
    assert client.get("/api/forms/nope").status_code == 400


def test_forms_endpoint_reflects_saved_settings_and_keeps_choices(hermetic):
    saved = client.post("/api/settings/crop-verification",
                        json={"classes": ["telehandler"], "limit": 7})
    assert saved.status_code == 200
    body = client.get("/api/forms/crop-verification").json()
    fields = {field["key"]: field
              for decision in body["forms"][0]["decisions"]
              for field in decision["fields"]}
    classes = fields["classes"]
    assert sorted(choice["value"] for choice in classes["choices"]) == sorted(config.CLASSES)
    assert [c["value"] for c in classes["choices"] if c["selected"]] == ["telehandler"]
    # limit lives in Advanced; find it there.
    advanced = {field["key"]: field
                for group in body["forms"][0]["advanced"]["groups"]
                for field in group["fields"]}
    assert advanced["limit"]["value"] == 7
    assert advanced["limit"]["is_default"] is False


def test_forms_endpoint_reads_history_and_last_result_from_the_audit_log(hermetic):
    events = [
        {"ts": "2026-12-10T10:00:00+00:00", "action": "workflow_execute",
         "target": "propose", "workflow": "annotation", "result": "ok",
         "returncode": 0,
         "argv": ["python", "scripts/annotation/propose.py",
                  "--dataset", "ds", "--frames", "20", "--out",
                  "reports/annotation/x.jsonl"]},
        {"ts": "2026-12-10T09:00:00+00:00", "action": "infer", "target": "crop",
         "status": "ok", "rows": 3, "model": "qwen3-vl-verification",
         "prompt_sha256": "a" * 64},
    ]
    (hermetic / "events.jsonl").write_text(
        "\n".join(json.dumps(row) for row in events) + "\n", encoding="utf-8")

    annotation = client.get("/api/forms/annotation").json()
    assert annotation["history"]["rows"][0]["id"].startswith("AN-")
    assert annotation["last"]["title"].startswith("Last run AN-")
    assert annotation["last"]["status"]["label"] == "Succeeded"
    assert any(link["label"] == "Open run report"
               for link in annotation["last"].get("links", []))

    inference_view = client.get("/api/forms/inference").json()
    row = inference_view["history"]["rows"][0]
    assert row["id"].startswith("IN-")
    detail = {item["k"]: item["v"] for item in row["detail"]}
    assert detail["Model"] == "qwen3-vl-verification"
    assert detail["Rows"] == "3"


# --- preview / execute carry the display views, the hash still holds --------

def test_annotation_preview_has_the_summary_and_still_executes(hermetic):
    preview = client.post("/api/workflows/annotation/preview",
                          json={"action": "propose",
                                "options": {"frames": 3, "workers": 2}})
    assert preview.status_code == 200
    body = preview.json()
    # Existing keys are unchanged.
    assert body["action"] == "propose"
    assert body["argv"][:2] == [sys.executable, "scripts/annotation/propose.py"]
    assert len(body["preview_sha256"]) == 64
    # The new display view is plain words.
    assert "Annotate 3 frames" in body["summary"]["headline"]
    facts = {fact["k"]: fact["v"] for fact in body["summary"]["facts"]}
    assert facts["Workers"] == "2 parallel requests"

    # The summary is part of the hashed payload: the confirmed execute passes.
    executed = client.post("/api/workflows/annotation/execute",
                           json={"preview": body, "confirm": True})
    assert executed.status_code == 200, executed.text
    record = executed.json()
    assert record["result"] == "ok"
    assert record["view"]["state"] == "ok"
    assert record["view"]["headline"] == "The run finished."


def test_tampering_with_the_summary_is_refused(hermetic):
    preview = client.post("/api/workflows/crop-verification/preview",
                          json={"action": "verify_crops"}).json()
    preview["summary"]["headline"] = "Something else entirely."
    response = client.post("/api/workflows/crop-verification/execute",
                           json={"preview": preview, "confirm": True})
    assert response.status_code == 400


def test_crop_preview_summary_reads_the_real_argv(hermetic):
    body = client.post("/api/workflows/crop-verification/preview",
                       json={"action": "verify_crops",
                             "options": {"limit": 3}}).json()
    facts = {fact["k"]: fact["v"] for fact in body["summary"]["facts"]}
    assert facts["Limit"] == "3"
    assert facts["Prompt"] == "Strict"
    assert body["summary"]["details"]["argv"].startswith(sys.executable)


def test_controls_preview_has_no_workflow_summary(hermetic):
    body = client.post("/api/workflows/controls/preview",
                       json={"action": "gpu_status"}).json()
    assert body["action"] == "gpu_status"
    assert "summary" not in body


# --- inference preview and display views ------------------------------------

@pytest.fixture
def infer_hermetic(hermetic, monkeypatch):
    image = hermetic / "crop.jpg"
    Image.new("RGB", (40, 40), "white").save(image)
    monkeypatch.setattr(settings, "resolve_path", lambda value: image)
    return hermetic


def _crop_options(**overrides):
    options = {"image": "reports/crop.jpg", "model": "qwen3-vl-verification",
               "classes": ["telehandler"], "prompt_mode": "strict",
               "max_tokens": 128}
    options.update(overrides)
    return options


def test_inference_preview_describes_the_request_without_side_effects(infer_hermetic):
    response = client.post("/api/infer/crop/preview",
                           json={"options": _crop_options()})
    assert response.status_code == 200
    body = response.json()
    assert body["headline"] == "Ask the model to judge this crop."
    facts = {fact["k"]: fact["v"] for fact in body["facts"]}
    assert facts["Classes"] == "telehandler"
    assert facts["Max tokens"] == "128 tokens"
    assert len(body["prompt"]["short"]) == 12
    assert len(body["prompt"]["full"]) == 64
    assert body["prompt"]["text"]
    # A preview never writes an audit row and never calls the model.
    assert _events(infer_hermetic / "events.jsonl") == []


def test_inference_preview_refuses_exactly_like_the_request(infer_hermetic):
    unknown = client.post("/api/infer/crop/preview",
                          json={"options": _crop_options(nope=1)})
    assert unknown.status_code == 400
    assert "not allowlisted" in unknown.json()["detail"]
    two_classes = client.post("/api/infer/crop/preview",
                              json={"options": _crop_options(
                                  classes=["telehandler", "concrete_mixer_truck"])})
    assert two_classes.status_code == 400
    assert "exactly one class" in two_classes.json()["detail"]
    assert client.post("/api/infer/nope/preview",
                       json={"options": _crop_options()}).status_code == 400


def test_inference_preview_carries_the_prompt_fingerprint_and_image_note(infer_hermetic):
    body = client.post("/api/infer/crop/preview",
                       json={"options": _crop_options()}).json()
    assert body["prompt"]["short"] == body["prompt"]["full"][:12]
    # No existing mount serves reports/, so the page gets an honest note.
    assert "note" in body["image"]


def test_inference_success_response_has_a_display_view(infer_hermetic, monkeypatch):
    monkeypatch.setattr(inference, "call", lambda options, prompt, image_path: {
        "validity": "good", "predicted_class": "telehandler",
        "confidence": 0.9, "reason": "valid machine"})
    response = client.post("/api/infer/crop",
                           json={"options": _crop_options(), "confirm": True})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["view"]["state"] == "ok"
    cells = {cell["k"]: cell["v"] for cell in body["view"]["rows"][0]["cells"]}
    assert cells["Verdict"] == "Good"
    assert cells["Confidence"] == "0.90"


def test_inference_failure_response_has_a_teaching_view(infer_hermetic, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("backend down")

    monkeypatch.setattr(inference, "call", boom)
    response = client.post("/api/infer/crop",
                           json={"options": _crop_options(), "confirm": True})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "backend_error"
    assert body["view"]["state"] == "failed"
    assert body["view"]["reason"] == "backend down"
    assert body["view"]["empty"]["title"] == "No measurement was returned"
