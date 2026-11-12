"""Ticket 12a: the extracted score_run seam preserves Ticket 11 byte-for-byte.

Mirrors the Phase 0 regression in test_pipeline_params.py: re-score the
committed mixer baseline in an isolated directory with a fixed date and
require byte-identical scores.json / curve.csv. All inputs are committed,
so no skipif is needed. The separation gate refuses carry-forward (c0107
at the dial), so the CLI must exit EXIT_GATE and write no carry_forward.
"""

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import score_measurement as sm

REPO = Path(__file__).resolve().parent.parent
BASE = REPO / "reports" / "confirmation" / "concrete_mixer_truck"

REGRESSION_INPUTS = [
    "measurement.jsonl", "measurement_run.json", "manifest_working.jsonl",
    "mapping_working.json", "mapping_examples.json", "prompts.json",
]


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_score_run_interface_exists():
    assert callable(sm.score_run)


def test_score_run_on_baseline_data(tmp_path):
    for name in REGRESSION_INPUTS:
        shutil.copyfile(BASE / name, tmp_path / name)
    shutil.copytree(BASE / "prompts", tmp_path / "prompts")
    committed_scores = json.loads((BASE / "scores.json").read_text(encoding="utf-8"))

    proc = subprocess.run(
        [sys.executable, str(REPO / "scripts" / "score_measurement.py"),
         "--class", "concrete_mixer_truck", "--out-dir", str(tmp_path),
         "--date", committed_scores["date"]],
        capture_output=True, text=True, cwd=tmp_path,
    )
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "carry-forward refused" in proc.stdout
    assert sha256(tmp_path / "scores.json") == sha256(BASE / "scores.json")
    assert sha256(tmp_path / "curve.csv") == sha256(BASE / "curve.csv")
    assert not (tmp_path / "carry_forward.json").exists()