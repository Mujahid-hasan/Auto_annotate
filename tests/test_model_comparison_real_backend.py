"""Ticket #18: gated real backend for the benchmark CLI.

External behaviour only: the CLI is exercised as a subprocess and the tests
assert on files, JSON and exit status. No GPU, no network, no private imports.
The real path is gated on a local launch decision produced by safe_execution.py.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CLI = REPO / "scripts" / "model_comparison" / "run_benchmark.py"
FROZEN = REPO / "tests" / "fixtures" / "model_comparison" / "frozen"


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def launch_decision(tmp_path, **overrides):
    """A locally supplied decision in the shape safe_execution.py writes."""
    payload = {
        "schema_version": 1,
        "class": "excavator",
        "profile": "miraz-gpu0",
        "gpu_ids": [0],
        "scratch_root": "/home/miraz/muja/comparison",
        "authorised": True,
        "launched": False,
        "execution_mode": "not executed",
        "announcement_id": "a" * 64,
        "announced_at": "2026-11-26T13:40:33Z",
        "approved_at": "2026-11-26T13:44:10Z",
        "approved_by": "owner",
        "go_ahead_provenance": "test fixture; not an owner approval",
        "remote_contacts": [],
        "remote_commands": [],
    }
    payload.update(overrides)
    path = tmp_path / "launch_decision.json"
    path.write_text(json.dumps(payload, sort_keys=True) + "\n",
                    encoding="utf-8", newline="\n")
    return path


def run_cli(tmp_path, *extra, out=None):
    out = out or tmp_path / "reports" / "model_comparison"
    proc = subprocess.run(
        [sys.executable, str(CLI),
         "--class", "excavator",
         "--frozen-dir", str(FROZEN),
         "--out-dir", str(out), *extra],
        capture_output=True, text=True, cwd=REPO,
    )
    return proc, Path(out) / "excavator"


def test_real_backend_without_launch_decision_fails_closed(tmp_path):
    """No decision means no launch: exit non-zero, failed progress, no results."""
    proc, class_dir = run_cli(tmp_path, "--backend", "real")
    assert proc.returncode != 0, proc.stdout + proc.stderr
    assert "launch decision" in proc.stderr.lower(), proc.stderr
    assert not (class_dir / "results.json").exists()
    progress = read_json(class_dir / "progress.json")
    assert progress["status"] == "failed"
    assert progress["errors"]


def test_real_backend_refuses_an_already_launched_decision(tmp_path):
    """A decision is single-use: a replay cannot authorise a second launch."""
    decision = launch_decision(tmp_path, launched=True)
    proc, class_dir = run_cli(
        tmp_path, "--backend", "real", "--launch-decision", str(decision))
    assert proc.returncode != 0, proc.stdout + proc.stderr
    assert "already launched" in proc.stderr.lower(), proc.stderr
    assert not (class_dir / "results.json").exists()


def test_real_backend_refuses_a_decision_for_another_class(tmp_path):
    """A decision for a different target class cannot authorise this run."""
    decision = launch_decision(tmp_path, **{"class": "bobcat"})
    proc, class_dir = run_cli(
        tmp_path, "--backend", "real", "--launch-decision", str(decision))
    assert proc.returncode != 0, proc.stdout + proc.stderr
    assert "class" in proc.stderr.lower(), proc.stderr
    assert not (class_dir / "results.json").exists()


def test_real_backend_refuses_a_dry_run_gate_decision(tmp_path):
    """A gate decision recorded as dry-run never authorises real execution."""
    decision = launch_decision(tmp_path, execution_mode="dry-run")
    proc, class_dir = run_cli(
        tmp_path, "--backend", "real", "--launch-decision", str(decision))
    assert proc.returncode != 0, proc.stdout + proc.stderr
    assert "execution_mode" in proc.stderr.lower(), proc.stderr
    assert not (class_dir / "results.json").exists()


def test_real_backend_enforces_profile_boundaries(tmp_path):
    """GPU, scratch, remote effects and profile all come from the gate, not flags."""
    cases = (
        ({"profile": "an-unknown-profile"}, "profile"),
        ({"profile": "muja-gpus1-4"}, "profile"),
        ({"gpu_ids": [1]}, "gpu"),
        ({"scratch_root": "/home/miraz/muja"}, "scratch"),
        ({"remote_contacts": ["ssh miraz@192.168.55.22"]}, "remote"),
        ({"remote_commands": ["ssh miraz@192.168.55.22 nvidia-smi"]}, "remote"),
    )
    for overrides, marker in cases:
        decision = launch_decision(tmp_path, **overrides)
        proc, class_dir = run_cli(
            tmp_path, "--backend", "real", "--launch-decision", str(decision))
        assert proc.returncode != 0, (overrides, proc.stdout + proc.stderr)
        assert marker in proc.stderr.lower(), (overrides, proc.stderr)
        assert not (class_dir / "results.json").exists()


def test_real_backend_dry_run_needs_no_checkpoint_root_and_hides_no_numbers(tmp_path):
    """Dry-run exercises the real seam without a launch: honest nulls, no weights root."""
    proc, class_dir = run_cli(tmp_path, "--backend", "real", "--dry-run")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    results = read_json(class_dir / "results.json")
    assert results["execution_mode"] == "real (dry-run)"
    assert results["measurement"]["status"] == "not_measured"
    for row in results["rows"]:
        for column in (
            "latency_p50_ms", "latency_p90_ms", "latency_p99_ms",
            "throughput_img_s", "peak_VRAM_alloc_MiB", "peak_VRAM_reserved_MiB",
        ):
            assert row["metrics"][column] is None
        assert row["provenance"]["init_seed"] == row["seed"]
        assert row["provenance"]["init_source"] == "seeded random linear probe"


def test_real_backend_requires_a_matching_announcement_and_owner_go_ahead(tmp_path):
    """A locally authored decision is not authority: it must match the gate artifacts."""
    decision_path = launch_decision(tmp_path)
    decision = read_json(decision_path)
    request = {
        "schema_version": 1,
        "announcement_id": decision["announcement_id"],
        "announced_at": decision["announced_at"],
        "class": "excavator",
        "profile": "miraz-gpu0",
        "gpu_ids": [0],
        "scratch_root": "/home/miraz/muja/comparison",
        "read_only": [],
    }
    owner = {
        "schema_version": 1,
        "announcement_id": decision["announcement_id"],
        "approved_by": "owner",
        "approved_at": decision["approved_at"],
        "class": "excavator",
        "profile": "miraz-gpu0",
        "gpu_ids": [0],
        "scratch_root": "/home/miraz/muja/comparison",
    }

    def write(name, payload):
        (tmp_path / name).write_text(
            json.dumps(payload, sort_keys=True) + "\n", encoding="utf-8", newline="\n")

    def run():
        return run_cli(
            tmp_path, "--backend", "real", "--launch-decision", str(decision_path))

    proc, class_dir = run()
    assert proc.returncode != 0
    assert "announcement" in proc.stderr.lower(), proc.stderr

    write("go_ahead_request.json", {**request, "announcement_id": "c" * 64})
    proc, class_dir = run()
    assert proc.returncode != 0
    assert "announcement" in proc.stderr.lower(), proc.stderr

    write("go_ahead_request.json", request)
    proc, class_dir = run()
    assert proc.returncode != 0
    assert "owner go-ahead" in proc.stderr.lower(), proc.stderr

    write("owner_go_ahead.json", {**owner, "approved_by": "someone-else"})
    proc, class_dir = run()
    assert proc.returncode != 0
    assert "owner" in proc.stderr.lower(), proc.stderr

    write("owner_go_ahead.json", {**owner, "approved_at": request["announced_at"]})
    proc, class_dir = run()
    assert proc.returncode != 0
    assert "in advance" in proc.stderr.lower(), proc.stderr

    assert not (class_dir / "results.json").exists()
