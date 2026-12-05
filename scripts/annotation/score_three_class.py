#!/usr/bin/env python3
"""Score the three-class whole-frame annotation run.

Inputs: the committed frame-set manifest, the human boxes of the reference set,
and the raw proposal/verification JSONL. A class is scored only on frames where
the manifest gives it a reference (`present` or `verified absent`). Proposals on
`unannotated` frames are unscoreable drawn counts, never negatives.

Detection and naming are reported separately; B2 is the false-accept rate on
`verified absent` frames. No model call and no GPU is involved.

Usage:
    python scripts/annotation/score_three_class.py \
        --manifest reports/annotation/three_class_manifest.json \
        --references <reference-set boxes>.json \
        --propose <proposal jsonl> --verify <verification jsonl> \
        --out <results json>
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vlm import iou  # noqa: E402

STATE_PRESENT = "present"
STATE_VERIFIED_ABSENT = "verified absent"
STATE_UNANNOTATED = "unannotated"
SCORED_STATES = (STATE_PRESENT, STATE_VERIFIED_ABSENT)
# The three-class proposal prompt names the mixer `concrete_mixer_truck`; the
# frame-set manifest names the class `mixer`. Same class, two agreed spellings.
LABEL_ALIASES = {"concrete_mixer_truck": "mixer"}


def percentile(values, p):
    """A distribution percentile, or None when there is no observation.

    None keeps the results JSON valid; NaN would be emitted as bare `NaN`.
    """
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(len(ordered) * p))]


def matches(box, goods, threshold):
    """Whether a proposal box overlaps any box of the reference set."""
    return any(iou(box, good) >= threshold for good in goods)


def read_jsonl(path: str | Path) -> list[dict]:
    text = Path(path).read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def frame_id(image: str) -> str:
    """Raw proposal/verify rows carry full dataset paths; frames key by basename."""
    return image.rsplit("/", 1)[-1]


def load_json(path: str | Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--references", required=True,
                    help="human boxes of the reference set, by class and frame")
    ap.add_argument("--propose", required=True)
    ap.add_argument("--verify", required=True)
    ap.add_argument("--out", required=True, help="structured results JSON")
    ap.add_argument("--iou-threshold", type=float, default=0.5,
                    help="IoU matching threshold (stated with every result)")
    args = ap.parse_args(argv)

    manifest = load_json(args.manifest)
    refs = load_json(args.references)
    frames = manifest["frames"]
    allowed_states = set(manifest.get("label_states", {}))
    for row in frames:
        for cls, state in row["states"].items():
            if state not in allowed_states:
                sys.exit("unknown label state %r for %s on %s"
                         % (state, cls, row["image"]))
    classes = sorted({c for row in frames for c in row["states"]})
    states = {row["image"]: row["states"] for row in frames}
    sets = {row["image"]: row.get("sets", []) for row in frames}

    verified = {}
    for row in read_jsonl(args.verify):
        verified[(frame_id(row["image"]), tuple(row["box"]))] = (
            row.get("verdict") is True)

    # Every drawn model box, and the subset the verification accepted.
    proposals = []
    for row in read_jsonl(args.propose):
        for proposal in row.get("all", []):
            label = LABEL_ALIASES.get(proposal["label"], proposal["label"])
            image, box = frame_id(row["image"]), proposal["box"]
            ok = verified.get((image, tuple(box)), False)
            proposals.append((label, image, box, ok))

    def scoreable(label, image, box, ok):
        """An accepted box whose claim has a reference on this frame."""
        return ok and states.get(image, {}).get(label) in SCORED_STATES

    scored_proposals = [item for item in proposals if scoreable(*item)]
    by_frame = {}
    for label, image, box, _ in scored_proposals:
        by_frame.setdefault(image, []).append((label, box))

    def good_boxes(cls, image):
        return [b["box_xyxy"] for b in refs.get(cls, {}).get(image, [])
                if b.get("status") == "good"]

    results = {"iou_threshold": args.iou_threshold, "classes": {},
               "unscoreable_drawn_counts": []}
    for cls in classes:
        scored = [row["image"] for row in frames
                  if row["states"].get(cls) in SCORED_STATES]
        present = [row["image"] for row in frames
                   if row["states"].get(cls) == STATE_PRESENT]
        class_accepted = [item for item in scored_proposals
                          if item[0] == cls and item[1] in scored]

        detected = named = total_good = correct = 0
        matched_ious = []
        for image in present:
            goods = good_boxes(cls, image)
            props = by_frame.get(image, [])
            total_good += len(goods)
            for good in goods:
                hits = [(label, iou(box, good)) for label, box in props]
                if any(v >= args.iou_threshold for _, v in hits):
                    detected += 1
                for _, v in hits:
                    if v >= args.iou_threshold:
                        matched_ious.append(v)
                if any(label == cls and v >= args.iou_threshold
                       for label, v in hits):
                    named += 1
        for label, image, box, _ in class_accepted:
            if image in present and matches(box, good_boxes(cls, image),
                                            args.iou_threshold):
                correct += 1

        # B1: a human-drawn box the detector never found, recovered by an
        # accepted proposal. Detector boxes (drawn == false) are not misses.
        missed = recovered = 0
        for image in present:
            frame_refs = refs.get(cls, {}).get(image, [])
            drawn_good = [b["box_xyxy"] for b in frame_refs
                          if b.get("status") == "good" and b.get("drawn") is True]
            detector = [b["box_xyxy"] for b in frame_refs if b.get("drawn") is False]
            props = by_frame.get(image, [])
            for good in drawn_good:
                if matches(good, detector, args.iou_threshold):
                    continue
                missed += 1
                if any(matches(box, [good], args.iou_threshold)
                       for _, box in props):
                    recovered += 1

        # One false-accept definition feeds both B2 and the confusion table:
        # an accepted claim of this class on a frame confirmed absent for it.
        confusion = {"correct": 0, "misnamed": {}, "false_accept": 0}
        for label, image, box, _ in scored_proposals:
            if image not in scored:
                continue
            if (states[image].get(cls) == STATE_VERIFIED_ABSENT
                    and label == cls):
                confusion["false_accept"] += 1
            elif matches(box, good_boxes(cls, image), args.iou_threshold):
                if label == cls:
                    confusion["correct"] += 1
                else:
                    confusion["misnamed"][label] = (
                        confusion["misnamed"].get(label, 0) + 1)
        false_accepts = confusion["false_accept"]
        n_accepted = len(class_accepted)

        results["classes"][cls] = {
            "scored_frames": len(scored),
            "accepted_on_scored_frames": n_accepted,
            "false_accepts": false_accepts,
            "detection": {"matched": detected, "total": total_good},
            "naming": {"matched": named, "total": total_good},
            "precision": {"correct": correct, "accepted": n_accepted},
            "iou": {"p10": percentile(matched_ious, 0.1),
                    "p50": percentile(matched_ious, 0.5),
                    "p90": percentile(matched_ious, 0.9)},
            "b1": {"missed": missed, "recovered": recovered},
            "b2": {"false_accepts": false_accepts,
                   "accepted_on_scored_frames": n_accepted,
                   "rate": false_accepts / n_accepted if n_accepted else 0.0},
            "confusion": confusion,
        }

    # Every drawn box of an unannotated class is a count, accepted or not.
    drawn: dict[tuple[str, str], int] = {}
    for label, image, _, _ in proposals:
        if states.get(image, {}).get(label) != STATE_UNANNOTATED:
            continue
        for frame_set in sets.get(image, []):
            key = (label, frame_set)
            drawn[key] = drawn.get(key, 0) + 1
    results["unscoreable_drawn_counts"] = [
        {"class": label, "frame_set": frame_set, "count": count}
        for (label, frame_set), count in sorted(drawn.items())
    ]

    def fmt(value):
        return "n/a" if value is None else "%.2f" % value

    print("THREE-CLASS SCORER - manifest iou>=%.2f" % args.iou_threshold)
    print("SCORED METRICS (reference set exists)")
    for cls in classes:
        m = results["classes"][cls]
        det, name, prec = m["detection"], m["naming"], m["precision"]
        dist, b1, b2 = m["iou"], m["b1"], m["b2"]
        print("  %-12s frames=%d accepted=%d false_accepts=%d"
              % (cls, m["scored_frames"], m["accepted_on_scored_frames"],
                 m["false_accepts"]))
        print("    DETECTION  boxed (any label) iou>=%.2f  %d/%d"
              % (args.iou_threshold, det["matched"], det["total"]))
        print("    NAMING     called '%s'        iou>=%.2f  %d/%d"
              % (cls, args.iou_threshold, name["matched"], name["total"]))
        print("    PRECISION  accepted %d/%d"
              % (prec["correct"], prec["accepted"]))
        print("    IoU        p10=%s p50=%s p90=%s (matched boxes)"
              % (fmt(dist["p10"]), fmt(dist["p50"]), fmt(dist["p90"])))
        print("    B1         missed %d recovered %d"
              % (b1["missed"], b1["recovered"]))
        print("    B2         false_accepts %d/%d = %.1f%%"
              % (b2["false_accepts"], b2["accepted_on_scored_frames"],
                 100.0 * b2["rate"]))
        print("    CONFUSION  correct=%d misnamed=%s false_accept=%d"
              % (m["confusion"]["correct"], m["confusion"]["misnamed"],
                 m["confusion"]["false_accept"]))
    print()
    print("UNSCOREABLE DRAWN COUNTS (no reference set - not accuracy)")
    for row in results["unscoreable_drawn_counts"]:
        print("  %-12s %-8s %d"
              % (row["class"], row["frame_set"], row["count"]))

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
