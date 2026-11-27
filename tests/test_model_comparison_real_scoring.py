"""Ticket #18: real dataset-side scoring seam.

External behaviour only: the scoring CLI is exercised as a subprocess and the
tests assert on files, JSON and exit status. No GPU, no network, no private
imports. The CPU ``fixture`` extractor is a test-only seam; the ``real``
extractor is gated on a launch decision and refuses to fabricate a score.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CLI = REPO / "scripts" / "model_comparison" / "score_real.py"


def write_json(path, payload):
    Path(path).write_text(
        json.dumps(payload, sort_keys=True, indent=2) + "\n",
        encoding="utf-8", newline="\n")


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def tiny_dataset(tmp_path):
    """Build a tiny class dataset with real crop bytes for every judged box."""
    root = tmp_path / "dataset"
    boxes = {}
    groups = {
        "train": ("g-train", 3, 2),
        "val": ("g-val", 1, 1),
        "test": ("g-test", 1, 1),
    }
    for cls in ("excavator", "bobcat"):
        folder = root / cls
        (folder / "crops").mkdir(parents=True)
        (folder / "classes.txt").write_text(cls + "\n", encoding="utf-8")
        entries = []
        for split, (group, n_good, n_bad) in groups.items():
            for status, count in (("good", n_good), ("bad", n_bad)):
                crops = folder / "crops" / status
                crops.mkdir(parents=True, exist_ok=True)
                for i in range(count):
                    name = f"{cls}_{split}_{status}_{i}.jpg"
                    (crops / name).write_bytes(f"crop|{cls}|{status}|{i}".encode("utf-8"))
                    key = f"test|{group}|{name}"
                    entries.append({
                        "image": f"images/{name}",
                        "source": "test",
                        "group": group,
                        "boxes": [{
                            "key": key, "class": cls, "status": status,
                            "box_xyxy": [0, 0, 10, 10],
                        }],
                    })
                    boxes[key] = {
                        "key": key, "class": cls, "status": status,
                        "group": group, "image": f"images/{name}",
                        "box_xyxy": [0, 0, 10, 10], "split": split,
                    }
        write_json(folder / "annotations.json", entries)

    frozen = tmp_path / "frozen"
    frozen.mkdir(parents=True, exist_ok=True)
    splits = {}
    for split, (group, n_good, n_bad) in groups.items():
        splits[split] = {
            "groups": [group], "positives": n_good, "bad": n_bad,
            "other_class_negatives": n_good,  # bobcat good boxes of this split
        }
    manifest = {
        "schema_version": 1, "class": "excavator", "seed": 1337,
        "dataset_fingerprint": "fp", "split_id": "sid",
        "rule": "test", "splits": splits,
        "excluded": {"unjudged": 0, "by_class": {}},
        "totals": {"positives": 5, "bad": 4, "other_class_candidates": 4,
                   "selected_other_class_negatives": 3},
    }
    negatives = [box for key, box in boxes.items()
                 if (box["class"] == "bobcat" and box["status"] == "good")
                 or (box["class"] == "excavator" and box["status"] == "bad")]
    write_json(frozen / "split_manifest.json", manifest)
    write_json(frozen / "negative_set.json", {
        "schema_version": 1, "class": "excavator", "seed": 1337,
        "rule": "test", "positives": 5, "requested_other_class_negatives": 3,
        "selected_other_class_negatives": 3, "bad_labels": 4,
        "boxes": sorted(negatives, key=lambda box: box["key"]),
    })
    return root, frozen


def run_cli(tmp_path, *extra, root=None, frozen=None, out=None):
    root = root or tmp_path / "dataset"
    frozen = frozen or tmp_path / "frozen"
    out = out or tmp_path / "scores.json"
    proc = subprocess.run(
        [sys.executable, str(CLI),
         "--class", "excavator",
         "--dataset-root", str(root),
         "--frozen-dir", str(frozen),
         "--out", str(out), *extra],
        capture_output=True, text=True, cwd=REPO,
    )
    return proc, Path(out)


def test_fixture_extractor_writes_an_honest_scores_contract(tmp_path):
    """A CPU seam proves the JSON contract without claiming a real model run."""
    root, frozen = tiny_dataset(tmp_path)
    proc, out = run_cli(tmp_path, "--extractor", "fixture", "--dry-run",
                        root=root, frozen=frozen)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    data = read_json(out)
    assert data["schema_version"] == 1
    assert data["class"] == "excavator"
    assert data["split_id"] == "sid"
    assert data["dataset_fingerprint"] == "fp"
    assert data["extractor"] == "fixture"
    assert "NOT a real model run" in data["scores_origin"]
    assert data["seeds"] == [1337, 1338, 1339]
    assert len(data["test"]["labels"]) == 3  # 1 positive + 1 bad + 1 other-class
    assert len(data["val"]["labels"]) == 3
    assert len(data["train"]["labels"]) == 8  # 3 good + 2 bad + 3 other-class
    for split in ("train", "val", "test"):
        assert set(data[split]["labels"]) <= {0, 1}
        assert len(data[split]["labels"]) == len(data[split]["keys"])
    for model, by_seed in data["scores"].items():
        for seed, pair in by_seed.items():
            assert len(pair["test"]) == len(data["test"]["labels"])
            assert len(pair["val"]) == len(data["val"]["labels"])
            assert all(0.0 <= p <= 1.0 for p in pair["test"] + pair["val"])
            provenance = data["provenance"][model][seed]
            assert provenance["init_seed"] == int(seed)
            assert "seeded" in provenance["init_source"]


def test_missing_crop_fails_closed_with_an_audit(tmp_path):
    """One absent crop means no scores: fail closed with a machine-readable audit."""
    root, frozen = tiny_dataset(tmp_path)
    victim = next((root / "excavator" / "crops" / "good").glob("*.jpg"))
    victim.unlink()
    audit = tmp_path / "audit.json"
    proc, out = run_cli(tmp_path, "--extractor", "fixture", "--dry-run",
                        "--audit-out", str(audit), root=root, frozen=frozen)
    assert proc.returncode != 0, proc.stdout + proc.stderr
    assert not out.exists()
    audit_data = read_json(audit)
    assert audit_data["status"] == "incomplete"
    assert len(audit_data["missing_crops"]) >= 1


def test_benchmark_consumes_a_scores_file_instead_of_stub_scores(tmp_path):
    """The seam is live: the benchmark publishes the scorer's scores and origin."""
    root, frozen = tiny_dataset(tmp_path)
    scores = tmp_path / "scores.json"
    scoring = subprocess.run(
        [sys.executable, str(CLI), "--class", "excavator",
         "--dataset-root", str(root), "--frozen-dir", str(frozen),
         "--out", str(scores), "--extractor", "fixture", "--dry-run"],
        capture_output=True, text=True, cwd=REPO)
    assert scoring.returncode == 0, scoring.stdout + scoring.stderr

    bench = REPO / "scripts" / "model_comparison" / "run_benchmark.py"
    out = tmp_path / "reports"
    proc = subprocess.run(
        [sys.executable, str(bench), "--class", "excavator",
         "--frozen-dir", str(frozen), "--dataset-root", str(root),
         "--out-dir", str(out), "--scores-file", str(scores), "--dry-run"],
        capture_output=True, text=True, cwd=REPO)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    results = read_json(out / "excavator" / "results.json")
    assert results["scores_origin"] == read_json(scores)["scores_origin"]
    assert "NOT a real model run" in results["scores_origin"]
    assert results["rows"]
    assert results["rows"][0]["provenance"]["scores_file"] == "scores.json"


def test_benchmark_refuses_incomplete_scores_instead_of_using_stub_scores(tmp_path):
    """A missing (model, seed) pair is an integrity failure, never a stub fallback."""
    root, frozen = tiny_dataset(tmp_path)
    scores = tmp_path / "scores.json"
    scoring = subprocess.run(
        [sys.executable, str(CLI), "--class", "excavator",
         "--dataset-root", str(root), "--frozen-dir", str(frozen),
         "--out", str(scores), "--extractor", "fixture", "--dry-run"],
        capture_output=True, text=True, cwd=REPO)
    assert scoring.returncode == 0, scoring.stdout + scoring.stderr
    data = read_json(scores)
    first_model = next(iter(data["scores"]))
    del data["scores"][first_model]["1338"]
    write_json(scores, data)

    bench = REPO / "scripts" / "model_comparison" / "run_benchmark.py"
    out = tmp_path / "reports"
    proc = subprocess.run(
        [sys.executable, str(bench), "--class", "excavator",
         "--frozen-dir", str(frozen), "--dataset-root", str(root),
         "--out-dir", str(out), "--scores-file", str(scores), "--dry-run"],
        capture_output=True, text=True, cwd=REPO)
    assert proc.returncode != 0, proc.stdout
    assert "scores file" in proc.stderr.lower(), proc.stderr
    assert not (out / "excavator" / "results.json").exists()


def test_fixture_extractor_requires_dry_run(tmp_path):
    """The CPU seam cannot be mistaken for a real scoring run."""
    root, frozen = tiny_dataset(tmp_path)
    proc, out = run_cli(tmp_path, "--extractor", "fixture",
                        root=root, frozen=frozen)
    assert proc.returncode != 0
    assert "dry-run" in proc.stderr.lower()
    assert not out.exists()


def test_real_extractor_requires_a_launch_decision(tmp_path):
    """A real scorer never runs without the gate: no decision, no scores."""
    root, frozen = tiny_dataset(tmp_path)
    proc, out = run_cli(tmp_path, "--extractor", "real", "--device", "cuda:0",
                        root=root, frozen=frozen)
    assert proc.returncode != 0, proc.stdout + proc.stderr
    assert "launch decision" in proc.stderr.lower(), proc.stderr
    assert not out.exists()


def test_session_release_frees_one_backbones_device_cache(tmp_path):
    """After a backbone's seeds are scored its cached device tensors are freed."""
    scripts = REPO / "scripts" / "model_comparison"
    sys.path.insert(0, str(scripts))
    try:
        import score_real
    finally:
        sys.path.pop(0)
    session = object.__new__(score_real.RealSession)
    session._features = {"a": {"train": object()}, "b": {"train": object()}}

    class FakeCuda:
        def __init__(self):
            self.cleared = 0

        def empty_cache(self):
            self.cleared += 1

    class FakeTorch:
        def __init__(self):
            self.cuda = FakeCuda()

    session.torch = FakeTorch()
    session.release("a")
    assert "a" not in session._features
    assert "b" in session._features
    assert session.torch.cuda.cleared == 1
