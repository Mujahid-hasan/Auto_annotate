"""Ticket #18: normalise a flat single-class export into the builder convention.

External behaviour only — both CLIs are exercised as subprocesses against the
committed synthetic flat-export fixture. No GPU, no network, no private-function
tests. The real download is normalised by the same CLI into local scratch.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
FIXTURES = REPO / "tests" / "fixtures" / "model_comparison" / "flat_exports"
NORMALISE = REPO / "scripts" / "model_comparison" / "normalise_export.py"
BUILD = REPO / "scripts" / "model_comparison" / "build_dataset.py"


def run(*args: object) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, *(str(arg) for arg in args)],
        capture_output=True, text=True, cwd=REPO,
    )


def normalise(out_root: Path, cls: str = "excavator", *extra: object):
    export = FIXTURES / f"{cls}_export"
    return run(NORMALISE, "--class", cls, "--export", export,
               "--out-root", out_root, "--dry-run", *extra)


def build(out_root: Path, out_dir: Path):
    return run(BUILD, "--class", "excavator", "--dataset-root", out_root,
               "--out-dir", out_dir, "--dry-run")


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_normalised_excavator_folder_excludes_unjudged_from_frozen_split(tmp_path):
    """One flat export becomes a class folder whose frozen split ignores unjudged."""
    out_root = tmp_path / "normalised"
    proc = normalise(out_root)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "dry-run" in proc.stdout.lower()

    class_dir = out_root / "excavator"
    assert (class_dir / "classes.txt").is_file()
    assert (class_dir / "annotations.json").is_file()
    assert (class_dir / "annotations.json").read_bytes() == (
        FIXTURES / "excavator_export" / "annotations.json"
    ).read_bytes()
    source_crops = FIXTURES / "excavator_export" / "crops"
    copied = sorted(p for p in (class_dir / "crops").rglob("*") if p.is_file())
    originals = sorted(p for p in source_crops.rglob("*") if p.is_file())
    assert len(copied) == len(originals) == 12
    for new, old in zip(copied, originals):
        assert new.read_bytes() == old.read_bytes(), new.name

    frozen = tmp_path / "frozen"
    built = build(out_root, frozen)
    assert built.returncode == 0, built.stdout + built.stderr
    manifest = read_json(frozen / "split_manifest.json")
    negatives = read_json(frozen / "negative_set.json")
    assert manifest["excluded"]["unjudged"] == 3
    assert manifest["excluded"]["by_class"] == {"excavator": 3}
    assert manifest["totals"]["positives"] == 6
    assert manifest["totals"]["bad"] == 3
    assert all(box["status"] != "unjudged" for box in negatives["boxes"])
    assert all("unjudged" not in box["key"] for box in negatives["boxes"])


def test_sibling_exports_share_disjoint_groups_and_supply_negatives(tmp_path):
    """Sibling classes normalise into one root; grouped splits never cross groups."""
    out_root = tmp_path / "normalised"
    proc = run(
        NORMALISE, "--class", "excavator",
        "--export", FIXTURES / "excavator_export",
        "--sibling", f"bobcat={FIXTURES / 'bobcat_export'}",
        "--out-root", out_root, "--dry-run",
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert (out_root / "bobcat" / "classes.txt").is_file()

    frozen = tmp_path / "frozen"
    built = build(out_root, frozen)
    assert built.returncode == 0, built.stdout + built.stderr
    manifest = read_json(frozen / "split_manifest.json")
    negatives = read_json(frozen / "negative_set.json")

    train = set(manifest["splits"]["train"]["groups"])
    val = set(manifest["splits"]["val"]["groups"])
    test = set(manifest["splits"]["test"]["groups"])
    assert train and val and test
    assert train.isdisjoint(val) and train.isdisjoint(test) and val.isdisjoint(test)
    assert train | val | test == {"g1", "g2", "g3"}
    assert manifest["excluded"]["unjudged"] == 6
    assert manifest["excluded"]["by_class"] == {"excavator": 3, "bobcat": 3}

    assert manifest["totals"]["other_class_candidates"] == 6
    assert manifest["totals"]["selected_other_class_negatives"] == 6
    assert negatives["positives"] == 6
    assert negatives["bad_labels"] == 3
    others = [box for box in negatives["boxes"] if box["class"] == "bobcat"]
    assert len(others) == 6
    assert all(box["status"] == "good" for box in others)
    assert all(box["status"] != "unjudged" for box in negatives["boxes"])
