#!/usr/bin/env python3
"""Score one arm run against the locked gold set (Task 5.1).

Reads a finished run directory (``run.json`` + ``predictions.jsonl`` +
``summary.json``) and the locked benchmark inputs, verifies every input
against the benchmark lock (the lock's own hashes - including any
``--manifest``/``--references`` override - the lock hash and split recorded
in ``run.json``, and the sealed ``predictions.sha256`` when present), matches
predictions to gold boxes per class (greedy one-to-one, IoU >= 0.5) and
writes ``results.json`` with the Section 5.1 metrics (per-class and micro
P/R/F1 each carrying its frame-bootstrap 95% CI under ``ci``, with the kept
draw count and the bootstrap parameters recorded), the Section 5.2 bars
pass/fail and the hashes of every consumed input.

Manifest states decide what is scorable: a class is scored on a frame only
when its state is ``present`` or ``verified absent``. ``unannotated`` frames
are never negatives - they contribute no tp/fp/fn for that class (their
predictions are counted as ignored).
``verified absent`` frames are negatives: any prediction of the class there
is a false positive. Gold boxes are the human references only (status
``good``, not a merged detector box with ``drawn`` false).

Usage:
    python scripts/annotation/score_arm.py --run reports/experiments/<run_id>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import statistics
import sys
from dataclasses import dataclass, field
from pathlib import Path

from vlm import area

from experiment.matching import (
    BOOTSTRAP_DRAWS, BOOTSTRAP_SEED, CI_LEVEL, CLASSES, SIZE_BUCKETS,
    BootstrapCI, Det, FrameCounts, bootstrap_ci, f1, match_frame, precision,
    recall, size_bucket, tightness, tightness_summary)
from experiment.record import (
    validate_prediction, validate_run_meta, validate_summary,
    write_canonical_json)
from lock_benchmark import DEFAULT_BASE as DEFAULT_GOLD_DIR
from lock_benchmark import sha256_of
from verify_benchmark import check as check_benchmark

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MANIFEST = DEFAULT_GOLD_DIR / "gold_manifest.json"
DEFAULT_REFERENCES = DEFAULT_GOLD_DIR / "gold_references.json"
DEFAULT_BARS = ROOT / "configs" / "experiments" / "bars.json"

RESULTS_SCHEMA_VERSION = 1

# Manifest state vocabulary (plan Section 3, gold_manifest.json label_states).
STATE_PRESENT = "present"
STATE_VERIFIED_ABSENT = "verified absent"
STATE_UNANNOTATED = "unannotated"
KNOWN_STATES = (STATE_PRESENT, STATE_VERIFIED_ABSENT, STATE_UNANNOTATED)

# Every per-class map is written in this order; canonical JSON sorts keys
# anyway, the order just keeps iteration deterministic.
SORTED_CLASSES = tuple(sorted(CLASSES))


# --- Reading and validating the inputs --------------------------------------

def _read_json(path: str | Path, what: str) -> dict:
    """Read one JSON object, naming the file and kind in every error."""
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError(f"{path}: cannot read {what}: {exc}") from exc
    except UnicodeDecodeError as exc:
        raise ValueError(f"{path}: {what} is not UTF-8 text: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path}: {what} is not valid JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise ValueError(
            f"{path}: {what}: expected a JSON object, "
            f"got {type(payload).__name__}")
    return payload


def load_manifest(path: str | Path) -> tuple[list[str], dict[str, dict[str, str]]]:
    """Read gold_manifest.json: frame order plus each frame's per-class state."""
    payload = _read_json(path, "manifest")
    frames = payload.get("frames")
    if not isinstance(frames, list):
        raise ValueError(f"{path}: frames: expected a list, got {frames!r}")
    order: list[str] = []
    states: dict[str, dict[str, str]] = {}
    for index, entry in enumerate(frames):
        where = f"{path}: frames[{index}]"
        if not isinstance(entry, dict) or not isinstance(
                entry.get("image"), str):
            raise ValueError(
                f"{where}: expected an object with an 'image' string, "
                f"got {entry!r}")
        image = entry["image"]
        if image in states:
            raise ValueError(f"{where}: duplicate frame {image!r}")
        row = entry.get("states")
        if not isinstance(row, dict):
            raise ValueError(
                f"{where}.states: expected an object, got {row!r}")
        unknown = sorted(set(row) - set(CLASSES))
        if unknown:
            raise ValueError(
                f"{where}.states: unknown class {unknown[0]!r}; "
                f"expected {', '.join(CLASSES)}")
        clean: dict[str, str] = {}
        for cls in CLASSES:
            if cls not in row:
                raise ValueError(f"{where}.states: missing class {cls!r}")
            state = row[cls]
            if state not in KNOWN_STATES:
                raise ValueError(
                    f"{where}.states.{cls}: unknown state {state!r}; "
                    f"expected one of {' | '.join(KNOWN_STATES)}")
            clean[cls] = state
        order.append(image)
        states[image] = clean
    if not order:
        raise ValueError(f"{path}: frames: the manifest is empty")
    return order, states


def _finite_number(where: str, value: object) -> float:
    """A finite number, rejecting booleans (record._number's contract)."""
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value)):
        raise ValueError(f"{where}: expected a finite number, got {value!r}")
    return float(value)


def load_gold_references(path: str | Path) -> dict[str, dict[str, list[Det]]]:
    """Read gold_references.json as class -> frame -> human gold boxes.

    A reference is gold when the human marked it ``good`` and it is not a
    merged detector box (``drawn`` is false; a missing ``drawn`` is human
    shorthand). The merged detector boxes are the B1 baseline, never ground
    truth. Field types are validated so a malformed reference can never be
    silently counted as gold.
    """
    payload = _read_json(path, "references")
    unknown = sorted(set(payload) - set(CLASSES))
    if unknown:
        raise ValueError(
            f"{path}: unknown class {unknown[0]!r}; "
            f"expected {', '.join(CLASSES)}")
    gold: dict[str, dict[str, list[Det]]] = {}
    for cls in CLASSES:
        section = payload.get(cls, {})
        if not isinstance(section, dict):
            raise ValueError(
                f"{path}: {cls}: expected an object, got {section!r}")
        gold[cls] = {}
        for frame, boxes in section.items():
            if not isinstance(boxes, list):
                raise ValueError(
                    f"{path}: {cls}.{frame}: expected a list, got {boxes!r}")
            kept: list[Det] = []
            for index, box in enumerate(boxes):
                where = f"{path}: {cls}.{frame}[{index}]"
                if not isinstance(box, dict):
                    raise ValueError(
                        f"{where}: expected an object, got {box!r}")
                xyxy = box.get("box_xyxy")
                if not isinstance(xyxy, list) or len(xyxy) != 4:
                    raise ValueError(
                        f"{where}.box_xyxy: expected 4 numbers, "
                        f"got {xyxy!r}")
                coords = tuple(
                    _finite_number(f"{where}.box_xyxy[{axis}]", value)
                    for axis, value in enumerate(xyxy))
                status = box.get("status")
                if not isinstance(status, str) or not status:
                    raise ValueError(
                        f"{where}.status: expected a non-empty string, "
                        f"got {status!r}")
                drawn = box.get("drawn", True)
                if not isinstance(drawn, bool):
                    raise ValueError(
                        f"{where}.drawn: expected a boolean, got {drawn!r}")
                if status == "good" and drawn:
                    kept.append(Det(cls, coords))
            gold[cls][frame] = kept
    return gold


def read_predictions(path: str | Path) -> tuple[list[dict], bytes]:
    """Read predictions.jsonl once; returns (records, the raw bytes read).

    Parsing and hashing share this single read, so the sealed predictions
    hash is checked against exactly the bytes that were scored.
    """
    try:
        raw = Path(path).read_bytes()
    except OSError as exc:
        raise ValueError(f"{path}: cannot read predictions: {exc}") from exc
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"{path}: not UTF-8 text: {exc}") from exc
    records: list[dict] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}:{lineno}: invalid JSON: {exc}") from exc
        try:
            validate_prediction(record)
        except ValueError as exc:
            raise ValueError(f"{path}:{lineno}: {exc}") from exc
        records.append(record)
    return records, raw


def _check_prediction_frames(run_frames: list[str],
                             predictions: list[dict]) -> dict[str, dict]:
    """One prediction line per run frame: no duplicates, no strays, no gaps."""
    by_frame: dict[str, dict] = {}
    for index, record in enumerate(predictions):
        frame = record["frame"]
        if frame in by_frame:
            raise ValueError(
                f"predictions: duplicate frame {frame!r}; one line per frame")
        by_frame[frame] = record
    run_set = set(run_frames)
    extra = [frame for frame in by_frame if frame not in run_set]
    if extra:
        raise ValueError(
            f"predictions: frame {extra[0]!r} is not in run.json")
    missing = [frame for frame in run_frames if frame not in by_frame]
    if missing:
        raise ValueError(
            f"predictions: missing frame {missing[0]!r} (run.json lists "
            f"{len(run_frames)} frame(s), predictions has {len(predictions)})")
    return by_frame


def _sidecar_hash(path: Path) -> str:
    """The hex digest from a sha256sum-style file: '<hex>  predictions.jsonl'."""
    try:
        # utf-8-sig: PowerShell writes UTF-8 with a BOM by default (the same
        # convention run_arm.py follows for its text inputs).
        text = path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise ValueError(f"{path}: cannot read: {exc}") from exc
    except UnicodeDecodeError as exc:
        raise ValueError(f"{path}: not UTF-8 text: {exc}") from exc
    tokens = text.split()
    token = tokens[0].lower() if tokens else ""
    if len(token) != 64 or any(
            char not in "0123456789abcdef" for char in token):
        raise ValueError(
            f"{path}: expected a sha256 hex digest, got {text.strip()!r}")
    return token


def _check_predictions_hash(run_dir: Path, predictions_digest: str,
                            run_meta: dict) -> None:
    """Verify the sealed predictions hash; a sealed run must have one.

    ``predictions_digest`` is the sha256 of the exact bytes that were parsed,
    never a re-read of the file.
    """
    sidecar = run_dir / "predictions.sha256"
    if sidecar.is_file():
        recorded = _sidecar_hash(sidecar)
        if recorded != predictions_digest:
            raise ValueError(
                f"{sidecar}: predictions.sha256 mismatch: recorded "
                f"{recorded}, actual {predictions_digest} - the predictions "
                "changed after they were hashed (plan 5.5)")
        return
    if run_meta["split"] == "sealed":
        raise ValueError(
            f"{run_dir}: sealed run without predictions.sha256 - hash the "
            "predictions before scoring (plan 5.5)")


# --- Locked-input checks ---------------------------------------------------

# The benchmark split each recorded run split must cover. "custom" is an
# explicit frame list (--frames-file) and is not tied to a benchmark split.
SPLIT_PARTS = {"pilot": ("pilot",), "sealed": ("sealed",),
               "all": ("pilot", "sealed")}


def _check_run_split(run_meta: dict, lock: dict, run_json_path: Path,
                     lock_path: Path) -> None:
    """A run claiming a benchmark split must cover exactly that split.

    Without this a run.json claiming ``sealed`` over pilot (or arbitrary)
    frames would flow into the decision.
    """
    split = run_meta["split"]
    if split == "custom":
        return
    parts = SPLIT_PARTS.get(split)
    if parts is None:
        raise ValueError(
            f"{run_json_path}: split {split!r} is not one of "
            f"{', '.join(SPLIT_PARTS)}, custom")
    section = lock.get("split")
    if not isinstance(section, dict):
        raise ValueError(
            f"{lock_path}: split: expected an object, got {section!r}")
    declared: set[str] = set()
    for part in parts:
        names = section.get(part)
        if not isinstance(names, list) or not all(
                isinstance(name, str) for name in names):
            raise ValueError(
                f"{lock_path}: split.{part}: expected a list of frame "
                f"names, got {names!r}")
        declared.update(names)
    frames = set(run_meta["frames"])
    if frames != declared:
        missing = sorted(declared - frames)
        extra = sorted(frames - declared)
        raise ValueError(
            f"{run_json_path}: split {split!r} does not match {lock_path}: "
            f"run has {len(frames)} frame(s), the locked split "
            f"{len(declared)}; missing {missing[:3]}, unexpected {extra[:3]}")


def _check_locked_override(name: str, path: Path, lock: dict,
                           lock_path: Path) -> None:
    """A scorer input must be the locked file, wherever the CLI points it.

    The benchmark check verifies ``<gold-dir>/<name>``, but --manifest and
    --references can point elsewhere: the actual path is re-hashed against
    the lock so an override can never bypass it.
    """
    files = lock.get("files")
    entry = files.get(name) if isinstance(files, dict) else None
    if not isinstance(entry, dict) or not isinstance(entry.get("sha256"), str):
        raise ValueError(f"{lock_path}: files.{name}: missing from the lock")
    actual = sha256_of(path)["sha256"]
    if actual != entry["sha256"]:
        raise ValueError(
            f"{path}: sha256 {actual} does not match the hash locked in "
            f"{lock_path} ({entry['sha256']}) - a scorer input was "
            "overridden or modified")


def _check_rate(usd_per_gpu_hour):
    """The USD rate must be a finite non-negative number (or None).

    NaN/inf would land in results.json as non-standard JSON and break every
    strict reader (the dashboard included).
    """
    if usd_per_gpu_hour is None:
        return None
    if (isinstance(usd_per_gpu_hour, bool)
            or not isinstance(usd_per_gpu_hour, (int, float))
            or not math.isfinite(usd_per_gpu_hour)
            or usd_per_gpu_hour < 0):
        raise ValueError(
            "usd_per_gpu_hour: expected a finite number >= 0, "
            f"got {usd_per_gpu_hour!r}")
    return float(usd_per_gpu_hour)


# --- Scoring ---------------------------------------------------------------

@dataclass
class _ClassMetrics:
    """Running counts for one class over the scored frames."""

    frames_scored: int = 0
    frames_unannotated: int = 0
    ignored_predictions: int = 0
    tp: int = 0
    fp: int = 0
    fn: int = 0
    ious: list[float] = field(default_factory=list)
    tightness: list[float] = field(default_factory=list)
    buckets: dict[str, list[int]] = field(
        default_factory=lambda: {name: [0, 0] for name in SIZE_BUCKETS})


def _metrics(acc: _ClassMetrics, in_range: tuple[float, float]) -> dict:
    """The Section 5.1 metrics of one accumulator."""
    precision_value = precision(acc.tp, acc.fp)
    recall_value = recall(acc.tp, acc.fn)
    return {
        "frames_scored": acc.frames_scored,
        "frames_unannotated": acc.frames_unannotated,
        "ignored_predictions": acc.ignored_predictions,
        "tp": acc.tp,
        "fp": acc.fp,
        "fn": acc.fn,
        "precision": precision_value,
        "recall": recall_value,
        "f1": f1(precision_value, recall_value),
        "mean_iou": statistics.fmean(acc.ious) if acc.ious else None,
        "tightness": tightness_summary(acc.tightness, in_range=in_range),
        "size_bucket_recall": {
            name: {"matched": matched, "total": total,
                   "recall": (matched / total) if total else None}
            for name, (matched, total) in acc.buckets.items()},
    }


def _ci_payload(ci: dict[str, BootstrapCI]) -> dict:
    """Serialize one bootstrap result for results.json (strict JSON only)."""
    return {
        name: {
            "interval": (list(result.interval)
                         if result.interval is not None else None),
            "draws_kept": result.draws_kept,
        }
        for name, result in ci.items()
    }


def _merged(accumulators: dict[str, _ClassMetrics]) -> _ClassMetrics:
    """Pool the per-class counts for micro metrics and overall distributions."""
    total = _ClassMetrics()
    for acc in accumulators.values():
        total.frames_scored += acc.frames_scored
        total.frames_unannotated += acc.frames_unannotated
        total.ignored_predictions += acc.ignored_predictions
        total.tp += acc.tp
        total.fp += acc.fp
        total.fn += acc.fn
        total.ious.extend(acc.ious)
        total.tightness.extend(acc.tightness)
        for name, (matched, count) in acc.buckets.items():
            total.buckets[name][0] += matched
            total.buckets[name][1] += count
    return total


def _tightness_range(config: dict) -> tuple[float, float]:
    """B5's tightness range; per-class tightness reports share it."""
    bars = config.get("bars")
    b5 = bars.get("B5", {}) if isinstance(bars, dict) else {}
    values = b5.get("tightness_range") if isinstance(b5, dict) else None
    if (not isinstance(values, list) or len(values) != 2
            or not all(isinstance(value, (int, float))
                       and not isinstance(value, bool) for value in values)
            or values[0] > values[1]):
        raise ValueError(
            f"bars.B5.tightness_range: expected [low, high], got {values!r}")
    return (float(values[0]), float(values[1]))


def evaluate_bars(*, per_class: dict, micro: dict, mean_iou_value,
                  tightness_values: dict, config: dict) -> dict:
    """Evaluate the pre-registered bars (Section 5.2) from the bar config.

    Thresholds come from the config, never from this file. A bar with an
    undefined value (None) fails: a bar is passed on evidence only.
    """
    bars = config.get("bars")
    if not isinstance(bars, dict):
        raise ValueError(
            f"bars: expected an object of bar id -> rule, got {bars!r}")
    results: dict[str, dict] = {}
    for bar_id, spec in bars.items():
        if not isinstance(spec, dict):
            raise ValueError(
                f"bars.{bar_id}: expected an object, got {spec!r}")
        if bar_id in ("B1", "B2"):
            metric = "recall" if bar_id == "B1" else "precision"
            if spec.get("metric") != metric:
                raise ValueError(
                    f"bars.{bar_id}.metric: expected {metric!r}, "
                    f"got {spec.get('metric')!r}")
            minima = spec.get("per_class_min")
            if not isinstance(minima, dict) or not minima:
                raise ValueError(
                    f"bars.{bar_id}.per_class_min: expected a non-empty "
                    "object of class -> minimum")
            per: dict[str, dict] = {}
            for cls, minimum in minima.items():
                if cls not in per_class:
                    raise ValueError(
                        f"bars.{bar_id}.per_class_min: unknown class {cls!r}")
                if (isinstance(minimum, bool)
                        or not isinstance(minimum, (int, float))
                        or not math.isfinite(minimum)):
                    raise ValueError(
                        f"bars.{bar_id}.per_class_min.{cls}: expected a "
                        f"finite number, got {minimum!r}")
                value = per_class[cls][metric]
                per[cls] = {"value": value, "min": minimum,
                            "pass": value is not None and value >= minimum}
            results[bar_id] = {
                "pass": all(row["pass"] for row in per.values()),
                "per_class": per,
            }
        elif bar_id == "B3":
            if spec.get("metric") != "micro_f1":
                raise ValueError(
                    f"bars.B3.metric: expected 'micro_f1', "
                    f"got {spec.get('metric')!r}")
            minimum = spec.get("min")
            if (isinstance(minimum, bool)
                    or not isinstance(minimum, (int, float))):
                raise ValueError(
                    f"bars.B3.min: expected a number, got {minimum!r}")
            value = micro["f1"]
            results[bar_id] = {
                "pass": value is not None and value >= minimum,
                "value": value, "min": minimum,
            }
        elif bar_id == "B5":
            if spec.get("metric") != "mean_iou":
                raise ValueError(
                    f"bars.B5.metric: expected 'mean_iou', "
                    f"got {spec.get('metric')!r}")
            minimum = spec.get("min")
            if (isinstance(minimum, bool)
                    or not isinstance(minimum, (int, float))):
                raise ValueError(
                    f"bars.B5.min: expected a number, got {minimum!r}")
            min_share = spec.get("tightness_min_share")
            if (isinstance(min_share, bool)
                    or not isinstance(min_share, (int, float))):
                raise ValueError(
                    "bars.B5.tightness_min_share: expected a number, "
                    f"got {min_share!r}")
            low, high = _tightness_range(config)
            mean_pass = (mean_iou_value is not None
                         and mean_iou_value >= minimum)
            share = tightness_values["in_range_share"]
            share_pass = share is not None and share >= min_share
            results[bar_id] = {
                "pass": mean_pass and share_pass,
                "mean_iou": {"value": mean_iou_value, "min": minimum,
                             "pass": mean_pass},
                "tightness": {"share": share, "min_share": min_share,
                              "range": [low, high], "pass": share_pass},
            }
        else:
            raise ValueError(
                f"bars: unknown bar {bar_id!r}; score_arm knows B1, B2, "
                "B3 and B5")
    return results


def cost_metrics(summary: dict, usd_per_gpu_hour: float | None) -> dict:
    """Cost per frame from the run summary; USD only with a configured rate."""
    frames = summary["frames_done"]
    gpu_s_per_frame = summary["gpu_s_total"] / frames if frames else None
    wall_s_per_frame = summary["wall_s_total"] / frames if frames else None
    usd_per_1k = (gpu_s_per_frame * 1000.0 / 3600.0 * usd_per_gpu_hour
                  if gpu_s_per_frame is not None
                  and usd_per_gpu_hour is not None else None)
    return {
        "gpu_s_per_frame": gpu_s_per_frame,
        "wall_s_per_frame": wall_s_per_frame,
        "peak_vram_mb": summary["peak_vram_mb"],
        "usd_per_1k_frames": usd_per_1k,
        "usd_rate_per_gpu_hour": usd_per_gpu_hour,
    }


def _results_path(run_dir: Path, out_path) -> Path:
    """results.json in the run directory unless an explicit path is given."""
    return Path(out_path) if out_path is not None else run_dir / "results.json"


def score_run(run_dir, *, gold_dir=DEFAULT_GOLD_DIR, lock_path=None,
              manifest_path=None, references_path=None,
              bars_path=DEFAULT_BARS, out_path=None,
              usd_per_gpu_hour=None) -> dict:
    """Score one finished run and write its results.json; returns the payload.

    Every input is verified before a single number is computed: the gold files
    against the benchmark lock (the actual paths read, not only the gold-dir
    defaults), the lock hash and split claim recorded in run.json, and the
    predictions against their sealed sidecar hash when one exists. Any
    mismatch raises ValueError naming the file.
    """
    run_dir = Path(run_dir)
    gold_dir = Path(gold_dir)
    lock_path = (Path(lock_path) if lock_path is not None
                 else gold_dir / "benchmark.lock.json")
    manifest_path = (Path(manifest_path) if manifest_path is not None
                     else gold_dir / "gold_manifest.json")
    references_path = (Path(references_path) if references_path is not None
                       else gold_dir / "gold_references.json")
    bars_path = Path(bars_path)
    out = _results_path(run_dir, out_path)
    usd_per_gpu_hour = _check_rate(usd_per_gpu_hour)

    # 1. The run itself: a complete, successful run against a locked benchmark.
    run_json_path = run_dir / "run.json"
    run_meta = _read_json(run_json_path, "run metadata")
    validate_run_meta(run_meta)
    if run_meta["run_id"] != run_dir.name:
        raise ValueError(
            f"{run_json_path}: run_id {run_meta['run_id']!r} does not match "
            f"the directory name {run_dir.name!r}")
    if len(set(run_meta["frames"])) != len(run_meta["frames"]):
        raise ValueError(f"{run_json_path}: frames: duplicate frame listed")

    problems = check_benchmark(lock_path, gold_dir)
    if problems:
        detail = "\n".join(f"  - {problem}" for problem in problems)
        raise ValueError(
            f"benchmark verification failed for {lock_path}:\n{detail}")

    lock = _read_json(lock_path, "benchmark lock")
    threshold = lock.get("iou_threshold")
    if isinstance(threshold, bool) or not isinstance(threshold, (int, float)):
        raise ValueError(
            f"{lock_path}: iou_threshold: expected a number, "
            f"got {threshold!r}")
    bars_config = _read_json(bars_path, "bars config")
    if ("iou_threshold" in bars_config
            and bars_config["iou_threshold"] != threshold):
        raise ValueError(
            f"{bars_path}: iou_threshold {bars_config['iou_threshold']!r} "
            f"disagrees with the lock's {threshold!r}")
    in_range = _tightness_range(bars_config)

    lock_digest = sha256_of(lock_path)["sha256"]
    if run_meta["benchmark_lock_sha256"] != lock_digest:
        raise ValueError(
            f"{run_json_path}: benchmark_lock_sha256 "
            f"{run_meta['benchmark_lock_sha256']!r} does not match "
            f"{lock_path} ({lock_digest})")
    _check_run_split(run_meta, lock, run_json_path, lock_path)
    # The benchmark check above verified <gold-dir>; the paths actually read
    # may be CLI overrides, so seal them against the lock too.
    _check_locked_override(
        "gold_manifest.json", manifest_path, lock, lock_path)
    _check_locked_override(
        "gold_references.json", references_path, lock, lock_path)

    predictions_path = run_dir / "predictions.jsonl"
    predictions, predictions_raw = read_predictions(predictions_path)
    predictions_digest = hashlib.sha256(predictions_raw).hexdigest()
    by_frame = _check_prediction_frames(run_meta["frames"], predictions)

    summary_path = run_dir / "summary.json"
    if not summary_path.is_file():
        raise ValueError(
            f"{summary_path}: missing - the run has not finished; refusing "
            "to score partial predictions")
    summary = _read_json(summary_path, "run summary")
    validate_summary(summary)
    if summary.get("exit_status") != "ok":
        raise ValueError(
            f"{summary_path}: exit_status {summary.get('exit_status')!r} - "
            "only a successful run is scored")
    if summary.get("run_id") != run_meta["run_id"]:
        raise ValueError(
            f"{summary_path}: run_id {summary.get('run_id')!r} does not "
            "match run.json")
    if summary.get("frames_done") != len(run_meta["frames"]):
        raise ValueError(
            f"{summary_path}: frames_done {summary.get('frames_done')!r} "
            f"does not cover the {len(run_meta['frames'])} frame(s) in "
            "run.json")

    _check_predictions_hash(run_dir, predictions_digest, run_meta)

    # 2. The benchmark: locked manifest states + human gold references.
    _, states = load_manifest(manifest_path)
    gold = load_gold_references(references_path)
    for frame in run_meta["frames"]:
        if frame not in states:
            raise ValueError(
                f"{manifest_path}: run frame {frame!r} is not in the manifest")

    # 3. Match and aggregate frame by frame. The per-frame counts are kept
    # too: the bootstrap CI resamples whole frames, so it needs the
    # frame-level distribution the pooled accumulator throws away.
    accumulators = {cls: _ClassMetrics() for cls in CLASSES}
    frame_counts: dict[str, list[FrameCounts]] = {cls: [] for cls in CLASSES}
    micro_frame_counts: list[FrameCounts] = []
    for frame in run_meta["frames"]:
        record = by_frame[frame]
        preds = [Det(box["class"], tuple(box["box_xyxy"]))
                 for box in record["boxes"]]
        gold_all = [det for cls in CLASSES for det in gold[cls].get(frame, [])]
        matched = match_frame(
            preds, gold_all, iou_threshold=threshold, classes=CLASSES)
        frame_states = states[frame]
        micro_counts = FrameCounts()
        scored_any = False
        for cls in CLASSES:
            acc = accumulators[cls]
            state = frame_states[cls]
            if state == STATE_UNANNOTATED:
                # No human decision: never a negative, just not scorable.
                acc.frames_unannotated += 1
                acc.ignored_predictions += sum(
                    1 for det in preds if det.cls == cls)
                continue
            scored_any = True
            acc.frames_scored += 1
            frame_gold = gold[cls].get(frame, [])
            if state == STATE_PRESENT and not frame_gold:
                raise ValueError(
                    f"{manifest_path}: frame {frame!r} is present for "
                    f"{cls!r} but has no human gold box")
            if state == STATE_VERIFIED_ABSENT and frame_gold:
                raise ValueError(
                    f"{manifest_path}: frame {frame!r} is verified absent "
                    f"for {cls!r} but has {len(frame_gold)} human gold box(es)")
            result = matched[cls]
            acc.tp += result.tp
            acc.fp += result.fp
            acc.fn += result.fn
            for pair in result.pairs:
                acc.ious.append(pair.iou)
                ratio = tightness(
                    preds[pair.pred].xyxy, gold_all[pair.gold].xyxy)
                if ratio is not None:
                    acc.tightness.append(ratio)
                bucket = acc.buckets[
                    size_bucket(area(gold_all[pair.gold].xyxy))]
                bucket[0] += 1
                bucket[1] += 1
            for gold_index in result.unmatched_gold:
                acc.buckets[
                    size_bucket(area(gold_all[gold_index].xyxy))][1] += 1
            counts = FrameCounts.from_match(result)
            frame_counts[cls].append(counts)
            micro_counts = micro_counts + counts
        # A frame where nothing was scorable carries no evidence for micro.
        if scored_any:
            micro_frame_counts.append(micro_counts)

    per_class: dict[str, dict] = {}
    for cls in SORTED_CLASSES:
        row = _metrics(accumulators[cls], in_range)
        row["ci"] = _ci_payload(bootstrap_ci(frame_counts[cls]))
        per_class[cls] = row
    overall_acc = _merged(accumulators)
    overall = _metrics(overall_acc, in_range)
    micro_precision = precision(overall_acc.tp, overall_acc.fp)
    micro_recall = recall(overall_acc.tp, overall_acc.fn)
    micro = {
        "tp": overall_acc.tp,
        "fp": overall_acc.fp,
        "fn": overall_acc.fn,
        "precision": micro_precision,
        "recall": micro_recall,
        "f1": f1(micro_precision, micro_recall),
        "ci": _ci_payload(bootstrap_ci(micro_frame_counts)),
    }
    bars = evaluate_bars(
        per_class=per_class, micro=micro,
        mean_iou_value=overall["mean_iou"],
        tightness_values=overall["tightness"], config=bars_config)

    inputs = {
        "run_json": sha256_of(run_json_path),
        # The digest of the bytes that were parsed and scored, not a re-read.
        "predictions_jsonl": {"sha256": predictions_digest,
                              "bytes": len(predictions_raw)},
        "summary_json": sha256_of(summary_path),
        "gold_manifest_json": sha256_of(manifest_path),
        "gold_references_json": sha256_of(references_path),
        "benchmark_lock_json": sha256_of(lock_path),
        "bars_json": sha256_of(bars_path),
    }

    results = {
        "schema": RESULTS_SCHEMA_VERSION,
        "run_id": run_meta["run_id"],
        "arm": run_meta["arm"],
        "split": run_meta["split"],
        "iou_threshold": threshold,
        "bootstrap": {"draws": BOOTSTRAP_DRAWS, "seed": BOOTSTRAP_SEED,
                      "level": CI_LEVEL},
        "classes": list(SORTED_CLASSES),
        "per_class": per_class,
        "micro": micro,
        "mean_iou": overall["mean_iou"],
        "tightness": overall["tightness"],
        "size_bucket_recall": overall["size_bucket_recall"],
        "cost": cost_metrics(summary, usd_per_gpu_hour),
        "bars": bars,
        "inputs": inputs,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    write_canonical_json(out, results)
    return results


# --- CLI ---------------------------------------------------------------------

def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--run", required=True, help="run directory to score")
    parser.add_argument("--gold-dir", default=str(DEFAULT_GOLD_DIR))
    parser.add_argument(
        "--lock", help="benchmark lock (default: <gold-dir>/benchmark.lock.json)")
    parser.add_argument(
        "--manifest", help="gold manifest (default: <gold-dir>/gold_manifest.json)")
    parser.add_argument(
        "--references",
        help="gold references (default: <gold-dir>/gold_references.json)")
    parser.add_argument("--bars", default=str(DEFAULT_BARS))
    parser.add_argument(
        "--out", help="results.json path (default: <run>/results.json)")
    parser.add_argument(
        "--usd-per-gpu-hour", type=float, default=None,
        help="GPU rate; USD/1k frames is reported only when it is set")
    return parser.parse_args(argv)


def _fmt(value) -> str:
    return "n/a" if value is None else f"{value:.3f}"


def main(argv: list[str] | None = None) -> int:
    """Thin CLI: score one run, print the headline numbers, return an exit code."""
    args = _parse_args(argv)
    try:
        results = score_run(
            args.run, gold_dir=args.gold_dir, lock_path=args.lock,
            manifest_path=args.manifest, references_path=args.references,
            bars_path=args.bars, out_path=args.out,
            usd_per_gpu_hour=args.usd_per_gpu_hour)
    except (ValueError, OSError, RuntimeError) as exc:
        print(f"score_arm: {exc}", file=sys.stderr)
        return 2
    print(f"scored {results['run_id']} ({results['arm']}, "
          f"{results['split']}) at IoU {results['iou_threshold']}")
    for cls in results["classes"]:
        row = results["per_class"][cls]
        print(f"  {cls:<12} P={_fmt(row['precision'])} "
              f"R={_fmt(row['recall'])} F1={_fmt(row['f1'])} "
              f"tp={row['tp']} fp={row['fp']} fn={row['fn']}")
    print(f"  micro        F1={_fmt(results['micro']['f1'])}")
    for bar_id, bar in results["bars"].items():
        print(f"  {bar_id}: {'PASS' if bar['pass'] else 'FAIL'}")
    print(f"wrote {_results_path(Path(args.run), args.out)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
