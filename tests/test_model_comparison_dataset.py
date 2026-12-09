"""Ticket #12: frozen grouped split and model-independent negative set.

External behaviour only — the CLI is exercised as a subprocess against the
committed synthetic fixture. No GPU, no network, no private-function tests.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
FIXTURE = REPO / "tests" / "fixtures" / "model_comparison" / "dataset"
FROZEN = REPO / "tests" / "fixtures" / "model_comparison" / "frozen"
CLI = REPO / "scripts" / "model_comparison" / "build_dataset.py"


def build(tmp_path, cls="excavator", dataset_root=FIXTURE, out=None):
    """Run the dataset CLI as a subprocess; return (CompletedProcess, out_dir)."""
    out = out or tmp_path / "out"
    proc = subprocess.run(
        [sys.executable, str(CLI),
         "--class", cls,
         "--dataset-root", str(dataset_root),
         "--out-dir", str(out),
         "--dry-run"],
        capture_output=True, text=True, cwd=REPO,
    )
    return proc, Path(out)


def build_ok(tmp_path, **kwargs):
    """Build and assert the CLI succeeded; return the output directory."""
    proc, out = build(tmp_path, **kwargs)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return out


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def test_dry_run_writes_manifest_and_negative_set(tmp_path):
    proc, out = build(tmp_path)  # keeps the process for the stdout assertion
    assert proc.returncode == 0, proc.stdout + proc.stderr
    manifest_path = out / "split_manifest.json"
    negatives_path = out / "negative_set.json"
    assert manifest_path.is_file(), proc.stdout + proc.stderr
    assert negatives_path.is_file(), proc.stdout + proc.stderr
    manifest = read_json(manifest_path)
    negatives = read_json(negatives_path)
    assert manifest["schema_version"] == 1
    assert manifest["class"] == "excavator"
    assert "split_id" in manifest
    assert set(manifest["splits"]) == {"train", "val", "test"}
    assert negatives["seed"] == 1337
    assert "dry-run" in proc.stdout.lower()


def test_group_ids_are_disjoint_across_all_three_splits(tmp_path):
    out = build_ok(tmp_path)
    manifest = read_json(out / "split_manifest.json")
    train = set(manifest["splits"]["train"]["groups"])
    val = set(manifest["splits"]["val"]["groups"])
    test = set(manifest["splits"]["test"]["groups"])
    assert train and val and test
    assert train.isdisjoint(val) and train.isdisjoint(test) and val.isdisjoint(test)
    assert train | val | test == {
        "dump/api/batch_a",
        "dump/api/batch_b",
        "dump/grounded/clustered-data",
        "dump/grounded/construction-site-detection",
        "inf/cv2_a",
        "inf/cv2_b",
    }


def test_split_id_and_manifest_are_stable_across_repeated_builds(tmp_path):
    out_a = build_ok(tmp_path, out=tmp_path / "a")
    out_b = build_ok(tmp_path, out=tmp_path / "b")
    manifest_a = read_json(out_a / "split_manifest.json")
    assert len(manifest_a["split_id"]) == 64
    assert (out_a / "split_manifest.json").read_bytes() == (
        out_b / "split_manifest.json"
    ).read_bytes()


def test_committed_frozen_artifacts_are_pinned_for_later_tickets(tmp_path):
    out = build_ok(tmp_path)
    for name in ("split_manifest.json", "negative_set.json"):
        assert (FROZEN / name).is_file(), f"missing committed frozen artifact: {name}"
        assert (out / name).read_bytes() == (FROZEN / name).read_bytes()


def test_unjudged_changes_do_not_alter_the_frozen_split(tmp_path):
    changed = tmp_path / "extra_unjudged"
    shutil.copytree(FIXTURE, changed)
    annotations_path = changed / "excavator" / "annotations.json"
    entries = json.loads(annotations_path.read_text(encoding="utf-8"))
    entries[0]["boxes"].append({
        "key": "dump|extra|excavator|unjudged_extra.jpg",
        "class": "excavator",
        "status": "unjudged",
        "box_xyxy": [1, 2, 3, 4],
    })
    annotations_path.write_text(
        json.dumps(entries, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8", newline="\n",
    )
    (changed / "excavator" / "crops" / "unjudged" / "excavator" / "unjudged_extra.jpg").write_bytes(b"extra-bytes")
    out_orig = build_ok(tmp_path, out=tmp_path / "original")
    out_changed = build_ok(tmp_path, dataset_root=changed, out=tmp_path / "changed")
    original = read_json(out_orig / "split_manifest.json")
    changed_manifest = read_json(out_changed / "split_manifest.json")
    assert changed_manifest["split_id"] == original["split_id"]
    assert changed_manifest["splits"] == original["splits"]
    assert changed_manifest["dataset_fingerprint"] == original["dataset_fingerprint"]
    assert changed_manifest["excluded"]["unjudged"] == original["excluded"]["unjudged"] + 1


def test_manifest_is_stable_across_line_ending_checkouts(tmp_path):
    crlf_root = tmp_path / "crlf_dataset"
    shutil.copytree(FIXTURE, crlf_root)
    for path in crlf_root.rglob("*"):
        if path.is_file() and path.suffix in {".json", ".txt"}:
            canonical = path.read_bytes().replace(b"\r\n", b"\n")
            path.write_bytes(canonical.replace(b"\n", b"\r\n"))
    out_lf = build_ok(tmp_path, out=tmp_path / "lf")
    out_crlf = build_ok(tmp_path, dataset_root=crlf_root, out=tmp_path / "crlf")
    assert (out_lf / "split_manifest.json").read_bytes() == (
        out_crlf / "split_manifest.json"
    ).read_bytes()


def test_unjudged_boxes_never_enter_the_dataset(tmp_path):
    out = build_ok(tmp_path)
    manifest = read_json(out / "split_manifest.json")
    negatives = read_json(out / "negative_set.json")
    assert manifest["excluded"]["unjudged"] == 18
    assert manifest["excluded"]["by_class"] == {
        "excavator": 6, "bobcat": 6, "forklift": 6,
    }
    assert all("unjudged" not in box["key"] for box in negatives["boxes"])
    assert all(box["status"] != "unjudged" for box in negatives["boxes"])


def test_negative_set_uses_plain_1_5x_rule_with_bad_labels(tmp_path):
    out = build_ok(tmp_path)
    negatives = read_json(out / "negative_set.json")
    manifest = read_json(out / "split_manifest.json")
    assert negatives["positives"] == 12
    assert negatives["requested_other_class_negatives"] == 18
    assert negatives["selected_other_class_negatives"] == 18
    assert negatives["bad_labels"] == 6
    boxes = negatives["boxes"]
    assert len(boxes) == 24
    others = [box for box in boxes if box["class"] != "excavator"]
    bad = [box for box in boxes if box["status"] == "bad"]
    assert len(others) == 18
    assert all(box["status"] == "good" for box in others)
    assert len(bad) == 6
    assert all(box["class"] == "excavator" for box in bad)
    assert manifest["totals"]["selected_other_class_negatives"] == 18


def test_negative_set_is_byte_identical_across_repeated_builds(tmp_path):
    out_a = build_ok(tmp_path, out=tmp_path / "a")
    out_b = build_ok(tmp_path, out=tmp_path / "b")
    assert (out_a / "negative_set.json").read_bytes() == (
        out_b / "negative_set.json"
    ).read_bytes()


def test_per_split_counts_reconcile_with_totals(tmp_path):
    out = build_ok(tmp_path)
    manifest = read_json(out / "split_manifest.json")
    negatives = read_json(out / "negative_set.json")
    splits = manifest["splits"].values()
    totals = manifest["totals"]
    for column, total in (
        ("positives", totals["positives"]),
        ("bad", totals["bad"]),
        ("other_class_negatives", totals["selected_other_class_negatives"]),
    ):
        assert sum(split[column] for split in splits) == total
    assert sum(len(split["groups"]) for split in splits) == 6
    assert totals["positives"] == negatives["positives"]
    assert totals["bad"] == negatives["bad_labels"]


def test_class_argument_selects_the_target_class(tmp_path):
    out = build_ok(tmp_path, cls="bobcat")
    manifest = read_json(out / "split_manifest.json")
    negatives = read_json(out / "negative_set.json")
    assert manifest["class"] == "bobcat"
    assert negatives["class"] == "bobcat"
    assert negatives["positives"] == 12
    assert negatives["bad_labels"] == 6
    assert {box["class"] for box in negatives["boxes"] if box["status"] == "good"} == {
        "excavator", "forklift",
    }


def test_missing_dataset_root_fails_without_writing_artifacts(tmp_path):
    proc, out = build(tmp_path, dataset_root=tmp_path / "missing")
    assert proc.returncode != 0
    assert "dataset root" in proc.stderr
    assert not (out / "split_manifest.json").exists()
    assert not (out / "negative_set.json").exists()


def test_unknown_class_fails_nonzero(tmp_path):
    proc, out = build(tmp_path, cls="not_a_class")
    assert proc.returncode != 0
    assert "not found" in proc.stderr
    assert not (out / "split_manifest.json").exists()


# --- content-addressed dedupe and grouped folds, imported directly ---------

sys.path.insert(0, str(REPO / "scripts" / "model_comparison"))

import hashlib  # noqa: E402

from build_dataset import BuildError, attach_folds, dedupe_by_content  # noqa: E402


def _write(path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def test_dedupe_names_an_unreadable_file(tmp_path):
    with pytest.raises(BuildError, match="missing.jpg"):
        dedupe_by_content([tmp_path / "missing.jpg"])


def test_dedupe_keeps_first_by_sorted_path_and_reports_drops(tmp_path):
    a = _write(tmp_path / "g1" / "x.jpg", b"same")
    b = _write(tmp_path / "g2" / "y.jpg", b"same")
    c = _write(tmp_path / "g1" / "z.jpg", b"other")
    kept, dropped = dedupe_by_content([b, c, a])  # order must not matter
    assert sorted(p.name for p in kept) == ["x.jpg", "z.jpg"]
    assert dropped == [{"path": str(b), "sha256": hashlib.sha256(b"same").hexdigest(),
                        "kept": str(a)}]


def test_attach_folds_adds_folds_and_makes_fold_zero_the_top_level():
    manifest = {"groups": ["a", "b", "c", "d", "e"], "train": [], "val": [], "test": []}
    out = attach_folds(manifest, k=5)
    assert len(out["folds"]) == 5
    assert out["train"] == out["folds"][0]["train"]
    assert out["fold_id"] == "fold-0"


def test_attach_folds_reads_groups_from_the_splits_shape():
    manifest = {"splits": {
        "train": {"groups": ["a", "b"]},
        "val": {"groups": ["c"]},
        "test": {"groups": ["d", "e"]},
    }}
    out = attach_folds(manifest, k=5)
    assert len(out["folds"]) == 5
    used = set()
    for fold in out["folds"]:
        used |= set(fold["train_groups"]) | set(fold["val_groups"]) | set(fold["test_groups"])
    assert used == {"a", "b", "c", "d", "e"}


def test_dedupe_and_folds_flags_keep_the_pinned_split_id(tmp_path):
    out = tmp_path / "flagged"
    proc = subprocess.run(
        [sys.executable, str(CLI), "--class", "excavator",
         "--dataset-root", str(FIXTURE), "--out-dir", str(out),
         "--dry-run", "--dedupe", "--folds", "5"],
        capture_output=True, text=True, cwd=REPO,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    manifest = read_json(out / "split_manifest.json")
    assert manifest["dedupe"]["kept"] >= 1
    assert isinstance(manifest["dedupe"]["dropped"], list)
    assert len(manifest["folds"]) == 5
    assert manifest["fold_id"] == "fold-0"
    assert manifest["split_id"] == read_json(FROZEN / "split_manifest.json")["split_id"]
