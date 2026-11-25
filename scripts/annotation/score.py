"""SCORE the annotation pipeline - detection, naming, false accept, load.

The reference is a HYBRID and it is NOT frame-complete (HANDOFF-ANNOTATION.md
5.8), so "not in the reference" splits three ways and only two of them are
evidence:

    A  the human drew it and marked it good   -> a real positive
    B  the human drew it and marked it bad    -> a real negative
    C  nobody ever looked there               -> UNKNOWN, not a negative

The 35 adjudicated candidates are all in bucket C, which is why the owner
looked at them by eye (12 telehandlers, 23 not). Those 35 answers are the
answer key for every scoring below.

Reported, always separately:
    DETECTION - did a box of ANY label land on the object?
    NAMING    - did a box labelled `telehandler` land on the object?

A single "recall" number hides both (design doc 2.15).

Matching is PER HUMAN BOX, not one-to-one: the question is "is this object
detected / is this object named correctly", which is a property of the human's
box, not of the pairing between two box sets.  Two overlaps are reported:
    iou      - the standard box-overlap criterion (>= 0.5)
    cover    - the fraction of the HUMAN box covered by a model box (>= 0.5).
               The one telehandler the strict criterion misses is the one
               where the model included the raised boom: the two boxes overlap
               poorly but the model's box does cover the human's.

Usage:
    python scripts/annotation/score.py \
        --propose reports/annotation/telehandler/raw_propose_v4.jsonl \
        --verify reports/annotation/telehandler/raw_verify_v4.jsonl
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import selection  # noqa: E402
from vlm import ROOT, area, inter_area, iou, read_jsonl  # noqa: E402

DATASETS = os.path.join(ROOT, "Datasets")


def pct(vals, p):
    if not vals:
        return float("nan")
    v = sorted(vals)
    return v[min(len(v) - 1, int(len(v) * p))]


def load_answer_key(kit):
    """The owner's adjudication for one target's adjudication kit."""
    answers = {}
    with open(os.path.join(kit, "answers.csv"), encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("index"):
                continue
            parts = line.split(",")
            a = (parts[1] or "").strip().lower().replace(" ", "_")
            if a:
                answers[int(parts[0])] = a
    key = json.load(open(os.path.join(kit, "key.json"), encoding="utf-8"))
    return [{"index": it["index"], "image": it["image"], "box": list(it["box"]),
             "answer": answers.get(it["index"], "")} for it in key["items"]]


def load_annotations(dataset):
    base = os.path.join(DATASETS, dataset)
    ann = json.load(open(os.path.join(base, "annotations.json"), encoding="utf-8"))
    return {e["image"]: e for e in ann}


def overlap(p, g):
    """(iou, cover) of a model box p against a human box g.

    cover = the fraction of the HUMAN box that lies inside the model box.
    """
    i = inter_area(p, g)
    return iou(p, g), i / max(1e-6, area(g))


def best_overlap(box, others):
    bi, bc, bj = 0.0, 0.0, -1
    for j, o in enumerate(others):
        v, c = overlap(box, o)
        if v > bi or (v == bi and c > bc):
            bi, bc, bj = v, c, j
    return bi, bc, bj


def score_propose(path, byimg, keyitems, target):
    rows = read_jsonl(path)
    print("=" * 74)
    print("PROPOSAL STAGE - %s" % os.path.basename(path))
    print("=" * 74)
    if rows:
        r0 = rows[0]
        print("  discriminators=%s box_rule=%s expand=%.2f" %
              (r0.get("discriminators"), r0.get("box_rule"), r0.get("expand", 0)))
        print("  prompt_sha256=%s" % r0.get("prompt_sha256"))

    frames = sorted({r["image"] for r in rows})
    props_by_frame = {}
    for r in rows:
        props_by_frame.setdefault(r["image"], []).extend(r.get("all", []))

    n_human_good = 0
    det_iou = det_cover = name_iou = name_cover = 0
    labels_at_good = {}
    ious_named, ratios, contain, mod_in_hum = [], [], [], []
    for im in frames:
        good = [b["box_xyxy"] for b in byimg[im]["boxes"] if b["status"] == "good"]
        n_human_good += len(good)
        props = props_by_frame.get(im, [])
        for j, g in enumerate(good):
            hit_iou = hit_cover = False
            nhit_iou = nhit_cover = False
            labs = []
            for p in props:
                v, c = overlap(p["box"], g)
                if v >= 0.5 or c >= 0.5:
                    labs.append(p["label"])
                if p["label"] == target:
                    if v >= 0.5:
                        nhit_iou = True
                    if c >= 0.5:
                        nhit_cover = True
                if v >= 0.5:
                    hit_iou = True
                if c >= 0.5:
                    hit_cover = True
            det_iou += hit_iou
            det_cover += hit_cover
            name_iou += nhit_iou
            name_cover += nhit_cover
            labels_at_good[(im, j)] = labs
            # geometry, measured on the best target-labelled match
            best = None
            for p in props:
                if p["label"] != target:
                    continue
                v, c = overlap(p["box"], g)
                if v >= 0.5 and (best is None or v > best[0]):
                    best = (v, p["box"])
            if best:
                v, pb = best
                ious_named.append(v)
                ratios.append(area(pb) / max(1e-6, area(g)))
                contain.append(inter_area(pb, g) / max(1e-6, area(g)))
                mod_in_hum.append(inter_area(pb, g) / max(1e-6, area(pb)))

    print("  frames                                     %d" % len(frames))
    print("  human-'good' boxes in those frames         %d" % n_human_good)
    print("  DETECTION  boxed (any label)  iou>=0.5     %d/%d = %.1f%%"
          % (det_iou, n_human_good, 100.0 * det_iou / max(1, n_human_good)))
    print("  DETECTION  boxed (any label)  cover>=0.5   %d/%d = %.1f%%"
          % (det_cover, n_human_good, 100.0 * det_cover / max(1, n_human_good)))
    print("  NAMING     called '%s'         iou>=0.5     %d/%d = %.1f%%"
          % (target, name_iou, n_human_good,
             100.0 * name_iou / max(1, n_human_good)))
    print("  NAMING     called '%s'         cover>=0.5   %d/%d = %.1f%%"
          % (target, name_cover, n_human_good,
             100.0 * name_cover / max(1, n_human_good)))
    miss = {}
    for k, labs in labels_at_good.items():
        if not labs:
            miss.setdefault("not named at all", []).append(k)
        elif target not in labs:
            for l in labs:
                miss.setdefault(l, []).append(k)
    print("  misnamed (detected but not called '%s'):" % target)
    for l, ks in sorted(miss.items()):
        print("      %-18s %d" % (l, len(ks)))

    # ---- the 35 adjudicated candidates ----
    n_true = sum(1 for k in keyitems if k["answer"] == target)
    n_wrong = sum(1 for k in keyitems if k["answer"] and k["answer"] != target)
    true_named = wrong_named = true_any = wrong_any = 0
    wrong_labels = {}
    for k in keyitems:
        hit_named = hit_any = False
        labs = []
        for p in props_by_frame.get(k["image"], []):
            v, c = overlap(p["box"], k["box"])
            # an adjudicated item is a LOCATION: match it loosely, because the
            # new boxes are bigger than the old ones
            if v >= 0.3 or c >= 0.5:
                hit_any = True
                labs.append(p["label"])
                if p["label"] == target:
                    hit_named = True
        if k["answer"] == target:
            true_any += hit_any
            true_named += hit_named
        elif k["answer"]:
            wrong_any += hit_any
            if hit_named:
                wrong_named += 1
            for l in labs:
                wrong_labels[l] = wrong_labels.get(l, 0) + 1
    print()
    print("  --- the 35 adjudicated (the answer key) ---")
    plural = selection.plural(target)
    print("  real %s still named '%s'      %d/%d"
          % (plural, target, true_named, n_true))
    print("  non-%s named '%s'      %d/%d = %.1f%%  <-- BAR B2"
          % (plural, target, wrong_named, n_wrong,
             100.0 * wrong_named / max(1, n_wrong)))
    print("  labels the model gave those 23 objects: %s" % wrong_labels)
    print("  objects with ANY proposal at all:      %d/%d true, %d/%d wrong"
          % (true_any, n_true, wrong_any, n_wrong))

    if ratios:
        print()
        print("  --- box geometry against the human box ---")
        print("  model area / human area      p10=%.2f  p50=%.2f  p90=%.2f"
              % (pct(ratios, .1), pct(ratios, .5), pct(ratios, .9)))
        print("  human box covered by model   p10=%.2f  p50=%.2f  p90=%.2f"
              % (pct(contain, .1), pct(contain, .5), pct(contain, .9)))
        print("  model box inside human box   p10=%.2f  p50=%.2f  p90=%.2f"
              % (pct(mod_in_hum, .1), pct(mod_in_hum, .5), pct(mod_in_hum, .9)))
        print("  IoU of the named matches      p10=%.2f  p50=%.2f  p90=%.2f"
              % (pct(ious_named, .1), pct(ious_named, .5), pct(ious_named, .9)))
        print("  model box SMALLER than human  %d/%d (%.0f%%)"
              % (sum(1 for v in ratios if v < 1.0), len(ratios),
                 100.0 * sum(1 for v in ratios if v < 1.0) / len(ratios)))
        print("  model box covers >=90%% of human box %d/%d (%.0f%%)"
              % (sum(1 for v in contain if v >= 0.9), len(contain),
                 100.0 * sum(1 for v in contain if v >= 0.9) / len(contain)))
    return {"n_human_good": n_human_good, "det_iou": det_iou,
            "det_cover": det_cover, "name_iou": name_iou,
            "name_cover": name_cover, "true_named": true_named,
            "wrong_named": wrong_named, "n_true": n_true, "n_wrong": n_wrong}


def _classify(rec, keyitems, byimg):
    """Return ('key', keyitem) | ('human_good', None) | ('unknown', None).

    A key item is an ADJUDICATED LOCATION, so the match is deliberately
    looser than the object match: the new proposal boxes are bigger than the
    old ones (the whole-machine box rule), so the old adjudicated box may sit
    inside the new one without a 0.5 IoU.
    """
    best, bk = 0.0, None
    for k in keyitems:
        if k["image"] != rec["image"]:
            continue
        v, c = overlap(rec["box"], k["box"])
        if v > best:
            best, bk = v, k
    if bk is not None:
        v, c = overlap(rec["box"], bk["box"])
        if v >= 0.3 or c >= 0.5:
            return "key", bk
    good = [b["box_xyxy"] for b in byimg[rec["image"]]["boxes"]
            if b["status"] == "good"]
    v, c, _ = best_overlap(rec["box"], good)
    if v >= 0.5 or c >= 0.5:
        return "human_good", None
    return "unknown", None


def _verdict(r, target=selection.DEFAULT_TARGET):
    """The accepted/rejected flag of a verification record.

    Newer records carry an explicit `verdict`; older ones (the v3 file) only
    carry the label the model chose.
    """
    if "verdict" in r:
        return r.get("verdict")
    return r.get("label") == target


def score_verify(path, byimg, keyitems, target):
    rows = read_jsonl(path)
    print()
    print("=" * 74)
    print("VERIFICATION STAGE - %s" % os.path.basename(path))
    print("=" * 74)
    arms = {}
    for r in rows:
        arms.setdefault(r["arm"], []).append(r)

    print("  %-28s %-16s %-16s %s" % ("arm", "true kept", "human-good kept",
                                      "wrong accepted (B2)"))
    summary = {}
    for arm in sorted(arms):
        nt = nw = nh = ta = wa = ha = 0
        for r in arms[arm]:
            kind, k = _classify(r, keyitems, byimg)
            v = _verdict(r, target) is True
            if kind == "key":
                if k["answer"] == target:
                    nt += 1
                    ta += v
                elif k["answer"]:
                    nw += 1
                    wa += v
            elif kind == "human_good":
                nh += 1
                ha += v
        summary[arm] = (nt, nw, nh, ta, wa, ha)
        print("  %-28s %2d/%-2d        %2d/%-2d           %2d/%-2d = %5.1f%%"
              % (arm, ta, nt, ha, nh, wa, nw, 100.0 * wa / max(1, nw)))
    return summary


def score_two_view(path, byimg, keyitems, pairs, target):
    """The pipeline rule: accept only when BOTH views agree."""
    rows = read_jsonl(path)
    byarm = {}
    for r in rows:
        byarm.setdefault(r["arm"], {})[(r["image"], tuple(r["box"]))] = r

    print()
    print("=" * 74)
    print("TWO-VIEW RULE (accept only when both views agree)")
    print("=" * 74)
    for a, b in pairs:
        va, vb = byarm.get(a, {}), byarm.get(b, {})
        nt = nw = ta = wa = 0
        for k in set(va) & set(vb):
            kind, kk = _classify(va[k], keyitems, byimg)
            if kind != "key":
                continue
            both = _verdict(va[k], target) is True and _verdict(vb[k], target) is True
            if kk["answer"] == target:
                nt += 1
                ta += both
            elif kk["answer"]:
                nw += 1
                wa += both
        print("  %-26s + %-26s  wrong accepted %2d/%2d = %5.1f%%   true kept %2d/%2d"
              % (a, b, wa, nw, 100.0 * wa / max(1, nw), ta, nt))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default="telehandler_all_all_20261107_122637")
    ap.add_argument("--propose", default="")
    ap.add_argument("--verify", default="")
    ap.add_argument("--pairs", default="",
                    help="comma list of arm+arm pairs for the two-view rule")
    selection.add_args(ap)
    args = ap.parse_args()
    selection_ctx = selection.from_args(args)
    target = selection_ctx.target
    kit = selection_ctx.answer_key_dir

    byimg = load_annotations(args.dataset)
    keyitems = load_answer_key(kit)
    if args.propose:
        score_propose(args.propose, byimg, keyitems, target)
    if args.verify:
        score_verify(args.verify, byimg, keyitems, target)
        if args.pairs:
            pairs = []
            for p in args.pairs.split(","):
                if "+" in p:
                    a, b = p.split("+", 1)
                    pairs.append((a.strip(), b.strip()))
            score_two_view(args.verify, byimg, keyitems, pairs, target)


if __name__ == "__main__":
    main()
