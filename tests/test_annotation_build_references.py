"""Reference-set builder for the three-class scorer.

The scorer needs human boxes keyed by class and frame id (basename). The raw
dataset annotations key by full image path and contain frames outside the
experiment, so this CLI seam is tested with small fixed fixtures: no GPU and no
real dataset is needed.
"""

import json
import sys

from conftest import REPO, run_script

sys.path.insert(0, str(REPO / "scripts" / "annotation"))
from build_manifest import DEFAULT_DIRS  # noqa: E402

BUILDER = REPO / "scripts" / "annotation" / "build_references.py"
DIRS = {
    "mixer": DEFAULT_DIRS["mixer"],
    "telehandler": DEFAULT_DIRS["telehandler"],
    "person": DEFAULT_DIRS["person"],
}


def _fixture(tmp_path):
    root = tmp_path / "datasets"
    for name, folder in DIRS.items():
        d = root / folder
        d.mkdir(parents=True)
        (d / "annotations.json").write_text(json.dumps([
            {"image": "dump/keep.jpg",
             "boxes": [{"box_xyxy": [0, 0, 10, 10], "status": "good",
                        "drawn": True},
                       {"box_xyxy": [50, 50, 60, 60], "status": "bad",
                        "drawn": False}]},
            {"image": "cv2/outside.jpg",
             "boxes": [{"box_xyxy": [1, 1, 2, 2], "status": "good",
                        "drawn": True}]},
        ]), encoding="utf-8")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"frames": [
        {"image": "keep.jpg", "sets": ["shared"],
         "states": {c: "present" for c in DIRS}},
    ]}), encoding="utf-8")
    return root, manifest


def test_builder_emits_only_manifest_frames_with_all_boxes(tmp_path):
    root, manifest = _fixture(tmp_path)
    out = tmp_path / "references.json"
    proc = run_script(BUILDER, "--datasets-root", str(root),
                      "--manifest", str(manifest), "--out", str(out))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    refs = json.loads(out.read_text(encoding="utf-8"))

    assert sorted(refs) == sorted(DIRS)
    for cls in DIRS:
        assert list(refs[cls]) == ["keep.jpg"]
        assert refs[cls]["keep.jpg"] == [
            {"box_xyxy": [0, 0, 10, 10], "status": "good", "drawn": True},
            {"box_xyxy": [50, 50, 60, 60], "status": "bad", "drawn": False},
        ]


def test_builder_fails_closed_on_missing_dataset(tmp_path):
    root, manifest = _fixture(tmp_path)
    (root / DIRS["person"] / "annotations.json").unlink()
    out = tmp_path / "references.json"
    proc = run_script(BUILDER, "--datasets-root", str(root),
                      "--manifest", str(manifest), "--out", str(out))
    assert proc.returncode != 0
    assert not out.exists()
