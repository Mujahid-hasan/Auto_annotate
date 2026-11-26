"""Ticket #14: backbone registry and LP/FT adapters.

External behaviour only. Every check drives the benchmark CLI as a subprocess
against the committed frozen artifacts (or local copies of them) and asserts on
the JSON it publishes. No GPU, no network, no private-module imports.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
FROZEN = REPO / "tests" / "fixtures" / "model_comparison" / "frozen"
DATASET = REPO / "tests" / "fixtures" / "model_comparison" / "dataset"
CLI = REPO / "scripts" / "model_comparison" / "run_benchmark.py"


def run_cli(tmp_path, *extra, cls="excavator", frozen=FROZEN, out=None):
    out = out or tmp_path / "reports" / "model_comparison"
    proc = subprocess.run(
        [sys.executable, str(CLI),
         "--class", cls,
         "--frozen-dir", str(frozen),
         "--out-dir", str(out),
         "--dry-run", *extra],
        capture_output=True, text=True, cwd=REPO,
    )
    return proc, Path(out) / cls


def run_ok(tmp_path, *extra, **kwargs):
    proc, class_dir = run_cli(tmp_path, *extra, **kwargs)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return class_dir, proc


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, data):
    Path(path).write_text(
        json.dumps(data, sort_keys=True, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8", newline="\n",
    )


def test_roughly_forty_backbones_are_addressable_across_three_libraries(tmp_path):
    class_dir, _ = run_ok(tmp_path)
    rows = read_json(class_dir / "results.json")["rows"]
    primary = [row for row in rows if row["table"] == "primary"]
    models = {row["model"] for row in primary}
    assert len(models) >= 40, models
    assert {row["provenance"]["library"] for row in rows} == {
        "torchvision", "timm", "huggingface",
    }
    assert {row["metrics"]["adaptation"] for row in rows} <= {"LP", "FT", "PEFT"}
    assert all(row["provenance"]["entrypoint"] for row in rows)
    for expected in ("resnet18", "resnet50", "convnextv2_tiny",
                     "efficientnetv2_s", "swin_t", "dinov2_vitb",
                     "dinov3_vitb", "siglip2_b16"):
        assert expected in models, expected


def test_baseline_is_resnet18_and_resnet50_is_an_ordinary_candidate(tmp_path):
    class_dir, _ = run_ok(tmp_path)
    results = read_json(class_dir / "results.json")
    assert results["baseline"] == {"model": "resnet18", "label": "current baseline"}
    primary = [row for row in results["rows"] if row["table"] == "primary"]
    baseline = {row["label"] for row in primary if row["model"] == "resnet18"}
    candidate = {row["label"] for row in primary if row["model"] == "resnet50"}
    assert baseline == {"current baseline: ResNet-18"}
    assert candidate == {"candidate"}


def test_frozen_features_computed_once_and_reused_by_every_lp_head(tmp_path):
    class_dir, _ = run_ok(tmp_path)
    results = read_json(class_dir / "results.json")
    cache = results["feature_cache"]
    lp_rows = [row for row in results["rows"] if row["metrics"]["adaptation"] == "LP"]
    lp_models = {row["model"] for row in lp_rows}
    assert set(cache) == lp_models
    for model, entry in cache.items():
        assert entry["computed_once"] is True, model
        assert entry["features_sha256"]
        reused = [row for row in lp_rows if row["model"] == model]
        assert len(entry["reused_by"]) == len(reused), model
        assert {row["provenance"]["features_sha256"] for row in reused} == {
            entry["features_sha256"],
        }, model
        assert all(ref.startswith(("primary|", "secondary|")) for ref in entry["reused_by"])


def test_default_head_is_one_linear_layer_and_tuned_head_is_configurable(tmp_path):
    class_dir, _ = run_ok(tmp_path)
    results = read_json(class_dir / "results.json")
    assert results["head_policy"]["default_layers"] == 1
    assert results["head_policy"]["type"] == "linear"
    primary_heads = {json.dumps(row["metrics"]["config_snapshot"]["head"], sort_keys=True)
                     for row in results["rows"] if row["table"] == "primary"}
    assert primary_heads == {'{"layers": 1, "type": "linear"}'}
    secondary_heads = {row["metrics"]["config_snapshot"]["head"]["layers"]
                       for row in results["rows"] if row["table"] == "secondary"}
    assert 2 in secondary_heads


def test_shortlist_is_configurable_and_unknown_models_fail_closed(tmp_path):
    shortlist = tmp_path / "shortlist.json"
    write_json(shortlist, {"models": ["resnet50", "convnextv2_tiny"]})
    class_dir, _ = run_ok(tmp_path, "--shortlist", str(shortlist))
    results = read_json(class_dir / "results.json")
    assert results["shortlist"] == ["resnet18", "resnet50", "convnextv2_tiny"]
    secondary_models = {row["model"] for row in results["rows"]
                        if row["table"] == "secondary"}
    assert secondary_models == {"resnet18", "resnet50", "convnextv2_tiny"}

    bad = tmp_path / "bad_shortlist.json"
    write_json(bad, {"models": ["not_a_backbone"]})
    proc, failed_dir = run_cli(tmp_path, "--shortlist", str(bad), out=tmp_path / "bad")
    assert proc.returncode != 0
    assert "error" in proc.stderr.lower()
    assert not (failed_dir / "results.json").exists()
    assert read_json(failed_dir / "progress.json")["status"] == "failed"


def test_class_and_dataset_root_are_arguments_and_labels_come_from_data(tmp_path):
    dataset_copy = tmp_path / "dataset_copy"
    shutil.copytree(DATASET, dataset_copy)
    rename = {"good": "positive", "bad": "negative", "unjudged": "unknown"}
    for path in dataset_copy.rglob("annotations.json"):
        payload = read_json(path)
        for entry in payload:
            for box in entry["boxes"]:
                box["status"] = rename[box["status"]]
        # Put the negative verdict first: role discovery must not depend on order.
        if path.parent.name == "excavator":
            for entry in payload:
                entry["boxes"].reverse()
        write_json(path, payload)

    frozen_copy = tmp_path / "renamed_frozen"
    shutil.copytree(FROZEN, frozen_copy)
    neg_path = frozen_copy / "negative_set.json"
    negatives = read_json(neg_path)
    for box in negatives["boxes"]:
        box["status"] = rename[box["status"]]
    write_json(neg_path, negatives)

    class_dir, _ = run_ok(tmp_path, "--frozen-dir", str(frozen_copy),
                          "--dataset-root", str(dataset_copy))
    results = read_json(class_dir / "results.json")
    assert results["labels"] == {
        "positive": "positive", "negative": "negative", "excluded": "unknown",
    }
    assert dataset_copy.name in results["dataset_root"]
    assert results["class"] == "excavator"

    # A different class is driven entirely by the argument, using its own frozen
    # artifacts built by the ticket #12 CLI (still a subprocess, no GPU).
    builder = REPO / "scripts" / "model_comparison" / "build_dataset.py"
    bobcat_frozen = tmp_path / "bobcat_frozen"
    built = subprocess.run(
        [sys.executable, str(builder), "--class", "bobcat",
         "--dataset-root", str(DATASET), "--out-dir", str(bobcat_frozen)],
        capture_output=True, text=True, cwd=REPO,
    )
    assert built.returncode == 0, built.stdout + built.stderr
    bobcat_dir, _ = run_ok(tmp_path, cls="bobcat", frozen=bobcat_frozen,
                           out=tmp_path / "bobcat_reports")
    bobcat_results = read_json(bobcat_dir / "results.json")
    assert bobcat_results["class"] == "bobcat"
    assert bobcat_results["split_id"] == read_json(
        bobcat_frozen / "split_manifest.json")["split_id"]


def test_checkpoint_hash_and_library_versions_are_recorded_per_row(tmp_path):
    class_dir, _ = run_ok(tmp_path)
    for row in read_json(class_dir / "results.json")["rows"]:
        provenance = row["provenance"]
        assert len(provenance["checkpoint_sha256"]) == 64, row["model"]
        assert provenance["checkpoint"]
        assert provenance["entrypoint"]
        assert provenance["library"] in {"torchvision", "timm", "huggingface"}
        versions = provenance["library_versions"]
        assert versions["python"] and versions["python"] != "not installed"
        assert versions["torch"] and versions["torch"] != "not installed"
        assert "transformers" in versions


def test_execution_mode_is_declared_and_real_backend_fails_closed(tmp_path):
    class_dir, proc = run_ok(tmp_path)
    results = read_json(class_dir / "results.json")
    assert results["execution_mode"] == "stub (dry-run)"
    assert {"torchvision", "timm", "huggingface"} <= set(results["backends"])
    assert "no gpu" in proc.stdout.lower()

    # Without --dry-run the real backend must be gated on an explicit local
    # checkpoint root; nothing is downloaded or launched when that is absent.
    proc = subprocess.run(
        [sys.executable, str(CLI), "--class", "excavator",
         "--frozen-dir", str(FROZEN), "--out-dir", str(tmp_path / "real"),
         "--backend", "real"],
        capture_output=True, text=True, cwd=REPO,
    )
    assert proc.returncode != 0
    assert "checkpoint" in proc.stderr.lower()
