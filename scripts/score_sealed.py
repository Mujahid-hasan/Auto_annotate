#!/usr/bin/env python3
"""Ticket 09: score the sealed opening at the fixed dial — no re-tuning.

Labels join LOCALLY from mapping_held_back.json after the replies exist. The
threshold is exactly scores.json -> carry_forward_dial.threshold; there is no
sweep here. Reports working vs sealed with numerator/denominator/Wilson 95% on
both sides, applies the dated bar mechanically, then the plan §11.1 downgrade
rules. The headline stays the working-set number, labelled provisional: ~274
crops detect gross overfitting only, they cannot certify 1%.
"""
import argparse
import hashlib
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import pipeline
from scoring import (
    FA_DECISION_LIMIT,
    TOUCHES_MARGINAL,
    TOUCHES_PASS,
    normalize_seen,
    score,
    uncertain_cause,
)

REPO = Path(__file__).resolve().parent.parent
BASE = RAW = MAPPING = MANIFEST = RUN = SCORES_WORKING = EXAMPLES = CTX = None
LEVELS = ["PASS", "MARGINAL", "FAIL"]


def configure(ctx):
    global BASE, RAW, MAPPING, MANIFEST, RUN, SCORES_WORKING, EXAMPLES, CTX
    CTX = ctx
    BASE = ctx.out_dir
    RAW = BASE / "raw_sealed.jsonl"
    MAPPING = BASE / "mapping_held_back.json"  # LOCAL ONLY, never sent to the server
    MANIFEST = BASE / "manifest_held_back.jsonl"
    RUN = BASE / "sealed_run.json"
    SCORES_WORKING = BASE / "scores.json"
    EXAMPLES = BASE / "mapping_examples.json"


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def classify_at_dial(s):
    fa = s["false_accept"]["rate"]
    touches = s["touches"]["rate"]
    if fa is None or fa > FA_DECISION_LIMIT:
        return "FAIL"
    if touches <= TOUCHES_PASS:
        return "PASS"
    if touches <= TOUCHES_MARGINAL:
        return "MARGINAL"
    return "FAIL"


def downgrade(classification, levels):
    idx = min(LEVELS.index(classification) + levels, len(LEVELS) - 1)
    return LEVELS[idx]


def load_and_validate():
    run = json.loads(RUN.read_text())
    held_boxes = run["sealed_boxes"]
    if run.get("missing_pairs"):
        sys.exit(f"FATAL: sealed run is incomplete: {len(run['missing_pairs'])} missing pairs")
    if run["ticket"] != "09-open-the-sealed-box" or run["arms_requested"] != ["arm-b"]:
        sys.exit("FATAL: sealed_run.json is not the ticket-09 arm-B-only opening")
    if sha256(MANIFEST) != run["held_back_manifest_sha256"]:
        sys.exit("FATAL: held-back manifest hash differs from the sealed run metadata")
    if sha256(CTX.decision_bar) != run["decision_bar"]["sha256"]:
        sys.exit("FATAL: decision bar file hash differs from the sealed run metadata")
    if run["prompt_sha256"]["arm-b"] != run["measurement_prompt_sha256_arm_b"]:
        sys.exit("FATAL: sealed prompt hash differs from the measurement run")

    mapping = {e["crop_id"]: e for e in json.loads(MAPPING.read_text())["entries"]}
    manifest_ids = {json.loads(l)["crop_id"] for l in MANIFEST.read_text().splitlines()
                    if l.strip()}
    if set(mapping) != manifest_ids or len(mapping) != held_boxes:
        sys.exit(f"FATAL: held-back mapping and manifest differ or are not {held_boxes}")
    example_entries = json.loads(EXAMPLES.read_text())["entries"]
    example_images = {e["image"] for e in example_entries}
    example_box_ids = {e["box_id"] for e in example_entries}
    if {e["box_id"] for e in mapping.values()} & example_box_ids:
        sys.exit("FATAL: a held-back box is an arm-B example box")

    rows = [json.loads(l) for l in RAW.read_text().splitlines() if l.strip()]
    ids = [r["crop_id"] for r in rows]
    if len(rows) != held_boxes or len(set(ids)) != held_boxes:
        sys.exit(f"FATAL: expected {held_boxes} unique sealed records, got {len(rows)}")
    if set(ids) != set(mapping):
        sys.exit("FATAL: sealed log crop set differs from the held-back mapping")

    items = []
    for r in rows:
        if r["arm"] != "arm-b":
            sys.exit(f"FATAL: non-arm-B record in the sealed log: {r['crop_id']}")
        if not r["reply_json_ok"]:
            sys.exit(f"FATAL: invalid JSON reply at {r['crop_id']}")
        if r["prompt_sha256"] != run["prompt_sha256"]["arm-b"]:
            sys.exit(f"FATAL: prompt hash mismatch at {r['crop_id']}")
        if r["temperature"] != run["temperature"]:
            sys.exit(f"FATAL: temperature mismatch at {r['crop_id']}")
        reply = json.loads(r["raw"])
        if reply["verdict"] not in ("good", "bad", "uncertain"):
            sys.exit(f"FATAL: unknown verdict at {r['crop_id']}")
        if not 0.0 <= reply["confidence"] <= 1.0:
            sys.exit(f"FATAL: confidence out of range at {r['crop_id']}")
        entry = mapping[r["crop_id"]]
        if entry["status"] not in ("good", "bad"):
            sys.exit(f"FATAL: unscorable status at {r['crop_id']}")
        items.append({
            "crop_id": r["crop_id"],
            "image": entry["image"],
            "box_index": entry["box_index"],
            "status": entry["status"],
            "verdict": reply["verdict"],
            "confidence": reply["confidence"],
            "seen_class": reply.get("seen_class"),
            "reason": reply.get("reason"),
            "checklist": reply.get("checklist"),
        })
    items.sort(key=lambda i: i["crop_id"])
    return run, items, example_images


def fmt_rate(m):
    if m["rate"] is None:
        return f"{m['numerator']}/{m['denominator']} (no denominator)"
    lo, hi = m["wilson95"]
    return (f"{m['numerator']}/{m['denominator']} = {m['rate']:.4f} "
            f"[{lo:.4f}, {hi:.4f}]")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    pipeline.add_class_args(ap)
    ap.add_argument("--scored-at", default=None,
                    help="override the scored_at timestamp (byte-identical regression)")
    args = ap.parse_args(argv)
    configure(pipeline.context_from_args(args))

    run, items, example_images = load_and_validate()
    working_scores = json.loads(SCORES_WORKING.read_text())
    if sha256(SCORES_WORKING) != run["scores_sha256"]:
        sys.exit("FATAL: scores.json changed since the sealed run — the dial is frozen")
    dial = working_scores["carry_forward_dial"]
    threshold = dial["threshold"]
    working = working_scores["arms"][dial["arm"]][dial["column"]]["dial"]["decision_1pct"]
    if working["threshold"] != threshold:
        sys.exit("FATAL: working decision dial differs from carry_forward_dial")

    print(f"Validated: {len(items)} sealed arm-B records; prompt/bar/manifest hashes match.")
    print(f"Fixed dial applied unchanged: t={threshold} ({dial['arm']}, {dial['column']})")
    print("No sweep, no re-tuning: the sealed side is scored at this one threshold.")

    sealed = score(items, threshold)
    sealed_class = classify_at_dial(sealed)
    raw0 = score(items, 0.0)
    strict_items = [i for i in items if i["image"] not in example_images]
    strict_dropped = sorted(i["crop_id"] for i in items if i["image"] in example_images)
    strict = score(strict_items, threshold)
    strict_class = classify_at_dial(strict)
    print(f"Strict column drops {len(strict_dropped)} crops from example images: "
          f"{strict_dropped}")

    print(f"\n=== Working vs sealed at t={threshold} (Wilson 95% both sides) ===")
    comparison = {}
    for metric in ("false_accept", "false_reject", "flag", "coverage", "touches"):
        w, s = working[metric], sealed[metric]
        comparison[metric] = {"working": w, "sealed": s}
        print(f"{metric:>13}: working {fmt_rate(w)} | sealed {fmt_rate(s)}")
    print(f"population: working n={working['n_all']} "
          f"(good {working['n_good']} / bad {working['n_bad']}) | "
          f"sealed n={sealed['n_all']} (good {sealed['n_good']} / bad {sealed['n_bad']})")
    print(f"bar at the dial: working -> {working['classification']} (provisional) | "
          f"sealed -> {sealed_class} | sealed strict -> {strict_class} "
          f"(touches {strict['touches']['numerator']}/{strict['touches']['denominator']}, "
          f"FA {strict['false_accept']['numerator']}/{strict['false_accept']['denominator']})")

    # Plan §11.1 downgrade rules, applied mechanically.
    w_fa = working["false_accept"]["rate"]
    s_fa = sealed["false_accept"]["rate"]
    fa_rule = {
        "rule": "sealed FA > 2x working FA AND sealed FA > 2%",
        "working_fa": w_fa,
        "sealed_fa": s_fa,
        "triggered": bool(s_fa is not None and w_fa is not None
                          and s_fa > 2 * w_fa and s_fa > 0.02),
    }
    w_flag = working["flag"]["rate"]
    s_flag = sealed["flag"]["rate"]
    flag_rule = {
        "rule": "sealed flag rate > working flag rate + 10 points",
        "working_flag_rate": w_flag,
        "sealed_flag_rate": s_flag,
        "delta_points": None if s_flag is None or w_flag is None
        else round((s_flag - w_flag) * 100, 2),
        "triggered": bool(s_flag is not None and w_flag is not None
                          and s_flag > w_flag + 0.10),
    }
    n_down = int(fa_rule["triggered"]) + int(flag_rule["triggered"])
    final = downgrade(working["classification"], n_down)

    print(f"\n=== Downgrade rules (plan §11.1) ===")
    print(f"FA rule  : {fa_rule['rule']} -> triggered={fa_rule['triggered']} "
          f"(working {w_fa}, sealed {s_fa})")
    print(f"flag rule: {flag_rule['rule']} -> triggered={flag_rule['triggered']} "
          f"(working {w_flag:.4f}, sealed {s_flag:.4f}, "
          f"delta {flag_rule['delta_points']} points)")
    print(f"Downgrades: {n_down}; working {working['classification']} (provisional) "
          f"-> final {final} (provisional)")

    causes = defaultdict(list)
    for i in items:
        if i["verdict"] == "uncertain":
            causes[uncertain_cause(i["checklist"], i["seen_class"], CTX.class_name)].append(i["crop_id"])
    fas_at_dial = [
        {"crop_id": i["crop_id"], "seen_class": normalize_seen(i["seen_class"]),
         "confidence": i["confidence"], "reason": i["reason"]}
        for i in items
        if i["status"] == "bad" and i["verdict"] == "good" and i["confidence"] >= threshold
    ]
    if fas_at_dial:
        print(f"\nSealed false accepts at the dial: {len(fas_at_dial)}")
        for fa in fas_at_dial:
            print(f"  {fa['crop_id']} seen={fa['seen_class']} conf={fa['confidence']}")

    out = {
        "generated_by": "scripts/score_sealed.py",
        "ticket": "09-open-the-sealed-box",
        "scored_at": args.scored_at or datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "box_opened": run["box_opened"],
        "label_source": "mapping_held_back.json (local join only)",
        "decision_bar": run["decision_bar"],
        "inputs": {
            "raw_sealed_sha256": sha256(RAW),
            "manifest_held_back_sha256": sha256(MANIFEST),
            "scores_working_sha256": sha256(SCORES_WORKING),
            "sealed_run": "sealed_run.json",
        },
        "dial_applied": {"arm": dial["arm"], "column": dial["column"],
                         "threshold": threshold, "source": "scores.json carry_forward_dial",
                         "retuned": False},
        "column_note": "twins-allowed is the decision column (carry_forward_dial); strict "
                       "drops held-back crops whose image also supplied an arm-B example "
                       "and is reported as the pessimistic check, as in ticket 08",
        "population": {"n_all": sealed["n_all"], "n_good": sealed["n_good"],
                       "n_bad": sealed["n_bad"]},
        "sealed_at_dial": {**sealed, "classification": sealed_class},
        "sealed_strict_check": {**strict, "classification": strict_class,
                                "dropped_crop_ids": strict_dropped},
        "sealed_raw_threshold_0": raw0,
        "working_at_dial": working,
        "comparison": comparison,
        "uncertain": {
            "n_uncertain": sum(len(v) for v in causes.values()),
            "causes": {c: {"count": len(ids), "crop_ids": ids}
                       for c, ids in sorted(causes.items())},
        },
        "false_accepts_at_dial": fas_at_dial,
        "downgrade_rules": {"fa_rule": fa_rule, "flag_rule": flag_rule,
                            "levels_downgraded": n_down},
        "verdict": {
            "working_classification": working["classification"],
            "sealed_classification": sealed_class,
            "final": final,
            "provisional": True,
            "headline": "the working-set number, labelled provisional",
        },
        "honest_limit": f"~{len(items)} crops cannot certify 1%; the sealed box detects gross "
                        "overfitting only. The reported headline stays the working-set "
                        "number, labelled provisional (plan §11.1).",
    }
    (BASE / "sealed_scores.json").write_text(json.dumps(out, indent=2) + "\n")
    print(f"\nHeadline: {final} (provisional) — working-set number; sealed box is the "
          f"sanity check, not a certification.")
    print("Wrote sealed_scores.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())