import hashlib
import json
from collections import UserDict

from dashboard import actions

def test_preview_is_allowlisted_and_hashed(tmp_path):
    p = actions.preview("release_gpu", tmp_path / "events.jsonl")
    assert p["argv"] == ["powershell", "-NoProfile", "-File",
                         "scripts/release_gpu.ps1", "-StopTasks"]
    assert len(p["preview_sha256"]) == 64
    assert p["checks"]["gpus"] == ["1", "2"]

def test_unknown_action_refused(tmp_path):
    try:
        actions.preview("rm_rf", tmp_path / "events.jsonl")
    except ValueError as exc:
        assert "not allowlisted" in str(exc)
    else:
        raise AssertionError("unknown action must be refused")

def test_execute_requires_confirm_and_writes_audit(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(actions.subprocess, "run",
                        lambda argv, **kw: calls.append(argv) or type("R", (), {"returncode": 0})())
    events = tmp_path / "events.jsonl"
    p = actions.preview("release_gpu", events)
    try:
        actions.execute(p, confirm=False, events_path=events)
    except ValueError as exc:
        assert "confirm" in str(exc)
    else:
        raise AssertionError("execute without confirm must fail")
    result = actions.execute(p, confirm=True, events_path=events)
    assert result["returncode"] == 0
    assert calls and calls[0][0] == "powershell"
    logged = [json.loads(l) for l in events.read_text().splitlines()]
    assert [r["action"] for r in logged][-1] == "execute"


def test_tampered_preview_is_refused(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(actions.subprocess, "run",
                        lambda argv, **kw: calls.append(argv) or type("R", (), {"returncode": 0})())
    events = tmp_path / "events.jsonl"
    p = actions.preview("release_gpu", events)
    p["argv"] = ["powershell", "-NoProfile", "-Command", "Write-Host tampered"]
    try:
        actions.execute(p, confirm=True, events_path=events)
    except ValueError as exc:
        assert "hash mismatch" in str(exc)
    else:
        raise AssertionError("tampered preview must be refused")
    assert calls == []


def test_execute_handles_missing_and_nonstring_output(tmp_path, monkeypatch):
    result = type("R", (), {"returncode": 0, "stdout": None})()
    monkeypatch.setattr(actions.subprocess, "run", lambda argv, **kw: result)
    events = tmp_path / "events.jsonl"
    p = actions.preview("release_gpu", events)
    record = actions.execute(p, confirm=True, events_path=events)
    assert record["stdout"] == ""
    assert record["stderr"] == ""


def test_forged_hash_cannot_bypass_allowlist(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(actions.subprocess, "run",
                        lambda argv, **kw: calls.append(argv) or type("R", (), {"returncode": 0})())
    events = tmp_path / "events.jsonl"
    p = actions.preview("release_gpu", events)
    malicious = ["powershell", "-NoProfile", "-Command", "Remove-Item -Recurse -Force C:\\"]
    p["argv"] = malicious
    # A caller forges the unkeyed digest over the malicious payload.
    p["preview_sha256"] = hashlib.sha256(json.dumps(
        {k: v for k, v in p.items() if k != "preview_sha256"},
        sort_keys=True).encode("utf-8")).hexdigest()
    record = actions.execute(p, confirm=True, events_path=events)
    assert calls and calls[0] == actions.COMMANDS["release_gpu"]
    assert calls[0] != malicious
    assert record["argv"] == actions.COMMANDS["release_gpu"]


def test_execute_audits_errors_and_refusals(tmp_path, monkeypatch):
    def boom(argv, **kw):
        raise actions.subprocess.SubprocessError("boom")

    monkeypatch.setattr(actions.subprocess, "run", boom)
    events = tmp_path / "events.jsonl"
    p = actions.preview("release_gpu", events)
    record = actions.execute(p, confirm=True, events_path=events)
    assert record["result"] == "error"
    assert record["error"] == "SubprocessError"
    assert record["returncode"] is None
    assert record["argv"] == actions.COMMANDS["release_gpu"]
    rows = [json.loads(line) for line in events.read_text().splitlines()]
    assert rows[-1]["action"] == "execute"
    assert rows[-1]["result"] == "error"
    # Malformed payloads are refused with ValueError, not KeyError/TypeError.
    try:
        actions.execute("not-a-dict", confirm=True, events_path=events)
    except ValueError as exc:
        assert "dict" in str(exc)
    else:
        raise AssertionError("malformed payload must raise ValueError")
    rows = [json.loads(line) for line in events.read_text().splitlines()]
    assert rows[-1]["result"] == "refused"


def test_gpu_status_action_is_read_only_script(tmp_path):
    p = actions.preview("gpu_status", tmp_path / "events.jsonl")
    assert p["argv"] == ["powershell", "-NoProfile", "-File", "scripts/gpu_status.ps1"]
    assert all("release_gpu" not in part for part in p["argv"])
    assert all("pkill" not in part.lower() for part in p["argv"])


def test_cancel_and_resume_are_allowlisted(tmp_path):
    cancel = actions.preview("cancel", tmp_path / "events.jsonl")
    resume = actions.preview("resume_last_frame", tmp_path / "events.jsonl")
    assert "Stop-ScheduledTask" in " ".join(cancel["argv"])
    assert "annotate_verify150" in " ".join(cancel["argv"])
    assert "Start-ScheduledTask" in " ".join(resume["argv"])
    assert "annotate_full" in " ".join(resume["argv"])


def test_open_gate_displays_path_only_and_writes_nothing(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(actions.subprocess, "run",
                        lambda argv, **kw: calls.append(argv) or type("R", (), {"returncode": 0})())
    events = tmp_path / "events.jsonl"
    p = actions.preview("open_gate",
                        {"class": "telehandler", "gate": "07-verdict"}, events)
    assert p["argv"] is None
    assert p["answer_file"].endswith("telehandler/gates/07-verdict/answers.txt")
    assert p["checks"]["never_writes_answer"] is True
    r = actions.execute(p, confirm=True, events_path=events)
    assert r["result"] == "displayed"
    assert r["answer_file"] == p["answer_file"]
    assert calls == []
    assert not (tmp_path / "answers.txt").exists()


def test_preview_validates_stage_class_and_gate(tmp_path):
    for options in ({"stage": "rm_rf"}, {"class": "../escape"}, {"gate": "99-nope"}):
        try:
            actions.preview("start_annotate", options, tmp_path / "events.jsonl")
        except ValueError as exc:
            assert "not allowlisted" in str(exc)
        else:
            raise AssertionError(f"options {options} must be refused")


def test_preview_options_shim_is_path_like_only(tmp_path):
    events = tmp_path / "events.jsonl"
    # Dict-like non-dict mappings are options, never an audit path.
    for options in (UserDict({"stage": "verify"}), [("stage", "verify")]):
        p = actions.preview("launch_gpu", options, events_path=events)
        assert p["options"]["stage"] == "verify"
        assert events.exists()
    # A non-path-like scalar must never become an audit path either.
    before = set(tmp_path.iterdir())
    try:
        actions.preview("launch_gpu", 7, events_path=events)
    except (TypeError, ValueError):
        pass  # refused in-process before any audit write
    assert set(tmp_path.iterdir()) == before

