"""Local-only regressions for the committed issue-#3 manifest.

The portable CLI tests live in test_annotation_manifest.py. These two checks run
when the gitignored datasets and the committed manifest are present, and pin the
real counts and byte-for-byte reproducibility of the frame lists.
"""

import json
from pathlib import Path

import pytest

from conftest import REPO, run_script

BUILDER = REPO / "scripts" / "annotation" / "build_manifest.py"
DATASETS = REPO / "Datasets"
MANIFEST = REPO / "reports" / "annotation" / "three_class_manifest.json"
INPUTS = [
    DATASETS / "concrete_mixer_truck_all_all_20261103_172908" / "annotations.json",
    DATASETS / "telehandler_all_all_20261107_122637" / "annotations.json",
    DATASETS / "person_rawp23_all_20261113_210759" / "annotations.json",
]
pytestmark = pytest.mark.skipif(
    not MANIFEST.exists() or not all(p.exists() for p in INPUTS),
    reason="gitignored datasets or the committed manifest are not present",
)


def regenerate(tmp_path):
    out = tmp_path / "manifest.json"
    proc = run_script(BUILDER, "--datasets-root", str(DATASETS), "--out", str(out))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return out


def test_committed_manifest_is_byte_for_byte_reproducible(tmp_path):
    out = regenerate(tmp_path)
    assert out.read_bytes() == MANIFEST.read_bytes()


def test_real_counts_match_the_agreed_rules(tmp_path):
    manifest = json.loads(regenerate(tmp_path).read_text(encoding="utf-8"))
    assert manifest["selection"]["shared"]["candidate_count"] == 66
    assert manifest["selection"]["person"]["candidate_count"] == 492
    assert manifest["counts"]["shared_frames"] == 66
    assert manifest["counts"]["person_frames"] == 66
    assert manifest["counts"]["experiment_frames"] == 132
    assert len(manifest["shared_frames"]) == 66
    assert len(manifest["person_frames"]) == 66
    assert manifest["counts"]["state_totals"] == {
        "present": 198, "verified absent": 0, "unannotated": 198}
