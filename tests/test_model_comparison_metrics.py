"""Ticket #15: full metric set, validation-fitted decisions and two result tables.

External behaviour only: the benchmark CLI is exercised as a subprocess against
the committed frozen artifacts. No GPU, no network, no private-function imports.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
FROZEN = REPO / "tests" / "fixtures" / "model_comparison" / "frozen"
CLI = REPO / "scripts" / "model_comparison" / "run_benchmark.py"
SEEDS = (1337, 1338, 1339)

NUMERIC_COLUMNS = (
    "AP_PR_AUC", "AP", "ROC_AUC", "precision", "recall", "specificity",
    "F1", "balanced_accuracy", "MCC", "Brier", "ECE",
    "latency_p50_ms", "latency_p90_ms", "latency_p99_ms", "throughput_img_s",
    "peak_VRAM_alloc_MiB", "peak_VRAM_reserved_MiB", "AP_delta_vs_baseline",
)


def run_cli(tmp_path, *extra, frozen=FROZEN, out=None):
    out = out or tmp_path / "reports" / "model_comparison"
    proc = subprocess.run(
        [sys.executable, str(CLI),
         "--class", "excavator",
         "--frozen-dir", str(frozen),
         "--out-dir", str(out),
         "--dry-run", *extra],
        capture_output=True, text=True, cwd=REPO,
    )
    return proc, Path(out) / "excavator"


def run_ok(tmp_path, *extra, **kwargs):
    proc, class_dir = run_cli(tmp_path, *extra, **kwargs)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return class_dir


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, data):
    Path(path).write_text(
        json.dumps(data, sort_keys=True, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8", newline="\n",
    )


def test_primary_and_secondary_are_separately_labelled_tables_with_aggregates(tmp_path):
    """Two labelled tables, each with mean/std aggregates; never one ranking."""
    class_dir = run_ok(tmp_path)
    results = read_json(class_dir / "results.json")
    tables = results["tables"]
    assert set(tables) == {"primary", "secondary"}

    for name in ("primary", "secondary"):
        table = tables[name]
        assert name in table["label"].lower(), table["label"]
        assert table["rows"]
        assert all(row["table"] == name for row in table["rows"])
        assert set(row["seed"] for row in table["rows"]) == set(SEEDS)
        models = {row["model"] for row in table["rows"]}
        assert set(table["aggregates"]) == models, name
        for model in models:
            model_rows = [row for row in table["rows"] if row["model"] == model]
            assert {row["seed"] for row in model_rows} == set(SEEDS)
            for column in NUMERIC_COLUMNS:
                aggregate = table["aggregates"][model][column]
                assert set(aggregate) >= {"mean", "std", "n"}, (name, model, column)
                values = [row["metrics"][column] for row in model_rows
                          if isinstance(row["metrics"][column], (int, float))]
                assert aggregate["n"] == len(values), (name, model, column)
                if not values:  # MCC is undefined on degenerate confusion matrices
                    assert aggregate["mean"] is None and aggregate["std"] is None
                    continue
                assert isinstance(aggregate["mean"], (int, float)), (name, model, column)
                assert isinstance(aggregate["std"], (int, float)), (name, model, column)
                expected = round(sum(values) / len(values), 6)
                assert aggregate["mean"] == expected, (name, model, column)

    assert tables["primary"]["selects_winner"] is True
    assert tables["secondary"]["selects_winner"] is False

    # Thresholds and early-stop epochs stay per model and per seed.
    for name in ("primary", "secondary"):
        table = tables[name]
        models = {row["model"] for row in table["rows"]}
        for field in ("threshold", "early_stop_epoch"):
            per_seed = table["per_seed"][field]
            assert set(per_seed) == models, (name, field)
            for model in models:
                assert set(per_seed[model]) == {str(seed) for seed in SEEDS}, (name, field, model)

    # No p-values or significance claims at three seeds.
    raw = (class_dir / "results.json").read_text(encoding="utf-8").lower()
    for forbidden in ("p_value", "pvalue", "p-value", "significant", "significance"):
        assert forbidden not in raw, forbidden


def _indexed_rows(class_dir):
    return {(row["model"], row["table"], row["seed"]): row
            for row in read_json(class_dir / "results.json")["rows"]}


def _frozen_copy(tmp_path, name):
    dest = tmp_path / name
    shutil.copytree(FROZEN, dest)
    return dest


def test_threshold_and_temperature_are_fitted_on_validation_only(tmp_path):
    """Validation selects the decision; changing test data cannot move it."""
    base_dir = run_ok(tmp_path, out=tmp_path / "base")
    base = _indexed_rows(base_dir)
    manifest = read_json(FROZEN / "split_manifest.json")
    negatives = read_json(FROZEN / "negative_set.json")
    expected_val_n = (manifest["splits"]["val"]["positives"]
                      + sum(box["split"] == "val" for box in negatives["boxes"]))
    for key, row in base.items():
        snapshot = row["metrics"]["config_snapshot"]
        fit = snapshot["decision_fit"]
        assert fit["source"] == "grouped validation only", key
        assert fit["groups"] == manifest["splits"]["val"]["groups"], key
        assert fit["validation_n"] == expected_val_n, key
        assert fit["test_used_for_selection"] is False, key
        assert isinstance(snapshot["temperature"], (int, float)), key
        assert snapshot["temperature"] > 0, key

    # Change test data only: scores move, but the fitted decision must not.
    test_only = _frozen_copy(tmp_path, "test_only")
    negative_path = test_only / "negative_set.json"
    changed_negatives = read_json(negative_path)
    test_boxes = [box for box in changed_negatives["boxes"] if box["split"] == "test"]
    assert test_boxes
    changed_negatives["boxes"].remove(test_boxes[0])
    write_json(negative_path, changed_negatives)
    changed = _indexed_rows(run_ok(tmp_path, frozen=test_only,
                                   out=tmp_path / "test_only_out"))
    assert set(changed) == set(base)
    assert any(base[key]["metrics"]["AP"] != changed[key]["metrics"]["AP"] for key in base)
    for key in base:
        assert changed[key]["metrics"]["threshold"] == base[key]["metrics"]["threshold"], key
        assert (changed[key]["metrics"]["config_snapshot"]["temperature"]
                == base[key]["metrics"]["config_snapshot"]["temperature"]), key

    # Change validation data only: the recorded fit must follow it.
    val_only = _frozen_copy(tmp_path, "val_only")
    manifest_path = val_only / "split_manifest.json"
    changed_manifest = read_json(manifest_path)
    changed_manifest["splits"]["val"]["positives"] += 2
    write_json(manifest_path, changed_manifest)
    val_rows = _indexed_rows(run_ok(tmp_path, frozen=val_only,
                                    out=tmp_path / "val_only_out"))
    for key in base:
        assert (val_rows[key]["metrics"]["config_snapshot"]["decision_fit"]["validation_n"]
                == expected_val_n + 2), key


def test_ap_estimator_is_pinned_step_ap_with_honest_disclosure(tmp_path):
    """One pinned step-AP estimator, no trapezoid mixing, prevalence printed."""
    class_dir = run_ok(tmp_path)
    results = read_json(class_dir / "results.json")
    estimators = results["metric_estimators"]
    ap = estimators["AP"]
    assert ap == estimators["AP_PR_AUC"]
    assert ap["name"] == "pinned step-AP v1"
    assert ap["sklearn_equivalent"] == "average_precision_score"
    assert ap["sklearn_version"] == results["library_versions"]["sklearn"]
    assert ap["active"] is True
    disclosure = ap["disclosure"].lower()
    assert "pinned" in disclosure and "step-ap" in disclosure
    assert estimators["trapezoidal_AUPRC"]["used"] is False

    prevalence = results["test_prevalence"]
    assert prevalence > 0
    assert all(row["metrics"]["pos_prevalence"] == prevalence for row in results["rows"])


def test_paired_deltas_use_resnet18_baseline_per_seed_and_aggregate(tmp_path):
    """Every row's delta is against the deployed baseline, never another row."""
    class_dir = run_ok(tmp_path)
    results = read_json(class_dir / "results.json")
    rows = results["rows"]
    baseline_ap = {
        row["seed"]: row["metrics"]["AP"]
        for row in rows
        if row["table"] == "primary" and row["model"] == "resnet18"
    }
    assert set(baseline_ap) == set(SEEDS)
    for row in rows:
        expected = round(row["metrics"]["AP"] - baseline_ap[row["seed"]], 6)
        assert row["metrics"]["AP_delta_vs_baseline"] == expected, row["model"]
    for name in ("primary", "secondary"):
        table = results["tables"][name]
        for model in {row["model"] for row in table["rows"]}:
            aggregate = table["aggregates"][model]["AP_delta_vs_baseline"]
            assert {"mean", "std"} <= set(aggregate), (name, model)


def test_failed_rerun_invalidates_stale_results(tmp_path):
    """A complete -> failure transition leaves no contradictory terminal artifact."""
    out = tmp_path / "same_out"
    class_dir = run_ok(tmp_path, out=out)
    assert (class_dir / "results.json").is_file()

    proc, failed_dir = run_cli(tmp_path, frozen=tmp_path / "missing_frozen", out=out)
    assert proc.returncode != 0
    assert read_json(failed_dir / "progress.json")["status"] == "failed"
    assert not (failed_dir / "results.json").exists()
    assert not list(failed_dir.glob(".*.tmp"))


def test_cli_prints_prevalence_beside_ap(tmp_path):
    """The chance level is visible on stdout, not only inside results.json."""
    proc, class_dir = run_cli(tmp_path)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    prevalence = read_json(class_dir / "results.json")["test_prevalence"]
    assert f"prevalence={prevalence:.6f}" in proc.stdout


def test_source_hash_tracks_stored_bytes_not_parsed_values(tmp_path):
    """Reformatting a frozen artifact changes its provenance hash."""
    reformatted = _frozen_copy(tmp_path, "reformatted")
    negative_path = reformatted / "negative_set.json"
    original = negative_path.read_bytes()
    write_json(negative_path, json.loads(original))  # same values, new whitespace
    new_bytes = negative_path.read_bytes()
    assert new_bytes != original

    class_dir = run_ok(tmp_path, frozen=reformatted, out=tmp_path / "reformatted_out")
    hashes = {row["provenance"]["source_sha256"]
              for row in read_json(class_dir / "results.json")["rows"]}
    assert len(hashes) == 1
    expected = hashlib.sha256(
        (reformatted / "split_manifest.json").read_bytes() + new_bytes).hexdigest()
    assert hashes.pop() == expected
