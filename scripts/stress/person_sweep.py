"""Stress test: can the VLM find and box every PERSON in a crowded site photo?

Why this test: the design doc's E5/tripwire says a VLM starts producing garbage
when one image holds ~10+ objects (635 of 720 replies unparseable in the published
benchmark). People are the hardest version of that: many, small, and clustered.

This is deliberately a SEPARATE script. It does not touch configs/classes.yaml,
the telehandler discriminators, or any hash-locked prompt. It reuses the shared
plumbing (tiles, call_vlm, parse_boxes, iou, nms) so a result here is comparable
with the machine tests.

Scoring is the same two-axis split the telehandler test uses, plus the axes a
crowd test needs:

    recall@IoU0.5      - of the people a human boxed, how many got a box
    precision@IoU0.5   - of the boxes the model drew, how many landed on a person
    recall@IoU0.1      - "saw it but boxed it badly" (separates looking from boxing)
    tile_status        - ok/empty/truncated/unparseable, per tile. This is the
                         tripwire readout: unparseable or truncated rising with
                         people-per-tile is the failure mode we are hunting.

Usage:
    python scripts/stress/person_sweep.py --frames 1 --upscale 1 --out r/u1.jsonl
    python scripts/stress/person_sweep.py --frames 1 --upscale 3 --out r/u3.jsonl

Resumable: images already present in --out are skipped.
"""

import argparse
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "annotation"))

from PIL import Image  # noqa: E402

from vlm import (  # noqa: E402
    DATASETS, MAX_PIXELS, call_vlm, encode_jpeg, iou, nms, parse_boxes,
    read_jsonl, tiles, to_pixels, write_jsonl,
)

PROMPT = (
    "You are an object-detection annotator for construction-site imagery.\n"
    "Look at every PERSON in this image - a human being on foot, standing,\n"
    "walking or working. Report the WHOLE body from head to feet where it is\n"
    "visible in the image.\n"
    "Include people who are small, distant, in the background, partly hidden\n"
    "behind a vehicle, a fence or another person, or wearing high-visibility\n"
    "clothing.\n"
    "Do NOT report machines, cones, poles, shadows, or reflections.\n"
    "Report every person you can see, including small or distant ones.\n"
    "If there are no people at all, reply with the single word: none.\n"
    "Reply with JSON only: a list of objects, each\n"
    '{"bbox_2d": [x1,y1,x2,y2], "label": "person"}.\n'
    "Coordinates are relative to the image, in the range 0-1000."
)


def pick_frames(ann, n):
    """The n frames holding the most human-boxed people."""
    scored = []
    for e in ann:
        good = [b for b in e["boxes"]
                if b.get("drawn") and b.get("status") == "good"]
        scored.append((len(good), e))
    scored.sort(key=lambda t: -t[0])
    return [e for c, e in scored[:n] if c > 0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default="person_rawp23_all_20261113_210759")
    ap.add_argument("--frames", type=int, default=1)
    ap.add_argument("--images", default="", help="comma-separated image stems")
    ap.add_argument("--size", type=int, default=1024)
    ap.add_argument("--overlap", type=float, default=0.2)
    ap.add_argument("--upscale", type=int, default=1)
    ap.add_argument("--workers", type=int, default=10)
    ap.add_argument("--max-tokens", type=int, default=4096,
                    help="a crowd reply is long; 512 truncates it")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    base = os.path.join(DATASETS, args.dataset)
    ann = json.load(open(os.path.join(base, "annotations.json"), encoding="utf-8"))
    if args.images:
        want = {s.strip() for s in args.images.split(",") if s.strip()}
        picked = [e for e in ann
                  if os.path.splitext(os.path.basename(e["image"]))[0] in want]
    else:
        picked = pick_frames(ann, args.frames)

    done = {r["image"] for r in read_jsonl(args.out)}
    fh = open(args.out, "a", encoding="utf-8")
    print("frames=%d size=%d up=%d overlap=%.2f" %
          (len(picked), args.size, args.upscale, args.overlap), flush=True)

    totals = {"human": 0, "hit05": 0, "hit01": 0, "props": 0, "true": 0,
              "unparseable": 0, "truncated": 0, "tiles": 0}
    t0 = time.time()

    for entry in picked:
        if entry["image"] in done:
            continue
        W, H = entry["width"], entry["height"]
        human = [b["box_xyxy"] for b in entry["boxes"]
                 if b.get("drawn") and b.get("status") == "good"]
        sl = tiles(W, H, args.size, args.overlap)
        frame = Image.open(os.path.join(base, entry["image"])).convert("RGB")
        img_lock = threading.Lock()
        acc_lock = threading.Lock()
        allb, status_count, ntok = [], {}, [0]

        def one(t):
            x0, y0, x1, y1 = t
            with img_lock:
                c = frame.crop((x0, y0, x1, y1))
                cw0, ch0 = c.size
                if cw0 * ch0 * args.upscale ** 2 > MAX_PIXELS:
                    with acc_lock:
                        status_count["oversize"] = status_count.get("oversize", 0) + 1
                    return []
                if args.upscale != 1:
                    c = c.resize((cw0 * args.upscale, ch0 * args.upscale),
                                 Image.NEAREST)
            b64 = encode_jpeg(c, 92)
            out, _dt = call_vlm(b64, PROMPT, max_tokens=args.max_tokens)
            content = out["choices"][0]["message"]["content"]
            boxes, status = parse_boxes(content)
            with acc_lock:
                status_count[status] = status_count.get(status, 0) + 1
                ntok[0] += out.get("usage", {}).get("prompt_tokens", 0)
            res = []
            for b in boxes:
                gx1, gy1, gx2, gy2 = to_pixels(list(b["bbox_2d"][:4]), cw0, ch0)
                res.append([x0 + gx1, y0 + gy1, x0 + gx2, y0 + gy2])
            return res

        with ThreadPoolExecutor(max_workers=args.workers) as ex:
            for r in ex.map(one, sl):
                allb.extend(r)

        kept = [b for b, _ in nms([(p, p) for p in allb])]

        hit05 = hit01 = 0
        for g in human:
            best = max([iou(g, p) for p in kept] or [0.0])
            hit05 += best >= 0.5
            hit01 += best >= 0.1
        true = sum(1 for p in kept
                   if max([iou(p, g) for g in human] or [0.0]) >= 0.5)

        rec = {
            "image": entry["image"], "width": W, "height": H,
            "n_slices": len(sl), "upscale": args.upscale, "size": args.size,
            "overlap": args.overlap, "prompt_sha256": None,
            "n_human": len(human), "n_props": len(kept),
            "hit_iou05": hit05, "hit_iou01": hit01, "props_true": true,
            "tile_status": status_count, "prompt_tokens": ntok[0],
            "boxes": [{"box": [round(v, 1) for v in p]} for p in kept],
        }
        write_jsonl(fh, rec)
        print("   %-38s ppl=%2d props=%3d hit@.5=%2d hit@.1=%2d true=%3d %s"
              % (os.path.basename(entry["image"])[:38], len(human), len(kept),
                 hit05, hit01, true, status_count), flush=True)
        totals["human"] += len(human)
        totals["hit05"] += hit05
        totals["hit01"] += hit01
        totals["props"] += len(kept)
        totals["true"] += true
        totals["unparseable"] += status_count.get("unparseable", 0)
        totals["truncated"] += status_count.get("truncated", 0)
        totals["tiles"] += len(sl)

    fh.close()
    h = max(1, totals["human"])
    p = max(1, totals["props"])
    print("\n=== SUMMARY (upscale %d, %d px tiles) ===" % (args.upscale, args.size))
    print("  people boxed by a human      %d" % totals["human"])
    print("  RECALL    @IoU0.5            %d/%d = %.1f%%"
          % (totals["hit05"], h, 100.0 * totals["hit05"] / h))
    print("  RECALL    @IoU0.1 (saw it)   %d/%d = %.1f%%"
          % (totals["hit01"], h, 100.0 * totals["hit01"] / h))
    print("  PRECISION @IoU0.5            %d/%d = %.1f%%"
          % (totals["true"], p, 100.0 * totals["true"] / p))
    print("  tiles %d | unparseable %d | truncated %d"
          % (totals["tiles"], totals["unparseable"], totals["truncated"]))
    print("  elapsed %.1f min" % ((time.time() - t0) / 60))


if __name__ == "__main__":
    main()
