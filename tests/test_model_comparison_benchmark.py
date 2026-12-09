"""Ticket #13: benchmark CLI seam and results/progress contracts.

External behaviour only — the CLI is exercised as a subprocess against the
committed frozen artifacts. No GPU, no network, no private-function tests.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
FROZEN = REPO / "tests" / "fixtures" / "model_comparison" / "frozen"
CLI = REPO / "scripts" / "model_comparison" / "run_benchmark.py"

# Owner-supplied feed contract (dashboard spec 4.6), verbatim.
METRIC_COLUMNS = (
    "model_id", "pretrain_source", "adaptation", "seed", "split_id",
    "pos_prevalence", "AP_PR_AUC", "AP", "ROC_AUC", "threshold",
    "precision", "recall", "specificity", "F1", "balanced_accuracy", "MCC",
    "confusion_matrix", "Brier", "ECE", "latency_p50_ms", "latency_p90_ms",
    "latency_p99_ms", "throughput_img_s", "peak_VRAM_alloc_MiB",
    "peak_VRAM_reserved_MiB", "config_snapshot", "AP_delta_vs_baseline",
)
PROGRESS_FIELDS = (
    "schema_version", "class", "status", "run_id", "updated_at", "table",
    "current_model", "adaptation", "current_seed", "seeds_completed",
    "seeds_total", "stage", "current_epoch", "epochs_total", "started_at",
    "last_update_at", "eta", "current_metrics", "checkpoint_sha256", "errors",
    "split_id", "in_flight", "label", "recipe", "harness_commit", "command",
    "baseline", "cuda_cudnn_versions", "library_versions", "n_seeds",
    "group_ids", "test_prevalence", "metric_estimators",
)


def run_benchmark(tmp_path, *extra, cls="excavator", frozen=FROZEN, out=None):
    """Run the benchmark CLI as a subprocess; return (CompletedProcess, class_dir)."""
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
    proc, class_dir = run_benchmark(tmp_path, *extra, **kwargs)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return class_dir, proc


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def test_dry_run_writes_results_and_progress_under_class_keyed_path(tmp_path):
    class_dir, proc = run_ok(tmp_path)
    assert (class_dir / "results.json").is_file()
    assert (class_dir / "progress.json").is_file()
    assert "dry-run" in proc.stdout.lower()
    assert "no remote writes" in proc.stdout.lower()
    assert "no gpu" in proc.stdout.lower()


def test_results_json_carries_the_reader_contract(tmp_path):
    class_dir, _ = run_ok(tmp_path)
    results = read_json(class_dir / "results.json")
    frozen_manifest = read_json(FROZEN / "split_manifest.json")
    assert results["schema_version"] == 1
    assert results["class"] == "excavator"
    assert results["status"] == "complete"
    assert results["generated_at"]
    assert results["split_id"] == frozen_manifest["split_id"]
    assert results["group_ids"] == frozen_manifest["splits"]["test"]["groups"]
    assert results["baseline"] == {"model": "resnet18", "label": "current baseline"}
    assert results["n_seeds"] == 3
    assert results["recipe"]["epochs"] == 8
    assert results["recipe"]["batch_size"] == 64
    assert results["test_prevalence"] > 0
    assert results["metric_estimators"]
    assert results["harness_commit"]
    assert results["command"]
    assert results["library_versions"]
    assert results["cuda_cudnn_versions"]


def test_rows_cover_both_tables_three_seeds_and_all_metric_columns(tmp_path):
    class_dir, _ = run_ok(tmp_path)
    rows = read_json(class_dir / "results.json")["rows"]
    assert rows
    assert {row["table"] for row in rows} == {"primary", "secondary"}
    assert all(row["in_flight"] is False for row in rows)
    assert all(set(row["metrics"]) == set(METRIC_COLUMNS) for row in rows)
    for table in ("primary", "secondary"):
        assert {row["seed"] for row in rows if row["table"] == table} == {1337, 1338, 1339}
    baseline = [row for row in rows if row["table"] == "primary" and row["model"] == "resnet18"]
    assert len(baseline) == 3
    assert all(row["metrics"]["AP_delta_vs_baseline"] == 0.0 for row in baseline)


def test_superseded_delta_metric_never_appears(tmp_path):
    class_dir, _ = run_ok(tmp_path)
    raw = (class_dir / "results.json").read_bytes()
    assert b"AP_delta_vs_ResNet50" not in raw
    assert b"AP_delta_vs_baseline" in raw


def test_provenance_is_recorded_per_row(tmp_path):
    class_dir, _ = run_ok(tmp_path)
    for row in read_json(class_dir / "results.json")["rows"]:
        provenance = row["provenance"]
        assert len(provenance["checkpoint_sha256"]) == 64
        assert provenance["split_id"]
        assert provenance["source_sha256"]
        assert provenance["library_versions"]


def test_chart_data_is_keyed_by_model_table_and_seed(tmp_path):
    class_dir, _ = run_ok(tmp_path)
    results = read_json(class_dir / "results.json")
    first_row = results["rows"][0]
    key = f"{first_row['model']}|{first_row['table']}|{first_row['seed']}"
    for field in ("pr_curves", "confusion_matrices", "latency", "vram"):
        assert key in results[field], field
    assert results["pr_curves"][key]
    assert {"TP", "FP", "FN", "TN"} <= set(results["confusion_matrices"][key]["pooled"])
    assert results["confusion_matrices"][key]["per_site"]
    assert {"p50_ms", "p90_ms", "p99_ms"} <= set(results["latency"][key])
    assert results["vram"][key]["status"] == "not_measured"
    assert results["vram"][key]["peak_reserved_MiB"] is None
    assert results["vram"][key]["peak_allocated_MiB"] is None


def test_ece_reliability_plot_states_its_bin_count(tmp_path):
    class_dir, _ = run_ok(tmp_path)
    results = read_json(class_dir / "results.json")
    first_row = results["rows"][0]
    key = f"{first_row['model']}|{first_row['table']}|{first_row['seed']}"
    plot = results["reliability_plots"][key]
    assert plot["bins"] == 10
    assert len(plot["points"]) == 10
    assert plot["points"][0]["range"] == [0.0, 0.1]


def test_every_row_reuses_the_same_frozen_source_hash(tmp_path):
    class_dir, _ = run_ok(tmp_path)
    hashes = {row["provenance"]["source_sha256"]
              for row in read_json(class_dir / "results.json")["rows"]}
    assert len(hashes) == 1


def test_progress_is_in_flight_labelled_and_complete(tmp_path):
    class_dir, _ = run_ok(tmp_path)
    progress = read_json(class_dir / "progress.json")
    assert all(field in progress for field in PROGRESS_FIELDS)
    assert progress["status"] == "complete"
    assert progress["in_flight"] is True
    assert progress["label"] == "in-flight - not a scored result"
    assert progress["seeds_completed"] == progress["seeds_total"] == 3
    assert progress["current_epoch"] == 8
    assert progress["table"] == "secondary"
    assert progress["stage"] in {"build_dataset", "features", "train", "evaluate", "latency"}
    assert progress["baseline"] == {"model": "resnet18", "label": "current baseline"}
    assert progress["n_seeds"] == 3
    assert progress["errors"] == []
    assert progress["current_metrics"]  # partial only, never a scored row
    assert "rows" not in progress
    assert "primary" not in progress
    assert "secondary" not in progress


def test_failed_run_writes_failed_progress_and_no_results(tmp_path):
    proc, class_dir = run_benchmark(tmp_path, frozen=tmp_path / "missing_frozen")
    assert proc.returncode != 0
    assert "error" in proc.stderr.lower()
    assert not (class_dir / "results.json").exists()
    progress = read_json(class_dir / "progress.json")
    assert progress["status"] == "failed"
    assert progress["errors"]
    assert progress["in_flight"] is True


def test_atomic_rewrites_leave_no_temp_files(tmp_path):
    class_dir, _ = run_ok(tmp_path)
    assert not list(class_dir.glob("*.tmp"))
    assert not list(class_dir.glob(".*.tmp"))
    proc, failed_dir = run_benchmark(tmp_path, frozen=tmp_path / "missing_frozen")
    assert proc.returncode != 0
    assert not list(failed_dir.glob("*.tmp"))
    assert not list(failed_dir.glob(".*.tmp"))


def test_frozen_class_mismatch_fails_closed(tmp_path):
    changed = tmp_path / "mismatched_frozen"
    shutil.copytree(FROZEN, changed)
    manifest_path = changed / "split_manifest.json"
    manifest = read_json(manifest_path)
    manifest["class"] = "bobcat"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8", newline="\n")
    proc, class_dir = run_benchmark(tmp_path, frozen=changed)
    assert proc.returncode != 0
    assert not (class_dir / "results.json").exists()
    assert read_json(class_dir / "progress.json")["status"] == "failed"


def test_scored_output_is_deterministic_across_runs(tmp_path):
    first, _ = run_ok(tmp_path, out=tmp_path / "first")
    second, _ = run_ok(tmp_path, out=tmp_path / "second")
    a = read_json(first / "results.json")
    b = read_json(second / "results.json")
    for field in ("rows", "pr_curves", "confusion_matrices", "latency", "vram", "test_prevalence"):
        assert a[field] == b[field], field


def test_load_frozen_rejects_unknown_fold(tmp_path):
    frozen = tmp_path / "frozen_with_folds"
    shutil.copytree(FROZEN, frozen)
    manifest_path = frozen / "split_manifest.json"
    manifest = read_json(manifest_path)
    manifest["folds"] = [
        {"fold": i, "train_groups": [f"train-{i}"], "val_groups": [f"val-{i}"],
         "test_groups": [f"test-{i}"]}
        for i in range(5)
    ]
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8", newline="\n")
    proc, class_dir = run_benchmark(tmp_path, "--fold", "99", frozen=frozen)
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert "unknown fold" in proc.stderr
    assert not (class_dir / "results.json").exists()


def base_groups():
    manifest = read_json(FROZEN / "split_manifest.json")
    return sorted({g for part in manifest["splits"].values() for g in part["groups"]})


def five_folds():
    groups = base_groups()
    folds = []
    for i in range(5):
        test = [groups[i]]
        val = [groups[(i + 1) % 5]]
        train = [g for g in groups if g not in test + val]
        folds.append({"fold": i, "train_groups": train,
                      "val_groups": val, "test_groups": test})
    return folds


def frozen_with_folds(tmp_path, folds, name="frozen_with_folds"):
    frozen = tmp_path / name
    shutil.copytree(FROZEN, frozen)
    manifest_path = frozen / "split_manifest.json"
    manifest = read_json(manifest_path)
    manifest["folds"] = folds
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8", newline="\n")
    return frozen


def test_fold_selection_repartitions_the_test_groups(tmp_path):
    folds = five_folds()
    frozen = frozen_with_folds(tmp_path, folds)
    class_dir, _ = run_ok(tmp_path, "--fold", "1", frozen=frozen)
    results = read_json(class_dir / "results.json")
    assert results["fold"] == 1
    assert results["group_ids"] == folds[1]["test_groups"]
    assert results["split_id"] == read_json(FROZEN / "split_manifest.json")["split_id"]


def test_fold_runs_have_distinct_identity_and_record_their_fold(tmp_path):
    frozen = frozen_with_folds(tmp_path, five_folds())
    dir0, _ = run_ok(tmp_path, "--fold", "0", frozen=frozen, out=tmp_path / "fold0")
    dir1, _ = run_ok(tmp_path, "--fold", "1", frozen=frozen, out=tmp_path / "fold1")
    first = read_json(dir0 / "results.json")
    second = read_json(dir1 / "results.json")
    assert first["fold"] == 0 and second["fold"] == 1
    assert first["split_id"] == second["split_id"]  # the base id is kept
    assert first["feature_cache"] != second["feature_cache"]  # fold-scoped identity
    assert first["rows"] != second["rows"]  # fold-scoped positive keys
    assert read_json(dir0 / "progress.json")["fold"] == 0
    assert read_json(dir1 / "progress.json")["fold"] == 1


def test_fold_without_folds_in_the_manifest_is_unknown(tmp_path):
    proc, class_dir = run_benchmark(tmp_path, "--fold", "1")
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert "unknown fold" in proc.stderr
    assert not (class_dir / "results.json").exists()


@pytest.mark.parametrize("fold", [
    {"fold": 0, "train_groups": ["x"], "val_groups": ["x"], "test_groups": ["y"]},
    {"fold": 0, "train_groups": ["x"], "val_groups": [], "test_groups": ["y"]},
])
def test_load_frozen_rejects_malformed_folds(tmp_path, fold):
    frozen = frozen_with_folds(tmp_path, [fold])
    proc, class_dir = run_benchmark(tmp_path, "--fold", "0", frozen=frozen)
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert "folds are invalid" in proc.stderr
    assert not (class_dir / "results.json").exists()


def test_load_frozen_rejects_a_fold_that_misses_a_group(tmp_path):
    groups = base_groups()
    fold = {"fold": 0, "train_groups": groups[2:-1],
            "val_groups": [groups[1]], "test_groups": [groups[0]]}
    frozen = frozen_with_folds(tmp_path, [fold])
    proc, class_dir = run_benchmark(tmp_path, "--fold", "0", frozen=frozen)
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert "does not cover" in proc.stderr
    assert not (class_dir / "results.json").exists()
