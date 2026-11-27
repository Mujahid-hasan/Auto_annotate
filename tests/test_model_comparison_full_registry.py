"""Ticket #18: full-registry enablement and the documented crop amendment.

External behaviour only: both CLIs are exercised as subprocesses; assertions are
on files, JSON, exit status and the planned remote argv. No GPU, no network, no
private imports. The fake remote binaries come from the existing remote-run
tests, so no test can contact the GPU host.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from test_model_comparison_real_scoring import tiny_dataset, write_json
from test_model_comparison_remote_run import (
    decision_bundle,
    read_json,
    remote_log,
    run_cli,
)

REPO = Path(__file__).resolve().parent.parent
AMEND = REPO / "scripts" / "model_comparison" / "apply_crop_amendment.py"
SCORER = REPO / "scripts" / "model_comparison" / "score_real.py"
SCRATCH = "/home/miraz/muja/comparison"
VENV = "/home/miraz/vllm-env/bin/python"


def test_amendment_removes_only_the_unresolvable_box_and_verifies(tmp_path):
    """One lost crop is removed explicitly; the rest of the frozen split survives."""
    root, frozen = tiny_dataset(tmp_path)
    victim = root / "excavator" / "crops" / "good" / "excavator_train_good_0.jpg"
    victim_key = "test|g-train|" + victim.name
    victim.unlink()
    before = read_json(frozen / "split_manifest.json")

    out_frozen = tmp_path / "amended_frozen"
    out_dataset = tmp_path / "amended_dataset"
    record = tmp_path / "amendment_record.json"
    proc = subprocess.run(
        [sys.executable, str(AMEND),
         "--class", "excavator", "--frozen-dir", str(frozen),
         "--dataset-root", str(root), "--out-frozen", str(out_frozen),
         "--out-dataset", str(out_dataset), "--amendment-out", str(record),
         "--expected-split-id", "sid"],
        capture_output=True, text=True, cwd=REPO)
    assert proc.returncode == 0, proc.stdout + proc.stderr

    amendment = read_json(record)
    assert amendment["removed_total"] == 1
    assert amendment["removed_by_split"] == {"train": 1}
    assert amendment["removed_by_role"] == {"positive": 1}
    assert amendment["removed_keys"] == [
        {"split": "train", "key": victim_key, "role": "positive"}]
    assert amendment["test_partition_changed"] is False
    assert amendment["verification"]["status"] == "verified"
    assert amendment["verification"]["missing_crops"] == 0

    after = read_json(out_frozen / "split_manifest.json")
    assert after["splits"]["train"]["positives"] == (
        before["splits"]["train"]["positives"] - 1)
    assert after["splits"]["test"] == before["splits"]["test"]
    assert after["split_id"] == before["split_id"]

    entries = read_json(out_dataset / "excavator" / "annotations.json")
    keys = [box["key"] for entry in entries for box in entry["boxes"]]
    assert victim_key not in keys
    assert all(crop.is_file() for crop in (out_dataset / "excavator").rglob("*.jpg"))

    scores = tmp_path / "scores.json"
    scoring = subprocess.run(
        [sys.executable, str(SCORER), "--class", "excavator",
         "--frozen-dir", str(out_frozen), "--dataset-root", str(out_dataset),
         "--out", str(scores), "--extractor", "fixture", "--dry-run"],
        capture_output=True, text=True, cwd=REPO)
    assert scoring.returncode == 0, scoring.stdout + scoring.stderr
    assert read_json(scores)["audit"]["status"] == "complete"


def test_amendment_refuses_a_changed_split_id(tmp_path):
    """A mismatched frozen split cannot be silently amended."""
    root, frozen = tiny_dataset(tmp_path)
    manifest = read_json(frozen / "split_manifest.json")
    manifest["split_id"] = "another-split"
    write_json(frozen / "split_manifest.json", manifest)
    proc = subprocess.run(
        [sys.executable, str(AMEND),
         "--class", "excavator", "--frozen-dir", str(frozen),
         "--dataset-root", str(root),
         "--out-frozen", str(tmp_path / "f"), "--out-dataset", str(tmp_path / "d"),
         "--amendment-out", str(tmp_path / "a.json"), "--expected-split-id", "sid"],
        capture_output=True, text=True, cwd=REPO)
    assert proc.returncode != 0
    assert "split_id" in proc.stderr.lower(), proc.stderr


def test_amendment_removes_negative_roles_and_declares_them(tmp_path):
    """A target bad box and a sibling-class good box are removed by role."""
    root, frozen = tiny_dataset(tmp_path)
    (root / "excavator" / "crops" / "bad" / "excavator_train_bad_0.jpg").unlink()
    (root / "bobcat" / "crops" / "good" / "bobcat_val_good_0.jpg").unlink()
    before = read_json(frozen / "split_manifest.json")
    record = tmp_path / "record.json"
    proc = subprocess.run(
        [sys.executable, str(AMEND),
         "--class", "excavator", "--frozen-dir", str(frozen),
         "--dataset-root", str(root),
         "--out-frozen", str(tmp_path / "frozen2"),
         "--out-dataset", str(tmp_path / "dataset2"),
         "--amendment-out", str(record), "--expected-split-id", "sid"],
        capture_output=True, text=True, cwd=REPO)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    amendment = read_json(record)
    assert amendment["removed_by_role"] == {"bad": 1, "other_class_negatives": 1}
    after = read_json(tmp_path / "frozen2" / "split_manifest.json")
    assert after["splits"]["train"]["bad"] == before["splits"]["train"]["bad"] - 1
    assert after["splits"]["val"]["other_class_negatives"] == (
        before["splits"]["val"]["other_class_negatives"] - 1)
    assert amendment["verification"]["test_partition_identical"] is True


def test_remote_plan_uses_the_reviewed_venv_and_scratch_only(tmp_path):
    """timm install, PYTHONPATH and the interpreter all stay inside the boundary."""
    decision = decision_bundle(tmp_path)
    proc, out, log = run_cli(
        tmp_path, decision, "--dry-run", "--python", VENV, "--install-timm")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert remote_log(log) == []
    plan = read_json(out / "remote_plan.json")
    assert plan["remote_contacts"] == []
    assert plan["planned_contacts"] == ["miraz@192.168.55.22"]
    commands = plan["remote_commands"]
    assert any("pip" in command and "--no-deps" in command
               and SCRATCH + "/pylibs" in command and "timm" in command
               for command in commands), commands
    scoring = [command for command in commands if "score_real.py" in command]
    assert scoring and all(VENV in command for command in scoring)
    assert all("PYTHONPATH=" + SCRATCH + "/pylibs" in command for command in scoring)
    for command in commands:
        for token in command.split():
            if token.startswith("/home/miraz/muja"):
                assert token == SCRATCH or token.startswith(SCRATCH + "/"), command


def test_watchdog_refuses_an_out_of_bound_scratch():
    """The host-side self-release cannot be aimed outside the scratch folder."""
    watchdog = REPO / "scripts" / "model_comparison" / "remote_watchdog.py"
    proc = subprocess.run(
        [sys.executable, str(watchdog), "--scratch", "/tmp/escape",
         "--token", "a" * 32, "--deadline", "1", "--class", "excavator"],
        capture_output=True, text=True, cwd=REPO)
    assert proc.returncode != 0
    assert "outside" in proc.stderr.lower(), proc.stderr


def test_watchdog_refuses_a_class_name_that_escapes_scratch():
    """A traversal class id cannot steer the results existence check outside scratch."""
    watchdog = REPO / "scripts" / "model_comparison" / "remote_watchdog.py"
    proc = subprocess.run(
        [sys.executable, str(watchdog), "--scratch", "/home/miraz/muja/comparison",
         "--token", "a" * 32, "--deadline", "1", "--class", "../../etc"],
        capture_output=True, text=True, cwd=REPO)
    assert proc.returncode == 2, proc.stderr
    assert "class must be a plain lowercase identifier" in proc.stderr, proc.stderr


def test_remote_plan_refuses_unreviewed_interpreter_and_outside_pythonpath(tmp_path):
    """Neither the interpreter nor the import path can widen the shell boundary."""
    decision = decision_bundle(tmp_path)
    for extra in (("--python", "/bin/sh"),
                  ("--pythonpath", "/tmp/escape"),
                  ("--pythonpath", SCRATCH + "/;touch /tmp/pwn"),
                  ("--pythonpath", SCRATCH + "/$(touch /tmp/pwn)"),
                  ("--python", "python", "--install-timm")):
        proc, out, log = run_cli(tmp_path, decision, "--dry-run", *extra)
        assert proc.returncode != 0, extra
        assert remote_log(log) == [], extra
