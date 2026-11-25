"""Local-only regressions on the real, gitignored telehandler v4 logs.

The portable, committed-fixture baselines live in test_annotation_target_selection.py.
These two tests run when the local raw logs are present and verify that the
selection interface did not change the existing telehandler numbers at all.
"""

from pathlib import Path

import pytest

from conftest import REPO, run_script

SCRIPTS = REPO / "scripts" / "annotation"
TELEHANDLER = REPO / "reports" / "annotation" / "telehandler"
KIT = TELEHANDLER / "inspect" / "adjudicate_v3"
CONFIG = REPO / "configs" / "discriminators_telehandler.yaml"
FIX = Path(__file__).resolve().parent / "fixtures"

INPUTS = {
    "proposals": TELEHANDLER / "raw_propose_v4.jsonl",
    "verifications": TELEHANDLER / "raw_verify_v4_all_exp.jsonl",
    "answers": KIT / "answers.csv",
    "key": KIT / "key.json",
    "dataset": REPO / "Datasets" / "telehandler_all_all_20261107_122637"
               / "annotations.json",
}
pytestmark = pytest.mark.skipif(
    not all(p.exists() for p in INPUTS.values()),
    reason="gitignored local telehandler raw logs are not present",
)
COMMON = [
    "--propose", str(INPUTS["proposals"]),
    "--verify", str(INPUTS["verifications"]),
    "--answer-key", str(KIT),
    "--target", "telehandler", "--config", str(CONFIG),
]


def test_real_telehandler_pipeline_baseline_is_byte_identical():
    proc = run_script(SCRIPTS / "score_pipeline.py", *COMMON,
                      "--rule", "tip_only", "--expand", "0.03",
                      "--label", "telehandler v4 baseline")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout == (FIX / "telehandler_score_baseline.txt").read_text(
        encoding="utf-8")


def test_real_telehandler_stage_baseline_is_byte_identical():
    proc = run_script(SCRIPTS / "score.py", *COMMON)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout == (FIX / "telehandler_score_py_baseline.txt").read_text(
        encoding="utf-8")
