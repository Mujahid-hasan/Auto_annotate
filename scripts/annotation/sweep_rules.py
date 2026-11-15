"""Sweep the VERIFICATION rules against the owner's adjudication answer key.

Every variant is SCORED, not guessed. For each rule the report carries the
numbers the pipeline needs:

    B2            wrong accepted / 23   (the bar: <= 2%)
    true kept     the 12 adjudicated real telehandlers still accepted
    human-good    the 41 human-'good' boxes still accepted (retention, B3)
    accepted      the boxes the pipeline would write to the dataset
    queue         boxes routed to a human, per frame (bar B5: <= 30%)
    precision     of the accepted set

A "rule" is a set of arms plus, for the feature arms, the decision rule that
turns the model's feature answers into a verdict. The feature answers are
stored raw, so alternative rules are scored OFFLINE - no GPU time.

Usage:
    python scripts/annotation/sweep_rules.py \
        --verify reports/annotation/telehandler/raw_verify_v4.jsonl
"""
import argparse
import itertools
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vlm import ROOT, read_jsonl  # noqa: E402

TARGET = "telehandler"
DATASETS = os.path.join(ROOT, "Datasets")
KIT = os.path.join(ROOT, "reports", "annotation", "telehandler", "inspect",
                   "adjudicate_v3")


def load_key():
    answers = {}
    with open(os.path.join(KIT, "answers.csv"), encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("index"):
                continue
            p = line.split(",")
            a = (p[1] or "").strip().lower().replace(" ", "_")
            if a:
                answers[int(p[0])] = a
    key = json.load(open(os.path.join(KIT, "key.json"), encoding="utf-8"))
    return [{"index": it["index"], "image": it["image"], "box": list(it["box"]),
             "answer": answers.get(it["index"], "")} for it in key["items"]]


import json  # noqa: E402  (used by load_key)


def iou(a, b):
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0:
        return 0.0
    aa = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])
    ab = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
    return inter / (aa + ab - inter)


def inter_area(a, b):
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    return max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)


# --------------------------------------------------------------------------
# candidate feature rules.  The verdict is computed from the model's own
# feature answers, never asked of the model.
# --------------------------------------------------------------------------
RULES = {
    # the rule as shipped in the config: all four positive features, no veto
    "strict": {
        "require_all": ["chassis_visible", "arm_attached_to_vehicle",
                        "telescopic_arm", "pivot_low_at_rear"],
        "veto_flags": ["front_mast", "wide_bucket_at_front"],
        "veto_tips": ["railed platform for people", "hook on a cable"],
        "allowed_tips": ["forks", "bucket", "container", "nothing", "not visible",
                         "digger bucket"],
    },
    # same, but the pivot may be unobserved (it is a small, hard-to-see detail)
    "no_pivot": {
        "require_all": ["chassis_visible", "arm_attached_to_vehicle",
                        "telescopic_arm"],
        "veto_flags": ["front_mast", "wide_bucket_at_front"],
        "veto_tips": ["railed platform for people", "hook on a cable"],
        "allowed_tips": ["forks", "bucket", "container", "nothing", "not visible",
                         "digger bucket"],
    },
    # the pivot OR the tip is enough to carry it
    "loose_pivot": {
        "require_all": ["chassis_visible", "arm_attached_to_vehicle",
                        "telescopic_arm"],
        "require_any": ["pivot_low_at_rear"],
        "veto_flags": ["front_mast", "wide_bucket_at_front"],
        "veto_tips": ["railed platform for people", "hook on a cable"],
        "allowed_tips": ["forks", "bucket", "container", "nothing", "not visible",
                         "digger bucket"],
    },
    # no tip veto at all - only the flags
    "flags_only": {
        "require_all": ["chassis_visible", "arm_attached_to_vehicle",
                        "telescopic_arm", "pivot_low_at_rear"],
        "veto_flags": ["front_mast", "wide_bucket_at_front"],
        "veto_tips": [],
        "allowed_tips": None,
    },
    # chassis + arm attached + telescopic, nothing else
    "minimal": {
        "require_all": ["chassis_visible", "arm_attached_to_vehicle",
                        "telescopic_arm"],
        "veto_flags": [],
        "veto_tips": [],
        "allowed_tips": None,
    },
    # ---- TIP rules -------------------------------------------------------
    # Measured on the 41 human-'good' boxes (independent of the 35 adjudicated
    # ones): the tip is the most reliable single answer.  At +100% pad the
    # human-'good' tips are forks 36, container 3, digger bucket 1, bucket 1
    # - i.e. 41/41 have a load-carrying tip - while the 23 adjudicated
    # wrong-class objects are 'railed platform for people' 15, 'not visible' 7,
    # 'nothing' 1.  A telehandler carries forks; a boom lift carries a railed
    # platform.  That is the owner's own distinction, so the rule is
    # mechanistic, not a fitted threshold.
    "tip_only": {
        "require_all": [], "veto_flags": [], "veto_tips": [],
        "allowed_tips": ["forks", "bucket", "container", "digger bucket"],
    },
    "tip_plus_chassis": {
        "require_all": ["chassis_visible"], "veto_flags": [], "veto_tips": [],
        "allowed_tips": ["forks", "bucket", "container", "digger bucket"],
    },
    "tip_plus_attached": {
        "require_all": ["chassis_visible", "arm_attached_to_vehicle"],
        "veto_flags": [], "veto_tips": [],
        "allowed_tips": ["forks", "bucket", "container", "digger bucket"],
    },
    "tip_plus_telescopic": {
        "require_all": ["chassis_visible", "arm_attached_to_vehicle",
                        "telescopic_arm"],
        "veto_flags": [], "veto_tips": [],
        "allowed_tips": ["forks", "bucket", "container", "digger bucket"],
    },
    "tip_plus_all": {
        "require_all": ["chassis_visible", "arm_attached_to_vehicle",
                        "telescopic_arm", "pivot_low_at_rear"],
        "veto_flags": [], "veto_tips": [],
        "allowed_tips": ["forks", "bucket", "container", "digger bucket"],
    },
    # forks only - the strictest tip rule
    "forks_only": {
        "require_all": [], "veto_flags": [], "veto_tips": [],
        "allowed_tips": ["forks"],
    },
    # the tip rule plus the one flag that separates a wheel loader (a wide
    # bucket at the FRONT on a short linkage) from a telehandler carrying a
    # bucket attachment at the tip of a long boom.
    "tip_no_wide_bucket": {
        "require_all": [], "veto_flags": ["wide_bucket_at_front"],
        "veto_tips": [], "allowed_tips": ["forks", "bucket", "container",
                                          "digger bucket"],
    },
    "tip_no_flags": {
        "require_all": [], "veto_flags": ["wide_bucket_at_front", "front_mast"],
        "veto_tips": [], "allowed_tips": ["forks", "bucket", "container",
                                          "digger bucket"],
    },
    "tip_chassis_no_wide": {
        "require_all": ["chassis_visible"],
        "veto_flags": ["wide_bucket_at_front"], "veto_tips": [],
        "allowed_tips": ["forks", "bucket", "container", "digger bucket"],
    },
}


def verdict(feats, rule):
    if not feats:
        return None
    for k in rule.get("require_all", []):
        if feats.get(k) is not True:
            return False
    any_keys = rule.get("require_any")
    if any_keys and not any(feats.get(k) is True for k in any_keys):
        return False
    for k in rule.get("veto_flags", []):
        if feats.get(k) is True:
            return False
    tip = (feats.get("tip") or "").strip().lower()
    for veto in rule.get("veto_tips", []):
        if veto.lower() in tip:
            return False
    allowed = rule.get("allowed_tips")
    if allowed is not None and tip not in [a.lower() for a in allowed]:
        return False
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default="telehandler_all_all_20261107_122637")
    ap.add_argument("--verify", required=True)
    ap.add_argument("--frames", type=int, default=20)
    ap.add_argument("--show", type=int, default=40)
    args = ap.parse_args()

    rows = read_jsonl(args.verify)
    byimg = {}
    ann = json.load(open(os.path.join(DATASETS, args.dataset, "annotations.json"),
                         encoding="utf-8"))
    for e in ann:
        byimg[e["image"]] = [b["box_xyxy"] for b in e["boxes"] if b["status"] == "good"]
    key = load_key()

    def classify(rec):
        best, bk = 0.0, None
        for k in key:
            if k["image"] != rec["image"]:
                continue
            v = iou(rec["box"], k["box"])
            if v > best:
                best, bk = v, k
        if bk is not None and best >= 0.5:
            return "true" if bk["answer"] == TARGET else "wrong"
        g = byimg.get(rec["image"], [])
        if any(iou(rec["box"], x) >= 0.5 for x in g):
            return "human_good"
        return "unknown"

    arms = {}
    for r in rows:
        arms.setdefault(r["arm"], {})[(r["image"], tuple(r["box"]))] = r

    # verdicts per (arm, rule)
    verdicts = {}
    for arm, recs in arms.items():
        feature = any(r.get("question") == "feat" for r in recs.values())
        if not feature:
            verdicts[arm] = {k: (r.get("label") == TARGET) for k, r in recs.items()}
        else:
            for rn, rule in RULES.items():
                verdicts[(arm, rn)] = {
                    k: verdict(r.get("features"), rule) for k, r in recs.items()}
            # the plain arm name uses the shipped rule, so a single-arm variant
            # and the same arm inside a pair mean the same thing
            verdicts[arm] = verdicts[(arm, "strict")]

    names = sorted(arms.keys())
    # every spec is (arm, rule_or_None)
    def is_feat(n):
        return any(r.get("question") == "feat" for r in arms[n].values())

    variants = []
    for n in names:
        variants.append(([(n, None)], n))
        if is_feat(n):
            for rn in RULES:
                variants.append(([(n, rn)], "%s[%s]" % (n, rn)))
    for a, b in itertools.combinations(names, 2):
        variants.append(([(a, None), (b, None)], "%s + %s" % (a, b)))
        if is_feat(b):
            for rn in RULES:
                variants.append(([(a, None), (b, rn)], "%s + %s[%s]" % (a, b, rn)))
        if is_feat(a):
            for rn in RULES:
                variants.append(([(a, rn), (b, None)], "%s[%s] + %s" % (a, rn, b)))

    print("=" * 100)
    print("VERIFICATION RULE SWEEP - scored on the 35-item answer key "
          "(12 real, 23 not) and the 41 human-'good' boxes")
    print("=" * 100)
    print("  %-42s %-12s %-14s %-14s %-10s %-8s"
          % ("rule", "B2 (bar<=2%)", "true kept", "human-good", "queue/frame",
             "precision"))
    print("  " + "-" * 98)
    results = []
    for combo, label in variants:
        sets = []
        for arm, rn in combo:
            sets.append(verdicts[(arm, rn)] if rn else verdicts[arm])
        common = set(sets[0].keys())
        for s in sets[1:]:
            common &= set(s.keys())
        n_true = n_wrong = n_hg = 0
        ta = wa = ha = acc = 0
        for k in common:
            rec = None
            for arm in arms.values():
                if k in arm:
                    rec = arm[k]
                    break
            c = classify(rec)
            accept = all(s.get(k) is True for s in sets)
            if c == "true":
                n_true += 1
                ta += accept
            elif c == "wrong":
                n_wrong += 1
                wa += accept
            elif c == "human_good":
                n_hg += 1
                ha += accept
            acc += accept
        b2 = 100.0 * wa / max(1, n_wrong)
        queue = len(common) - acc
        prec = 100.0 * (ta + ha) / max(1, acc)
        results.append((b2, label, wa, n_wrong, ta, n_true, ha, n_hg,
                        queue / args.frames, prec, acc, queue))
    results.sort(key=lambda r: (r[0], -r[5], -r[6]))
    for (b2, label, wa, nw, ta, nt, ha, nh, qpf, prec, acc, queue) in results[:args.show]:
        flag = "OK " if b2 <= 2.0 else "RED"
        print("  %-42s %s %2d/%-2d %5.1f%% %2d/%-2d       %2d/%-2d       %5.2f      %5.1f%%"
              % (label[:42], flag, wa, nw, b2, ta, nt, ha, nh, qpf, prec))


if __name__ == "__main__":
    main()
