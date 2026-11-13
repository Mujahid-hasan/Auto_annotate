"""PROPOSAL-STAGE FORCED CHOICE for the telehandler.

Hypothesis (from the 20-frame verification result): for the telehandler, the
forced choice belongs in the PROPOSAL stage, not (only) in verification.

  - the mixer's confusion set is narrow (pump trucks) and its objects are big
    (5.8 visual tokens), so a crop-level forced choice can tell them apart;
  - the telehandler's confusion set is broad (skid steer, excavator, boom
    lift, ...) and its objects are small (2.4-4 tokens), so at crop scale
    (median 126 px) they are indistinguishable.

In the proposal stage the object is seen in a 1024 px tile upscaled 2x, where
it is 4.8 tokens, and the model must CHOOSE a category rather than affirm
one. The 12-label menu and its discriminators are the telehandler's own
written definition (configs/classes.yaml confusable + must_have + reject).

Measures, against the human's full-frame review:
  recall    = proposals labelled telehandler that match a human-good box
  precision = of those, how many are correct
  yield     = proposals labelled telehandler per frame
"""
import argparse
import base64
import io
import json
import math
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from PIL import Image

REPO = r"G:\Project\Insite\Auto_annotate"
sys.path.insert(0, os.path.join(REPO, ".scratch"))
from full_annotate_measure import (MAX_PIXELS, call_vlm, parse_boxes,
                                   to_pixels, iou)  # noqa: E402

DATASETS = os.path.join(REPO, "Datasets")
_lock = threading.Lock()

DISCRIMINATORS = """telehandler = a self-propelled wheeled chassis with ONE long telescopic boom
  that slides in and out, pivoted LOW at the REAR of the chassis, normally carrying
  forks or a lifting attachment at its tip. A fully retracted boom is still a
  telehandler if the pivot is low at the rear.
skid_steer = short wheelbase, a bucket on two arms, NO telescopic boom.
excavator = a digger arm with a bucket; if only the arm is visible with NO chassis,
  it is not a telehandler.
forklift = a vertical mast standing directly ahead of the operator, no boom.
wheel_loader = a bucket on a short front linkage, not a long telescopic boom.
boom_lift = a boom carrying a basket or platform for a person.
mobile_crane = a lattice or telescopic jib on a truck chassis, with a hook.
reach_stacker = a container-handling machine with a tall telescopic boom, usually
  on a wheeled chassis with a driver's cab to the side.
cement_mixer_truck = a truck chassis carrying a rotating drum.
water_truck = a tanker.
utility_vehicle = a pickup, van or ute.
other = anything else, including no machine at all."""

OPTIONS = ["telehandler", "skid_steer", "excavator", "forklift", "wheel_loader",
           "boom_lift", "mobile_crane", "reach_stacker", "cement_mixer_truck",
           "water_truck", "utility_vehicle", "other"]

PROMPT = (
    "You are an object-detection annotator for construction-site imagery.\n"
    "Look at EVERY machine in this image and label each one.\n"
    "For each machine, choose EXACTLY ONE label from this list:\n"
    "{options}\n"
    "Pay attention to what distinguishes them:\n"
    "{discriminators}\n"
    "Report every occurrence, including small or distant ones.\n"
    "If there are no machines at all, reply with the single word: none.\n"
    "Reply with JSON only: a list of objects, each "
    "{{\"bbox_2d\": [x1,y1,x2,y2], \"label\": \"<one label from the list>\"}}.\n"
    "Coordinates are relative to the image, in the range 0-1000."
)


def tiles(W, H, size, overlap):
    step = max(1, int(size * (1.0 - overlap)))
    out = []
    y = 0
    while y < H:
        x = 0
        while x < W:
            out.append((x, y, min(W, x + size), min(H, y + size)))
            x += step
        y += step
    return out


def nms(boxes, thr=0.5):
    keep = []
    for p in boxes:
        if all(iou(p, q) < thr for q in keep):
            keep.append(p)
    return keep


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default="telehandler_all_all_20261107_122637")
    ap.add_argument("--target", default="telehandler")
    ap.add_argument("--frames", type=int, default=20)
    ap.add_argument("--workers", type=int, default=10)
    ap.add_argument("--size", type=int, default=1024)
    ap.add_argument("--overlap", type=float, default=0.2)
    ap.add_argument("--upscale", type=int, default=2)
    ap.add_argument("--resample", default="NEAREST")
    ap.add_argument("--out", default=os.path.join(REPO, "reports", "annotation",
                                                  "telehandler", "raw_choice_proposal.jsonl"))
    args = ap.parse_args()

    base = os.path.join(DATASETS, args.dataset)
    ann = json.load(open(os.path.join(base, "annotations.json"), encoding="utf-8"))
    prompt = PROMPT.format(options="\n".join("  - " + o for o in OPTIONS),
                            discriminators=DISCRIMINATORS)

    def good_count(e):
        return sum(1 for b in e["boxes"] if b["status"] == "good")
    cands = sorted([e for e in ann if good_count(e)], key=good_count, reverse=True)
    picked = cands[:args.frames]
    print("frames=%d  size=%d up=%d resample=%s" % (len(picked), args.size,
                                                   args.upscale, args.resample), flush=True)

    done = set()
    if os.path.exists(args.out):
        for l in open(args.out, encoding="utf-8"):
            try:
                done.add(json.loads(l)["image"])
            except Exception:
                pass
    fh = open(args.out, "a", encoding="utf-8")
    t0 = time.time()

    def work(entry):
        if entry["image"] in done:
            return
        W, H = entry["width"], entry["height"]
        good = [b["box_xyxy"] for b in entry["boxes"] if b["status"] == "good"]
        bad = [b["box_xyxy"] for b in entry["boxes"] if b["status"] == "bad"]
        det = [b["box_xyxy"] for b in entry["boxes"] if not b.get("drawn")]
        drawn = [b["box_xyxy"] for b in entry["boxes"]
                 if b["status"] == "good" and b.get("drawn")]
        sl = tiles(W, H, args.size, args.overlap)
        allb = []          # (box, label)
        ntok = 0
        nbad = 0

        def one(t):
            nonlocal ntok, nbad
            x0, y0, x1, y1 = t
            im = Image.open(os.path.join(base, entry["image"])).convert("RGB")
            c = im.crop((x0, y0, x1, y1))
            cw0, ch0 = c.size
            if cw0 * ch0 * args.upscale ** 2 > MAX_PIXELS:
                return []
            if args.upscale != 1:
                c = c.resize((cw0 * args.upscale, ch0 * args.upscale),
                             getattr(Image, args.resample))
            buf = io.BytesIO()
            c.save(buf, format="JPEG", quality=92)
            b64 = base64.b64encode(buf.getvalue()).decode()
            try:
                out, dt = call_vlm(b64, prompt)
            except Exception:
                return []
            ntok += out.get("usage", {}).get("prompt_tokens", 0)
            boxes, status = parse_boxes(out["choices"][0]["message"]["content"])
            if status in ("truncated", "unparseable"):
                nbad += 1
            res = []
            for b in boxes:
                gx1, gy1, gx2, gy2 = to_pixels(list(b["bbox_2d"][:4]), cw0, ch0)
                res.append(([x0 + gx1, y0 + gy1, x0 + gx2, y0 + gy2],
                            (b.get("label") or "").strip().lower().replace(" ", "_")))
            return res

        with ThreadPoolExecutor(max_workers=args.workers) as ex:
            for r in ex.map(one, sl):
                allb.extend(r)

        labelled = nms([p for p, _ in allb])
        keep = set(id(p) for p in labelled)
        # nms keeps the first of each cluster; rebuild label per kept box
        kept = []
        for p, lb in allb:
            if id(p) in keep:
                kept.append((p, lb))
                keep.discard(id(p))
        th = [p for p, lb in kept if lb == args.target]
        found = set()
        used = set()
        for p in th:
            best, bj = 0.0, -1
            for j, g in enumerate(good):
                if j in used:
                    continue
                v = iou(p, g)
                if v > best:
                    best, bj = v, j
            if best >= 0.5:
                used.add(bj)
                found.add(bj)
        missed = [g for g in drawn
                  if max([iou(g, d) for d in det] or [0]) < 0.5]
        labels_seen = {}
        for p, lb in kept:
            labels_seen[lb] = labels_seen.get(lb, 0) + 1
        rec = {"image": entry["image"], "n_slices": len(sl), "prompt_tokens": ntok,
               "n_bad_status": nbad, "n_good": len(good),
               "n_good_found": len(found), "n_target_proposals": len(th),
               "n_all_proposals": len(kept), "labels_seen": labels_seen,
               "n_det_missed": len(missed),
               "n_det_missed_found": sum(1 for g in missed
                                         if any(iou(g, p) >= 0.5 for p in th)),
               "pred": th}
        with _lock:
            fh.write(json.dumps(rec) + "\n")
            fh.flush()
            print("   %-44s tok=%7d all=%3d target=%3d found=%2d/%2d missed=%d/%d  %s"
                  % (os.path.basename(entry["image"])[:44], ntok, len(kept), len(th),
                     len(found), len(good),
                     rec["n_det_missed_found"], rec["n_det_missed"], labels_seen),
                  flush=True)

    with ThreadPoolExecutor(max_workers=max(1, args.workers // 4)) as ex:
        list(ex.map(work, picked))
    fh.close()
    print("DONE in %.1f min" % ((time.time() - t0) / 60))


if __name__ == "__main__":
    main()
