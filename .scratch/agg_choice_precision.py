import json
import os

REPO = r"G:\Project\Insite\Auto_annotate"
R = os.path.join(REPO, "reports", "annotation", "telehandler")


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

rows = [json.loads(l) for l in
        open(os.path.join(R, "raw_choice_proposal.jsonl"), encoding="utf-8") if l.strip()]

good_n = bad_n = unlab_n = 0
for r in rows:
    e = byimg[r["image"]]
    good = [b["box_xyxy"] for b in e["boxes"] if b["status"] == "good"]
    bad = [b["box_xyxy"] for b in e["boxes"] if b["status"] == "bad"]
    used = set()
    for p in r["pred"]:
        best, bj = 0.0, -1
        for j, g in enumerate(good):
            if j in used:
                continue
            v = iou(p, g)
            if v > best:
                best, bj = v, j
        if best >= 0.5:
            used.add(bj)
            good_n += 1
            continue
        if any(iou(p, b) >= 0.5 for b in bad):
            bad_n += 1
        else:
            unlab_n += 1

tot = good_n + bad_n + unlab_n
print("the %d telehandler-labelled proposals, broken down:" % tot)
print("  match a human-'good' box (CORRECT)          %3d  (%.1f%%)" % (good_n, 100 * good_n / tot))
print("  match a human-'bad' box (real object, wrong class) %3d  (%.1f%%)" % (bad_n, 100 * bad_n / tot))
print("  on nothing the human boxed                 %3d  (%.1f%%)" % (unlab_n, 100 * unlab_n / tot))
print()
print("so the 'wrong' ones are %d real objects the human rejected as not-telehandler" % (bad_n + unlab_n))
print("and %d of those sit on a human-'bad' box, i.e. the human DID box them and called them"
      % bad_n)
print("another class -- so the model drew a real machine and called it a telehandler.")
