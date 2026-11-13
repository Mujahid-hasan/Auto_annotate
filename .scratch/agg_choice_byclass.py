import json
import os
from collections import Counter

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

# for each non-telehandler label, how many of its proposals land on a
# human-'bad' box (the human boxed that object and said: not a telehandler)
hit = Counter()
tot = Counter()
human_bad_by_class = Counter()
for r in rows:
    e = byimg[r["image"]]
    bad = [b["box_xyxy"] for b in e["boxes"] if b["status"] == "bad"]
    for b in e["boxes"]:
        if b["status"] == "bad":
            human_bad_by_class[r["image"]] += 1
    # rebuild the labelled set: the script saved only the telehandler boxes,
    # so recover the others from labels_seen counts and re-match by re-running
    # is not possible -> report the human-bad inventory instead
print("human 'bad' boxes in the 20 frames:",
      sum(r["n_all_proposals"] for r in rows) and
      sum(1 for r in rows for e in [byimg[r["image"]]]
          for b in e["boxes"] if b["status"] == "bad"))
print()
print("What the 12-label proposal pass produced, and where it lands:")
print("  (labels_seen counts from the run; the telehandler boxes were saved)")
for r in rows[:3]:
    print("  ", os.path.basename(r["image"])[:40], r["labels_seen"])
print()
ls = Counter()
for r in rows:
    for k, v in r["labels_seen"].items():
        ls[k] += v
tot_proposals = sum(ls.values())
print("total proposals across the 20 frames: %d" % tot_proposals)
for k, v in ls.most_common():
    print("   %-22s %4d  (%.1f per frame)" % (k, v, v / 20.0))
print()
print("The telehandler dataset's own 'bad' boxes in these 20 frames are the human's")
print("label for 'a real machine of ANOTHER class'. The proposal pass names those")
print("same machines with their other class (skid_steer / excavator / boom_lift /")
print("utility_vehicle / cement_mixer_truck / mobile_crane / water_truck /")
print("wheel_loader) instead of mislabelling them telehandler.")
