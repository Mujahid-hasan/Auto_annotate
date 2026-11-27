"""Ticket #18: the safety gate accepts the owner-authorised miraz/GPU-0 profile.

Subprocess seam only: exit status, stdout/stderr and JSON artifacts. No GPU, no
network, no private-function imports. The default profile and its refusals stay
covered by the ticket #17 test file.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CLI = REPO / "scripts" / "model_comparison" / "safe_execution.py"
PROFILE = "miraz-gpu0"
SCRATCH = "/home/miraz/muja/comparison"


def run_gate(tmp_path, *args, env=None):
    return subprocess.run(
        [sys.executable, str(CLI), "--out-dir", str(tmp_path), *args],
        capture_output=True, text=True, cwd=REPO, env=env,
    )


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def announce(tmp_path, gpu="0", scratch=SCRATCH):
    return run_gate(tmp_path, "announce", "--class", "excavator", "--gpu", gpu,
                    "--scratch-root", scratch, "--profile", PROFILE)


def owner_go_ahead(tmp_path):
    request = read_json(tmp_path / "go_ahead_request.json")
    later = datetime.fromisoformat(request["announced_at"].replace("Z", "+00:00"))
    later = (later + timedelta(seconds=1)).isoformat(timespec="seconds").replace("+00:00", "Z")
    payload = {
        "schema_version": 1,
        "approved_by": "owner",
        "approved_at": later,
        "announcement_id": request["announcement_id"],
        "class": request["class"],
        "gpu_ids": request["gpu_ids"],
        "scratch_root": request["scratch_root"],
        "profile": PROFILE,
    }
    path = tmp_path / "owner_go_ahead.json"
    path.write_text(json.dumps(payload) + "\n", encoding="utf-8")
    return path


def test_miraz_profile_announces_gpu0_and_dedicated_comparison_scratch(tmp_path):
    proc = announce(tmp_path)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    request = read_json(tmp_path / "go_ahead_request.json")
    assert request["profile"] == PROFILE
    assert request["gpu_ids"] == [0]
    assert request["scratch_root"] == SCRATCH
    assert "go-ahead" in proc.stdout.lower()

    refused_gpu = announce(tmp_path / "gpu1", gpu="1")
    assert refused_gpu.returncode != 0
    assert "refused" in (refused_gpu.stdout + refused_gpu.stderr).lower()
    refused_scratch = announce(tmp_path / "parent", scratch="/home/miraz/muja")
    assert refused_scratch.returncode != 0
    assert "scratch" in (refused_scratch.stdout + refused_scratch.stderr).lower()


TRIPWIRE = '''\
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
_orig_connect = socket.socket.connect
def _connect(self, address):
    _flag("connect:" + str(address))
    return _orig_connect(self, address)
socket.socket.connect = _connect
'''


def test_miraz_profile_check_records_profile_and_makes_no_remote_contact(tmp_path):
    assert announce(tmp_path).returncode == 0
    go_ahead = owner_go_ahead(tmp_path)
    probe = tmp_path / "probe_bin"
    probe.mkdir()
    (probe / "sitecustomize.py").write_text(TRIPWIRE, encoding="utf-8")
    marker = tmp_path / "remote_contact.txt"
    env = dict(os.environ)
    env.update({"PYTHONPATH": str(probe), "MC_REMOTE_PROBE_MARKER": str(marker),
                "PATH": str(probe)})

    proc = run_gate(tmp_path, "check", "--class", "excavator", "--gpu", "0",
                    "--scratch-root", SCRATCH, "--profile", PROFILE,
                    "--owner-go-ahead", str(go_ahead), "--dry-run", env=env)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert not marker.exists()

    decision = read_json(tmp_path / "launch_decision.json")
    assert decision["profile"] == PROFILE
    assert decision["writes"] == [SCRATCH]
    assert decision["authorised"] is True
    assert decision["launched"] is False
    assert decision["execution_mode"] == "dry-run"
    assert decision["remote_contacts"] == [] and decision["remote_commands"] == []
    assert "/home/miraz/muja" in " ".join(decision["read_only"])
