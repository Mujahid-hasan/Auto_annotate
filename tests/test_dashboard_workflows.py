import hashlib
import json
import sys

import pytest

from dashboard import config, settings, workflows


def _preview(action="verify_crops", workflow="crop-verification", options=None, events=None):
    return workflows.preview(workflow, action, options=options or {}, events_path=events)


def _result(returncode=0, stdout="", stderr=""):
    return type("R", (), {"returncode": returncode, "stdout": stdout, "stderr": stderr})()


def test_preview_returns_exact_argv_checks_and_hash(tmp_path):
    events = tmp_path / "events.jsonl"
    preview = _preview(events=events)
    assert preview["argv"][:2] == [sys.executable, "scripts/verify_crops.py"]
    assert "--annotations" in preview["argv"]
    assert preview["options"]["classes"] == list(config.CLASSES)
    assert preview["checks"]["prompt_modes"] == ["strict", "lenient", "file"]
    assert len(preview["preview_sha256"]) == 64
    rows = [json.loads(line) for line in events.read_text().splitlines()]
    assert rows[-1]["action"] == "preview" and rows[-1]["target"] == "verify_crops"


def test_lenient_and_manifest_change_argv(tmp_path):
    events = tmp_path / "events.jsonl"
    base = _preview(events=events)
    lenient = _preview(options={"prompt_mode": "lenient"}, events=events)
    assert "--lenient" not in base["argv"] and "--lenient" in lenient["argv"]
    manifest = "reports/annotation/telehandler/pilot_manifest.json"
    with_manifest = _preview(options={"manifest": manifest}, events=events)
    assert with_manifest["argv"][-2:] == ["--manifest", manifest]


def test_propose_argv_uses_the_real_flags(tmp_path):
    preview = workflows.preview("annotation", "propose",
                                options={"frames": 3, "box_rule": "none"},
                                events_path=tmp_path / "events.jsonl")
    assert preview["argv"][:2] == [sys.executable, "scripts/annotation/propose.py"]
    assert preview["argv"][preview["argv"].index("--frames") + 1] == "3"
    assert preview["argv"][preview["argv"].index("--box-rule") + 1] == "none"


def test_unknown_workflow_and_action_refused(tmp_path):
    events = tmp_path / "events.jsonl"
    with pytest.raises(ValueError, match="not allowlisted"):
        workflows.preview("nope", "verify_crops", events_path=events)
    with pytest.raises(ValueError, match="not allowlisted"):
        workflows.preview("crop-verification", "launch_gpu", events_path=events)


def test_control_actions_delegate_to_the_existing_allowlist(tmp_path):
    preview = workflows.preview("controls", "gpu_status", events_path=tmp_path / "e.jsonl")
    assert preview["argv"] == ["powershell", "-NoProfile", "-File", "scripts/gpu_status.ps1"]


def test_execute_requires_confirm_and_matching_hash(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(workflows.subprocess, "run",
                        lambda argv, **kw: calls.append(argv) or _result())
    events = tmp_path / "events.jsonl"
    preview = _preview(events=events)
    with pytest.raises(ValueError, match="confirm"):
        workflows.execute("crop-verification", preview, False, events_path=events)
    tampered = dict(preview)
    tampered["argv"] = [sys.executable, "-c", "print('tampered')"]
    with pytest.raises(ValueError, match="hash mismatch"):
        workflows.execute("crop-verification", tampered, True, events_path=events)
    assert calls == []
    record = workflows.execute("crop-verification", preview, True, events_path=events)
    assert record["result"] == "ok"
    assert calls[0] == preview["argv"]
    rows = [json.loads(line) for line in events.read_text().splitlines()]
    assert {row["action"] for row in rows} >= {"preview", "workflow_execute"}


def test_forged_hash_cannot_select_argv(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(workflows.subprocess, "run",
                        lambda argv, **kw: calls.append(argv) or _result())
    events = tmp_path / "events.jsonl"
    preview = _preview(events=events)
    original = list(preview["argv"])
    preview["argv"] = ["powershell", "-NoProfile", "-Command", "Remove-Item -Recurse -Force C:\\"]
    preview["preview_sha256"] = hashlib.sha256(json.dumps(
        {key: value for key, value in preview.items() if key != "preview_sha256"},
        sort_keys=True).encode("utf-8")).hexdigest()
    workflows.execute("crop-verification", preview, True, events_path=events)
    assert calls[0] == original
    assert calls[0] != preview["argv"]


def test_summary_is_not_measured_when_output_is_absent(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "SETTINGS_PATH", tmp_path / "settings.json")
    monkeypatch.setattr(workflows.settings, "resolve_path",
                        lambda value: tmp_path / "missing.json")
    monkeypatch.setattr(workflows.subprocess, "run", lambda argv, **kw: _result())
    events = tmp_path / "events.jsonl"
    record = workflows.execute("crop-verification", _preview(events=events), True,
                               events_path=events)
    assert record["summary"]["status"] == "not_measured"
    assert record["summary"]["agreement_rate"] is None
    assert record["summary"]["prompt_sha256"] is None
    assert record["summary"]["rows"] == []


def test_summary_is_measured_from_an_allowlisted_output(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "SETTINGS_PATH", tmp_path / "settings.json")
    output = tmp_path / "verifications.json"
    output.write_text(json.dumps([
        {"crop_key": "k1",
         "prediction": {"validity": "good", "predicted_class": "telehandler", "confidence": 0.9},
         "baseline": {"status": "good"}},
        {"crop_key": "k2",
         "prediction": {"validity": "bad", "predicted_class": None, "confidence": 0.1},
         "baseline": {"status": "bad"}},
    ]), encoding="utf-8")
    monkeypatch.setattr(workflows.settings, "resolve_path", lambda value: output)
    digest = "a" * 64
    monkeypatch.setattr(workflows.subprocess, "run",
                        lambda argv, **kw: _result(stdout="prompt_sha256: " + digest))
    events = tmp_path / "events.jsonl"
    record = workflows.execute("crop-verification", _preview(events=events), True,
                               events_path=events)
    summary = record["summary"]
    assert summary["status"] == "measured"
    assert summary["agreement_rate"] == 1.0
    assert summary["prompt_sha256"] == digest
    assert [row["crop_key"] for row in summary["rows"]] == ["k1", "k2"]
