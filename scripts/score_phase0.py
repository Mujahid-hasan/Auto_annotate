#!/usr/bin/env python3
"""Ticket 08: score the measurement log and sweep the dial. No server, no GPU.

Labels join LOCALLY from mapping_working.json after the replies exist; nothing
here is sent anywhere and the held-back side is never read. Outputs per plan §8:
scores.json, curve.csv, review_queue.csv, false_accepts_by_category.csv and
contact sheets under inspect/. The dial recommendation is mechanical: minimum
touches among thresholds with false accept <= the limit (1% decision, 2%/3%
informational), classified against the dated bar.
"""
import argparse
import csv
import hashlib
import json
import random
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

import pipeline
from discovery_analysis import COLS, ROWS, normalize_seen, render_sheet
from scoring import (
    FA_DECISION_LIMIT,
    baseline_scores,
    rate,
    recommend_dial,
    score,
    sweep,
    uncertain_cause,
)

REPO = Path(__file__).resolve().parent.parent
BASE = RAW = MAPPING = EXAMPLES = MANIFEST = RUN = BAR = CTX = None
COLUMNS = ("twins-allowed", "strict")
UNCERTAIN_SAMPLE_N = 24
UNCERTAIN_SAMPLE_SEED = 0


def configure(ctx):
    global BASE, RAW, MAPPING, EXAMPLES, MANIFEST, RUN, BAR, CTX
    CTX = ctx
    BASE = ctx.out_dir
    RAW = BASE / "raw.jsonl"
    MAPPING = BASE / "mapping_working.json"  # LOCAL ONLY, never sent to the server
    EXAMPLES = BASE / "mapping_examples.json"  # LOCAL ONLY
    MANIFEST = BASE / "manifest_working.jsonl"
    RUN = BASE / "measurement_run.json"
    BAR = ctx.decision_bar


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_and_validate():
    run = json.loads(RUN.read_text())
    arms = tuple(run["arms_requested"])
    if sha256(BAR) != run["decision_bar"]["sha256"]:
        sys.exit("FATAL: decision bar file hash differs from the run metadata")
    if sha256(MANIFEST) != run["manifest_sha256"]:
        sys.exit("FATAL: manifest hash differs from the run metadata")
    mapping = {e["crop_id"]: e for e in json.loads(MAPPING.read_text())["entries"]}
    example_images = {e["image"] for e in json.loads(EXAMPLES.read_text())["entries"]}
    manifest_ids = {json.loads(l)["crop_id"] for l in MANIFEST.read_text().splitlines() if l.strip()}
    if set(mapping) != manifest_ids:
        sys.exit("FATAL: mapping and manifest crop sets differ")

    rows = [json.loads(l) for l in RAW.read_text().splitlines() if l.strip()]
    pairs = {(r["crop_id"], r["arm"]) for r in rows}
    expected_pairs = run["working_boxes"] * len(arms)
    if len(rows) != expected_pairs or len(pairs) != expected_pairs:
        sys.exit(f"FATAL: expected {expected_pairs} unique (crop, arm) records, "
                 f"got {len(rows)}/{len(pairs)}")
    if {r["crop_id"] for r in rows} != set(mapping):
        sys.exit("FATAL: raw log crop set differs from the working mapping")

    items = {arm: [] for arm in arms}
    for r in rows:
        arm = r["arm"]
        if arm not in items:
            sys.exit(f"FATAL: unknown arm {arm}")
        if not r["reply_json_ok"]:
            sys.exit(f"FATAL: invalid JSON reply at {r['crop_id']} {arm}")
        if r["prompt_sha256"] != run["prompt_sha256"][arm]:
            sys.exit(f"FATAL: prompt hash mismatch at {r['crop_id']} {arm}")
        if r["temperature"] != run["temperature"]:
            sys.exit(f"FATAL: temperature mismatch at {r['crop_id']} {arm}")
        reply = json.loads(r["raw"])
        if reply["verdict"] not in ("good", "bad", "uncertain"):
            sys.exit(f"FATAL: unknown verdict at {r['crop_id']} {arm}")
        if not 0.0 <= reply["confidence"] <= 1.0:
            sys.exit(f"FATAL: confidence out of range at {r['crop_id']} {arm}")
        entry = mapping[r["crop_id"]]
        if entry["status"] not in ("good", "bad"):
            sys.exit(f"FATAL: unscorable status at {r['crop_id']}")
        items[arm].append({
            "crop_id": r["crop_id"],
            "file": r["file"],
            "image": entry["image"],
            "box_index": entry["box_index"],
            "source": entry["image"].split("/")[1],
            "status": entry["status"],
            "verdict": reply["verdict"],
            "confidence": reply["confidence"],
            "seen_class": reply.get("seen_class"),
            "reason": reply.get("reason"),
            "checklist": reply.get("checklist"),
        })
    for arm in arms:
        items[arm].sort(key=lambda i: i["crop_id"])
        if len(items[arm]) != run["working_boxes"]:
            sys.exit(f"FATAL: {arm} has {len(items[arm])} records, "
                     f"expected {run['working_boxes']}")
    return run, items, example_images


def column_items(items, column, example_images):
    if column == "twins-allowed":
        return items
    return [i for i in items if i["image"] not in example_images]


def uncertain_split(items):
    causes = defaultdict(list)
    for i in items:
        if i["verdict"] == "uncertain":
            causes[uncertain_cause(i["checklist"], i["seen_class"], CTX.class_name)].append(i["crop_id"])
    n = len(items)
    return {
        "n_uncertain": sum(len(v) for v in causes.values()),
        "causes": {
            cause: {"count": len(ids), "of_all_crops": rate(len(ids), n), "crop_ids": ids}
            for cause, ids in sorted(causes.items())
        },
    }


def false_accepts(items, threshold=0.0):
    return [
        i for i in items
        if i["status"] == "bad" and i["verdict"] == "good" and i["confidence"] >= threshold
    ]


def write_curve(curves):
    fields = ["arm", "column", "threshold", "n_all", "n_good", "n_bad", "n_flagged",
              "n_auto_accept", "n_auto_reject"]
    for metric in ("false_accept", "false_reject", "flag", "coverage", "touches"):
        fields += [f"{metric}_num", f"{metric}_den", f"{metric}_rate",
                   f"{metric}_wilson_lo", f"{metric}_wilson_hi"]
    with open(BASE / "curve.csv", "w", newline="") as f:
        writer = csv.writer(f)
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


def write_review_queue(items_by_arm, dials):
    with open(BASE / "review_queue.csv", "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["arm", "dial_threshold", "crop_id", "image", "box_index",
                         "status", "verdict", "confidence", "touch_reason",
                         "seen_class", "reason"])
        for arm, items in items_by_arm.items():
            t = dials[arm]
            if t is None:
                continue
            for i in items:
                if i["verdict"] == "uncertain":
                    why = "model_uncertain"
                elif i["confidence"] < t:
                    why = "below_dial"
                elif i["status"] == "bad" and i["verdict"] == "good":
                    why = "false_accept"
                else:
                    continue
                writer.writerow([arm, t, i["crop_id"], i["image"], i["box_index"],
                                 i["status"], i["verdict"], i["confidence"], why,
                                 i["seen_class"], i["reason"]])


def write_fa_categories(items_by_arm):
    with open(BASE / "false_accepts_by_category.csv", "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["arm", "category_seen_class", "count", "crop_ids"])
        for arm, items in items_by_arm.items():
            clusters = defaultdict(list)
            for i in false_accepts(items):
                clusters[normalize_seen(i["seen_class"])].append(i["crop_id"])
            for category, ids in sorted(clusters.items(), key=lambda kv: (-len(kv[1]), kv[0])):
                writer.writerow([arm, category, len(ids), " ".join(ids)])


def render_inspect(items_by_arm, no_inspect=False):
    per_sheet = COLS * ROWS
    arms = list(items_by_arm)
    if not no_inspect:
        for arm in arms:
            fas = false_accepts(items_by_arm[arm])
            sheet_dir = BASE / "inspect" / "measurement-fa" / arm
            if fas:
                sheet_dir.mkdir(parents=True, exist_ok=True)
            for start in range(0, len(fas), per_sheet):
                chunk = [dict(i) for i in fas[start:start + per_sheet]]
                render_sheet(chunk, sheet_dir / f"sheet-{start // per_sheet + 1:02d}.jpg", BASE)
            print(f"{arm}: {len(fas)} measurement false accepts rendered -> inspect/measurement-fa/{arm}/")
    unc = [i for i in items_by_arm[arms[0]] if i["verdict"] == "uncertain"]
    sample = random.Random(UNCERTAIN_SAMPLE_SEED).sample(unc, min(UNCERTAIN_SAMPLE_N, len(unc)))
    sample.sort(key=lambda i: i["crop_id"])
    if not no_inspect:
        sheet_dir = BASE / "inspect" / "uncertain-sample"
        if sample:
            sheet_dir.mkdir(parents=True, exist_ok=True)
        for start in range(0, len(sample), per_sheet):
            chunk = [dict(i) for i in sample[start:start + per_sheet]]
            render_sheet(chunk, sheet_dir / f"sheet-{start // per_sheet + 1:02d}.jpg", BASE)
    print(f"{arms[0]}: {len(sample)} of {len(unc)} uncertain sampled (seed {UNCERTAIN_SAMPLE_SEED})"
          f" -> inspect/uncertain-sample/" + (" [sheets skipped]" if no_inspect else ""))
    return [i["crop_id"] for i in sample]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    pipeline.add_class_args(ap)
    ap.add_argument("--date", default=None,
                    help="override the scores.json date (byte-identical regression)")
    ap.add_argument("--no-inspect", action="store_true",
                    help="skip contact-sheet rendering; scores.json is unchanged")
    args = ap.parse_args(argv)
    configure(pipeline.context_from_args(args))

    run, items, example_images = load_and_validate()
    arms = tuple(run["arms_requested"])
    dropped = sorted(i["crop_id"] for i in items[arms[0]] if i["image"] in example_images)
    print(f"Validated: {run['working_boxes'] * len(arms)} records, "
          f"prompt/bar/manifest hashes match run metadata.")
    print(f"Working population: {len(items[arms[0]])} crops; strict drops {len(dropped)}: {dropped}")

    curves, scores_arms = {}, {}
    for arm in arms:
        scores_arms[arm] = {}
        for column in COLUMNS:
            sub = column_items(items[arm], column, example_images)
            rows = sweep(sub)
            curves[(arm, column)] = rows
            decision = recommend_dial(rows, FA_DECISION_LIMIT)
            by_source = {}
            for source in sorted({i["source"] for i in sub}):
                by_source[source] = score([i for i in sub if i["source"] == source], 0.0)
            scores_arms[arm][column] = {
                "population": {"n_all": len(sub),
                               "n_good": sum(1 for i in sub if i["status"] == "good"),
                               "n_bad": sum(1 for i in sub if i["status"] == "bad")},
                "raw_threshold_0": score(sub, 0.0),
                "uncertain": uncertain_split(sub),
                "baselines": baseline_scores(sub),
                "by_source_threshold_0": by_source,
                "dial": {
                    "decision_1pct": decision,
                    "informational_2pct": recommend_dial(rows, 0.02),
                    "informational_3pct": recommend_dial(rows, 0.03),
                },
            }
            d = decision
            print(f"{arm} {column}: n={len(sub)} "
                  f"raw FA={scores_arms[arm][column]['raw_threshold_0']['false_accept']['numerator']}"
                  f"/{scores_arms[arm][column]['population']['n_bad']} "
                  f"FR={scores_arms[arm][column]['raw_threshold_0']['false_reject']['numerator']}"
                  f"/{scores_arms[arm][column]['population']['n_good']} "
                  f"flag={scores_arms[arm][column]['raw_threshold_0']['n_flagged']} | "
                  f"dial@1%: t={d['threshold']} {d['classification']} "
                  f"touches={d['touches']['numerator']}/{d['touches']['denominator']} "
                  f"FA={d['false_accept']['numerator']}/{d['false_accept']['denominator']}")

    gap = {}
    for arm in arms:
        twin = scores_arms[arm]["twins-allowed"]["dial"]["decision_1pct"]
        strict = scores_arms[arm]["strict"]["dial"]["decision_1pct"]
        gap[arm] = {
            "twins_threshold": twin["threshold"], "strict_threshold": strict["threshold"],
            "twins_touches": twin["touches"]["rate"], "strict_touches": strict["touches"]["rate"],
            "twins_fa": twin["false_accept"]["rate"], "strict_fa": strict["false_accept"]["rate"],
            "twins_classification": twin["classification"],
            "strict_classification": strict["classification"],
        }

    carry_cfg = CTX.cfg.get("carry_forward")
    if not carry_cfg:
        sys.exit("FATAL: no carry_forward selection configured for this class; "
                 "arm selection is a pre-registered decision (see ticket 11)")
    carry_arm = carry_cfg["arm"]
    carry = scores_arms[carry_arm]["twins-allowed"]["dial"]["decision_1pct"]
    carry_forward = {
        "arm": carry_arm,
        "column": "twins-allowed",
        "threshold": carry["threshold"],
        "classification": carry["classification"],
        "rationale": carry_cfg["rationale"],
        "strict_check": scores_arms[carry_arm]["strict"]["dial"]["decision_1pct"],
    }

    write_curve(curves)
    dials = {arm: scores_arms[arm]["twins-allowed"]["dial"]["decision_1pct"]["threshold"]
             for arm in arms}
    write_review_queue(items, dials)
    write_fa_categories(items)
    sample_ids = render_inspect(items, args.no_inspect)

    scores = {
        "generated_by": "scripts/score_phase0.py",
        "ticket": "08-score-and-curve",
        "date": args.date or date.today().isoformat(),
        "label_source": "mapping_working.json (local join only)",
        "decision_bar": {"file": CTX.decision_bar_rel,
                         "date": run["decision_bar"]["date"],
                         "sha256": run["decision_bar"]["sha256"]},
        "inputs": {"raw_sha256": sha256(RAW), "manifest_sha256": sha256(MANIFEST),
                   "measurement_run": "measurement_run.json"},
        "scope": f"working set only; the sealed {run['held_back_boxes_never_read']} "
                 f"are never read here",
        "strict_dropped_crop_ids": dropped,
        "arms": scores_arms,
        "twins_strict_gap_at_recommended_dial": gap,
        "carry_forward_dial": carry_forward,
        "review_queue": "per arm at its twins-allowed 1% decision dial",
        "false_accept_categories": "raw verdicts (threshold 0), keyed on normalized seen_class",
        "uncertain_sample": {"seed": UNCERTAIN_SAMPLE_SEED, "n": len(sample_ids),
                             "crop_ids": sample_ids},
    }
    (BASE / "scores.json").write_text(json.dumps(scores, indent=2) + "\n")
    print(f"Carry-forward dial (ticket 09): {carry_arm} twins-allowed t={carry['threshold']} "
          f"-> {carry['classification']}")
    print("Wrote scores.json, curve.csv, review_queue.csv, false_accepts_by_category.csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())