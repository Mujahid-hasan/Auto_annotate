import json
import os
from collections import Counter

REPO = r"G:\Project\Insite\Auto_annotate"
R = os.path.join(REPO, "reports", "annotation", "telehandler")


def load(p):
    out = []
    for line in open(p, encoding="utf-8"):
        line = line.strip()
        if line:
            try:
                out.append(json.loads(line))
            except Exception:
                pass
    return out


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


ann = json.load(open(os.path.join(REPO, "Datasets",
                                  "telehandler_all_all_20261107_122637",
                                  "annotations.json"), encoding="utf-8"))
byimg = {e["image"]: e for e in ann}

ch = load(os.path.join(R, "raw_choice_proposal.jsonl"))
print("proposal-stage forced choice, telehandler, 20 frames, 1024px tiles @2x NEAREST")
print()
g = sum(r["n_good"] for r in ch)
f = sum(r["n_good_found"] for r in ch)
dm = sum(r["n_det_missed"] for r in ch)
dmf = sum(r["n_det_missed_found"] for r in ch)
allp = sum(r["n_all_proposals"] for r in ch)
tgt = sum(r["n_target_proposals"] for r in ch)
# precision of the target-labelled proposals
hit = 0
for r in ch:
    e = byimg[r["image"]]
    good = [b["box_xyxy"] for b in e["boxes"] if b["status"] == "good"]
    used = set()
    for p in r["pred"]:
        best, bj = 0.0, -1
        for j, g2 in enumerate(good):
            if j in used:
                continue
            v = iou(p, g2)
            if v > best:
                best, bj = v, j
        if best >= 0.5:
            used.add(bj)
            hit += 1
print("%-40s %s" % ("recall (human-good found)", "%d/%d = %.1f%%" % (f, g, 100 * f / g)))
print("%-40s %s" % ("detector-miss recovery", "%d/%d = %.1f%%" % (dmf, dm, 100 * dmf / dm)))
print("%-40s %d   (%.1f per frame)" % ("all proposals (12 labels)", allp, allp / len(ch)))
print("%-40s %d   (%.1f per frame)" % ("labelled telehandler", tgt, tgt / len(ch)))
print("%-40s %d/%d = %.1f%%" % ("PRECISION of telehandler labels", hit, tgt, 100 * hit / tgt))
print("%-40s %d   (%.1f per frame)" % ("telehandler labels that are wrong", tgt - hit, (tgt - hit) / len(ch)))
print()
print("compare, same 20 frames:")
print("  whole frame      recall  0/47 =  0.0%   proposals/frame  4.3")
print("  SAHI-2048        recall 26/47 = 55.3%   proposals/frame  5.8   unmatched 77.4%")
print("  SAHI-1024 @2x    recall 43/47 = 91.5%   proposals/frame 17.9   unmatched 88.0%")
print("  CHOICE @2x       recall %d/%d = %5.1f%%   proposals/frame %4.1f   (telehandler labels only)"
      % (f, g, 100 * f / g, tgt / len(ch)))
print()
labs = Counter()
for r in ch:
    for k, v in r["labels_seen"].items():
        labs[k] += v
print("what the 12-label proposal pass labelled, all frames:")
for k, v in labs.most_common():
    print("   %-22s %4d" % (k, v))
