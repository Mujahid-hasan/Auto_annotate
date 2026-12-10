#!/usr/bin/env python3
"""decide.py - the sealed-split decision (Task 5.3).

Reads every sealed ``results.json`` under a results root plus ``bars.json``,
re-verifies every artifact hash recorded in each ``results.json`` against the
file on disk, applies the pre-registered decision rule (plan Section 5.4) and
writes ``reports/experiments/DECISION.md``: the arm table, the Pareto front and
per-arm portability notes.

Decision rule (plan 5.4), as implemented:

- Gating: an arm passes when B1, B2, B3 and B5 all pass. B6 (cost) is
  recorded, never gated - it only ranks the arms that pass.
- Winner: among gating arms, the lowest ``gpu_s_per_frame``; ties go to the
  lower ``wall_s_per_frame``, then to the arm id so the outcome is
  deterministic.
- No gating arm: status ``no-deployment`` and every failed check's gap
  (actual vs required) is listed; the protocol may only be revised by ADR.
- Pareto front: maximise sealed micro-F1, minimise GPU-s/frame - the two axes
  of the plan's compare page (P3). Standard dominance: an arm is dominated
  when another is >= on both objectives and > on at least one.

``results.json`` is expected beside the run artifacts it hashes (score_arm's
default layout): ``run.json``, ``predictions.jsonl`` and ``summary.json`` in
its own directory, the gold files under ``--gold-dir`` and ``bars.json`` at
``--bars``.

Usage:
    python scripts/annotation/decide.py --results-root reports/experiments
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path

from experiment.record import validate_run_meta, validate_summary
from lock_benchmark import DEFAULT_BASE as DEFAULT_GOLD_DIR
from lock_benchmark import sha256_of
from score_arm import (RESULTS_SCHEMA_VERSION, SPLIT_PARTS, cost_metrics,
                       evaluate_bars)

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RESULTS_ROOT = ROOT / "reports" / "experiments"
DEFAULT_BARS = ROOT / "configs" / "experiments" / "bars.json"
DEFAULT_OUT = DEFAULT_RESULTS_ROOT / "DECISION.md"

RESULTS_FILE = "results.json"

# The split vocabulary score_arm accepts; everything but "sealed" is listed
# as ignored, anything else is an error.
KNOWN_SPLITS = tuple(SPLIT_PARTS) + ("custom",)

# The pre-registered gating bars (plan 5.2). B6 (cost) is recorded, never
# gated: it ranks the arms that pass.
GATING_BARS = ("B1", "B2", "B3", "B5")

# A percentile CI is only quoted as evidence when this share of the bootstrap
# draws kept a defined value. matching.MIN_CI_DRAWS = 2 is a floor, not proof.
MIN_CI_KEPT_SHARE = 0.9

# A passing check this close to its minimum is flagged "at risk" in the
# portability notes.
RISK_MARGIN = 0.05

# What a failed bar says about porting an arm to TAI (the stack is quoted from
# plan 5.4 in the report itself).
_BAR_TAI = {
    "B1": "recall: the proposer side (tiling coverage, per-class detector "
          "threshold, clustering)",
    "B2": "precision: the verifier side (gemma verify/relabel must reject "
          "false boxes)",
    "B3": "micro-F1: the pooled quality gate over both sides",
    "B5": "localization: box tightening and geometry",
}

_RULE_TEXT = (
    "Decision rule (plan 5.4): an arm is gating when it passes B1, B2, B3 "
    "and B5 on the sealed split (B6 cost is recorded, never gated). Among "
    "gating arms the winner has the lowest GPU-s/frame; ties break on wall "
    "s/frame, then arm id. With no gating arm the outcome is `no-deployment` "
    "and every failed bar's gap is listed below.")


# --- Reading and validating ------------------------------------------------

def _read_json(path: Path, what: str) -> dict:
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


def _number(where: str, value: object) -> float:
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value)):
        raise ValueError(f"{where}: expected a finite number, got {value!r}")
    return float(value)


def _number_or_none(where: str, value: object) -> float | None:
    if value is None:
        return None
    return _number(where, value)


def _check_ci(where: str, value: object) -> None:
    """``ci`` is optional metadata: validate what decide reads, tolerate keys."""
    if value is None:
        return
    if not isinstance(value, dict):
        raise ValueError(f"{where}: expected an object, got {value!r}")
    for metric, entry in value.items():
        if not isinstance(entry, dict):
            raise ValueError(
                f"{where}.{metric}: expected an object, got {entry!r}")
        interval = entry.get("interval")
        if interval is not None:
            if not isinstance(interval, list) or len(interval) != 2:
                raise ValueError(
                    f"{where}.{metric}.interval: expected [low, high] or "
                    f"null, got {interval!r}")
            for index, bound in enumerate(interval):
                _number(f"{where}.{metric}.interval[{index}]", bound)
        kept = entry.get("draws_kept")
        if kept is not None and (isinstance(kept, bool)
                                 or not isinstance(kept, int) or kept < 0):
            raise ValueError(
                f"{where}.{metric}.draws_kept: expected a non-negative "
                f"integer, got {kept!r}")


def _metric(where: str, row: dict, name: str) -> None:
    """A metric decide reads must exist - a missing key is not a null metric."""
    if name not in row:
        raise ValueError(f"{where}.{name}: missing")
    _number_or_none(f"{where}.{name}", row[name])


def _validate_results(path: Path, payload: dict) -> None:
    """Check the fields decide reads; the full schema is score_arm's."""
    schema = payload.get("schema")
    if schema != RESULTS_SCHEMA_VERSION:
        raise ValueError(
            f"{path}: schema {schema!r}, expected {RESULTS_SCHEMA_VERSION}")
    for name in ("run_id", "arm", "split"):
        value = payload.get(name)
        if not isinstance(value, str) or not value:
            raise ValueError(
                f"{path}: {name}: expected a non-empty string, got {value!r}")
    _number(f"{path}: iou_threshold", payload.get("iou_threshold"))
    per_class = payload.get("per_class")
    if not isinstance(per_class, dict) or not per_class:
        raise ValueError(
            f"{path}: per_class: expected a non-empty object, "
            f"got {per_class!r}")
    for cls, row in per_class.items():
        if not isinstance(row, dict):
            raise ValueError(
                f"{path}: per_class.{cls}: expected an object, got {row!r}")
        for metric in ("precision", "recall", "f1"):
            _metric(f"{path}: per_class.{cls}", row, metric)
        _check_ci(f"{path}: per_class.{cls}.ci", row.get("ci"))
    micro = payload.get("micro")
    if not isinstance(micro, dict):
        raise ValueError(f"{path}: micro: expected an object, got {micro!r}")
    for metric in ("precision", "recall", "f1"):
        _metric(f"{path}: micro", micro, metric)
    _check_ci(f"{path}: micro.ci", micro.get("ci"))
    if "mean_iou" not in payload:
        raise ValueError(f"{path}: mean_iou: missing")
    _number_or_none(f"{path}: mean_iou", payload["mean_iou"])
    tightness = payload.get("tightness")
    if not isinstance(tightness, dict):
        raise ValueError(
            f"{path}: tightness: expected an object, got {tightness!r}")
    _metric(f"{path}: tightness", tightness, "in_range_share")
    cost = payload.get("cost")
    if not isinstance(cost, dict):
        raise ValueError(f"{path}: cost: expected an object, got {cost!r}")
    for name in ("gpu_s_per_frame", "wall_s_per_frame"):
        if name not in cost:
            raise ValueError(f"{path}: cost.{name}: missing")
        _number_or_none(f"{path}: cost.{name}", cost[name])
    _number_or_none(f"{path}: cost.usd_rate_per_gpu_hour",
                    cost.get("usd_rate_per_gpu_hour"))
    bars = payload.get("bars")
    if not isinstance(bars, dict) or not bars:
        raise ValueError(
            f"{path}: bars: expected a non-empty object, got {bars!r}")
    missing = [bar_id for bar_id in GATING_BARS if bar_id not in bars]
    if missing:
        raise ValueError(
            f"{path}: bars: missing {', '.join(missing)} - the decision "
            f"gates on {', '.join(GATING_BARS)}")
    bootstrap = payload.get("bootstrap")
    if not isinstance(bootstrap, dict):
        raise ValueError(
            f"{path}: bootstrap: expected an object, got {bootstrap!r}")
    draws = bootstrap.get("draws")
    if isinstance(draws, bool) or not isinstance(draws, int) or draws < 1:
        raise ValueError(
            f"{path}: bootstrap.draws: expected a positive integer, "
            f"got {draws!r}")
    inputs = payload.get("inputs")
    if not isinstance(inputs, dict) or not inputs:
        raise ValueError(
            f"{path}: inputs: expected a non-empty object, got {inputs!r}")


# --- Artifact verification -------------------------------------------------

# Every input score_arm records in results.json; decide must locate (and
# therefore verify) all of them.
_KNOWN_INPUTS = (
    "bars_json", "benchmark_lock_json", "gold_manifest_json",
    "gold_references_json", "predictions_jsonl", "run_json", "summary_json",
)


def _input_path(name: str, run_dir: Path, gold_dir: Path,
                bars_path: Path) -> Path:
    """Where a results.json input name lives on disk.

    results.json records hashes, not paths, so the layout is resolved here:
    run artifacts beside results.json (score_arm's default), the gold files
    under the gold dir and the bars config where decide read it.
    """
    fixed = {
        "run_json": run_dir / "run.json",
        "predictions_jsonl": run_dir / "predictions.jsonl",
        "summary_json": run_dir / "summary.json",
        "gold_manifest_json": gold_dir / "gold_manifest.json",
        "gold_references_json": gold_dir / "gold_references.json",
        "benchmark_lock_json": gold_dir / "benchmark.lock.json",
        "bars_json": bars_path,
    }
    if name not in fixed:
        raise ValueError(
            f"inputs.{name}: unknown artifact - decide can only verify "
            f"{', '.join(sorted(fixed))}; extend _input_path for a new "
            "scorer input")
    return fixed[name]


def _verify_inputs(results_path: Path, payload: dict, *, gold_dir: Path,
                   bars_path: Path) -> dict[str, Path]:
    """Re-hash every artifact the results.json claims to have consumed.

    A results.json is only trusted when each recorded ``{sha256, bytes}`` pair
    still matches the file on disk; any mismatch raises ValueError naming the
    artifact and the file.
    """
    recorded = payload["inputs"]
    resolved: dict[str, Path] = {}
    for name in sorted(recorded):
        path = _input_path(name, results_path.parent, gold_dir, bars_path)
        entry = recorded[name]
        if not isinstance(entry, dict):
            raise ValueError(
                f"{results_path}: inputs.{name}: expected an object with "
                f"sha256 and bytes, got {entry!r}")
        digest = entry.get("sha256")
        size = entry.get("bytes")
        if (not isinstance(digest, str) or len(digest) != 64
                or any(char not in "0123456789abcdef"
                       for char in digest.lower())):
            raise ValueError(
                f"{results_path}: inputs.{name}.sha256: expected a sha256 "
                f"hex digest, got {digest!r}")
        if isinstance(size, bool) or not isinstance(size, int) or size < 0:
            raise ValueError(
                f"{results_path}: inputs.{name}.bytes: expected a "
                f"non-negative integer, got {size!r}")
        try:
            actual = sha256_of(path)
        except OSError as exc:
            raise ValueError(
                f"{results_path}: inputs.{name}: cannot read {path}: "
                f"{exc}") from exc
        if actual["sha256"] != digest.lower():
            raise ValueError(
                f"{results_path}: inputs.{name}: {path} sha256 is "
                f"{actual['sha256']}, recorded {digest}")
        if actual["bytes"] != size:
            raise ValueError(
                f"{results_path}: inputs.{name}: {path} is "
                f"{actual['bytes']} bytes, recorded {size}")
        resolved[name] = path
    missing = sorted(set(_KNOWN_INPUTS) - set(recorded))
    if missing:
        raise ValueError(
            f"{results_path}: inputs: missing {', '.join(missing)} - every "
            "artifact the decision relies on must be listed")
    return resolved


def _cross_check_run(results_path: Path, payload: dict,
                     inputs: dict[str, Path]) -> None:
    """results.json must describe the run.json and summary.json it hashes.

    The hashes prove the artifacts are genuine; parsing them proves the
    numbers in results.json are theirs. Without this a hand-edited
    results.json could flip the winner (a cheaper cost) or pull another
    split into the decision (a relabelled split) while every hash still
    matches.
    """
    run_json = inputs["run_json"]
    run_meta = _read_json(run_json, "run metadata")
    validate_run_meta(run_meta)
    for name in ("run_id", "arm", "split"):
        if run_meta[name] != payload[name]:
            raise ValueError(
                f"{results_path}: {name} {payload[name]!r} does not match "
                f"{run_json} ({run_meta[name]!r})")

    summary_json = inputs["summary_json"]
    summary = _read_json(summary_json, "run summary")
    validate_summary(summary)
    recorded = payload["cost"]
    recomputed = cost_metrics(summary, recorded.get("usd_rate_per_gpu_hour"))
    for name in ("gpu_s_per_frame", "wall_s_per_frame", "peak_vram_mb",
                 "usd_per_1k_frames", "usd_rate_per_gpu_hour"):
        if recomputed[name] != recorded.get(name):
            raise ValueError(
                f"{results_path}: cost.{name} {recorded.get(name)!r} does "
                f"not match {summary_json} ({recomputed[name]!r})")


def _check_bars_block(path: Path, payload: dict, bars_config: dict) -> None:
    """The recorded bar evaluation must be the one bars.json produces.

    Re-evaluated from the recorded metrics, so a hand-edited pass flag can
    never steer the winner rule while the metrics stay untouched.
    """
    computed = evaluate_bars(
        per_class=payload["per_class"], micro=payload["micro"],
        mean_iou_value=payload["mean_iou"],
        tightness_values=payload["tightness"], config=bars_config)
    recorded = payload["bars"]
    for bar_id in sorted(computed):
        if bar_id not in recorded:
            raise ValueError(
                f"{path}: bars.{bar_id}: missing - bars.json evaluates it but "
                "the results do not record it")
        if recorded[bar_id] != computed[bar_id]:
            raise ValueError(
                f"{path}: bars.{bar_id}: recorded {recorded[bar_id]!r} "
                f"disagrees with the bars.json evaluation {computed[bar_id]!r}")
    extra = sorted(set(recorded) - set(computed))
    if extra:
        raise ValueError(
            f"{path}: bars.{extra[0]}: not in bars.json - the recorded "
            "evaluation cannot be reproduced")


def _check_threshold(arms: list["ArmResult"], bars_config: dict,
                     bars_path: Path) -> None:
    """Every arm must have been scored at the threshold bars.json declares."""
    expected = bars_config.get("iou_threshold")
    if expected is None:
        return
    for arm in arms:
        actual = arm.payload["iou_threshold"]
        if actual != expected:
            raise ValueError(
                f"{arm.path}: iou_threshold {actual!r} disagrees with "
                f"{bars_path} ({expected!r}) - the arms were not scored at "
                "the same matching threshold")


# --- The loaded arm ---------------------------------------------------------

@dataclass(frozen=True)
class ArmResult:
    """One verified sealed results.json, ready for the decision."""

    path: Path
    run_id: str
    arm: str
    split: str
    payload: dict
    inputs: dict[str, Path]

    @property
    def bars(self) -> dict:
        return self.payload["bars"]

    @property
    def gating(self) -> dict[str, bool]:
        return {bar_id: self.bars[bar_id]["pass"] for bar_id in GATING_BARS}

    @property
    def passes_all(self) -> bool:
        return all(self.gating.values())

    @property
    def micro_f1(self) -> float | None:
        return self.payload["micro"]["f1"]

    @property
    def gpu_s_per_frame(self) -> float | None:
        return self.payload["cost"]["gpu_s_per_frame"]

    @property
    def wall_s_per_frame(self) -> float | None:
        return self.payload["cost"]["wall_s_per_frame"]


def collect_results(results_paths, *, bars_path: Path, gold_dir: Path,
                    bars_config: dict) -> tuple[list[ArmResult], list[dict]]:
    """Read, verify and deduplicate the sealed results; note the rest.

    Non-sealed results (pilot runs live in the same root) are returned in the
    ignored list with their split, never silently dropped.
    """
    paths = [Path(raw) for raw in results_paths]
    sealed: list[ArmResult] = []
    ignored: list[dict] = []
    seen: dict[str, Path] = {}
    for path in paths:
        payload = _read_json(path, "results")
        split = payload.get("split")
        if split != "sealed":
            if split not in KNOWN_SPLITS:
                raise ValueError(
                    f"{path}: split: expected one of "
                    f"{', '.join(KNOWN_SPLITS)}, got {split!r}")
            ignored.append({"path": str(path),
                            "run_id": payload.get("run_id"),
                            "split": split})
            continue
        _validate_results(path, payload)
        inputs = _verify_inputs(path, payload, gold_dir=gold_dir,
                                bars_path=bars_path)
        _cross_check_run(path, payload, inputs)
        _check_bars_block(path, payload, bars_config)
        arm = payload["arm"]
        if arm in seen:
            raise ValueError(
                f"{path}: arm {arm!r} already has sealed results at "
                f"{seen[arm]} - one sealed result per arm")
        seen[arm] = path
        sealed.append(ArmResult(path=path, run_id=payload["run_id"], arm=arm,
                                split=split, payload=payload,
                                inputs=inputs))
    if not sealed:
        raise ValueError(
            f"no sealed results.json found (read {len(paths)} results "
            "file(s)) - the decision needs sealed runs (plan 5.4)")
    ignored.sort(key=lambda row: row["path"])
    return sealed, ignored


# --- The pure decision ------------------------------------------------------

def _check(bar_id: str, subject: str, entry: object, *,
           actual_key: str = "value", required_key: str = "min") -> dict:
    """One threshold check of a recorded bar entry."""
    if not isinstance(entry, dict):
        raise ValueError(
            f"bars.{bar_id}.{subject}: expected an object, got {entry!r}")
    where = f"bars.{bar_id}.{subject}"
    actual = _number_or_none(f"{where}.{actual_key}", entry.get(actual_key))
    required = _number(f"{where}.{required_key}", entry.get(required_key))
    passed = entry.get("pass")
    if not isinstance(passed, bool):
        raise ValueError(f"{where}.pass: expected a boolean, got {passed!r}")
    return {
        "bar": bar_id,
        "subject": subject,
        "actual": actual,
        "required": required,
        "pass": passed,
        "margin": None if actual is None else actual - required,
    }


def _bar_checks(bars: dict) -> list[dict]:
    """Every individual threshold check of the recorded bars, in fixed order."""
    checks: list[dict] = []
    for bar_id in sorted(bars):
        row = bars[bar_id]
        if not isinstance(row, dict):
            raise ValueError(
                f"bars.{bar_id}: expected an object, got {row!r}")
        if bar_id in ("B1", "B2"):
            per_class = row.get("per_class")
            if not isinstance(per_class, dict):
                raise ValueError(
                    f"bars.{bar_id}.per_class: expected an object, "
                    f"got {per_class!r}")
            for cls in sorted(per_class):
                checks.append(_check(bar_id, cls, per_class[cls]))
        elif bar_id == "B3":
            checks.append(_check(bar_id, "micro_f1", row))
        elif bar_id == "B5":
            checks.append(_check(bar_id, "mean_iou", row.get("mean_iou")))
            checks.append(_check(
                bar_id, "tightness_in_range", row.get("tightness"),
                actual_key="share", required_key="min_share"))
        else:
            raise ValueError(
                f"bars.{bar_id}: decide does not know this bar; the gating "
                f"set is {', '.join(GATING_BARS)}")
    return checks


def _nearest(checks: list[dict]) -> dict | None:
    """The bar the arm is closest to crossing.

    With any failure that is the failure with the largest margin (closest to
    passing); otherwise the passing check with the smallest margin. A check
    whose metric is undefined (None) has no numeric margin, so it can never
    be the nearest one.
    """
    failed = [check for check in checks if not check["pass"]]
    if failed:
        return sorted(
            failed,
            key=lambda check: (
                check["margin"] is None,
                -(check["margin"] if check["margin"] is not None else 0.0),
                check["bar"], check["subject"]))[0]
    defined = [check for check in checks if check["margin"] is not None]
    if not defined:
        return None
    return min(defined,
               key=lambda check: (check["margin"], check["bar"],
                                  check["subject"]))


def _dominates(better: ArmResult, worse: ArmResult) -> bool:
    """Standard Pareto dominance on (max micro-F1, min GPU-s/frame)."""
    not_worse = (better.micro_f1 >= worse.micro_f1
                 and better.gpu_s_per_frame <= worse.gpu_s_per_frame)
    strictly_better = (better.micro_f1 > worse.micro_f1
                       or better.gpu_s_per_frame < worse.gpu_s_per_frame)
    return not_worse and strictly_better


def _pareto(arms: list[ArmResult]) -> tuple[list[str], dict[str, str],
                                           list[str]]:
    """The non-dominated arms, each dominated arm's dominator, and the rest."""
    def comparable(arm: ArmResult) -> bool:
        return arm.micro_f1 is not None and arm.gpu_s_per_frame is not None

    points = [arm for arm in arms if comparable(arm)]
    not_comparable = [arm.arm for arm in arms if not comparable(arm)]
    front: list[str] = []
    dominated: dict[str, str] = {}
    for arm in points:
        better = sorted(other.arm for other in points
                        if other is not arm and _dominates(other, arm))
        if better:
            dominated[arm.arm] = better[0]
        else:
            front.append(arm.arm)
    return front, dominated, not_comparable


def _summary(arm: ArmResult) -> dict:
    """The in-memory arm summary the decision and the report work from."""
    payload = arm.payload
    micro = payload["micro"]
    tightness = payload["tightness"]
    cost = payload["cost"]
    return {
        "arm": arm.arm,
        "run_id": arm.run_id,
        "path": str(arm.path),
        "inputs": {name: str(path)
                   for name, path in sorted(arm.inputs.items())},
        "bootstrap_draws": payload["bootstrap"]["draws"],
        "gates": arm.gating,
        "passes": arm.passes_all,
        "micro": {
            "precision": micro.get("precision"),
            "recall": micro.get("recall"),
            "f1": micro.get("f1"),
            "ci": micro.get("ci"),
        },
        "per_class": {
            cls: {
                "precision": row.get("precision"),
                "recall": row.get("recall"),
                "f1": row.get("f1"),
                "ci": row.get("ci"),
            }
            for cls, row in sorted(payload["per_class"].items())
        },
        "mean_iou": payload["mean_iou"],
        "tightness": {
            "n": tightness.get("n"),
            "median": tightness.get("median"),
            "p90": tightness.get("p90"),
            "in_range_share": tightness.get("in_range_share"),
        },
        "cost": {
            "gpu_s_per_frame": cost.get("gpu_s_per_frame"),
            "wall_s_per_frame": cost.get("wall_s_per_frame"),
            "peak_vram_mb": cost.get("peak_vram_mb"),
            "usd_per_1k_frames": cost.get("usd_per_1k_frames"),
        },
    }


def decide(arms: list[ArmResult]) -> dict:
    """Pure decision: arm summaries in, winner / Pareto front / status out.

    The winner rule is plan 5.4: gating arms only, lowest GPU-s/frame, ties on
    wall time and then arm id. With no gating arm the status is
    ``no-deployment``; either way every failed check is listed as a gap.
    """
    ordered = sorted(arms, key=lambda arm: arm.arm)
    summaries = {arm.arm: _summary(arm) for arm in ordered}
    gaps: list[dict] = []
    for arm in ordered:
        checks = _bar_checks(arm.payload["bars"])
        summaries[arm.arm]["nearest_bar"] = _nearest(checks)
        gaps.extend({"arm": arm.arm, **check}
                    for check in checks if not check["pass"])

    passing = [arm for arm in ordered if arm.passes_all]
    ranking: list[str] = []
    winner = None
    if passing:
        no_cost = [arm.arm for arm in passing
                   if arm.gpu_s_per_frame is None]
        if no_cost:
            raise ValueError(
                f"{', '.join(no_cost)}: passes every gating bar but records "
                "no gpu_s_per_frame - the 5.4 winner rule cannot rank it")
        ranked = sorted(
            passing,
            key=lambda arm: (
                arm.gpu_s_per_frame,
                math.inf if arm.wall_s_per_frame is None
                else arm.wall_s_per_frame,
                arm.arm))
        ranking = [arm.arm for arm in ranked]
        winner = ranked[0]

    pareto, dominated, not_comparable = _pareto(ordered)
    return {
        "status": "winner" if winner is not None else "no-deployment",
        "winner": None if winner is None else {
            "arm": winner.arm,
            "run_id": winner.run_id,
            "gpu_s_per_frame": winner.gpu_s_per_frame,
            "wall_s_per_frame": winner.wall_s_per_frame,
        },
        "ranking": ranking,
        "pareto": pareto,
        "dominated": dominated,
        "not_comparable": not_comparable,
        "gaps": gaps,
        "arms": [summaries[arm.arm] for arm in ordered],
    }


# --- DECISION.md ------------------------------------------------------------

def _fmt(value, digits: int = 3) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return str(value)
    return f"{value:.{digits}f}"


def _signed(value) -> str:
    return "n/a" if value is None else f"{value:+.3f}"


def _pass(value) -> str:
    if value is True:
        return "PASS"
    if value is False:
        return "FAIL"
    return "n/a"


def _metric_ci(ci: object, name: str) -> dict | None:
    """One named CI entry, tolerating a missing or non-object ``ci``."""
    if not isinstance(ci, dict):
        return None
    entry = ci.get(name)
    return entry if isinstance(entry, dict) else None


def _ci_reliable(kept, draws) -> bool:
    return (isinstance(kept, int) and not isinstance(kept, bool)
            and isinstance(draws, int) and kept >= MIN_CI_KEPT_SHARE * draws)


def _ci_quote(entry: dict | None, draws: int) -> str:
    """The CI part of a sentence, or an explicit statement it is no evidence."""
    if entry is None:
        return "missing"
    interval = entry.get("interval")
    kept = entry.get("draws_kept")
    kept_text = (f"{kept}/{draws} draws"
                 if isinstance(kept, int) and not isinstance(kept, bool)
                 else "draws unknown")
    if interval is None:
        return f"unavailable ({kept_text})"
    low, high = interval
    if not _ci_reliable(kept, draws):
        return f"unreliable ({kept_text}): [{_fmt(low)}, {_fmt(high)}]"
    return f"[{_fmt(low)}, {_fmt(high)}]"


def _ci_cell(entry: dict | None, draws: int) -> str:
    """A labelled CI quote for the arms table."""
    return f"CI {_ci_quote(entry, draws)}"


def _unreliable_ci(summary: dict) -> list[str]:
    """Every defined CI that kept too few bootstrap draws to be quoted."""
    draws = summary["bootstrap_draws"]
    found: list[str] = []

    def collect(name: str, entry: object) -> None:
        if not isinstance(entry, dict):
            return
        kept = entry.get("draws_kept")
        if (isinstance(kept, bool) or not isinstance(kept, int)
                or kept == 0 or _ci_reliable(kept, draws)):
            return
        text = f"{name} kept {kept}/{draws} draws"
        interval = entry.get("interval")
        if isinstance(interval, list) and len(interval) == 2:
            text += f" (interval [{_fmt(interval[0])}, {_fmt(interval[1])}])"
        found.append(text)

    micro_ci = summary["micro"].get("ci")
    if isinstance(micro_ci, dict):
        for metric in sorted(micro_ci):
            collect(f"micro.{metric}", micro_ci[metric])
    for cls, row in summary["per_class"].items():
        row_ci = row.get("ci")
        if isinstance(row_ci, dict):
            for metric in sorted(row_ci):
                collect(f"per_class.{cls}.{metric}", row_ci[metric])
    return found


def _portability_lines(summary: dict) -> list[str]:
    """Per-arm notes: what the sealed evidence says about porting to TAI."""
    lines: list[str] = []
    gates = summary["gates"]
    lines.append("- Gates: " + ", ".join(
        f"{bar} {_pass(gates.get(bar))}" for bar in GATING_BARS) + ".")
    nearest = summary.get("nearest_bar")
    if nearest:
        at_risk = (nearest["pass"] and nearest["margin"] is not None
                   and nearest["margin"] <= RISK_MARGIN)
        suffix = " - at risk: the margin is small" if at_risk else ""
        lines.append(
            f"- Nearest bar: {nearest['bar']} {nearest['subject']} "
            f"{_fmt(nearest['actual'])} vs >= {_fmt(nearest['required'])} "
            f"(margin {_signed(nearest['margin'])}){suffix}.")
    micro = summary["micro"]
    lines.append(
        f"- Evidence: micro-F1 {_fmt(micro['f1'])} with CI "
        f"{_ci_quote(_metric_ci(micro.get('ci'), 'f1'), summary['bootstrap_draws'])}"
        f"; mIoU {_fmt(summary['mean_iou'])}; tightness in range "
        f"{_fmt(summary['tightness']['in_range_share'])} "
        f"(median {_fmt(summary['tightness']['median'])}, "
        f"P90 {_fmt(summary['tightness']['p90'])}).")
    unreliable = _unreliable_ci(summary)
    if unreliable:
        lines.append("- CI reliability: " + "; ".join(unreliable)
                     + " - unreliable, do not quote as portability evidence.")
    else:
        lines.append(
            f"- CI reliability: every defined interval kept at least "
            f"{int(MIN_CI_KEPT_SHARE * 100)}% of its "
            f"{summary['bootstrap_draws']} bootstrap draws.")
    cost = summary["cost"]
    usd = ("no GPU rate configured"
           if cost["usd_per_1k_frames"] is None
           else f"USD {_fmt(cost['usd_per_1k_frames'], 2)}/1k frames")
    lines.append(
        f"- Cost: {_fmt(cost['gpu_s_per_frame'])} GPU-s/frame, "
        f"{_fmt(cost['wall_s_per_frame'])} wall s/frame, peak VRAM "
        f"{_fmt(cost['peak_vram_mb'], 0)} MB, {usd}.")
    failed = [bar for bar in GATING_BARS if not gates.get(bar)]
    if not failed:
        lines.append(
            "- Portable to TAI: yes as far as the sealed evidence goes - "
            "every gating bar clears; re-check the margins above when the "
            "TAI components are swapped in.")
    else:
        detail = "; ".join(f"{bar} ({_BAR_TAI.get(bar, 'unknown side')})"
                           for bar in failed)
        lines.append(
            f"- Portable to TAI: not as-is - {detail}. Re-tune that TAI "
            "component or drop the arm.")
    return lines


def render_decision(decision: dict) -> str:
    """Render DECISION.md; deterministic - it holds no timestamp."""
    lines: list[str] = []
    add = lines.append
    arms = decision["arms"]
    winner = decision["winner"]

    add("# DECISION - whole-frame auto-annotation arms")
    add("")
    add(_RULE_TEXT)
    add("")
    add("## Outcome")
    add("")
    if winner is None:
        add("**No deployment.** No sealed arm passes every gating bar "
            "(B1, B2, B3, B5). The protocol may only be revised by ADR "
            "(plan 5.4). Every arm's gap to each failed bar is listed below.")
    else:
        add(f"**Winner: {winner['arm']}** (`{winner['run_id']}`) - "
            f"{_fmt(winner['gpu_s_per_frame'])} GPU-s/frame, "
            f"{_fmt(winner['wall_s_per_frame'])} wall s/frame.")
        if len(decision["ranking"]) > 1:
            add("")
            add("Order among gating arms (lowest cost first): "
                + " > ".join(decision["ranking"]) + ".")
    add("")

    add("## Arms")
    add("")
    add("| Arm | Run | B1 | B2 | B3 | B5 | Gates | micro-F1 (95% CI) "
        "| mIoU | tight in range | GPU-s/frame | wall s/frame "
        "| peak VRAM MB | USD/1k frames |")
    add("|" + "---|" * 14)
    for row in arms:
        gates = row["gates"]
        micro_ci = _ci_cell(
            _metric_ci(row["micro"].get("ci"), "f1"), row["bootstrap_draws"])
        add("| " + " | ".join([
            row["arm"],
            f"`{row['run_id']}`",
            _pass(gates.get("B1")),
            _pass(gates.get("B2")),
            _pass(gates.get("B3")),
            _pass(gates.get("B5")),
            "PASS" if row["passes"] else "FAIL",
            f"{_fmt(row['micro']['f1'])} {micro_ci}",
            _fmt(row["mean_iou"]),
            _fmt(row["tightness"]["in_range_share"]),
            _fmt(row["cost"]["gpu_s_per_frame"]),
            _fmt(row["cost"]["wall_s_per_frame"]),
            _fmt(row["cost"]["peak_vram_mb"], 0),
            _fmt(row["cost"]["usd_per_1k_frames"], 2),
        ]) + " |")
    add("")
    add("B1, B2, B3 and B5 are the gating bars; cost (B6) is recorded, never "
        "gated. `n/a` is an undefined metric - a null metric fails its bar.")
    add("")

    add("## Pareto front")
    add("")
    add("Objectives: maximise sealed micro-F1, minimise GPU-s/frame (the two "
        "axes of the plan's compare page, P3). An arm dominates another when "
        "it is at least as good on both and strictly better on one; the front "
        "is every arm no other arm dominates.")
    add("")
    add(f"- On the front: {', '.join(decision['pareto']) or 'none'}")
    dominated = decision["dominated"]
    if dominated:
        add("- Dominated: " + ", ".join(
            f"{arm} (by {by})" for arm, by in sorted(dominated.items())))
    if decision["not_comparable"]:
        add("- Not comparable (undefined micro-F1 or cost): "
            + ", ".join(decision["not_comparable"]))
    add("")

    add("## Gaps to the bars")
    add("")
    add("`margin = actual - required`: a negative margin is how far an arm "
        "is from passing, and `n/a` marks an undefined metric.")
    add("")
    gaps = decision["gaps"]
    if not gaps:
        add("- None: every sealed arm passes every gating bar.")
    else:
        add("| Arm | Bar | Check | Actual | Required | Margin |")
        add("|---|---|---|---|---|---|")
        for gap in gaps:
            add(f"| {gap['arm']} | {gap['bar']} | {gap['subject']} "
                f"| {_fmt(gap['actual'])} | {_fmt(gap['required'])} "
                f"| {_signed(gap['margin'])} |")
    add("")

    add("## Portability notes")
    add("")
    add("TAI stack (plan 5.4): Flask server; queue -> handler -> infer -> "
        "upload; v6 tiling + per-class YOLO proposers + clustering + gemma "
        "verify/relabel. The plan fixes no per-component checklist, so each "
        "note states what the sealed evidence supports: a failed bar names "
        "the TAI side that must be re-tuned before porting.")
    add("")
    for row in arms:
        add(f"### {row['arm']} - `{row['run_id']}`")
        add("")
        lines.extend(_portability_lines(row))
        add("")

    add("## Verified inputs")
    add("")
    add("Every `{sha256, bytes}` pair recorded in each sealed `results.json` "
        "was re-hashed from disk and matched (results.json is expected beside "
        "the run artifacts it hashes).")
    add("")
    for row in arms:
        add(f"- {row['arm']} `{row['run_id']}`:")
        for name, path in sorted(row["inputs"].items()):
            add(f"  - `{name}` - `{path}`")
    add("")

    ignored = decision.get("ignored") or []
    if ignored:
        add("## Ignored results")
        add("")
        add("Only sealed results enter the decision (plan 5.4); these were "
            "read and skipped:")
        add("")
        for row in ignored:
            add(f"- `{row.get('run_id') or row['path']}` "
                f"(split `{row.get('split')}`, `{row['path']}`).")
        add("")
    return "\n".join(lines)


def write_decision(path: Path, text: str) -> None:
    """Write the report with LF endings, creating its directory."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


# --- Wiring -----------------------------------------------------------------

def run_decision(results_paths, *, bars_path=DEFAULT_BARS,
                 gold_dir=DEFAULT_GOLD_DIR, out_path=DEFAULT_OUT) -> dict:
    """Read, verify, decide and write DECISION.md; returns the decision."""
    bars_path = Path(bars_path)
    gold_dir = Path(gold_dir)
    out_path = Path(out_path)
    bars_config = _read_json(bars_path, "bars config")
    arms, ignored = collect_results(
        list(results_paths), bars_path=bars_path, gold_dir=gold_dir,
        bars_config=bars_config)
    _check_threshold(arms, bars_config, bars_path)
    decision = decide(arms)
    decision["ignored"] = ignored
    write_decision(out_path, render_decision(decision))
    return decision


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--results-root", default=str(DEFAULT_RESULTS_ROOT),
        help="directory whose */results.json are read")
    parser.add_argument(
        "--results", nargs="+",
        help="explicit results.json paths (overrides --results-root)")
    parser.add_argument("--bars", default=str(DEFAULT_BARS))
    parser.add_argument("--gold-dir", default=str(DEFAULT_GOLD_DIR))
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    return parser.parse_args(argv)


def _results_paths(args: argparse.Namespace) -> list[Path]:
    if args.results:
        return [Path(path) for path in args.results]
    root = Path(args.results_root)
    paths = sorted(root.glob(f"*/{RESULTS_FILE}"))
    if not paths:
        raise ValueError(f"{root}: no */{RESULTS_FILE} found")
    return paths


def main(argv: list[str] | None = None) -> int:
    """Thin CLI: decide over sealed results, print the outcome, exit code."""
    args = _parse_args(argv)
    try:
        paths = _results_paths(args)
        decision = run_decision(
            paths, bars_path=args.bars, gold_dir=args.gold_dir,
            out_path=args.out)
    except (ValueError, OSError) as exc:
        print(f"decide: {exc}", file=sys.stderr)
        return 2
    if decision["winner"] is None:
        print("decision: no-deployment - no arm passes every gating bar")
    else:
        print(f"decision: winner {decision['winner']['arm']} "
              f"({decision['winner']['run_id']})")
    print(f"pareto front: {', '.join(decision['pareto']) or 'none'}")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
