#!/usr/bin/env python3
"""Ticket #14: registry-backed benchmark CLI seam and results/progress contracts.

Runs end to end on the committed synthetic fixture with deterministic stub
scoring over the real backbone registry. It consumes the frozen split manifest
and negative set produced by ``build_dataset.py`` (ticket #12) and writes two
local files per class:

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
import importlib.metadata as metadata
import importlib.util as importlib_util
import json
import math
import os
import platform
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import NamedTuple

from adapters import TUNED_HEAD_LAYERS, FeatureCache, head_config
from backbones import (
    BACKBONES, BASELINE_DISPLAY, BASELINE_LABEL, BASELINE_MODEL_ID,
    DEFAULT_HEAD_LAYERS, VERSION_MODULES, Backbone, load_shortlist,
)
from folds import FoldError, validate_folds
from metric_estimators import average_precision, estimator_info
from safe_execution import MIRAZ_PROFILE, PROFILES, scratch_in_profile

REPO = Path(__file__).resolve().parents[2]
TARGET_PROFILE = MIRAZ_PROFILE
DEFAULT_DATASET_ROOT = REPO / "tests" / "fixtures" / "model_comparison" / "dataset"
SCHEMA_VERSION = 1
SEEDS = (1337, 1338, 1339)
ECE_BINS = 10
EPOCHS_TOTAL = 8
PROGRESS_LABEL = "in-flight - not a scored result"
BACKENDS = ("stub", "real")
CHECKPOINT_HASH_SOURCE = (
    "registry architecture descriptor, not a weight file; clean random init, no checkpoint weights"
)
STAGE_BUILD, STAGE_FEATURES, STAGE_TRAIN, STAGE_EVALUATE, STAGE_LATENCY = (
    "build_dataset", "features", "train", "evaluate", "latency",
)


class RowSpec(NamedTuple):
    """One benchmark row: a registry backbone plus its table and recipe."""

    backbone: Backbone
    adaptation: str
    label: str
    table: str
    head_layers: int


class EvaluationContext(NamedTuple):
    """Immutable per-run inputs shared by every row computation."""

    labels: list[int]
    keys: list[str]
    sites: list[str]
    split_id: str
    prevalence: float
    source_sha256: str
    versions: dict
    cache: FeatureCache
    execution_mode: str
    val_labels: list[int] = ()
    val_keys: list[str] = ()
    val_groups: tuple[str, ...] = ()
    scores_map: dict | None = None  # (model_id, seed) -> {"test": [...], "val": [...]}
    scores_origin: str | None = None


def primary_specs() -> list[RowSpec]:
    """All addressable backbones under one frozen recipe; baseline is pinned."""
    specs = []
    for backbone in BACKBONES:
        if backbone.model_id == BASELINE_MODEL_ID:
            specs.append(RowSpec(backbone, "FT",
                                 f"current baseline: {BASELINE_DISPLAY}",
                                 "primary", DEFAULT_HEAD_LAYERS))
        else:
            specs.append(RowSpec(backbone, "LP", "candidate",
                                 "primary", DEFAULT_HEAD_LAYERS))
    return specs


def secondary_specs(shortlist: tuple[Backbone, ...]) -> list[RowSpec]:
    """Configurable shortlist; the tuned recipe is declared on the registry row."""
    specs = []
    for backbone in shortlist:
        adaptation = backbone.tuned_adaptation
        layers = (TUNED_HEAD_LAYERS if adaptation == "FT"
                  else backbone.default_head_layers)
        specs.append(RowSpec(
            backbone, adaptation,
            f"secondary: tuned {backbone.model_id}, {layers}-layer head",
            "secondary", layers,
        ))
    return specs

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


DIST_NAMES = {"sklearn": "scikit-learn"}
VERSION_PROBES = ("sklearn", "numpy", "torch", "torchvision", "timm", "transformers")


def library_versions() -> dict:
    """Record installed versions without importing the heavy libraries."""
    versions = {"python": platform.python_version()}
    for name in VERSION_PROBES:
        if importlib_util.find_spec(name) is None:
            versions[name] = "not installed"
            continue
        try:
            versions[name] = metadata.version(DIST_NAMES.get(name, name))
        except metadata.PackageNotFoundError:
            versions[name] = "unknown"
    return versions


def backend_availability(versions: dict) -> dict:
    """Every registry library is addressable; record whether it is installed."""
    return {library: versions.get(module, "not installed")
            for library, module in VERSION_MODULES.items()}


def display_path(path: Path) -> str:
    """Repo-relative when possible, absolute otherwise (tmp roots can be elsewhere)."""
    resolved = Path(path).resolve()
    try:
        return resolved.relative_to(REPO).as_posix()
    except ValueError:
        return str(resolved)


def discover_labels(dataset_root: Path, cls: str, negatives: dict) -> dict:
    """Read label names from data, never from a constant, without relying on order.

    The frozen negative set says which status belongs to target-class bad boxes
    (the negative role) and which to other-class good boxes (the positive role).
    Only the remaining name is the excluded role; a dataset with two judged
    labels records the third role as absent.
    """
    annotation = Path(dataset_root) / cls / "annotations.json"
    try:
        payload = json.loads(annotation.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BenchmarkError(f"cannot read {annotation}: {exc}") from exc
    statuses: list[str] = []
    for entry in payload:
        for box in entry.get("boxes", []):
            status = box.get("status")
            if isinstance(status, str) and status and status not in statuses:
                statuses.append(status)
    if not statuses:
        raise BenchmarkError(f"class {cls!r} in {dataset_root} exposes no labels")

    boxes = negatives.get("boxes", [])
    target = {box.get("status") for box in boxes
              if box.get("class") == cls and box.get("status") in statuses}
    others = {box.get("status") for box in boxes
              if box.get("class") != cls and box.get("status") in statuses}
    absent = "not present"
    positive = next(iter(others)) if len(others) == 1 else statuses[0]
    negative = next(iter(target)) if len(target) == 1 else (
        statuses[1] if len(statuses) > 1 else absent)
    remaining = [status for status in statuses if status not in (positive, negative)]
    return {
        "positive": positive,
        "negative": negative,
        "excluded": remaining[0] if len(remaining) == 1 else absent,
    }


def validate_launch_decision(path: Path | None, cls: str) -> dict:
    """Read the local gate artifact; never infer authorisation from a chat reply.

    This is a procedural control, not proof of owner identity: the decision is a
    locally supplied JSON that safe_execution.py matched against an announced
    request. The benchmark refuses to start a real backend without it.
    """
    if path is None:
        raise BenchmarkError(
            "real backend is gated on an authorised launch decision; no checkpoint "
            "root is used and no weights are downloaded")
    try:
        decision = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BenchmarkError(f"the launch decision could not be read: {exc}") from exc
    if not isinstance(decision, dict):
        raise BenchmarkError("the launch decision must be a JSON object")
    if decision.get("authorised") is not True:
        raise BenchmarkError(
            "the launch decision is not authorised; no checkpoint root is used "
            "and no launch occurred")
    if decision.get("launched") is not False:
        raise BenchmarkError("the launch decision has already launched; a replay is refused")
    if decision.get("class") != cls:
        raise BenchmarkError(
            f"the launch decision is for class {decision.get('class')!r}, not {cls!r}; refused")
    mode = decision.get("execution_mode")
    if mode != "not executed":
        raise BenchmarkError(
            f"the launch decision execution_mode is {mode!r}, not 'not executed'; "
            "a dry-run gate decision cannot authorise real execution")
    profile = decision.get("profile")
    if profile not in PROFILES:
        raise BenchmarkError(f"the launch decision profile {profile!r} is unknown; refused")
    if profile != TARGET_PROFILE:
        raise BenchmarkError(
            f"the launch decision profile {profile!r} is not the announced target "
            f"{TARGET_PROFILE!r}; refused")
    allowed_gpus = PROFILES[profile]["gpus"]
    gpus = decision.get("gpu_ids")
    if not isinstance(gpus, list) or not gpus or any(g not in allowed_gpus for g in gpus):
        raise BenchmarkError(
            f"the launch decision gpu_ids {gpus!r} are outside profile {profile!r}; refused")
    scratch = decision.get("scratch_root")
    if not scratch_in_profile(scratch, profile):
        raise BenchmarkError(
            f"the launch decision scratch_root {scratch!r} is outside the dedicated "
            f"folder {PROFILES[profile]['scratch_root']}; refused")
    for field in ("remote_contacts", "remote_commands"):
        if decision.get(field):
            raise BenchmarkError(
                f"the launch decision records {field}; a benchmark launch must not "
                "depend on remote effects; refused")

    # A locally authored JSON is not authority. It must be traceable to the
    # advance announcement and the owner go-ahead that safe_execution.py matched.
    folder = Path(path).parent

    def load_gate_artifact(name: str, label: str) -> dict:
        try:
            payload = json.loads((folder / name).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise BenchmarkError(f"the {label} artifact is missing or unreadable: {exc}") from exc
        if not isinstance(payload, dict):
            raise BenchmarkError(f"the {label} artifact must be a JSON object")
        return payload

    request = load_gate_artifact("go_ahead_request.json", "advance announcement")
    if request.get("announcement_id") != decision.get("announcement_id"):
        raise BenchmarkError(
            "the launch decision does not match the advance announcement id; refused")
    owner = load_gate_artifact("owner_go_ahead.json", "owner go-ahead")
    if owner.get("announcement_id") != decision.get("announcement_id"):
        raise BenchmarkError(
            "the owner go-ahead does not match the advance announcement id; refused")
    if owner.get("approved_by") != "owner":
        raise BenchmarkError("the go-ahead was not explicitly approved by the owner")
    if owner.get("approved_at", "") <= request.get("announced_at", ""):
        raise BenchmarkError("the go-ahead was not announced in advance; refused")
    for key in ("class", "profile", "gpu_ids", "scratch_root"):
        if request.get(key) != decision.get(key) or owner.get(key) != decision.get(key):
            raise BenchmarkError(
                f"the launch decision {key} does not match the announced plan; refused")
    if (decision.get("approved_at") != owner.get("approved_at")
            or decision.get("approved_by") != "owner"):
        raise BenchmarkError("the launch decision does not match the owner go-ahead; refused")
    return decision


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


def load_frozen(frozen_dir: Path, cls: str, fold: int = 0) -> tuple[dict, dict, str]:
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
    # A manifest without folds is a single fold: fold 0 is a no-op. With folds,
    # only the group lists are re-partitioned in memory - the frozen counts stay
    # as they are (dry-run stub; no data is re-counted here).
    folds = manifest.get("folds")
    if folds is None:
        if fold != 0:
            raise BenchmarkError("unknown fold")
    else:
        try:
            validate_folds(folds)
        except FoldError as exc:
            raise BenchmarkError(f"frozen folds are invalid: {exc}") from exc
        if fold < 0 or fold >= len(folds):
            raise BenchmarkError("unknown fold")
        base_groups = set()
        for part in ("train", "val", "test"):
            base_groups |= set(manifest["splits"].get(part, {}).get("groups", []))
        selected = folds[fold]
        covered = (set(selected["train_groups"]) | set(selected["val_groups"])
                   | set(selected["test_groups"]))
        if covered != base_groups:
            raise BenchmarkError(
                f"fold {fold} does not cover the frozen split groups")
        for part in ("train", "val", "test"):
            manifest["splits"][part]["groups"] = list(selected[f"{part}_groups"])
        # The base split_id stays the published id; fold_id scopes keys and
        # features so two fold runs cannot collide.
        manifest["fold_id"] = f"fold-{fold}"
    raw = (frozen_dir / "split_manifest.json").read_bytes() + (frozen_dir / "negative_set.json").read_bytes()
    return manifest, negatives, hashlib.sha256(raw).hexdigest()


def fold_identity(manifest: dict) -> str:
    """Scope keys and features to the selected fold; the base id when unfolded."""
    fold_id = manifest.get("fold_id")
    return f"{manifest['split_id']}:{fold_id}" if fold_id else manifest["split_id"]


def partition_set(manifest: dict, negatives: dict, split: str,
                  positive_prefix: str) -> tuple[list[int], list[str], list[str], list[str]]:
    """Build one frozen partition from its counts, groups and negative boxes.

    Both the test and validation partitions go through this one builder so the
    two cannot drift apart; that is what makes "test data selects nothing"
    a property of the data flow and not just of a metadata claim. Positive keys
    carry the fold identity, so two folds never share keys.
    """
    part = manifest["splits"][split]
    n_pos = part["positives"]
    neg_boxes = [box for box in negatives.get("boxes", []) if box.get("split") == split]
    labels = [1] * n_pos + [0] * len(neg_boxes)
    identity = fold_identity(manifest)
    keys = [f"{positive_prefix}|{identity}|{i}" for i in range(n_pos)]
    keys += [str(box.get("key", f"negative|{i}")) for i, box in enumerate(neg_boxes)]
    groups = part.get("groups") or ["unknown"]
    sites = [groups[i % len(groups)] for i in range(len(labels))]
    return labels, keys, groups, sites


def evaluation_set(manifest: dict, negatives: dict) -> tuple[list[int], list[str], list[str]]:
    """Build labels/keys/sites from frozen counts and frozen negative boxes.

    The stub's positive keys are synthesized from the pinned split id; the
    later real harness replaces them with dataset crop keys. Every backbone
    still sees the exact same frozen negative boxes.
    """
    if manifest["splits"]["test"]["positives"] < 1:
        raise BenchmarkError("frozen test split has no positives")
    if not [box for box in negatives.get("boxes", []) if box.get("split") == "test"]:
        raise BenchmarkError("frozen negative set has no test boxes")
    labels, keys, _, sites = partition_set(manifest, negatives, "test", "positive")
    return labels, keys, sites


TEMPERATURE_GRID = (0.5, 0.75, 1.0, 1.25, 1.5)


def validation_set(manifest: dict, negatives: dict) -> tuple[list[int], list[str], list[str]]:
    """The grouped validation partition; the only source of decision choices."""
    labels, keys, groups, _ = partition_set(manifest, negatives, "val", "val_positive")
    return labels, keys, groups


def _best_f1_threshold(labels: list[int], scores: list[float]) -> float:
    threshold = None
    best_f1 = -1.0
    for candidate in sorted(set(scores)):
        tp = fp = fn = 0
        for label, score in zip(labels, scores):
            if score >= candidate:
                if label:
                    tp += 1
                else:
                    fp += 1
            elif label:
                fn += 1
        denom = 2 * tp + fp + fn
        f1 = 2 * tp / denom if denom else 0.0
        if f1 > best_f1:
            best_f1, threshold = f1, candidate
    return threshold if threshold is not None else 0.5


def fit_decision(labels: list[int], scores: list[float],
                 groups: list[str]) -> tuple[float, float, dict]:
    """Fit temperature then threshold on validation only; test data never reads.

    Temperature minimises validation Brier over a declared grid; the threshold
    maximises validation F1 at that temperature. Ties break on the smaller
    grid value / lower threshold, so the fit is reproducible.
    """
    temperature = min(
        TEMPERATURE_GRID,
        key=lambda t: (sum((p ** t - y) ** 2 for p, y in zip(scores, labels)) / len(labels), t),
    )
    adjusted = [p ** temperature for p in scores]
    threshold = _best_f1_threshold(labels, adjusted)
    metadata = {
        "source": "grouped validation only",
        "groups": list(groups),
        "validation_n": len(labels),
        "test_used_for_selection": False,
        "temperature_grid": list(TEMPERATURE_GRID),
        "criterion": "temperature: minimum validation Brier; threshold: maximum validation F1",
    }
    return temperature, round(threshold, 6), metadata


def stub_scores(labels: list[int], keys: list[str], seed: int,
                identity: str, feature_vector: list[float] | None = None) -> list[float]:
    """Deterministic stand-in for a backbone's predicted probabilities.

    A linear probe passes the vector computed once by ``FeatureCache``, so
    every head and seed scores from the same frozen features. A trained path
    passes only the backbone's checkpoint identity.
    """
    bias = int(digest(f"bias|{identity}|{seed}")[:8], 16) / 2**32
    scores = []
    for index, (key, label) in enumerate(zip(keys, labels)):
        u = (feature_vector[index] if feature_vector is not None
             else int(digest(f"score|{seed}|{identity}|{key}")[:16], 16) / 2**64)
        score = 0.18 + 0.62 * u + (0.06 * bias if label else 0.0)
        scores.append(min(0.999, max(0.001, round(score, 6))))
    return scores


def roc_auc(labels: list[int], scores: list[float]) -> float:
    """Mann-Whitney AUC with averaged tie ranks, in O(n log n).

    Matches the pairwise definition (wins + half ties) without the quadratic
    cross product, which is intractable on the ~16k-row real test partition.
    """
    positives = sum(labels)
    negatives = len(labels) - positives
    if not positives or not negatives:
        return 0.0
    ordered = sorted(zip(scores, labels))
    rank_sum = 0.0
    index = 0
    total = len(ordered)
    while index < total:
        end = index + 1
        while end < total and ordered[end][0] == ordered[index][0]:
            end += 1
        average_rank = (index + 1 + end) / 2.0  # ranks index+1 .. end
        rank_sum += average_rank * sum(
            1 for _, label in ordered[index:end] if label)
        index = end
    return (rank_sum - positives * (positives + 1) / 2.0) / (positives * negatives)


def pr_curve(labels: list[int], scores: list[float]) -> list[dict]:
    """Step PR curve in O(n log n): one point per distinct score.

    Each threshold uses ``score >= threshold``. Equal scores are accumulated as
    one group, so ties keep a single step exactly as the former quadratic
    comprehension did. The real test split has ~16k rows x 40 backbones; the
    quadratic form was intractable there.
    """
    pairs = sorted(zip(scores, labels), reverse=True)
    positives = sum(labels)
    points: list[dict] = []
    tp = fp = 0
    index = 0
    total = len(pairs)
    while index < total:
        threshold = pairs[index][0]
        while index < total and pairs[index][0] == threshold:
            if pairs[index][1]:
                tp += 1
            else:
                fp += 1
            index += 1
        denom = tp + fp
        points.append({
            "threshold": round(threshold, 6),
            "precision": round(safe_div(tp, denom), 6),
            "recall": round(safe_div(tp, positives), 6),
        })
    return points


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


MEASUREMENT_STATUS = {
    "status": "not_measured",
    "reason": ("dry-run: no CUDA device is used; latency and VRAM are not "
               "measured and must never be fabricated"),
}

# Written protocol for the authorised real run (ticket #16). Dry-run has no
# CUDA device, so it publishes the declaration plus null values — never numbers
# invented from a digest. The measuring path is gated on the run ticket.
MEASUREMENT_PROTOCOL_DISCLOSURE = {
    **MEASUREMENT_STATUS,
    "latency": {
        "estimator": ("CUDA events (torch.cuda.Event start/end) around "
                      "inference with torch.cuda.synchronize() after warmup"),
        "warmup": 10,
        "iterations": 50,
        "batch": 1,
        "precision": ("unquantised random-initialised encoder from the declared "
                      "library (torchvision/timm/HF), no checkpoint weights; "
                      "input tensors fp32 on CUDA"),
        "flags": ["cuda_events", "synchronized", "warmup_before_timing"],
        "percentiles": ["p50", "p90", "p99"],
        "throughput_regime": ("large-batch images/s measured at batch_size=64 over "
                              "50 timed iterations; latency is measured at batch=1"),
    },
    "vram": {
        "allocated": ("torch.cuda.reset_peak_memory_stats() then "
                      "torch.cuda.max_memory_allocated()"),
        "reserved": "torch.cuda.max_memory_reserved()",
        "separate_columns": True,
    },
}


def compute_row(spec: RowSpec, seed: int,
                ctx: EvaluationContext, *,
                measurement: dict | None = None,
                score_pair: dict | None = None) -> tuple[dict, dict]:
    backbone, adaptation, label, table, head_layers = spec
    model_id = backbone.model_id
    labels, keys, sites = ctx.labels, ctx.keys, ctx.sites
    head = head_config(head_layers)
    checkpoint_sha = backbone.checkpoint_sha256()
    if adaptation == "LP":
        features = ctx.cache.get(backbone)
        identity = features["features_sha256"]
        vector = ctx.cache.vector(backbone)
        ctx.cache.reuse(backbone, f"{table}|{model_id}|{seed}")
    else:
        features, vector = None, None
        identity = checkpoint_sha
    if ctx.scores_map is not None and score_pair is None:
        raise BenchmarkError(
            f"the scores file has no pair for {model_id}|{seed}; refusing to fall back "
            "to stub scores in a scored run")
    if score_pair is not None and len(score_pair.get("test", [])) == len(labels) \
            and len(score_pair.get("val", [])) == len(ctx.val_labels):
        scores = list(score_pair["test"])
        val_scores = list(score_pair["val"])
        scores_source = "scores_file"
    else:
        if ctx.scores_map is not None:
            raise BenchmarkError(
                f"the scores file pair for {model_id}|{seed} is malformed; refusing "
                "to fall back to stub scores in a scored run")
        scores = stub_scores(labels, keys, seed, identity, vector)
        # Fit identity must not depend on test keys: the test partition selects
        # nothing, not even the stub's feature hash.
        fit_identity = f"val|{checkpoint_sha}|{head_layers}"
        val_scores = stub_scores(ctx.val_labels, ctx.val_keys, seed, fit_identity)
        scores_source = "stub_scores"
    temperature, threshold, fit = fit_decision(
        ctx.val_labels, val_scores, ctx.val_groups)
    scores = [p ** temperature for p in scores]
    pooled = confusion(labels, scores, threshold)
    per_site = {}
    for site in sorted(set(sites)):
        subset_labels = [y for y, s in zip(labels, sites) if s == site]
        subset_scores = [p for p, s in zip(scores, sites) if s == site]
        per_site[site] = confusion(subset_labels, subset_scores, threshold)
    tp, fp, fn, tn = (pooled[key] for key in ("TP", "FP", "FN", "TN"))
    denom = math.sqrt((tp + fp) * (tp + fn) * (tn + fp) * (tn + fn))
    mcc = (tp * tn - fp * fn) / denom if denom else None  # undefined on degenerate matrices
    # Dry-run has no timing device. Never publish plausible-looking numbers.
    if measurement is None:
        p50 = p90 = p99 = throughput = alloc = reserved = None
        latency_status = dict(MEASUREMENT_STATUS)
        vram_status = dict(MEASUREMENT_STATUS)
    else:
        p50 = measurement["p50_ms"]
        p90 = measurement["p90_ms"]
        p99 = measurement["p99_ms"]
        throughput = measurement["throughput_img_s"]
        alloc = measurement["peak_allocated_MiB"]
        reserved = measurement["peak_reserved_MiB"]
        latency_status = {"status": "measured", "reason": measurement["reason"]}
        vram_status = {"status": "measured", "reason": measurement["reason"]}
    ap = average_precision(labels, scores)
    row_id = f"{model_id}|{seed}"
    metrics = {
        "model_id": model_id,
        "pretrain_source": backbone.pretrain_source,
        "adaptation": adaptation,
        "seed": seed,
        "split_id": ctx.split_id,
        "pos_prevalence": round(ctx.prevalence, 6),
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
            "params_M": measurement["params_M"] if measurement else None,
            "params_M_status": (
                "measured from encoder.parameters()" if measurement
                else "not_measured; no CUDA encoder was built"),
            "resolution": RECIPE["image_size"],
            "epochs": RECIPE["epochs"],
            "early_stop_epoch": None,
            "early_stop_status": (
                "not applicable: fixed-epoch seeded linear probe, no early stopping"),
            "loss_sampler": "weighted CE; plain negatives at 1.5x positives",
            "head": head,
            "temperature": temperature,
            "decision_fit": fit,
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
            "checkpoint_sha256": checkpoint_sha,
            "checkpoint": backbone.checkpoint,
            "library": backbone.library,
            "entrypoint": backbone.entrypoint,
            "address": backbone.address,
            "adaptations": list(backbone.adaptations),
            "head": head,
            "checkpoint_hash_source": CHECKPOINT_HASH_SOURCE,
            "init_seed": seed,
            "init_source": "seeded random linear probe",
            "features_sha256": features["features_sha256"] if features else None,
            "trained_checkpoint_sha256": digest(
                f"ckpt|{model_id}|{adaptation}|{head_layers}|{seed}"),
            "library_versions": ctx.versions,
            "execution_mode": ctx.execution_mode,
            "scores_source": scores_source,
            "scores_origin": ctx.scores_origin or "frozen deterministic stub (dry-run)",
            "split_id": ctx.split_id,
            "source_path": "frozen/split_manifest.json + frozen/negative_set.json",
            "source_sha256": ctx.source_sha256,
        },
    }
    chart = {
        "pr_curve": pr_curve(labels, scores),
        "confusion_matrix": metrics["confusion_matrix"],
        "reliability_plot": {
            "bins": ECE_BINS,
            "estimator": "ECE diagnostic; not a ranking criterion",
            "points": reliability_bins(labels, scores),
        },
        "latency": {
            "p50_ms": p50, "p90_ms": p90, "p99_ms": p99,
            "throughput_img_s": throughput,
            **latency_status,
        },
        "vram": {
            "peak_allocated_MiB": alloc, "peak_reserved_MiB": reserved,
            **vram_status,
        },
    }
    if set(metrics) != set(METRIC_COLUMNS):
        raise BenchmarkError(f"metric columns drift for {row_id}: "
                             f"{sorted(set(METRIC_COLUMNS) ^ set(metrics))}")
    return row, chart


AGGREGATED_COLUMNS = (
    "AP_PR_AUC", "AP", "ROC_AUC", "precision", "recall", "specificity",
    "F1", "balanced_accuracy", "MCC", "Brier", "ECE",
    "latency_p50_ms", "latency_p90_ms", "latency_p99_ms", "throughput_img_s",
    "peak_VRAM_alloc_MiB", "peak_VRAM_reserved_MiB", "AP_delta_vs_baseline",
)

TABLE_LABELS = {
    "primary": "primary - frozen production recipe; the only winner basis",
    "secondary": "secondary - tuned shortlist; illustrative ceiling only",
}


def build_tables(rows: list[dict]) -> dict:
    """Publish two separately labelled tables; never merge them into one rank.

    Numeric columns aggregate across seeds as mean +/- std. Thresholds and
    early-stop epochs stay per seed: they are fitted quantities, not scores to
    be averaged. Only the primary table selects a winner (ADR 0003).
    """
    tables = {}
    for name in ("primary", "secondary"):
        selected = [row for row in rows if row["table"] == name]
        by_model: dict[str, list[dict]] = {}
        for row in selected:
            by_model.setdefault(row["model"], []).append(row)
        aggregates: dict[str, dict] = {}
        per_seed = {"threshold": {}, "early_stop_epoch": {}}
        for model, model_rows in by_model.items():
            aggregates[model] = {}
            for column in AGGREGATED_COLUMNS:
                values = [row["metrics"][column] for row in model_rows
                          if isinstance(row["metrics"][column], (int, float))]
                aggregates[model][column] = {
                    "mean": round(statistics.fmean(values), 6) if values else None,
                    "std": round(statistics.pstdev(values), 6) if values else None,
                    "n": len(values),
                }
            per_seed["threshold"][model] = {
                str(row["seed"]): row["metrics"]["threshold"] for row in model_rows}
            per_seed["early_stop_epoch"][model] = {
                str(row["seed"]): row["metrics"]["config_snapshot"]["early_stop_epoch"]
                for row in model_rows}
        tables[name] = {
            "label": TABLE_LABELS[name],
            "selects_winner": name == "primary",
            "rows": selected,
            "aggregates": aggregates,
            "per_seed": per_seed,
        }
    return tables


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
    real_decision = None
    real_measurements: dict[str, dict] = {}
    run_id = digest(f"run|{args.class_name}|{args.frozen_dir}")
    started_at = now_iso()
    versions = library_versions()
    execution_mode = f"{args.backend} (dry-run)" if args.dry_run else f"{args.backend} (real)"
    feed_meta = {
        "baseline": {"model": BASELINE_MODEL_ID, "label": BASELINE_LABEL},
        "cuda_cudnn_versions": {
            "cuda": "not used (stub)", "cudnn": "not used (stub)", "gpu": "none",
        },
        "library_versions": versions,
        "n_seeds": len(SEEDS),
        "group_ids": [],
        "test_prevalence": 0.0,
        "metric_estimators": estimator_info(versions, ECE_BINS),
        "execution_mode": execution_mode,
        "backends": backend_availability(versions),
        "labels": {},
        "label_source": "target-class annotations mapped by frozen negative-set role",
        "dataset_root": display_path(args.dataset_root),
        "fold": args.fold,
    }

    def publish(status, stage, **kwargs):
        atomic_write_json(progress_path, make_progress(
            args.class_name, manifest, RECIPE, command, commit, status,
            stage, run_id=run_id, started_at=started_at,
            feed_meta=feed_meta, **kwargs))

    try:
        # Invalidate the previous generation before any work: a failed rerun
        # must never leave complete results beside a failed progress file.
        results_path.unlink(missing_ok=True)
        publish("running", STAGE_BUILD)
        if args.backend == "real" and not args.dry_run:
            real_decision = validate_launch_decision(
                args.launch_decision, args.class_name)
        manifest, negatives, source_sha256 = load_frozen(
            args.frozen_dir, args.class_name, args.fold)
        labels, keys, sites = evaluation_set(manifest, negatives)
        val_labels, val_keys, val_groups = validation_set(manifest, negatives)
        scores_map = None
        scores_origin = None
        scores_amendment = None
        if args.scores_file is not None:
            try:
                scored = json.loads(Path(args.scores_file).read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise BenchmarkError(f"cannot read the scores file: {exc}") from exc
            if not isinstance(scored, dict) or scored.get("schema_version") != SCHEMA_VERSION:
                raise BenchmarkError("unsupported scores file schema_version")
            for field, expected in (
                ("class", args.class_name),
                ("split_id", manifest["split_id"]),
                ("dataset_fingerprint", manifest.get("dataset_fingerprint", "")),
            ):
                if scored.get(field) != expected:
                    raise BenchmarkError(f"the scores file {field} does not match the frozen inputs")
            for split in ("test", "val"):
                partition = scored.get(split)
                if not isinstance(partition, dict) or len(partition.get("labels", [])) != len(
                        labels if split == "test" else val_labels):
                    raise BenchmarkError(f"the scores file {split} partition has the wrong size")
            labels = list(scored["test"]["labels"])
            keys = list(scored["test"]["keys"])
            sites = list(scored["test"]["sites"])
            val_labels = list(scored["val"]["labels"])
            val_keys = list(scored["val"]["keys"])
            val_groups = tuple(scored["val"]["sites"])
            scores_map = scored.get("scores", {})
            scores_origin = scored.get("scores_origin", "scores file without an origin")
            scores_amendment = scored.get("partition_amendment")
        if not val_labels or not set(val_labels) <= {0, 1} or len(set(val_labels)) < 2:
            raise BenchmarkError("grouped validation split needs both classes to fit decisions")
        prevalence = sum(labels) / len(labels)
        feed_meta["labels"] = discover_labels(args.dataset_root, args.class_name, negatives)
        feed_meta["group_ids"] = manifest["splits"]["test"]["groups"]
        feed_meta["test_prevalence"] = round(prevalence, 6)
        primary = primary_specs()
        shortlist = load_shortlist(args.shortlist)
        secondary = secondary_specs(shortlist)
        if scores_map is not None:
            for spec in primary + secondary:
                for seed in SEEDS:
                    pair = scores_map.get(spec.backbone.model_id, {}).get(str(seed))
                    if (not isinstance(pair, dict)
                            or len(pair.get("test", [])) != len(labels)
                            or len(pair.get("val", [])) != len(val_labels)):
                        raise BenchmarkError(
                            f"the scores file has no valid pair for "
                            f"{spec.backbone.model_id}|{seed}; refusing to fall back "
                            "to stub scores")
        if real_decision is not None:
            from adapters import build_encoder
            from real_backend import cuda_context, cuda_versions, measure
            try:
                torch, device = cuda_context(int(real_decision["gpu_ids"][0]))
            except Exception as exc:
                raise BenchmarkError(f"real measurement could not start: {exc}") from exc
            feed_meta["cuda_cudnn_versions"] = cuda_versions(
                torch, int(real_decision["gpu_ids"][0]))
            torch.manual_seed(1337)
            for spec in primary + secondary:
                if spec.backbone.model_id in real_measurements:
                    continue
                encoder = build_encoder(spec.backbone, args.checkpoint_root)
                encoder.to(device)
                model_id = spec.backbone.model_id
                real_measurements[model_id] = measure(encoder, torch, device)
                real_measurements[model_id]["params_M"] = round(
                    sum(parameter.numel() for parameter in encoder.parameters())
                    / 1e6, 1)
                del encoder
                torch.cuda.empty_cache()
        cache = FeatureCache(fold_identity(manifest),
                             manifest.get("dataset_fingerprint", ""), keys)
        ctx = EvaluationContext(labels, keys, sites, manifest["split_id"],
                                prevalence, source_sha256, versions, cache,
                                execution_mode, val_labels, val_keys,
                                tuple(val_groups), scores_map, scores_origin)
        publish("running", STAGE_FEATURES, current_model=primary[0].backbone.model_id,
                adaptation=primary[0].adaptation, table=primary[0].table)

        rows = []
        charts = {"pr_curves": {}, "confusion_matrices": {},
                  "reliability_plots": {}, "latency": {}, "vram": {}}
        for specs in (primary, secondary):
            for spec_index, spec in enumerate(specs):
                for seed_index, seed in enumerate(SEEDS):
                    pair = None
                    if scores_map is not None:
                        pair = scores_map.get(spec.backbone.model_id, {}).get(str(seed))
                    row, chart = compute_row(
                        spec, seed, ctx,
                        measurement=real_measurements.get(spec.backbone.model_id),
                        score_pair=pair)
                    rows.append(row)
                    chart_key = f"{row['model']}|{spec.table}|{seed}"
                    charts["pr_curves"][chart_key] = chart["pr_curve"]
                    charts["confusion_matrices"][chart_key] = chart["confusion_matrix"]
                    charts["reliability_plots"][chart_key] = chart["reliability_plot"]
                    charts["latency"][chart_key] = chart["latency"]
                    charts["vram"][chart_key] = chart["vram"]
                    if spec_index == 0 and seed_index == 0:
                        for epoch in range(1, EPOCHS_TOTAL + 1):
                            publish("running", STAGE_TRAIN,
                                    current_model=spec.backbone.model_id,
                                    adaptation=spec.adaptation, table=spec.table,
                                    current_seed=seed, current_epoch=epoch,
                                    seeds_completed=seed_index,
                                    checkpoint=digest(f"ckpt|{spec.backbone.model_id}|{seed}"))
                    if spec_index == 0:  # one atomic rewrite per completed seed
                        publish("running", STAGE_TRAIN,
                                current_model=spec.backbone.model_id,
                                adaptation=spec.adaptation, table=spec.table,
                                current_seed=seed, current_epoch=EPOCHS_TOTAL,
                                seeds_completed=seed_index + 1,
                                checkpoint=digest(f"ckpt|{spec.backbone.model_id}|{seed}"))
        publish("running", STAGE_EVALUATE, current_model=secondary[0].backbone.model_id,
                adaptation=secondary[0].adaptation, table=secondary[0].table,
                current_seed=SEEDS[-1], current_epoch=EPOCHS_TOTAL,
                seeds_completed=len(SEEDS))

        baseline_ap = {
            row["seed"]: row["metrics"]["AP"]
            for row in rows
            if row["table"] == "primary" and row["model"] == BASELINE_MODEL_ID
        }
        for row in rows:
            if scores_map is not None:
                row["provenance"]["scores_file"] = Path(args.scores_file).name
            row["metrics"]["AP_delta_vs_baseline"] = round(
                row["metrics"]["AP"] - baseline_ap[row["seed"]], 6)
            # Criterion 4: version provenance lives on every row, not only in
            # the results header. Dry-run states honestly that no CUDA was used.
            row["provenance"]["cuda_cudnn_versions"] = feed_meta["cuda_cudnn_versions"]

        last_model = secondary[-1]
        last_checkpoint = digest(f"ckpt|{last_model.backbone.model_id}|{SEEDS[-1]}")
        partial_metrics = {"AP": rows[-1]["metrics"]["AP"],
                   "ROC_AUC": rows[-1]["metrics"]["ROC_AUC"],
                   "threshold": rows[-1]["metrics"]["threshold"]}
        publish("running", STAGE_LATENCY, current_model=last_model.backbone.model_id,
                adaptation=last_model.adaptation, table=last_model.table,
                current_seed=SEEDS[-1], current_epoch=EPOCHS_TOTAL,
                seeds_completed=len(SEEDS), current_metrics=partial_metrics,
                checkpoint=last_checkpoint)

        measurement = dict(MEASUREMENT_PROTOCOL_DISCLOSURE)
        scores_origin = ctx.scores_origin or "frozen deterministic stub (dry-run)"
        if real_measurements:
            measurement = {
                **measurement,
                "status": "measured",
                "reason": "CUDA events with torch.cuda.synchronize(); no estimated values",
                "models": real_measurements,
            }
            if ctx.scores_origin is None:
                scores_origin = (
                    "frozen linear probe on seeded random features; AP values are "
                    "NOT from a real dataset run and must not be reported as such")
        results = {
            "schema_version": SCHEMA_VERSION,
            "class": args.class_name,
            "generated_at": now_iso(),
            "status": "complete",
            "recipe": RECIPE,
            "split_id": manifest["split_id"],
            "fold": args.fold,
            "dataset_fingerprint": manifest.get("dataset_fingerprint", ""),
            **{key: feed_meta[key] for key in (
                "group_ids", "baseline", "n_seeds", "test_prevalence",
                "metric_estimators", "cuda_cudnn_versions", "library_versions")},
            "seeds": list(SEEDS),
            "metric_columns": list(METRIC_COLUMNS),
            "harness_commit": commit,
            "command": command,
            "execution_mode": execution_mode,
            "measurement": measurement,
            "scores_origin": scores_origin,
            "partition_amendment": scores_amendment,
            "checkpoint_hash_source": CHECKPOINT_HASH_SOURCE,
            "backends": backend_availability(versions),
            "labels": feed_meta["labels"],
            "label_source": feed_meta["label_source"],
            "dataset_root": feed_meta["dataset_root"],
            "shortlist": [backbone.model_id for backbone in shortlist],
            "head_policy": {
                "type": "linear",
                "default_layers": DEFAULT_HEAD_LAYERS,
                "tuned_layers": TUNED_HEAD_LAYERS,
            },
            "feature_cache": cache.as_dict(),
            "rows": rows,
            "tables": build_tables(rows),
            **charts,
        }
        atomic_write_json(results_path, results)
        publish("complete", STAGE_LATENCY, current_model=last_model.backbone.model_id,
                adaptation=last_model.adaptation, table=last_model.table,
                current_seed=SEEDS[-1], current_epoch=EPOCHS_TOTAL,
                seeds_completed=len(SEEDS), current_metrics=results["rows"][-1]["metrics"],
                checkpoint=last_checkpoint)
    except (BenchmarkError, KeyError, OSError, TypeError, ValueError) as exc:
        publish("failed", STAGE_BUILD, errors=[f"{type(exc).__name__}: {exc}"])
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.dry_run:
        print("[dry-run] deterministic stub scoring over the registry; no GPU, no network, no remote writes")
    else:
        print("note: ticket #14 keeps the deterministic stub; no GPU launch")
    print(f"prevalence={prevalence:.6f} (test prevalence; AP chance level)")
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
    parser.add_argument("--dataset-root", type=Path, default=DEFAULT_DATASET_ROOT,
                        help="parent of the class folders; label names are read from it")
    parser.add_argument("--shortlist", type=Path, default=None,
                        help="JSON object with a 'models' list for the tuned table")
    parser.add_argument("--backend", choices=BACKENDS, default="stub",
                        help="registry addressability only in this ticket; stub by default")
    parser.add_argument("--checkpoint-root", type=Path, default=None,
                        help="legacy local weights root; optional and unused by the clean linear probe")
    parser.add_argument("--launch-decision", type=Path, default=None,
                        help="local launch_decision.json from safe_execution.py; required for a real launch")
    parser.add_argument("--scores-file", type=Path, default=None,
                        help="scores.json from score_real.py; replaces stub scores in every row")
    parser.add_argument("--fold", type=int, default=0,
                        help="grouped fold index from the frozen manifest; 0 is the canonical split")
    parser.add_argument("--dry-run", action="store_true",
                        help="local artifacts only; no GPU, network or remote writes")
    args = parser.parse_args(argv)
    command = " ".join([Path(sys.argv[0]).name, *sys.argv[1:]])
    return run(args, command, harness_commit())


if __name__ == "__main__":
    raise SystemExit(main())
