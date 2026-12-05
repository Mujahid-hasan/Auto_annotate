"""Issue #6 — label-state-aware three-class scorer.

Tests the agreed seam: the scorer command line, with the frame-set manifest,
human reference boxes and proposal/verification JSONL in; per-class metrics and
a separate drawn-count table out. Fixtures are small and deterministic: no
model call, GPU or local raw log is needed.
"""

import json
import shutil
from pathlib import Path

from conftest import run_script

REPO = Path(__file__).resolve().parent.parent
SCORER = REPO / "scripts" / "annotation" / "score_three_class.py"
FIX = Path(__file__).resolve().parent / "fixtures" / "three_class"


def score_fixture(tmp_path, root=FIX):
    out = tmp_path / "results.json"
    proc = run_script(
        SCORER,
        "--manifest", str(root / "manifest.json"),
        "--references", str(root / "references.json"),
        "--propose", str(root / "proposals.jsonl"),
        "--verify", str(root / "verifications.jsonl"),
        "--out", str(out),
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return proc, json.loads(out.read_text(encoding="utf-8"))


def test_unannotated_is_drawn_count_and_verified_absent_is_false_accept(tmp_path):
    """An unannotated class is never scored; a verified-absent one is."""
    proc, results = score_fixture(tmp_path)

    # The accepted proposal on the mixer 'verified absent' frame is a false
    # accept. The person proposal on an unannotated frame is not one.
    assert results["classes"]["mixer"]["false_accepts"] == 1
    assert results["classes"]["person"]["false_accepts"] == 0
    assert results["classes"]["telehandler"]["false_accepts"] == 0

    # B2 is the headline false-accept bar, reported explicitly per class.
    assert results["classes"]["mixer"]["b2"] == {
        "false_accepts": 1, "accepted_on_scored_frames": 2, "rate": 0.5}
    assert results["classes"]["person"]["b2"]["false_accepts"] == 0
    assert results["classes"]["telehandler"]["b2"]["false_accepts"] == 0

    drawn = results["unscoreable_drawn_counts"]
    assert {"class": "person", "frame_set": "shared", "count": 1} in drawn
    assert {"class": "mixer", "frame_set": "person", "count": 1} in drawn

    # The table is visibly separate from the scored metrics and names both
    # the class and the frame set.
    assert "UNSCOREABLE DRAWN COUNTS" in proc.stdout
    assert "person" in proc.stdout and "shared" in proc.stdout


def test_detection_naming_precision_and_iou_distribution(tmp_path):
    """Detection and naming are separate; IoU is a distribution at a stated cut."""
    proc, results = score_fixture(tmp_path)
    assert results["iou_threshold"] == 0.5

    for cls in ("mixer", "telehandler", "person"):
        m = results["classes"][cls]
        assert m["detection"] == {"matched": 1, "total": 1}, cls
        assert m["naming"] == {"matched": 1, "total": 1}, cls
        assert m["iou"] == {"p10": 1.0, "p50": 1.0, "p90": 1.0}, cls

    # The verified-absent accept is counted in precision's denominator and is
    # not a correct accept, but it never enters detection/naming numerators.
    assert results["classes"]["mixer"]["precision"] == {"correct": 1, "accepted": 2}

    assert "DETECTION" in proc.stdout
    assert "NAMING" in proc.stdout
    assert "iou>=0.50" in proc.stdout


def test_b1_miss_recovery_and_confusion_table(tmp_path):
    """B1 counts only human-drawn boxes the detector missed."""
    proc, results = score_fixture(tmp_path)

    assert results["classes"]["mixer"]["b1"] == {"missed": 1, "recovered": 1}
    assert results["classes"]["person"]["b1"] == {"missed": 1, "recovered": 1}
    # The telehandler good box has a detector box on it, so it was not a miss.
    assert results["classes"]["telehandler"]["b1"] == {"missed": 0, "recovered": 0}

    # Confusion keeps the verified-absent accept separate from a correct one.
    assert results["classes"]["mixer"]["confusion"] == {
        "correct": 1, "misnamed": {}, "false_accept": 1}
    assert results["classes"]["telehandler"]["confusion"] == {
        "correct": 1, "misnamed": {}, "false_accept": 0}
    assert "CONFUSION" in proc.stdout
    assert "B1" in proc.stdout


def test_cross_class_claim_is_confusion_not_naming(tmp_path):
    """A box on a good object claimed as another class is a naming error."""
    root = tmp_path / "fixtures"
    shutil.copytree(FIX, root)
    path = root / "proposals.jsonl"
    lines = path.read_text(encoding="utf-8").splitlines()
    lines.insert(1, json.dumps({"image": "shared_a.jpg", "all": [
        {"box": [0, 0, 100, 100], "label": "telehandler"}]}))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    _, results = score_fixture(tmp_path, root=root)
    confusion = results["classes"]["mixer"]["confusion"]
    assert confusion["misnamed"].get("telehandler") == 1
    # It landed on the object, but naming still requires the mixer claim.
    assert results["classes"]["mixer"]["naming"] == {"matched": 1, "total": 1}


def test_unknown_label_state_fails_closed(tmp_path):
    """A state outside the manifest's vocabulary must never be scored."""
    root = tmp_path / "fixtures"
    shutil.copytree(FIX, root)
    path = root / "manifest.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["frames"][0]["states"]["mixer"] = "maybe absent"
    path.write_text(json.dumps(data), encoding="utf-8")

    proc = run_script(
        SCORER,
        "--manifest", str(path),
        "--references", str(root / "references.json"),
        "--propose", str(root / "proposals.jsonl"),
        "--verify", str(root / "verifications.jsonl"),
        "--out", str(tmp_path / "results.json"),
    )
    assert proc.returncode != 0
    assert "unknown label state" in proc.stderr.lower()


def test_rejected_proposal_on_unannotated_frame_is_still_a_drawn_count(tmp_path):
    """Drawn counts include every model box, not only accepted ones."""
    root = tmp_path / "fixtures"
    shutil.copytree(FIX, root)
    proposals = root / "proposals.jsonl"
    lines = proposals.read_text(encoding="utf-8").splitlines()
    lines.append(json.dumps({"image": "shared_a.jpg", "all": [
        {"box": [900, 900, 950, 950], "label": "person"}]}))
    proposals.write_text("\n".join(lines) + "\n", encoding="utf-8")
    verify = root / "verifications.jsonl"
    vlines = verify.read_text(encoding="utf-8").splitlines()
    vlines.append(json.dumps({"image": "shared_a.jpg",
                              "box": [900, 900, 950, 950], "verdict": False}))
    verify.write_text("\n".join(vlines) + "\n", encoding="utf-8")

    _, results = score_fixture(tmp_path, root=root)
    drawn = results["unscoreable_drawn_counts"]
    assert {"class": "person", "frame_set": "shared", "count": 2} in drawn
    # It never becomes a false accept for any scored class.
    assert results["classes"]["mixer"]["b2"]["false_accepts"] == 1


def test_full_image_paths_in_raw_rows_match_manifest_basenames(tmp_path):
    """Raw proposal/verify rows carry full paths; the manifest keys by basename.

    Both sides must resolve to the same frame or every real run would score as
    if nothing had been proposed.
    """
    root = tmp_path / "fixtures"
    shutil.copytree(FIX, root)
    for name in ("proposals.jsonl", "verifications.jsonl"):
        path = root / name
        rows = [json.loads(line) for line in
                path.read_text(encoding="utf-8").splitlines()]
        for row in rows:
            row["image"] = "some/dataset/subdir/" + row["image"]
        path.write_text("\n".join(json.dumps(r) for r in rows) + "\n",
                        encoding="utf-8")

    _, results = score_fixture(tmp_path, root=root)
    # Same numbers as the fixture baseline when keys are basenames.
    assert results["classes"]["telehandler"]["detection"] == {
        "matched": 1, "total": 1}
    assert results["classes"]["mixer"]["false_accepts"] == 1
    assert results["classes"]["person"]["false_accepts"] == 0


def test_concrete_mixer_truck_label_aliases_to_mixer(tmp_path):
    """The proposal prompt says `concrete_mixer_truck`; the manifest says `mixer`.

    Without the alias every mixer proposal falls into the drawn-count table and
    the class scores as if nothing had been proposed.
    """
    root = tmp_path / "fixtures"
    shutil.copytree(FIX, root)
    path = root / "proposals.jsonl"
    rows = [json.loads(line) for line in
            path.read_text(encoding="utf-8").splitlines()]
    for row in rows:
        for proposal in row["all"]:
            if proposal["label"] == "mixer":
                proposal["label"] = "concrete_mixer_truck"
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n",
                    encoding="utf-8")

    _, results = score_fixture(tmp_path, root=root)
    assert results["classes"]["mixer"]["detection"] == {
        "matched": 1, "total": 1}
    assert results["classes"]["mixer"]["naming"] == {
        "matched": 1, "total": 1}
    assert results["classes"]["mixer"]["false_accepts"] == 1


def test_iou_distribution_is_valid_json_without_a_named_match(tmp_path):
    """An empty distribution is null, never NaN (which is not valid JSON)."""
    root = tmp_path / "fixtures"
    shutil.copytree(FIX, root)
    path = root / "proposals.jsonl"
    lines = [json.loads(line) for line in
             path.read_text(encoding="utf-8").splitlines()]
    lines[0]["all"] = [p for p in lines[0]["all"] if p["label"] != "telehandler"]
    path.write_text("\n".join(json.dumps(line) for line in lines) + "\n",
                    encoding="utf-8")

    proc, results = score_fixture(tmp_path, root=root)
    assert results["classes"]["telehandler"]["detection"] == {"matched": 0, "total": 1}
    assert results["classes"]["telehandler"]["iou"] == {
        "p10": None, "p50": None, "p90": None}
    assert "NaN" not in proc.stdout
