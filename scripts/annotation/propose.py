"""PROPOSAL STAGE - the annotator draws the boxes.

The frame is sliced into native-resolution tiles (SAHI-style), each tile is
upscaled with NEAREST and sent to the VLM, and the model must CHOOSE a class
for every machine it sees (not affirm one). Every label's boxes are kept, so
the other classes are scoreable too.

The prompt carries the OWNER'S DOMAIN RULES, not just a class name:
  - report the whole machine, not a part of it
  - an arm/boom is a machine only when attached to a visible vehicle
  - a boom lift carries a railed platform; a telehandler carries forks

The discriminators come from `configs/discriminators_telehandler.yaml`, which
is hash-locked with the run: every row records the sha256 of the rendered
prompt and of the discriminators file, so a number can always be tied to the
exact text that produced it.

Usage (the 20-frame test):
    python scripts/annotation/propose.py --frames 20 \
        --discriminators sharpened --box-rule whole \
        --out reports/annotation/telehandler/raw_propose_v4.jsonl
"""
import argparse
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import yaml
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vlm import (MAX_PIXELS, ROOT, aspect, call_vlm, iou, nms, parse_boxes,  # noqa: E402
                 read_jsonl, sha256_file, sha256_text, tiles, to_pixels,
                 write_jsonl)

DATASETS = os.path.join(ROOT, "Datasets")
DISC_FILE = os.path.join(ROOT, "configs", "discriminators_telehandler.yaml")

# The scaffolding around the menu. The discriminators themselves come from the
# config file, so only the shape of the prompt lives here.
PROMPT_TEMPLATE = (
    "You are an object-detection annotator for construction-site imagery.\n"
    "Look at every MACHINE in this image - a vehicle or a piece of plant - and\n"
    "label each one. Report the WHOLE machine: its chassis and its arm or body\n"
    "together, not a part of it.\n"
    "Ignore everything that is not a machine: loose objects, materials, cones,\n"
    "pallets, ground features, shadows, and fragments of something cut off by\n"
    "the edge of the image.\n"
    "A boom, pole, mast or jib that is NOT attached to a vehicle is NOT a\n"
    "machine - do not report it.\n"
    "{box_rule}"
    "For each machine, choose EXACTLY ONE label from this list:\n"
    "{options}\n"
    "Pay attention to what distinguishes them:\n"
    "{discriminators}\n"
    "Report every machine you can see, including small or distant ones.\n"
    "If there are no machines at all, reply with the single word: none.\n"
    "Reply with JSON only: a list of objects, each "
    "{{\"bbox_2d\": [x1,y1,x2,y2], \"label\": \"<one label from the list>\"}}.\n"
    "Coordinates are relative to the image, in the range 0-1000."
)

# The box-size fix, as a prompt rule (owner complaint, 2026-11-15: the machine
# is "partially visible inside the red box"). A box that cuts the machine is a
# bad TRAINING box, not only a bad review picture.
BOX_RULES = {
    "none": "",
    "whole": (
        "The box must enclose the WHOLE machine: the chassis, its wheels, the\n"
        "arm, and whatever is at the tip of the arm - including a boom that is\n"
        "raised or extended, and the attachment hanging from it. Do not cut the\n"
        "machine off. If the machine runs off the edge of the image, box only\n"
        "the part that is visible.\n"
    ),
}

SLIVER_ASPECT = 3.0


def load_discriminators(which):
    spec = yaml.safe_load(open(DISC_FILE, encoding="utf-8"))
    return spec, spec[which]


def pick_frames(ann, n, images):
    if images:
        want = {s.strip() for s in images.split(",") if s.strip()}
        return [e for e in ann if e["image"] in want]
    cands = sorted(
        [e for e in ann if any(b["status"] == "good" for b in e["boxes"])],
        key=lambda e: sum(1 for b in e["boxes"] if b["status"] == "good"),
        reverse=True)
    if n <= 0:                       # every frame of the class
        return [e for e in ann]
    return cands[:n]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default="telehandler_all_all_20261107_122637")
    ap.add_argument("--target", default="telehandler")
    ap.add_argument("--frames", type=int, default=20)
    ap.add_argument("--images", default="")
    ap.add_argument("--workers", type=int, default=10)
    ap.add_argument("--size", type=int, default=1024)
    ap.add_argument("--overlap", type=float, default=0.2)
    ap.add_argument("--upscale", type=int, default=2)
    ap.add_argument("--resample", default="NEAREST")
    ap.add_argument("--max-tokens", type=int, default=8192)
    ap.add_argument("--discriminators", default="sharpened",
                    choices=["current", "sharpened"])
    ap.add_argument("--box-rule", default="whole", choices=list(BOX_RULES))
    ap.add_argument("--expand", type=float, default=0.0,
                    help="expand every kept box by this fraction of its size on "
                         "each side, after NMS (0 = off)")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    spec, disc = load_discriminators(args.discriminators)
    labels = spec["labels"]
    prompt = PROMPT_TEMPLATE.format(
        options="\n".join("  - " + o for o in labels),
        discriminators=disc,
        box_rule=BOX_RULES[args.box_rule])
    prompt_hash = sha256_text(prompt)
    disc_hash = sha256_file(DISC_FILE)

    base = os.path.join(DATASETS, args.dataset)
    ann = json.load(open(os.path.join(base, "annotations.json"), encoding="utf-8"))
    picked = pick_frames(ann, args.frames, args.images)
    print("frames=%d size=%d up=%d resample=%s disc=%s box_rule=%s expand=%.2f"
          % (len(picked), args.size, args.upscale, args.resample,
             args.discriminators, args.box_rule, args.expand), flush=True)
    print("prompt_sha256=%s  discriminators_sha256=%s" % (prompt_hash, disc_hash),
          flush=True)

    done = {r["image"] for r in read_jsonl(args.out)}
    fh = open(args.out, "a", encoding="utf-8")
    t0 = time.time()

    def work(entry):
        if entry["image"] in done:
            return
        W, H = entry["width"], entry["height"]
        good = [b["box_xyxy"] for b in entry["boxes"] if b["status"] == "good"]
        bad = [b["box_xyxy"] for b in entry["boxes"] if b["status"] == "bad"]
        det = [b["box_xyxy"] for b in entry["boxes"] if not b.get("drawn")]
        sl = tiles(W, H, args.size, args.overlap)
        allb = []
        ntok = 0
        tile_status = {}
        bad_replies = []
        errors = []
        frame = Image.open(os.path.join(base, entry["image"])).convert("RGB")
        img_lock = threading.Lock()
        # The per-frame accounting is read-modify-write, so it needs its own
        # lock: two tiles finishing together lost an increment, and the
        # sum(tile_status) == n_slices assert then aborted a HEALTHY frame.
        acc_lock = threading.Lock()

        def one(t):
            nonlocal ntok
            x0, y0, x1, y1 = t
            # the frame is decoded ONCE per frame, not once per tile: the api
            # group is 15,224x5,583 and re-reading it for each of its 133
            # tiles was ~1 GB of disk I/O per frame for nothing.
            with img_lock:
                c = frame.crop((x0, y0, x1, y1))
                cw0, ch0 = c.size
                if cw0 * ch0 * args.upscale ** 2 > MAX_PIXELS:
                    with acc_lock:
                        tile_status["oversize"] = tile_status.get("oversize", 0) + 1
                    return []
                if args.upscale != 1:
                    c = c.resize((cw0 * args.upscale, ch0 * args.upscale),
                                 getattr(Image, args.resample))
            from vlm import encode_jpeg
            b64 = encode_jpeg(c, 92)
            try:
                out, dt = call_vlm(b64, prompt, max_tokens=args.max_tokens)
            except Exception as e:
                # A tile that never got an answer is NOT a tile with nothing in
                # it. Returning [] here wrote 652 of 680 frames as empty rows on
                # 2026-11-16 while the server was unreachable (error rule E1).
                with acc_lock:
                    errors.append("%s: %s" % (type(e).__name__, e))
                return []
            content = out["choices"][0]["message"]["content"]
            boxes, status = parse_boxes(content)
            with acc_lock:
                ntok += out.get("usage", {}).get("prompt_tokens", 0)
                tile_status[status] = tile_status.get(status, 0) + 1
                if status in ("truncated", "unparseable"):
                    bad_replies.append({
                        "tile": [x0, y0, x1, y1], "status": status,
                        "finish": out["choices"][0].get("finish_reason"),
                        "reply": (content or "")[:2000]})
            res = []
            for b in boxes:
                gx1, gy1, gx2, gy2 = to_pixels(list(b["bbox_2d"][:4]), cw0, ch0)
                res.append(([x0 + gx1, y0 + gy1, x0 + gx2, y0 + gy2],
                            (b.get("label") or "").strip().lower().replace(" ", "_")))
            return res

        with ThreadPoolExecutor(max_workers=args.workers) as ex:
            for r in ex.map(one, sl):
                allb.extend(r)

        # Fail closed: a tile with no reply means the frame is UNKNOWN, never
        # empty. Nothing is written, so a resume re-runs this frame.
        if errors:
            raise SystemExit(
                "FATAL: %d of %d tiles got no reply on %s (first: %s) - "
                "a tile that never answered is not a zero"
                % (len(errors), len(sl), entry["image"], errors[0]))
        accounted = sum(tile_status.values())
        if accounted != len(sl):
            raise SystemExit(
                "FATAL: %s accounted for %d of %d tiles (%s)"
                % (entry["image"], accounted, len(sl), tile_status))

        # per-class NMS: a box of one class must never delete a box of another
        bylabel = {}
        for p, lb in allb:
            bylabel.setdefault(lb, []).append(p)
        kept = []
        for lb, bs in bylabel.items():
            for b, _ in nms([(p, p) for p in bs]):
                kept.append((b, lb))

        # optional geometric box expansion (alternative to the prompt rule)
        if args.expand:
            grown = []
            for p, lb in kept:
                w = (p[2] - p[0]) * args.expand
                h = (p[3] - p[1]) * args.expand
                grown.append(([p[0] - w, p[1] - h, p[2] + w, p[3] + h], lb))
            kept = grown

        th = [(p, lb) for p, lb in kept if lb == args.target]
        found, used = set(), set()
        for p, _ in th:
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
        # DETECTION: a box of ANY label on the object
        found_any, used_any = set(), set()
        for p, _ in kept:
            best, bj = 0.0, -1
            for j, g in enumerate(good):
                if j in used_any:
                    continue
                v = iou(p, g)
                if v > best:
                    best, bj = v, j
            if best >= 0.5:
                used_any.add(bj)
                found_any.add(bj)
        drawn = [b["box_xyxy"] for b in entry["boxes"]
                 if b["status"] == "good" and b.get("drawn")]
        missed = [g for g in drawn if max([iou(g, d) for d in det] or [0]) < 0.5]
        labels_seen = {}
        for p, lb in kept:
            labels_seen[lb] = labels_seen.get(lb, 0) + 1

        rec = {"image": entry["image"], "n_slices": len(sl), "prompt_tokens": ntok,
               "n_bad_status": sum(v for k, v in tile_status.items()
                                   if k in ("truncated", "unparseable")),
               "tile_status": tile_status, "bad_replies": bad_replies[:8],
               "prompt_sha256": prompt_hash, "discriminators_sha256": disc_hash,
               "discriminators": args.discriminators, "box_rule": args.box_rule,
               "expand": args.expand, "size": args.size, "upscale": args.upscale,
               "overlap": args.overlap, "resample": args.resample,
               "n_good": len(good), "n_good_found_named": len(found),
               "n_good_found_any": len(found_any),
               "n_target_proposals": len(th), "n_all_proposals": len(kept),
               "n_det_missed": len(missed),
               "n_det_missed_found_named": sum(
                   1 for g in missed if any(iou(g, p) >= 0.5 for p, _ in th)),
               "n_det_missed_found_any": sum(
                   1 for g in missed if any(iou(g, p) >= 0.5 for p, _ in kept)),
               "labels_seen": labels_seen,
               "all": [{"box": [round(v, 1) for v in p], "label": lb,
                        "sliver": aspect(p) >= SLIVER_ASPECT} for p, lb in kept]}
        write_jsonl(fh, rec)
        print("   %-44s tok=%7d all=%3d target=%3d named=%2d/%2d any=%2d/%2d %s"
              % (os.path.basename(entry["image"])[:44], ntok, len(kept), len(th),
                 len(found), len(good), len(found_any), len(good), labels_seen),
              flush=True)

    with ThreadPoolExecutor(max_workers=max(1, args.workers // 4)) as ex:
        list(ex.map(work, picked))
    fh.close()
    print("DONE in %.1f min -> %s" % ((time.time() - t0) / 60, args.out))


if __name__ == "__main__":
    main()
