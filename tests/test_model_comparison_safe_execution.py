"""Ticket #17: safe execution gate for the model-comparison path.

External behaviour only: the gate CLI is exercised as a subprocess; assertions
read its exit status, stdout/stderr and the JSON artifacts it writes. No private
function imports, no GPU, no network and no remote writes.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
CLI = REPO / "scripts" / "model_comparison" / "safe_execution.py"
FIXTURES = REPO / "tests" / "fixtures" / "model_comparison" / "safe_execution"


def run_gate(tmp_path, *args, env=None):
    return subprocess.run(
        [sys.executable, str(CLI), "--out-dir", str(tmp_path), *args],
        capture_output=True, text=True, cwd=REPO, env=env,
    )


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def announce(tmp_path, cls="excavator", gpu="2", scratch="/home/muja/model_comparison_scratch"):
    return run_gate(tmp_path, "announce", "--class", cls, "--gpu", gpu,
                    "--scratch-root", scratch)


def _one_second_later(timestamp):
    parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    return (parsed + timedelta(seconds=1)).isoformat(timespec="seconds").replace("+00:00", "Z")


def owner_go_ahead(tmp_path, **overrides):
    request = read_json(tmp_path / "go_ahead_request.json")
    payload = {
        "schema_version": 1,
        "approved_by": "owner",
        "approved_at": _one_second_later(request["announced_at"]),
        "announcement_id": request["announcement_id"],
        "class": request["class"],
        "gpu_ids": request["gpu_ids"],
        "scratch_root": request["scratch_root"],
        "profile": request["profile"],
    }
    payload.update(overrides)
    path = tmp_path / "owner_go_ahead.json"
    path.write_text(json.dumps(payload) + "\n", encoding="utf-8")
    return path


# Injected into the CLI subprocess only. It writes a marker if that process
# ever attempts a subprocess remote command or any socket connection, so the
# "dry-run makes no remote contact" claim is observed from outside, not merely
# repeated by the program's own JSON output.
SITECUSTOMIZE = '''\
import os, socket, subprocess
_marker = os.environ.get("MC_REMOTE_PROBE_MARKER", "")
def _flag(kind):
    if _marker:
        with open(_marker, "a", encoding="utf-8") as fh:
            fh.write(kind + "\\n")
_orig_run = subprocess.run
def _run(*args, **kwargs):
    argv = args[0] if args else kwargs.get("args", ())
    text = argv if isinstance(argv, str) else " ".join(map(str, argv))
    if any(w in text for w in ("ssh", "scp", "curl", "wget")):
        _flag("run:" + text)
    return _orig_run(*args, **kwargs)
subprocess.run = _run
_OrigPopen = subprocess.Popen
class _Popen(_OrigPopen):
    def __init__(self, *args, **kwargs):
        argv = args[0] if args else kwargs.get("args", ())
        text = argv if isinstance(argv, str) else " ".join(map(str, argv))
        if any(w in text for w in ("ssh", "scp", "curl", "wget")):
            _flag("popen:" + text)
        super().__init__(*args, **kwargs)
subprocess.Popen = _Popen
_orig_connect = socket.socket.connect
def _connect(self, address):
    _flag("connect:" + str(address))
    return _orig_connect(self, address)
socket.socket.connect = _connect
'''


def probe_env(tmp_path):
    bin_dir = tmp_path / "probe_bin"
    bin_dir.mkdir(exist_ok=True)
    (bin_dir / "sitecustomize.py").write_text(SITECUSTOMIZE, encoding="utf-8")
    marker = tmp_path / "remote_contact.txt"
    env = dict(os.environ)
    env["PYTHONPATH"] = str(bin_dir)
    env["MC_REMOTE_PROBE_MARKER"] = str(marker)
    env["PATH"] = str(bin_dir)  # no ssh/scp executable can be found
    return env, marker


def test_announce_writes_a_go_ahead_request_and_announces_in_advance(tmp_path):
    proc = run_gate(tmp_path, "announce", "--class", "excavator", "--gpu", "2",
                    "--scratch-root", "/home/muja/model_comparison_scratch")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    request = read_json(tmp_path / "go_ahead_request.json")
    assert request["class"] == "excavator"
    assert request["gpu_ids"] == [2]
    assert request["announced_at"]
    assert "owner go-ahead" in proc.stdout.lower()


def test_check_without_an_owner_go_ahead_is_refused(tmp_path):
    assert announce(tmp_path).returncode == 0
    proc = run_gate(tmp_path, "check", "--class", "excavator", "--gpu", "2",
                    "--dry-run")
    assert proc.returncode != 0
    assert "go-ahead" in (proc.stdout + proc.stderr).lower()
    assert not (tmp_path / "launch_decision.json").exists()


def test_dry_run_with_an_owner_go_ahead_makes_no_remote_contact(tmp_path):
    assert announce(tmp_path).returncode == 0
    go_ahead = owner_go_ahead(tmp_path)
    env, marker = probe_env(tmp_path)
    proc = run_gate(tmp_path, "check", "--class", "excavator", "--gpu", "2",
                    "--owner-go-ahead", str(go_ahead), "--dry-run", env=env)

    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert not marker.exists(), marker.read_text(encoding="utf-8") if marker.exists() else ""
    decision = read_json(tmp_path / "launch_decision.json")
    assert decision["authorised"] is True
    assert decision["launched"] is False
    assert decision["execution_mode"] == "dry-run"
    assert decision["remote_contacts"] == []
    assert decision["remote_commands"] == []


@pytest.mark.parametrize("gpu", ["0", "5", "0,2", "1,5"])
def test_gpus_outside_1_to_4_are_refused(tmp_path, gpu):
    assert announce(tmp_path, gpu="2").returncode == 0
    go_ahead = owner_go_ahead(tmp_path)
    env, marker = probe_env(tmp_path)
    proc = run_gate(tmp_path, "check", "--class", "excavator", "--gpu", gpu,
                    "--owner-go-ahead", str(go_ahead), "--dry-run", env=env)

    assert proc.returncode != 0
    assert "gpu" in (proc.stdout + proc.stderr).lower()
    assert "refused" in (proc.stdout + proc.stderr).lower()
    assert not marker.exists()
    assert not (tmp_path / "launch_decision.json").exists()


def test_gpus_1_to_4_are_selectable(tmp_path):
    assert announce(tmp_path, gpu="1,2,3,4").returncode == 0
    go_ahead = owner_go_ahead(tmp_path)
    proc = run_gate(tmp_path, "check", "--class", "excavator", "--gpu", "1,2,3,4",
                    "--owner-go-ahead", str(go_ahead), "--dry-run")

    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert read_json(tmp_path / "launch_decision.json")["gpu_ids"] == [1, 2, 3, 4]


@pytest.mark.parametrize("scratch", [
    "/home/miraz/ai-research/runs",
    "/home/miraz/muja/logs",
    "/home/miraz/flask-ai-server/exports",
    "/home/muja/auto-annotate",
    "/tmp/model_comparison",
    "http://192.168.55.22:8090",
    "/home/muja/model_comparison_scratch/../ai-research",
])
def test_writes_outside_dedicated_muja_scratch_are_refused(tmp_path, scratch):
    assert announce(tmp_path).returncode == 0
    go_ahead = owner_go_ahead(tmp_path)
    env, marker = probe_env(tmp_path)
    proc = run_gate(tmp_path, "check", "--class", "excavator", "--gpu", "2",
                    "--scratch-root", scratch, "--owner-go-ahead", str(go_ahead),
                    "--dry-run", env=env)

    assert proc.returncode != 0
    assert "scratch" in (proc.stdout + proc.stderr).lower()
    assert not marker.exists()
    assert not (tmp_path / "launch_decision.json").exists()


def test_read_only_targets_are_declared_and_never_written(tmp_path):
    assert announce(tmp_path).returncode == 0
    go_ahead = owner_go_ahead(tmp_path)
    proc = run_gate(tmp_path, "check", "--class", "excavator", "--gpu", "2",
                    "--owner-go-ahead", str(go_ahead), "--dry-run")

    assert proc.returncode == 0, proc.stdout + proc.stderr
    decision = read_json(tmp_path / "launch_decision.json")
    assert decision["writes"] == ["/home/muja/model_comparison_scratch"]
    read_only = " ".join(decision["read_only"])
    for forbidden in ("miraz", "8090", "/home/miraz/ai-research",
                      "/home/miraz/flask-ai-server", "/home/miraz/annotaion"):
        assert forbidden in read_only
    assert all("/home/miraz" not in write and "8090" not in write
               for write in decision["writes"])


@pytest.mark.parametrize("field,value", [
    ("announcement_id", "0" * 64),
    ("class", "bobcat"),
    ("gpu_ids", [1]),
    ("scratch_root", "/home/miraz/ai-research"),
])
def test_go_ahead_must_match_the_announced_plan(tmp_path, field, value):
    assert announce(tmp_path).returncode == 0
    go_ahead = owner_go_ahead(tmp_path, **{field: value})
    proc = run_gate(tmp_path, "check", "--class", "excavator", "--gpu", "2",
                    "--owner-go-ahead", str(go_ahead), "--dry-run")

    assert proc.returncode != 0
    assert "match" in (proc.stdout + proc.stderr).lower()
    assert not (tmp_path / "launch_decision.json").exists()


def test_go_ahead_must_postdate_the_announcement(tmp_path):
    assert announce(tmp_path).returncode == 0
    request = read_json(tmp_path / "go_ahead_request.json")
    go_ahead = owner_go_ahead(tmp_path, approved_at=request["announced_at"])
    proc = run_gate(tmp_path, "check", "--class", "excavator", "--gpu", "2",
                    "--owner-go-ahead", str(go_ahead), "--dry-run")

    assert proc.returncode != 0
    assert "advance" in (proc.stdout + proc.stderr).lower()
    assert not (tmp_path / "launch_decision.json").exists()


def test_launch_is_refused_when_no_announcement_was_made(tmp_path):
    assert announce(tmp_path).returncode == 0
    go_ahead = owner_go_ahead(tmp_path)
    (tmp_path / "go_ahead_request.json").unlink()
    proc = run_gate(tmp_path, "check", "--class", "excavator", "--gpu", "2",
                    "--owner-go-ahead", str(go_ahead), "--dry-run")

    assert proc.returncode != 0
    assert "announce" in (proc.stdout + proc.stderr).lower()
    assert not (tmp_path / "launch_decision.json").exists()


def test_check_repeats_the_announcement_and_records_its_provenance(tmp_path):
    assert announce(tmp_path).returncode == 0
    request = read_json(tmp_path / "go_ahead_request.json")
    go_ahead = owner_go_ahead(tmp_path)
    proc = run_gate(tmp_path, "check", "--class", "excavator", "--gpu", "2",
                    "--owner-go-ahead", str(go_ahead), "--dry-run")

    assert proc.returncode == 0, proc.stdout + proc.stderr
    output = (proc.stdout + proc.stderr).lower()
    assert "go-ahead" in output and "read-only" in output
    decision = read_json(tmp_path / "launch_decision.json")
    assert decision["announcement_id"] == request["announcement_id"]
    assert decision["announced_at"] == request["announced_at"]
    assert decision["approved_at"] == read_json(go_ahead)["approved_at"]
    assert decision["approved_by"] == "owner"


def test_production_repository_on_muja_is_declared_read_only(tmp_path):
    assert announce(tmp_path).returncode == 0
    go_ahead = owner_go_ahead(tmp_path)
    proc = run_gate(tmp_path, "check", "--class", "excavator", "--gpu", "2",
                    "--owner-go-ahead", str(go_ahead), "--dry-run")

    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "/home/muja/auto-annotate" in read_json(
        tmp_path / "launch_decision.json")["read_only"]


def test_web_app_endpoint_on_port_8090_is_declared_read_only(tmp_path):
    assert announce(tmp_path).returncode == 0
    go_ahead = owner_go_ahead(tmp_path)
    proc = run_gate(tmp_path, "check", "--class", "excavator", "--gpu", "2",
                    "--owner-go-ahead", str(go_ahead), "--dry-run")

    assert proc.returncode == 0, proc.stdout + proc.stderr
    read_only = read_json(tmp_path / "launch_decision.json")["read_only"]
    assert "http://192.168.55.23:8090" in read_only
    assert "http://192.168.55.22:8090" not in read_only


def test_decision_discloses_owner_identity_is_not_verified(tmp_path):
    assert announce(tmp_path).returncode == 0
    go_ahead = owner_go_ahead(tmp_path)
    proc = run_gate(tmp_path, "check", "--class", "excavator", "--gpu", "2",
                    "--owner-go-ahead", str(go_ahead), "--dry-run")

    assert proc.returncode == 0, proc.stdout + proc.stderr
    disclosure = read_json(tmp_path / "launch_decision.json")["go_ahead_provenance"]
    assert "not cryptographically verified" in disclosure
    assert "procedural" in disclosure
    assert "identity" in (proc.stdout + proc.stderr).lower()


def test_dry_run_against_committed_synthetic_fixture_makes_no_remote_contact(tmp_path):
    for name in ("go_ahead_request.json", "owner_go_ahead.json"):
        shutil.copy2(FIXTURES / name, tmp_path / name)
        # The committed synthetic fixture predates the explicit-profile rule.
        # Add profile to the *working copies* only so the fixture files stay
        # untouched while this test remains a dry-run / no-remote-contact test.
        payload = read_json(tmp_path / name)
        payload["profile"] = "muja-gpus1-4"
        (tmp_path / name).write_text(json.dumps(payload) + "\n", encoding="utf-8")
    env, marker = probe_env(tmp_path)
    proc = run_gate(tmp_path, "check", "--class", "excavator", "--gpu", "2",
                    "--owner-go-ahead", str(tmp_path / "owner_go_ahead.json"),
                    "--dry-run", env=env)

    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert not marker.exists()
    decision = read_json(tmp_path / "launch_decision.json")
    assert decision["announcement_id"] == read_json(
        tmp_path / "go_ahead_request.json")["announcement_id"]
    assert decision["remote_contacts"] == [] and decision["launched"] is False


def test_check_refused_when_announcement_omits_profile(tmp_path):
    assert announce(tmp_path).returncode == 0
    go_ahead = owner_go_ahead(tmp_path)  # carries an explicit, matching profile
    request_path = tmp_path / "go_ahead_request.json"
    request = read_json(request_path)
    del request["profile"]
    request_path.write_text(json.dumps(request) + "\n", encoding="utf-8")
    decision_path = tmp_path / "launch_decision.json"
    decision_path.write_text("SENTINEL", encoding="utf-8")

    proc = run_gate(tmp_path, "check", "--class", "excavator", "--gpu", "2",
                    "--owner-go-ahead", str(go_ahead), "--dry-run")

    assert proc.returncode != 0
    assert "profile" in (proc.stdout + proc.stderr).lower()
    assert decision_path.read_text(encoding="utf-8") == "SENTINEL"


def test_check_refused_when_owner_go_ahead_omits_profile(tmp_path):
    assert announce(tmp_path).returncode == 0
    go_ahead = owner_go_ahead(tmp_path)
    payload = read_json(go_ahead)
    del payload["profile"]
    go_ahead.write_text(json.dumps(payload) + "\n", encoding="utf-8")

    proc = run_gate(tmp_path, "check", "--class", "excavator", "--gpu", "2",
                    "--owner-go-ahead", str(go_ahead), "--dry-run")

    assert proc.returncode != 0
    assert "profile" in (proc.stdout + proc.stderr).lower()
    assert not (tmp_path / "launch_decision.json").exists()


def test_check_refused_when_profile_mismatches(tmp_path):
    assert run_gate(tmp_path, "announce", "--class", "excavator", "--gpu", "0",
                    "--scratch-root", "/home/miraz/muja/comparison",
                    "--profile", "miraz-gpu0").returncode == 0
    # Announced profile is miraz-gpu0; the go-ahead claims a different one.
    go_ahead = owner_go_ahead(tmp_path, profile="muja-gpus1-4")

    proc = run_gate(tmp_path, "check", "--class", "excavator", "--gpu", "0",
                    "--scratch-root", "/home/miraz/muja/comparison",
                    "--profile", "miraz-gpu0", "--owner-go-ahead", str(go_ahead),
                    "--dry-run")

    assert proc.returncode != 0
    assert "profile" in (proc.stdout + proc.stderr).lower()
    assert not (tmp_path / "launch_decision.json").exists()


def test_explicit_matching_profile_succeeds_without_dry_run(tmp_path):
    announced = run_gate(tmp_path, "announce", "--class", "excavator", "--gpu", "0",
                         "--scratch-root", "/home/miraz/muja/comparison",
                         "--profile", "miraz-gpu0")
    assert announced.returncode == 0, announced.stdout + announced.stderr
    request = read_json(tmp_path / "go_ahead_request.json")
    assert request["profile"] == "miraz-gpu0"
    go_ahead = owner_go_ahead(tmp_path)
    assert read_json(go_ahead)["profile"] == "miraz-gpu0"

    # No --dry-run: the gate must still only record "not executed".
    proc = run_gate(tmp_path, "check", "--class", "excavator", "--gpu", "0",
                    "--scratch-root", "/home/miraz/muja/comparison",
                    "--profile", "miraz-gpu0", "--owner-go-ahead", str(go_ahead))

    assert proc.returncode == 0, proc.stdout + proc.stderr
    decision = read_json(tmp_path / "launch_decision.json")
    assert decision["profile"] == "miraz-gpu0"
    assert decision["execution_mode"] == "not executed"
    assert decision["authorised"] is True
    assert decision["launched"] is False
    assert decision["remote_contacts"] == [] and decision["remote_commands"] == []
