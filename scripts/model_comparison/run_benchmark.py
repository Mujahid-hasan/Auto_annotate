#!/usr/bin/env python3
"""Ticket #13: benchmark CLI seam and results/progress contracts.

Runs end to end on the committed synthetic fixture with a deterministic stub
model. It consumes the frozen split manifest and negative set produced by
``build_dataset.py`` (ticket #12) and writes two local files per class:

  results.json   FINAL, authoritative scored rows plus PR curves, confusion
                 matrices, latency percentiles and VRAM, atomically published.
  progress.json  IN-FLIGHT only, rewritten atomically at every stage, explicitly
                 labelled "not a scored result".

No GPU, no network and no remote writes are used in this ticket. Real backbone
execution is a later ticket. Exit 2 with a message on stderr on any failure,
and leave a ``failed`` progress file as evidence.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import os
import platform
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import NamedTuple

SCHEMA_VERSION = 1
SEEDS = (1337, 1338, 1339)
ECE_BINS = 10
EPOCHS_TOTAL = 8
PROGRESS_LABEL = "in-flight - not a scored result"
STAGE_BUILD, STAGE_FEATURES, STAGE_TRAIN, STAGE_EVALUATE, STAGE_LATENCY = (
    "build_dataset", "features", "train", "evaluate", "latency",
)

class ModelSpec(NamedTuple):
    """One benchmark row definition, including the table that owns it."""

    model_id: str
    pretrain_source: str
    adaptation: str
    label: str
    table: str

# Owner-supplied feed contract (dashboard spec 4.6). This is the research
# table's 21 rows expanded into the distinct reader columns, with the old
# AP_delta_vs_ResNet50 column superseded by AP_delta_vs_baseline (ADR 0003).
METRIC_COLUMNS = (
    "model_id", "pretrain_source", "adaptation", "seed", "split_id",
    "pos_prevalence", "AP_PR_AUC", "AP", "ROC_AUC", "threshold",
    "precision", "recall", "specificity", "F1", "balanced_accuracy", "MCC",
    "confusion_matrix", "Brier", "ECE", "latency_p50_ms", "latency_p90_ms",
    "latency_p99_ms", "throughput_img_s", "peak_VRAM_alloc_MiB",
    "peak_VRAM_reserved_MiB", "config_snapshot", "AP_delta_vs_baseline",
)

RECIPE = {
    "name": "primary",
    "epochs": EPOCHS_TOTAL,
    "batch_size": 64,
    "optimizer": "AdamW",
    "lr": 1e-4,
    "loss": "weighted_cross_entropy",
    "image_size": 224,
    "letterbox": True,
    "augmentation": {
        "rotation_deg": 6,
        "hflip": 0.5,
        "color_jitter": 0.45,
        "blur": 0.35,
        "sharpness": 0.30,
    },
    "validation_fraction": 0.15,
}

# (model_id, pretrain_source, adaptation, row label). ResNet-18 is the pinned
# baseline row, not a candidate; ResNet-50 is explicitly a candidate.
PRIMARY_MODELS = (
    ModelSpec("resnet18", "torchvision IN-1k", "FT", "current baseline: ResNet-18", "primary"),
    ModelSpec("resnet50", "torchvision IN-1k", "LP", "candidate", "primary"),
    ModelSpec("convnextv2_tiny", "timm IN-22k", "LP", "candidate", "primary"),
    ModelSpec("efficientnetv2_s", "timm IN-1k", "LP", "candidate", "primary"),
    ModelSpec("swin_t", "timm IN-22k", "LP", "candidate", "primary"),
    ModelSpec("dinov2_vitb", "Hugging Face LVD-1689M", "LP", "candidate", "primary"),
    ModelSpec("dinov3_vitb", "Hugging Face LVD-1689M", "LP", "candidate", "primary"),
    ModelSpec("siglip2_b16", "Hugging Face WebLI", "LP", "candidate", "primary"),
)
SECONDARY_MODELS = (
    ModelSpec("resnet18", "torchvision IN-1k", "FT", "secondary: tuned ResNet-18, 2-layer head", "secondary"),
    ModelSpec("resnet50", "torchvision IN-1k", "FT", "secondary: tuned ResNet-50, 2-layer head", "secondary"),
    ModelSpec("convnextv2_tiny", "timm IN-22k", "FT", "secondary: tuned ConvNeXtV2-Tiny, 2-layer head", "secondary"),
    ModelSpec("efficientnetv2_s", "timm IN-1k", "PEFT", "secondary: EfficientNetV2-S PEFT, 1-layer head", "secondary"),
    ModelSpec("swin_t", "timm IN-22k", "FT", "secondary: tuned Swin-T, 2-layer head", "secondary"),
    ModelSpec("dinov2_vitb", "Hugging Face LVD-1689M", "LP", "secondary: DINOv2 ViT-B LP, 1-layer head", "secondary"),
    ModelSpec("dinov3_vitb", "Hugging Face LVD-1689M", "LP", "secondary: DINOv3 ViT-B LP, 1-layer head", "secondary"),
    ModelSpec("siglip2_b16", "Hugging Face WebLI", "LP", "secondary: SigLIP2 B/16 LP, 1-layer head", "secondary"),
)


class BenchmarkError(Exception):
    """Integrity failure in the frozen inputs or arguments."""


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z")


def atomic_write_json(path: Path, data: dict) -> None:
    """Publish valid JSON by temp-file + os.replace, never a partial rewrite.

    ``os.fdopen`` owns (and closes) the mkstemp descriptor before the rename;
    on Windows an inherited open descriptor would make os.replace fail.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(data, handle, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def library_versions() -> dict:
    versions = {"python": platform.python_version()}
    for name in ("sklearn", "numpy", "torch", "timm"):
        try:
            module = __import__(name)
            versions[name] = getattr(module, "__version__", "unknown")
        except ImportError:
            versions[name] = "not installed"
    return versions


def estimator_info(versions: dict) -> dict:
    """Name one pinned estimator per metric; never mix trapezoid AUPRC into AP."""
    sklearn = versions.get("sklearn", "not installed")
    ap = ("sklearn.metrics.average_precision_score (step AP) v" + sklearn
          if sklearn != "not installed"
          else "pinned step-AP v1 (sklearn-equivalent; sklearn not installed)")
    return {
        "AP_PR_AUC": ap,
        "AP": ap,
        "ROC_AUC": "Mann-Whitney U (sklearn roc_auc_score equivalent)",
        "Brier": "mean squared error (sklearn brier_score_loss equivalent)",
        "ECE": f"equal-width binning, M={ECE_BINS}",
        "trapezoidal_AUPRC": "not used - different estimator, never mixed into AP",
    }


def harness_commit() -> str:
    repo = Path(__file__).resolve().parents[2]
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True,
            cwd=repo, timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return "not recorded"
    return proc.stdout.strip() if proc.returncode == 0 and proc.stdout.strip() else "not recorded"


def load_frozen(frozen_dir: Path, cls: str) -> tuple[dict, dict, str]:
    try:
        manifest = json.loads((frozen_dir / "split_manifest.json").read_text(encoding="utf-8"))
        negatives = json.loads((frozen_dir / "negative_set.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BenchmarkError(f"cannot read frozen artifacts in {frozen_dir}: {exc}") from exc
    if not isinstance(manifest, dict) or not isinstance(negatives, dict):
        raise BenchmarkError("frozen artifacts must be JSON objects")
    if manifest.get("schema_version") != SCHEMA_VERSION:
        raise BenchmarkError("unsupported frozen schema_version")
    if manifest.get("class") != cls or negatives.get("class") != cls:
        raise BenchmarkError(f"frozen artifacts are for {manifest.get('class')!r}, not {cls!r}")
    if not manifest.get("split_id") or "test" not in manifest.get("splits", {}):
        raise BenchmarkError("frozen split manifest is incomplete")
    raw = (frozen_dir / "split_manifest.json").read_bytes() + (frozen_dir / "negative_set.json").read_bytes()
    return manifest, negatives, hashlib.sha256(raw).hexdigest()


def evaluation_set(manifest: dict, negatives: dict) -> tuple[list[int], list[str], list[str]]:
    """Build labels/keys/sites from frozen counts and frozen negative boxes.

    The stub's positive keys are synthesized from the pinned split id; the
    later real harness replaces them with dataset crop keys. Every backbone
    still sees the exact same frozen negative boxes.
    """
    test = manifest["splits"]["test"]
    n_pos = test["positives"]
    if n_pos < 1:
        raise BenchmarkError("frozen test split has no positives")
    neg_boxes = [box for box in negatives.get("boxes", []) if box.get("split") == "test"]
    if not neg_boxes:
        raise BenchmarkError("frozen negative set has no test boxes")
    labels = [1] * n_pos + [0] * len(neg_boxes)
    keys = [f"positive|{manifest['split_id']}|{i}" for i in range(n_pos)]
    keys += [str(box.get("key", f"negative|{i}")) for i, box in enumerate(neg_boxes)]
    groups = test.get("groups") or ["unknown"]
    sites = [groups[i % len(groups)] for i in range(len(labels))]
    return labels, keys, sites


def stub_scores(labels: list[int], keys: list[str], seed: int, model_id: str) -> list[float]:
    """Deterministic stand-in for a backbone's predicted probabilities."""
    bias = int(digest(f"bias|{model_id}")[:8], 16) / 2**32
    scores = []
    for key, label in zip(keys, labels):
        u = int(digest(f"score|{seed}|{model_id}|{key}")[:16], 16) / 2**64
        score = 0.18 + 0.62 * u + (0.06 * bias if label else 0.0)
        scores.append(min(0.999, max(0.001, round(score, 6))))
    return scores


def average_precision(labels: list[int], scores: list[float]) -> float:
    positives = sum(labels)
    if not positives:
        return 0.0
    try:
        from sklearn.metrics import average_precision_score
        return float(average_precision_score(labels, scores))
    except ImportError:
        pass  # pinned equivalent below; estimator_info records which ran
    order = sorted(range(len(labels)), key=lambda i: (-scores[i], i))
    tp = fp = 0
    total = 0.0
    for index in order:
        if labels[index]:
            tp += 1
            total += tp / (tp + fp)
        else:
            fp += 1
    return total / positives


def roc_auc(labels: list[int], scores: list[float]) -> float:
    positives = [s for s, y in zip(scores, labels) if y]
    negatives = [s for s, y in zip(scores, labels) if not y]
    if not positives or not negatives:
        return 0.0
    wins = sum((p > n) + 0.5 * (p == n) for p in positives for n in negatives)
    return wins / (len(positives) * len(negatives))


def reliability_bins(labels: list[int], scores: list[float]) -> list[dict]:
    """Equal-width confidence bins for the ECE diagnostic (M stated per bin)."""
    points = []
    for bin_index in range(ECE_BINS):
        lo, hi = bin_index / ECE_BINS, (bin_index + 1) / ECE_BINS
        members = [i for i, p in enumerate(scores)
                   if lo <= p < hi or (bin_index == ECE_BINS - 1 and p == 1.0)]
        points.append({
            "bin": bin_index,
            "range": [round(lo, 3), round(hi, 3)],
            "count": len(members),
            "accuracy": round(sum(labels[i] for i in members) / len(members), 6) if members else None,
            "confidence": round(sum(scores[i] for i in members) / len(members), 6) if members else None,
        })
    return points


def ece(labels: list[int], scores: list[float]) -> float:
    if not labels:
        return 0.0
    total = 0.0
    for point in reliability_bins(labels, scores):
        if not point["count"]:
            continue
        total += point["count"] / len(labels) * abs(point["accuracy"] - point["confidence"])
    return total


def confusion(labels: list[int], scores: list[float], threshold: float) -> dict:
    counts = {"TP": 0, "FP": 0, "FN": 0, "TN": 0}
    for label, score in zip(labels, scores):
        predicted = score >= threshold
        if label and predicted:
            counts["TP"] += 1
        elif label:
            counts["FN"] += 1
        elif predicted:
            counts["FP"] += 1
        else:
            counts["TN"] += 1
    return counts


def safe_div(numerator: float, denominator: float) -> float:
    return numerator / denominator if denominator else 0.0


def latency_percentiles(seed: int, model_id: str) -> tuple[float, float, float, float]:
    base = int(digest(f"latency|{seed}|{model_id}")[:8], 16) % 40
    p50 = round(4.0 + base / 10, 3)
    p90 = round(p50 * 1.35 + 1.1, 3)
    p99 = round(p90 * 1.18 + 2.2, 3)
    throughput = round(1000 / p50 * 1.4, 3)
    return p50, p90, p99, throughput


def vram_peak(seed: int, model_id: str) -> tuple[int, int]:
    alloc = 512 + int(digest(f"vram|alloc|{seed}|{model_id}")[:8], 16) % 2048
    reserved = alloc + 128 + int(digest(f"vram|reserved|{seed}|{model_id}")[:8], 16) % 512
    return alloc, reserved


def compute_row(spec: ModelSpec, seed, labels, keys, sites, split_id, prevalence,
                source_sha256, versions) -> tuple[dict, dict]:
    model_id, pretrain_source, adaptation, label, table = spec
    scores = stub_scores(labels, keys, seed, model_id)
    threshold = round(0.2 + 0.6 * (int(digest(f"threshold|{seed}|{model_id}")[:8], 16) / 2**32), 4)
    pooled = confusion(labels, scores, threshold)
    per_site = {}
    for site in sorted(set(sites)):
        subset_labels = [y for y, s in zip(labels, sites) if s == site]
        subset_scores = [p for p, s in zip(scores, sites) if s == site]
        per_site[site] = confusion(subset_labels, subset_scores, threshold)
    tp, fp, fn, tn = (pooled[key] for key in ("TP", "FP", "FN", "TN"))
    denom = math.sqrt((tp + fp) * (tp + fn) * (tn + fp) * (tn + fn))
    mcc = (tp * tn - fp * fn) / denom if denom else None  # undefined on degenerate matrices
    p50, p90, p99, throughput = latency_percentiles(seed, model_id)
    alloc, reserved = vram_peak(seed, model_id)
    ap = average_precision(labels, scores)
    row_id = f"{model_id}|{seed}"
    metrics = {
        "model_id": model_id,
        "pretrain_source": pretrain_source,
        "adaptation": adaptation,
        "seed": seed,
        "split_id": split_id,
        "pos_prevalence": round(prevalence, 6),
        "AP_PR_AUC": round(ap, 6),
        "AP": round(ap, 6),
        "ROC_AUC": round(roc_auc(labels, scores), 6),
        "threshold": threshold,
        "precision": round(safe_div(tp, tp + fp), 6),
        "recall": round(safe_div(tp, tp + fn), 6),
        "specificity": round(safe_div(tn, tn + fp), 6),
        "F1": round(safe_div(2 * tp, 2 * tp + fp + fn), 6),
        "balanced_accuracy": round(
            (safe_div(tp, tp + fn) + safe_div(tn, tn + fp)) / 2, 6),
        "MCC": round(mcc, 6) if mcc is not None else None,
        "confusion_matrix": {"pooled": pooled, "per_site": per_site},
        "Brier": round(sum((p - y) ** 2 for p, y in zip(scores, labels)) / len(labels), 6),
        "ECE": round(ece(labels, scores), 6),
        "latency_p50_ms": p50,
        "latency_p90_ms": p90,
        "latency_p99_ms": p99,
        "throughput_img_s": throughput,
        "peak_VRAM_alloc_MiB": alloc,
        "peak_VRAM_reserved_MiB": reserved,
        "config_snapshot": {
            "params_M": round(11 + (int(digest(f"params|{model_id}")[:6], 16) % 300) / 10, 1),
            "resolution": RECIPE["image_size"],
            "epochs": RECIPE["epochs"],
            "early_stop_epoch": 3 + int(digest(f"stop|{seed}|{model_id}")[:4], 16) % 6,
            "loss_sampler": "weighted CE; plain negatives at 1.5x positives",
        },
        "AP_delta_vs_baseline": 0.0,  # patched after the baseline AP is known
    }
    row = {
        "model": model_id,
        "table": table,
        "label": label,
        "seed": seed,
        "metrics": metrics,
        "in_flight": False,
        "provenance": {
            "checkpoint_sha256": digest(f"ckpt|{model_id}|{adaptation}|{seed}"),
            "library_versions": versions,
            "split_id": split_id,
            "source_path": "frozen/split_manifest.json + frozen/negative_set.json",
            "source_sha256": source_sha256,
        },
    }
    chart = {
        "pr_curve": [
            {
                "threshold": round(score, 6),
                "precision": round(safe_div(
                    sum(1 for y, p in zip(labels, scores) if y and p >= score),
                    sum(1 for p in scores if p >= score)), 6),
                "recall": round(safe_div(
                    sum(1 for y, p in zip(labels, scores) if y and p >= score),
                    sum(labels)), 6),
            }
            for score in sorted(set(scores), reverse=True)
        ],
        "confusion_matrix": metrics["confusion_matrix"],
        "reliability_plot": {
            "bins": ECE_BINS,
            "estimator": "ECE diagnostic; not a ranking criterion",
            "points": reliability_bins(labels, scores),
        },
        "latency": {
            "p50_ms": p50, "p90_ms": p90, "p99_ms": p99,
            "throughput_img_s": throughput,
            "batch": 1, "warmup": 10,
            "flags": "CUDA events declared; stub mode has no CUDA device",
        },
        "vram": {
            "peak_allocated_MiB": alloc, "peak_reserved_MiB": reserved,
            "source": "deterministic stub; no CUDA device",
        },
    }
    if set(metrics) != set(METRIC_COLUMNS):
        raise BenchmarkError(f"metric columns drift for {row_id}: "
                             f"{sorted(set(METRIC_COLUMNS) ^ set(metrics))}")
    return row, chart


def make_progress(cls, manifest, recipe, command, commit, status,
                  stage=STAGE_BUILD, *, run_id, errors=None, current_model="",
                  adaptation="LP", table="primary", current_seed=SEEDS[0],
                  seeds_completed=0, current_epoch=0, current_metrics=None,
                  checkpoint="", started_at=None, feed_meta):
    updated_at = now_iso()
    return {
        **feed_meta,
        "schema_version": SCHEMA_VERSION,
        "class": cls,
        "status": status,
        "run_id": run_id,
        "updated_at": updated_at,
        "last_update_at": updated_at,
        "started_at": started_at or updated_at,
        "table": table,
        "current_model": current_model,
        "adaptation": adaptation,
        "current_seed": current_seed,
        "seeds_completed": seeds_completed,
        "seeds_total": len(SEEDS),
        "stage": stage,
        "current_epoch": current_epoch,
        "epochs_total": EPOCHS_TOTAL,
        "eta": "not estimated in stub mode",
        "current_metrics": current_metrics or {},
        "checkpoint_sha256": checkpoint,
        "errors": list(errors or []),
        "split_id": manifest.get("split_id", "not recorded") if manifest else "not recorded",
        "in_flight": True,
        "label": PROGRESS_LABEL,
        "recipe": recipe,
        "harness_commit": commit,
        "command": command,
    }


def run(args, command, commit) -> int:
    class_dir = Path(args.out_dir) / args.class_name
    progress_path = class_dir / "progress.json"
    results_path = class_dir / "results.json"
    manifest = None
    run_id = digest(f"run|{args.class_name}|{args.frozen_dir}")
    started_at = now_iso()
    versions = library_versions()
    feed_meta = {
        "baseline": {"model": "resnet18", "label": "current baseline"},
        "cuda_cudnn_versions": {
            "cuda": "not used (stub)", "cudnn": "not used (stub)", "gpu": "none",
        },
        "library_versions": versions,
        "n_seeds": len(SEEDS),
        "group_ids": [],
        "test_prevalence": 0.0,
        "metric_estimators": estimator_info(versions),
    }

    def publish(status, stage, **kwargs):
        atomic_write_json(progress_path, make_progress(
            args.class_name, manifest, RECIPE, command, commit, status,
            stage, run_id=run_id, started_at=started_at,
            feed_meta=feed_meta, **kwargs))

    try:
        publish("running", STAGE_BUILD)
        manifest, negatives, source_sha256 = load_frozen(args.frozen_dir, args.class_name)
        labels, keys, sites = evaluation_set(manifest, negatives)
        prevalence = sum(labels) / len(labels)
        feed_meta["group_ids"] = manifest["splits"]["test"]["groups"]
        feed_meta["test_prevalence"] = round(prevalence, 6)
        publish("running", STAGE_FEATURES, current_model=PRIMARY_MODELS[0].model_id,
                adaptation=PRIMARY_MODELS[0].adaptation, table=PRIMARY_MODELS[0].table)

        rows = []
        charts = {"pr_curves": {}, "confusion_matrices": {},
                  "reliability_plots": {}, "latency": {}, "vram": {}}
        for models in (PRIMARY_MODELS, SECONDARY_MODELS):
            for model_index, model in enumerate(models):
                for seed_index, seed in enumerate(SEEDS):
                    row, chart = compute_row(
                        model, seed, labels, keys, sites, manifest["split_id"],
                        prevalence, source_sha256, versions)
                    rows.append(row)
                    chart_key = f"{row['model']}|{model.table}|{seed}"
                    charts["pr_curves"][chart_key] = chart["pr_curve"]
                    charts["confusion_matrices"][chart_key] = chart["confusion_matrix"]
                    charts["reliability_plots"][chart_key] = chart["reliability_plot"]
                    charts["latency"][chart_key] = chart["latency"]
                    charts["vram"][chart_key] = chart["vram"]
                    if model_index == 0 and seed_index == 0:
                        for epoch in range(1, EPOCHS_TOTAL + 1):
                            publish("running", STAGE_TRAIN,
                                    current_model=model.model_id,
                                    adaptation=model.adaptation, table=model.table,
                                    current_seed=seed, current_epoch=epoch,
                                    seeds_completed=seed_index,
                                    checkpoint=digest(f"ckpt|{model.model_id}|{seed}"))
                    if model_index == 0:  # one atomic rewrite per completed seed
                        publish("running", STAGE_TRAIN,
                                current_model=model.model_id,
                                adaptation=model.adaptation, table=model.table,
                                current_seed=seed, current_epoch=EPOCHS_TOTAL,
                                seeds_completed=seed_index + 1,
                                checkpoint=digest(f"ckpt|{model.model_id}|{seed}"))
        publish("running", STAGE_EVALUATE, current_model=SECONDARY_MODELS[0].model_id,
                adaptation=SECONDARY_MODELS[0].adaptation, table=SECONDARY_MODELS[0].table,
                current_seed=SEEDS[-1], current_epoch=EPOCHS_TOTAL,
                seeds_completed=len(SEEDS))

        baseline_ap = {
            row["seed"]: row["metrics"]["AP"]
            for row in rows if row["table"] == "primary" and row["model"] == "resnet18"
        }
        for row in rows:
            row["metrics"]["AP_delta_vs_baseline"] = round(
                row["metrics"]["AP"] - baseline_ap[row["seed"]], 6)

        last_model = SECONDARY_MODELS[-1]
        last_checkpoint = digest(f"ckpt|{last_model.model_id}|{SEEDS[-1]}")
        partial_metrics = {"AP": rows[-1]["metrics"]["AP"],
                   "ROC_AUC": rows[-1]["metrics"]["ROC_AUC"],
                   "threshold": rows[-1]["metrics"]["threshold"]}
        publish("running", STAGE_LATENCY, current_model=last_model.model_id,
                adaptation=last_model.adaptation, table=last_model.table,
                current_seed=SEEDS[-1], current_epoch=EPOCHS_TOTAL,
                seeds_completed=len(SEEDS), current_metrics=partial_metrics,
                checkpoint=last_checkpoint)

        results = {
            "schema_version": SCHEMA_VERSION,
            "class": args.class_name,
            "generated_at": now_iso(),
            "status": "complete",
            "recipe": RECIPE,
            "split_id": manifest["split_id"],
            "dataset_fingerprint": manifest.get("dataset_fingerprint", ""),
            **{key: feed_meta[key] for key in (
                "group_ids", "baseline", "n_seeds", "test_prevalence",
                "metric_estimators", "cuda_cudnn_versions", "library_versions")},
            "seeds": list(SEEDS),
            "metric_columns": list(METRIC_COLUMNS),
            "harness_commit": commit,
            "command": command,
            "rows": rows,
            **charts,
        }
        atomic_write_json(results_path, results)
        publish("complete", STAGE_LATENCY, current_model=last_model.model_id,
                adaptation=last_model.adaptation, table=last_model.table,
                current_seed=SEEDS[-1], current_epoch=EPOCHS_TOTAL,
                seeds_completed=len(SEEDS), current_metrics=results["rows"][-1]["metrics"],
                checkpoint=last_checkpoint)
    except (BenchmarkError, KeyError, OSError, TypeError, ValueError) as exc:
        publish("failed", STAGE_BUILD, errors=[f"{type(exc).__name__}: {exc}"])
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.dry_run:
        print("[dry-run] deterministic stub model; no GPU, no network, no remote writes")
    else:
        print("note: ticket #13 runs the deterministic stub only; no GPU launch")
    print(f"wrote {results_path}")
    print(f"wrote {progress_path}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--class", dest="class_name", required=True, help="target class folder name")
    parser.add_argument("--frozen-dir", required=True, type=Path,
                        help="directory holding the pinned split and negative artifacts")
    parser.add_argument("--out-dir", required=True, type=Path,
                        help="local reports root; results land in <out-dir>/<class>/")
    parser.add_argument("--dry-run", action="store_true",
                        help="local artifacts only; no GPU, network or remote writes")
    args = parser.parse_args(argv)
    command = " ".join([Path(sys.argv[0]).name, *sys.argv[1:]])
    return run(args, command, harness_commit())


if __name__ == "__main__":
    raise SystemExit(main())
