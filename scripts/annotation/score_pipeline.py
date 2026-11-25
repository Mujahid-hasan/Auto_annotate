"""SCORE the END-TO-END annotation pipeline.

    frame -> SAHI tiles (1024 px @2x, NEAREST) -> the Annotator CHOOSES a
    class for every machine -> per-class NMS -> the box is expanded by the
    measured calibration -> the Verifier answers the FEATURE question on a
    padded crop -> accept / queue / discard.

Reported, always separately (design doc 2.15):
    DETECTION  - did a box land on the object at all?
    NAMING     - was it called `telehandler`?

And, on the 35 adjudicated locations (the owner's answer key):
    BAR B2     - false accept = non-telehandlers the pipeline accepts.

Usage:
    python scripts/annotation/score_pipeline.py \
        --propose reports/annotation/telehandler/raw_propose_v4.jsonl \
        --verify reports/annotation/telehandler/raw_verify_v4_all.jsonl \
        --rule tip_only
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import selection  # noqa: E402
from sweep_rules import RULES, verdict  # noqa: E402
from vlm import ROOT, area, inter_area, iou, read_jsonl  # noqa: E402

DATASETS = os.path.join(ROOT, "Datasets")


def pct(v, p):
    if not v:
        return float("nan")
    v = sorted(v)
    return v[min(len(v) - 1, int(len(v) * p))]


def overlap(p, g):
    i = inter_area(p, g)
    return iou(p, g), i / max(1e-6, area(g))


def load_key(kit):
    answers = {}
    with open(os.path.join(kit, "answers.csv"), encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("index"):
                continue
            p = line.split(",")
            a = (p[1] or "").strip().lower().replace(" ", "_")
            if a:
                answers[int(p[0])] = a
    key = json.load(open(os.path.join(kit, "key.json"), encoding="utf-8"))
    return [{"index": it["index"], "image": it["image"], "box": list(it["box"]),
             "answer": answers.get(it["index"], "")} for it in key["items"]]


def expand(b, f):
    if not f:
        return list(b)
    w = (b[2] - b[0]) * f
    h = (b[3] - b[1]) * f
    return [b[0] - w, b[1] - h, b[2] + w, b[3] + h]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default="telehandler_all_all_20261107_122637")
    ap.add_argument("--propose", required=True)
    ap.add_argument("--verify", required=True)
    ap.add_argument("--rule", default="tip_only")
    ap.add_argument("--expand", type=float, default=0.0,
                    help="the box-expansion fraction applied before "
                         "verification (the crop is cut from the expanded box)")
    ap.add_argument("--frames", type=int, default=20)
    ap.add_argument("--rescue", default="all",
                    help="which proposal labels may be RESCUED (promoted to "
                         "the target by the verification): 'all', 'none', or "
                         "a comma list of labels")
    ap.add_argument("--label", default="")
    selection.add_args(ap)
    args = ap.parse_args()
    selection_ctx = selection.from_args(args)
    target = selection_ctx.target
    kit = selection_ctx.answer_key_dir

    if args.rescue == "none":
        rescue_set = set()
    elif args.rescue == "all":
        rescue_set = None          # every label
    else:
        rescue_set = {s.strip() for s in args.rescue.split(",") if s.strip()}

    rule = RULES[args.rule]
    rows = read_jsonl(args.propose)
    ann = json.load(open(os.path.join(DATASETS, args.dataset, "annotations.json"),
                         encoding="utf-8"))
    byimg = {e["image"]: e for e in ann}
    key = load_key(kit)

    # the proposal stage
    props = {}
    for r in rows:
        props.setdefault(r["image"], []).extend(r.get("all", []))
    # the verification stage
    ver = {}
    for r in read_jsonl(args.verify):
        ver[(r["image"], tuple(round(v, 1) for v in r["box"]))] = r

    def find_ver(pbox, image):
        for key2, r in ver.items():
            if key2[0] != image:
                continue
            if iou(list(key2[1]), pbox) >= 0.98:
                return r
        return None

    print("=" * 74)
    print("END-TO-END PIPELINE - %s" % (args.label or os.path.basename(args.propose)))
    print("=" * 74)
    print("  rule=%s  expand=%.2f  frames=%d" % (args.rule, args.expand, len(rows)))

    # ---------- per proposal: the VERIFICATION decides, not the label ----
    n_prop = 0
    n_cand = 0
    rescued = 0
    accepted = []
    for image, plist in props.items():
        for p in plist:
            n_prop += 1
            box = expand(p["box"], args.expand)
            r = find_ver(p["box"], image)
            if r is None:
                continue
            v = verdict(r.get("features"), rule) if r.get("question") == "feat" \
                else (r.get("label") == target)
            if p["label"] == target:
                n_cand += 1
            elif v and (rescue_set is None or p["label"] in rescue_set):
                rescued += 1
            if v and (p["label"] == target
                      or rescue_set is None or p["label"] in rescue_set):
                accepted.append((image, box, p["label"],
                                 "candidate" if p["label"] == target else "rescued"))

    def classify(image, box):
        best, bk = 0.0, None
        for k in key:
            if k["image"] != image:
                continue
            v, c = overlap(box, k["box"])
            if v > best:
                best, bk = v, k
        if bk is not None:
            v, c = overlap(box, bk["box"])
            if v >= 0.3 or c >= 0.5:
                return ("true" if bk["answer"] == target else "wrong"), bk
        g = [b["box_xyxy"] for b in byimg[image]["boxes"] if b["status"] == "good"]
        v, c = 0.0, 0.0
        for x in g:
            vv, cc = overlap(box, x)
            if vv > v:
                v, c = vv, cc
        if v >= 0.5 or c >= 0.5:
            return "human_good", None
        return "unknown", None

    # ---------- DETECTION and NAMING over the human-'good' boxes ----------
    n_good = 0
    det = 0
    named = 0
    nmm = {}
    for image, plist in props.items():
        g = [b["box_xyxy"] for b in byimg[image]["boxes"] if b["status"] == "good"]
        n_good += len(g)
        for j, gb in enumerate(g):
            hit = False
            hit_named = False
            labs = set()
            for p in plist:
                box = expand(p["box"], args.expand)
                v, c = overlap(box, gb)
                if v >= 0.5 or c >= 0.5:
                    hit = True
                    labs.add(p["label"])
                    r = find_ver(p["box"], image)
                    if r is None:
                        continue
                    vv = verdict(r.get("features"), rule) if r.get("question") == "feat" \
                        else (r.get("label") == target)
                    if vv and (p["label"] == target
                               or rescue_set is None or p["label"] in rescue_set):
                        hit_named = True
            det += hit
            named += hit_named
            if hit and not hit_named:
                for l in labs:
                    nmm[l] = nmm.get(l, 0) + 1

    # ---------- the 35 adjudicated locations ----------
    n_true = sum(1 for k in key if k["answer"] == target)
    n_wrong = sum(1 for k in key if k["answer"] and k["answer"] != target)
    true_ok = wrong_ok = 0
    for k in key:
        hit = False
        for image, plist in props.items():
            if image != k["image"]:
                continue
            for p in plist:
                box = expand(p["box"], args.expand)
                v, c = overlap(box, k["box"])
                if not (v >= 0.3 or c >= 0.5):
                    continue
                r = find_ver(p["box"], image)
                if r is None:
                    continue
                vv = verdict(r.get("features"), rule) if r.get("question") == "feat" \
                    else (r.get("label") == target)
                if vv and (p["label"] == target
                           or rescue_set is None or p["label"] in rescue_set):
                    hit = True
        if k["answer"] == target:
            true_ok += hit
        elif k["answer"]:
            wrong_ok += hit

    # ---------- the queue ----------
    queued = 0
    for image, plist in props.items():
        for p in plist:
            if p["label"] != target:
                continue
            r = find_ver(p["box"], image)
            if r is None:
                continue
            vv = verdict(r.get("features"), rule) if r.get("question") == "feat" \
                else (r.get("label") == target)
            if not vv:
                queued += 1

    print()
    print("  proposals (all labels)        %d  = %.1f per frame"
          % (n_prop, n_prop / max(1, len(rows))))
    print("  candidates (claim %s) %d  = %.2f per frame"
          % (target, n_cand, n_cand / max(1, len(rows))))
    print("  accepted by verification      %d  (%d rescued from a wrong label)"
          % (len(accepted), rescued))
    print()
    print("  --- the 47 human-'good' boxes ---")
    print("  DETECTION  a box on the object      %d/%d = %.1f%%"
          % (det, n_good, 100.0 * det / max(1, n_good)))
    # NAMING includes RESCUE: with --rescue all, any box the verifier confirms
    # counts as named <target> regardless of the proposal's label. Use
    # --rescue none for a target-faithful naming metric (label must match).
    print("  NAMING     called '%s'     %d/%d = %.1f%%"
          % (target, named, n_good, 100.0 * named / max(1, n_good)))
    print("  boxed but not named: %s" % nmm)
    print()
    print("  --- the 35 adjudicated locations ---")
    plural = selection_ctx.plural
    print("  real %s accepted       %d/%d" % (plural, true_ok, n_true))
    print("  non-%s accepted       %d/%d = %.1f%%   <-- BAR B2 (bar <= 2%%)"
          % (plural, wrong_ok, n_wrong, 100.0 * wrong_ok / max(1, n_wrong)))
    # ---------- BAR B1: detector-miss recovery ----------
    n_missed = n_missed_ok = 0
    for image, plist in props.items():
        e = byimg[image]
        det = [b["box_xyxy"] for b in e["boxes"] if not b.get("drawn")]
        drawn = [b["box_xyxy"] for b in e["boxes"]
                 if b["status"] == "good" and b.get("drawn")]
        for g in drawn:
            if max([iou(g, d) for d in det] or [0]) >= 0.5:
                continue          # the detector found it; not a miss
            n_missed += 1
            ok = False
            for p in plist:
                box = expand(p["box"], args.expand)
                v, c = overlap(box, g)
                if not (v >= 0.5 or c >= 0.5):
                    continue
                r = find_ver(p["box"], image)
                if r is None:
                    continue
                vv = verdict(r.get("features"), rule) if r.get("question") == "feat" \
                    else (r.get("label") == target)
                if vv and (p["label"] == target
                           or rescue_set is None or p["label"] in rescue_set):
                    ok = True
            n_missed_ok += ok

    print()
    print("  --- BAR B1: detector-miss recovery ---")
    print("  human-drawn boxes the detector MISSED   %d" % n_missed)
    print("  of those, accepted by the pipeline       %d = %.1f%%   (bar >= 80%%)"
          % (n_missed_ok, 100.0 * n_missed_ok / max(1, n_missed)))

    print()
    print("  human queue                      %d boxes = %.2f per frame"
          % (queued, queued / max(1, args.frames)))
    n_acc_true = sum(1 for image, box, lab, how in accepted
                      if classify(image, box)[0] == "true")
    n_acc_hg = sum(1 for image, box, lab, how in accepted
                   if classify(image, box)[0] == "human_good")
    n_acc_wr = sum(1 for image, box, lab, how in accepted
                   if classify(image, box)[0] == "wrong")
    print("  precision of the accepted set    %d/%d = %.1f%%"
          % (n_acc_true + n_acc_hg, len(accepted),
             100.0 * (n_acc_true + n_acc_hg) / max(1, len(accepted))))


if __name__ == "__main__":
    main()
