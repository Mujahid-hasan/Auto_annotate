#!/usr/bin/env python3
"""Ticket 11: score the measurement matrix, curves, arm selection, hard gates.

Labels join LOCALLY from mapping_working.json after every reply exists; nothing
here is sent anywhere and the held-back side is never read. The loader proves
the joins before any arithmetic: measurement_run.json's manifest hash must match
manifest_working.jsonl, every mapping row must carry the manifest's sha256, and
every measurement row must carry the run's prompt hash and temperature.

The dial is mechanical per plan §8 (minimum touches among thresholds with
FA <= 1%, ties to lowest). The arm winner is pre-registered (plan §5): among
arms meeting FA <= 1% at their own dial, minimum touches, tie -> lower prompt
token cost. Two fail-closed gates decide whether a carry-forward record may
exist at all: confidence separation (plan §7) and false rejects at the dial
against the owner's ceiling (plan §9).
"""
import argparse
import csv
import hashlib
import json
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import NamedTuple, Optional

import pipeline
from discovery_analysis import normalize_seen
from scoring import (
    FA_DECISION_LIMIT,
    baseline_scores,
    fr_at_dial,
    rate,
    recommend_dial,
    score,
    select_arm,
    separation_check,
    sweep,
    uncertain_cause,
)

# These globals remain only for compatibility with the direct loader tests.
# The reusable score_run seam receives every dependency explicitly.
BASE = CTX = None
COLUMNS = ("twins-allowed", "strict")
CARRIED_COLUMN = "twins-allowed"
EXIT_GATE = 1


class ScoreError(RuntimeError):
    """Fail-closed scoring refusal: the inputs or the gates refuse to proceed."""


class ScoreResult(NamedTuple):
    success: bool
    scores: dict
    refusals: list[str]
    carry_forward: Optional[dict]


def configure(ctx):
    global BASE, CTX
    CTX = ctx
    BASE = ctx.out_dir


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_and_validate(measurement_dir: Path, working_source_dir: Path, prompt_manifest: Path):
    """Join measurement log, run metadata, prompt manifest and local labels."""
    run = json.loads((measurement_dir / "measurement_run.json").read_text(encoding="utf-8"))
    prompts = json.loads(prompt_manifest.read_text(encoding="utf-8"))
    for arm, run_hash in run["prompt_sha256"].items():
        key = "arm_" + arm.rsplit("-", 1)[-1]
        if prompts.get(key, {}).get("prompt_sha256") != run_hash:
            raise ScoreError(f"prompt manifest hash differs from the run for {arm}")
    arms = tuple(run["matrix"]["arms"])
    if sha256(working_source_dir / "manifest_working.jsonl") != run["manifest_sha256"]:
        raise ScoreError("manifest hash differs from the measurement run metadata")

    manifest_rows = [
        json.loads(line) for line in
        (working_source_dir / "manifest_working.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    manifest = {row["crop_id"]: row for row in manifest_rows}
    mapping = {
        e["crop_id"]: e for e in
        json.loads((working_source_dir / "mapping_working.json").read_text(encoding="utf-8"))["entries"]
    }
    if set(mapping) != set(manifest):
        raise ScoreError("mapping and manifest crop sets differ")
    for crop_id, entry in mapping.items():
        if entry.get("sha256") != manifest[crop_id].get("sha256"):
            raise ScoreError(
                f"mapping and manifest sha256 differ for crop {crop_id}")
    examples = json.loads((working_source_dir / "mapping_examples.json").read_text(encoding="utf-8"))
    example_images = {e["image"] for e in examples["entries"]}

    matrix = run["matrix"]
    expected = matrix.get("expected_pairs", len(manifest) * len(arms))
    if not matrix.get("complete") or expected != len(manifest) * len(arms):
        raise ScoreError(
            "measurement matrix is not complete: scoring refuses a partial matrix")

    rows = [
        json.loads(line) for line in
        (measurement_dir / "measurement.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    pairs = {(row["crop_id"], row["arm"]) for row in rows}
    if len(rows) != expected or len(pairs) != expected:
        raise ScoreError(
            f"expected {expected} unique (crop, arm) records, "
            f"got {len(rows)} rows / {len(pairs)} pairs")
    if {row["crop_id"] for row in rows} != set(manifest):
        raise ScoreError("measurement crop set differs from the working manifest")

    items = {arm: [] for arm in arms}
    token_totals = {arm: 0 for arm in arms}
    for row in rows:
        arm = row["arm"]
        if arm not in items:
            raise ScoreError(f"unknown arm {arm}")
        if not row.get("reply_json_ok"):
            raise ScoreError(
                f"invalid JSON reply at {row['crop_id']} {arm}; zero tolerated")
        if not row.get("fits_context"):
            raise ScoreError(
                f"window overflow at {row['crop_id']} {arm}; zero tolerated")
        if row["prompt_sha256"] != run["prompt_sha256"][arm]:
            raise ScoreError(
                f"prompt hash mismatch at {row['crop_id']} {arm}")
        if row["temperature"] != run["temperature"]:
            raise ScoreError(
                f"temperature mismatch at {row['crop_id']} {arm}")
        try:
            reply = json.loads(row["raw"])
        except (ValueError, TypeError):
            raise ScoreError(f"invalid JSON reply at {row['crop_id']} {arm}")
        if not isinstance(reply, dict):
            raise ScoreError(f"invalid JSON reply at {row['crop_id']} {arm}")
        if reply.get("verdict") not in ("good", "bad", "uncertain"):
            raise ScoreError(f"unknown verdict at {row['crop_id']} {arm}")
        confidence = reply.get("confidence")
        if not isinstance(confidence, (int, float)) or not 0.0 <= confidence <= 1.0:
            raise ScoreError(
                f"confidence out of range at {row['crop_id']} {arm}")
        entry = mapping[row["crop_id"]]
        if entry["status"] not in ("good", "bad"):
            raise ScoreError(f"unscorable status at {row['crop_id']}")
        items[arm].append({
            "crop_id": row["crop_id"],
            "file": row["file"],
            "image": entry["image"],
            "box_index": entry["box_index"],
            "source": entry["image"].split("/")[1],
            "status": entry["status"],
            "verdict": reply["verdict"],
            "confidence": confidence,
            "seen_class": reply.get("seen_class"),
            "reason": reply.get("reason"),
            "checklist": reply.get("checklist"),
            "prompt_tokens": row["prompt_tokens"],
        })
        token_totals[arm] += row["prompt_tokens"]

    for arm in arms:
        items[arm].sort(key=lambda i: i["crop_id"])
        if len(items[arm]) != len(manifest):
            raise ScoreError(
                f"{arm} has {len(items[arm])} records, expected {len(manifest)}")
    token_costs = {arm: token_totals[arm] / len(items[arm]) for arm in arms}
    return run, items, example_images, token_costs


def column_items(items, column, example_images):
    """Plan §9 columns: twins-allowed keeps every crop; strict drops examples."""
    if column == "twins-allowed":
        return items
    return [i for i in items if i["image"] not in example_images]


def uncertain_split(items, class_name):
    causes = defaultdict(list)
    for i in items:
        if i["verdict"] == "uncertain":
            causes[uncertain_cause(i["checklist"], i["seen_class"], class_name)].append(
                i["crop_id"])
    n = len(items)
    return {
        "n_uncertain": sum(len(v) for v in causes.values()),
        "causes": {
            cause: {"count": len(ids), "of_all_crops": rate(len(ids), n), "crop_ids": ids}
            for cause, ids in sorted(causes.items())
        },
    }


def raw_false_accepts(items):
    """Every bad crop called good, at any confidence (plan §7's raw set)."""
    return [
        {
            "crop_id": i["crop_id"],
            "file": i["file"],
            "confidence": i["confidence"],
            "seen_class": normalize_seen(i["seen_class"]),
            "verdict": i["verdict"],
        }
        for i in items if i["status"] == "bad" and i["verdict"] == "good"
    ]


def score_run(
    measurement_dir: Path,
    working_source_dir: Path,
    prompt_manifest: Path,
    output_dir: Path,
    ticket_metadata: dict,
) -> ScoreResult:
    """Execute the scoring pipeline as a reusable seam."""
    run, items, example_images, token_costs = load_and_validate(
        measurement_dir, working_source_dir, prompt_manifest)
    class_name = ticket_metadata["class_name"]
    arms = tuple(run["matrix"]["arms"])
    curves, scores_arms = {}, {}
    for arm in arms:
        scores_arms[arm] = {}
        for column in COLUMNS:
            sub = column_items(items[arm], column, example_images)
            rows = sweep(sub)
            curves[(arm, column)] = rows
            decision = recommend_dial(rows, FA_DECISION_LIMIT)
            threshold = decision["threshold"]
            scores_arms[arm][column] = {
                "population": {
                    "n_all": len(sub),
                    "n_good": sum(1 for i in sub if i["status"] == "good"),
                    "n_bad": sum(1 for i in sub if i["status"] == "bad"),
                },
                "raw_threshold_0": score(sub, 0.0),
                "uncertain": uncertain_split(sub, class_name),
                "baselines": baseline_scores(sub),
                "dial": {
                    "decision_1pct": decision,
                    "informational_2pct": recommend_dial(rows, 0.02),
                    "informational_3pct": recommend_dial(rows, 0.03),
                },
                "gates_at_dial": {
                    "separation": separation_check(sub, threshold)
                    if threshold is not None else None,
                    "false_rejects": fr_at_dial(sub, threshold)
                    if threshold is not None else None,
                },
                "raw_false_accepts": raw_false_accepts(sub),
            }

    for column in COLUMNS:
        base = column_items(items[arms[0]], column, example_images)
        for name, row in baseline_scores(base).items():
            curves[(f"baseline-{name.replace('_', '-')}", column)] = [row]

    selection = select_arm(
        {arm: scores_arms[arm][CARRIED_COLUMN]["dial"]["decision_1pct"] for arm in arms},
        token_costs)

    gap = {}
    for arm in arms:
        twin = scores_arms[arm]["twins-allowed"]["dial"]["decision_1pct"]
        strict = scores_arms[arm]["strict"]["dial"]["decision_1pct"]
        gap[arm] = {
            "twins_threshold": twin.get("threshold"),
            "strict_threshold": strict.get("threshold"),
            "twins_touches": (twin.get("touches") or {}).get("rate"),
            "strict_touches": (strict.get("touches") or {}).get("rate"),
            "twins_fa": (twin.get("false_accept") or {}).get("rate"),
            "strict_fa": (strict.get("false_accept") or {}).get("rate"),
            "twins_classification": twin.get("classification"),
            "strict_classification": strict.get("classification"),
        }

    rule = c_arm_rule(scores_arms)
    winner = selection["arm"]
    refusals = []
    if winner is None:
        separation = false_rejects = None
        refusals.append("no arm meets the false-accept limit at any threshold")
    else:
        carried = scores_arms[winner][CARRIED_COLUMN]["gates_at_dial"]
        separation = carried["separation"]
        false_rejects = carried["false_rejects"]
        if not separation["ok"]:
            refusals.append(
                f"separation: {len(separation['violations'])} raw false accept(s) "
                f"at/above the dial {separation['dial']}")
        if false_rejects["breach"]:
            refusals.append(
                f"false rejects {false_rejects['numerator']}"
                f"/{false_rejects['denominator']} exceed the "
                f"{false_rejects['ceiling']:.0%} ceiling")

    carry_forward = None
    if winner is not None and not refusals:
        carry_forward = {
            "generated_by": "scripts/score_measurement.py",
            "ticket": ticket_metadata.get("ticket_id", "11-score-and-gates"),
            "date": ticket_metadata.get("date") or date.today().isoformat(),
            "class": class_name,
            "arm": winner,
            "column": CARRIED_COLUMN,
            "dial": {
                "threshold": selection["threshold"],
                "classification": selection["classification"],
                "touches": selection["touches"],
                "false_accept": selection["false_accept"],
                "fa_limit": selection["fa_limit"],
            },
            "prompt": prompt_record(winner, run, prompt_manifest),
            "gates": {"separation": separation, "false_rejects": false_rejects},
            "strict_report_at_own_dial": scores_arms[winner]["strict"]["dial"]["decision_1pct"],
            "source_hashes": source_hashes(
                working_source_dir, measurement_dir, prompt_manifest),
            "scope": "the only configuration ticket 14 may send",
        }

    scores = {
        "generated_by": "scripts/score_measurement.py",
        "ticket": ticket_metadata.get("ticket_id", "11-score-and-gates"),
        "date": ticket_metadata.get("date") or date.today().isoformat(),
        "class": class_name,
        "label_source": "mapping_working.json (local join only)",
        "inputs": source_hashes(
            working_source_dir, measurement_dir, prompt_manifest),
        "scope": f"working set only; the sealed {run['held_back_boxes_never_read']} "
                 "are never read here",
        "working": {
            "n_crops": len(items[arms[0]]),
            "n_good": sum(1 for i in items[arms[0]] if i["status"] == "good"),
            "n_bad": sum(1 for i in items[arms[0]] if i["status"] == "bad"),
            "held_back_boxes_never_read": run["held_back_boxes_never_read"],
        },
        "columns": list(COLUMNS),
        "token_cost": token_costs,
        "strict_dropped_crop_ids": sorted(
            i["crop_id"] for i in items[arms[0]] if i["image"] in example_images),
        "arms": scores_arms,
        "twins_strict_gap_at_recommended_dial": gap,
        "selection": selection,
        "c_arm_rule": rule,
        "gates": {
            "separation": separation,
            "false_rejects": false_rejects,
            "carry_forward_written": carry_forward is not None,
            "refusals": refusals,
        },
        "carry_forward": carry_forward,
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    write_curve(curves, output_dir)
    (output_dir / "scores.json").write_text(json.dumps(scores, indent=2) + "\n", encoding="utf-8")
    carry_path = output_dir / "carry_forward.json"
    if carry_forward is not None:
        carry_path.write_text(json.dumps(carry_forward, indent=2) + "\n", encoding="utf-8")
    elif carry_path.exists():
        carry_path.unlink()

    return ScoreResult(carry_forward is not None, scores, refusals, carry_forward)


def write_curve(curves, output_dir):
    """Every threshold for every arm and column, plus the trivial baselines."""
    fields = ["arm", "column", "threshold", "n_all", "n_good", "n_bad", "n_flagged",
              "n_auto_accept", "n_auto_reject"]
    for metric in ("false_accept", "false_reject", "flag", "coverage", "touches"):
        fields += [f"{metric}_num", f"{metric}_den", f"{metric}_rate",
                   f"{metric}_wilson_lo", f"{metric}_wilson_hi"]
    with open(output_dir / "curve.csv", "w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(fields)
        for (arm, column), rows in curves.items():
            for row in rows:
                line = [arm, column] + [row[k] for k in fields[2:9]]
                for metric in ("false_accept", "false_reject", "flag", "coverage", "touches"):
                    m = row[metric]
                    lo, hi = m["wilson95"] if m["wilson95"] else ("", "")
                    line += [m["numerator"], m["denominator"],
                             f"{m['rate']:.6f}" if m["rate"] is not None else "",
                             f"{lo:.6f}" if lo != "" else "",
                             f"{hi:.6f}" if hi != "" else ""]
                writer.writerow(line)


def prompt_record(arm, run, prompt_manifest):
    """The carried prompt's file and hash, re-verified against run metadata."""
    prompts = json.loads(prompt_manifest.read_text(encoding="utf-8"))
    key = "arm_" + arm.rsplit("-", 1)[-1]
    entry = prompts.get(key)
    if not entry:
        raise ScoreError(f"prompts.json has no entry for {arm}")
    if entry.get("prompt_sha256") != run["prompt_sha256"][arm]:
        raise ScoreError(f"prompts.json prompt hash differs from the run for {arm}")
    return {
        "arm": arm,
        "name": entry.get("name"),
        "file": entry.get("file"),
        "sha256": entry["prompt_sha256"],
    }


def source_hashes(working_source_dir, measurement_dir, prompt_manifest=None):
    prompt_manifest = prompt_manifest or working_source_dir / "prompts.json"
    return {
        "measurement_sha256": sha256(measurement_dir / "measurement.jsonl"),
        "measurement_run_sha256": sha256(measurement_dir / "measurement_run.json"),
        "manifest_sha256": sha256(working_source_dir / "manifest_working.jsonl"),
        "mapping_sha256": sha256(working_source_dir / "mapping_working.json"),
        "examples_sha256": sha256(working_source_dir / "mapping_examples.json"),
        "prompts_sha256": sha256(prompt_manifest),
    }


def c_arm_rule(scores_arms, column=CARRIED_COLUMN):
    """Plan §4, informational: C inherits the template only with >= 5pp fewer touches."""
    def dial(arm):
        return (scores_arms.get(arm, {}).get(column, {})
                .get("dial", {}).get("decision_1pct"))

    def touches(entry):
        return (entry or {}).get("touches", {}).get("rate")

    b, c = dial("arm-b"), dial("arm-c")
    b_touches, c_touches = touches(b), touches(c)
    if b_touches is None or c_touches is None:
        return {
            "column": column,
            "template_default": "arm-b",
            "reason": "B or C has no FA-qualified dial; plan §4 default stands",
            "threshold_pp": 5.0,
        }
    delta_pp = (b_touches - c_touches) * 100
    return {
        "column": column,
        "basis": "C carries forward only if >= 5pp fewer touches than B at their own dials",
        "arm_b": {"arm": "arm-b", "threshold": b["threshold"], "touches": b["touches"]},
        "arm_c": {"arm": "arm-c", "threshold": c["threshold"], "touches": c["touches"]},
        "delta_touches_pp": delta_pp,
        "threshold_pp": 5.0,
        "template_default": "arm-c" if delta_pp >= 5.0 else "arm-b",
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    pipeline.add_class_args(ap)
    ap.add_argument("--date", default=None,
                    help="override the scores.json date (byte-identical regression)")
    args = ap.parse_args(argv)
    ctx = pipeline.context_from_args(args)
    configure(ctx)

    measurement_dir = ctx.out_dir
    try:
        res = score_run(
            measurement_dir=measurement_dir,
            working_source_dir=measurement_dir,
            prompt_manifest=measurement_dir / "prompts.json",
            output_dir=measurement_dir,
            ticket_metadata={
                "ticket_id": "11-score-and-gates",
                "date": args.date,
                "class_name": ctx.class_name,
            },
        )
    except (FileNotFoundError, KeyError, ScoreError, ValueError) as exc:
        print(f"FATAL: {exc}")
        return EXIT_GATE

    selection = res.scores["selection"]
    separation = res.scores["gates"]["separation"]
    false_rejects = res.scores["gates"]["false_rejects"]
    rule = res.scores["c_arm_rule"]
    print(f"Selection (plan §5): {selection['arm'] or 'none'} "
          f"eligible={selection['eligible']}")
    if separation is not None:
        verdict = "PASS" if separation["ok"] else "FAIL"
        print(f"Separation gate (plan §7): {verdict} — "
              f"{separation['n_false_accepts']} raw false accept(s), "
              f"{len(separation['violations'])} at/above dial "
              f"{separation['dial']}")
    if false_rejects is not None:
        verdict = "BREACH" if false_rejects["breach"] else "PASS"
        print(f"False rejects at dial (plan §9): {verdict} — "
              f"{false_rejects['numerator']}/{false_rejects['denominator']} "
              f"against the {false_rejects['ceiling']:.0%} ceiling")
    print(f"C-arm rule (plan §4): template default {rule['template_default']}")

    if not res.success:
        print("FATAL: carry-forward refused — " + "; ".join(res.refusals))
        print("REPORT TO OWNER: no sealed opening; no carry-forward record was written.")
        print("Wrote scores.json, curve.csv (evidence preserved)")
        return EXIT_GATE
    
    print("Wrote scores.json, curve.csv, carry_forward.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

