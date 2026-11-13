"""20-FRAME CLASS TEST: compare proposal configs on the same frames.

Configs
  whole     1 call, the frame downscaled to the model's 16,384-token cap
  s2048     SAHI 2048px tiles at native resolution, overlap 0.2
  s1024u2   SAHI 1024px tiles at native resolution, upscaled 2x before sending
            (token density is fixed at 32px/token, so upscaling a tile raises
            the effective resolution over a small object)

Reports, per config: recall over human-good boxes, detector-miss recovery,
proposals, unmatched rate, requests and prompt tokens per frame.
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
from full_annotate_measure import (MAX_PIXELS, PROMPT, REFERING, call_vlm,
                                   parse_boxes, to_pixels, iou, smart_resize)  # noqa: E402

DATASETS = os.path.join(REPO, "Datasets")
_lock = threading.Lock()


def tiles(W, H, size, overlap):
    if size == 0:
        return [(0, 0, W, H)]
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


def match(pred, good, thr=0.5):
    used, found = set(), []
    for p in pred:
        best, bj = 0.0, -1
        for j, g in enumerate(good):
            if j in used:
                continue
            v = iou(p, g)
            if v > best:
                best, bj = v, j
        if best >= thr:
            used.add(bj)
            found.append((bj, best))
    return found


def run_config(path, W, H, prompt, cfg, workers, resample="LANCZOS"):
    """cfg = dict(kind, size, overlap, upscale). Returns (pred, n_req, tokens, n_bad)."""
    pred, ntok, nbad, nreq = [], 0, 0, 0
    if cfg["kind"] == "whole":
        im = Image.open(path).convert("RGB")
        sh, sw = smart_resize(H, W)
        if (sw, sh) != (W, H):
            im = im.resize((sw, sh), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=90)
        b64 = base64.b64encode(buf.getvalue()).decode()
        out, dt = call_vlm(b64, prompt)
        ntok = out.get("usage", {}).get("prompt_tokens", 0)
        boxes, status = parse_boxes(out["choices"][0]["message"]["content"])
        if status in ("truncated", "unparseable"):
            nbad += 1
        cw, ch = im.size
        for b in boxes:
            gx1, gy1, gx2, gy2 = to_pixels(list(b["bbox_2d"][:4]), cw, ch)
            pred.append([gx1, gy1, gx2, gy2])
        return pred, 1, ntok, nbad

    sl = tiles(W, H, cfg["size"], cfg["overlap"])
    up = cfg["upscale"]

    def one(t):
        nonlocal ntok, nbad
        x0, y0, x1, y1 = t
        im = Image.open(path).convert("RGB")
        c = im.crop((x0, y0, x1, y1))
        cw0, ch0 = c.size
        if cw0 * ch0 * up * up > MAX_PIXELS:
            return []
        if up != 1:
            c = c.resize((cw0 * up, ch0 * up), getattr(Image, resample))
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
            res.append([x0 + gx1, y0 + gy1, x0 + gx2, y0 + gy2])
        return res

    with ThreadPoolExecutor(max_workers=workers) as ex:
        for r in ex.map(one, sl):
            pred.extend(r)
    return pred, len(sl), ntok, nbad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default="telehandler_all_all_20261107_122637")
    ap.add_argument("--target", default="telehandler")
    ap.add_argument("--frames", type=int, default=20)
    ap.add_argument("--pick", default="top", choices=["top", "hardest"])
    ap.add_argument("--workers", type=int, default=10)
    ap.add_argument("--resample", default="BICUBIC", choices=["LANCZOS","BICUBIC","NEAREST","BILINEAR"])
    ap.add_argument("--tag", default="")
    ap.add_argument("--only", default="")
    ap.add_argument("--out", default=os.path.join(REPO, "reports", "annotation", "telehandler", "raw_class_test20.jsonl"))
    args = ap.parse_args()

    base = os.path.join(DATASETS, args.dataset)
    ann = json.load(open(os.path.join(base, "annotations.json"), encoding="utf-8"))
    prompt = PROMPT % (args.target,
                       REFERING.get(args.target, args.target.replace("_", " ")),
                       args.target)

    def good_count(e):
        return sum(1 for b in e["boxes"] if b["status"] == "good")

    def min_short(e):
        s = [min(b["box_xyxy"][2] - b["box_xyxy"][0],
                 b["box_xyxy"][3] - b["box_xyxy"][1])
             for b in e["boxes"] if b["status"] == "good"]
        return min(s) if s else 10 ** 9

    cands = [e for e in ann if good_count(e)]
    if args.pick == "top":
        cands.sort(key=good_count, reverse=True)
    else:
        cands.sort(key=min_short)
    picked = cands[:args.frames]

    CONFIGS = [
        {"name": "whole", "kind": "whole", "size": 0, "overlap": 0, "upscale": 1},
        {"name": "s2048", "kind": "tiles", "size": 2048, "overlap": 0.2, "upscale": 1},
        {"name": "s1024u2", "kind": "tiles", "size": 1024, "overlap": 0.2, "upscale": 2},
    ]

    print("dataset=%s target=%s frames=%d pick=%s" % (args.dataset, args.target,
                                                      len(picked), args.pick))
    print("referring expression: %s" % REFERING.get(args.target, ""))
    for e in picked:
        print("   %-46s %dx%d  good=%d" % (os.path.basename(e["image"])[:46],
                                           e["width"], e["height"], good_count(e)))
    print(flush=True)

    done = set()
    if os.path.exists(args.out):
        for l in open(args.out, encoding="utf-8"):
            try:
                done.add(json.loads(l)["key"])
            except Exception:
                pass
    fh = open(args.out, "a", encoding="utf-8")
    t0 = time.time()

    if args.only:
        CONFIGS[:] = [c for c in CONFIGS if c["name"] in args.only.split(",")]
    for cfg in CONFIGS:
        print("=== config %s ===" % cfg["name"], flush=True)

        def work(entry):
            key = entry["image"] + "|" + cfg["name"] + ("|" + args.tag if args.tag else "")
            if key in done:
                return
            path = os.path.join(base, entry["image"])
            good = [b["box_xyxy"] for b in entry["boxes"] if b["status"] == "good"]
            bad = [b["box_xyxy"] for b in entry["boxes"] if b["status"] == "bad"]
            det = [b["box_xyxy"] for b in entry["boxes"] if not b.get("drawn")]
            drawn = [b["box_xyxy"] for b in entry["boxes"]
                     if b["status"] == "good" and b.get("drawn")]
            raw, nreq, ntok, nbad = run_config(path, entry["width"], entry["height"],
                                                prompt, cfg, args.workers, args.resample)
            kept = nms(raw)
            found = match(kept, good)
            matched = {a for a, _ in found}
            on_bad = sum(1 for i, p in enumerate(kept)
                         if i not in matched and any(iou(p, b) >= 0.5 for b in bad))
            missed = [g for g in drawn
                      if max([iou(g, d) for d in det] or [0]) < 0.5]
            rec = {"image": entry["image"], "config": cfg["name"],
                   "n_good": len(good), "n_good_found": len(found),
                   "n_pred_raw": len(raw), "n_pred": len(kept),
                   "n_on_bad": on_bad,
                   "n_pure_fp": len(kept) - len(found) - on_bad,
                   "n_det_missed": len(missed),
                   "n_det_missed_found": sum(
                       1 for g in missed if any(iou(g, p) >= 0.5 for p in kept)),
                   "requests": nreq, "prompt_tokens": ntok, "n_bad_status": nbad, "resample": args.resample, "tag": args.tag,
                   "ious": sorted([round(v, 3) for _, v in found], reverse=True),
                   "pred": [[round(v, 1) for v in p] for p in kept]}
            with _lock:
                fh.write(json.dumps(rec) + "\n")
                fh.flush()
                print("   %-46s req=%3d tok=%7d pred=%3d found=%2d/%2d  missed=%d/%d"
                      % (os.path.basename(entry["image"])[:46], nreq, ntok,
                         rec["n_pred"], rec["n_good_found"], rec["n_good"],
                         rec["n_det_missed_found"], rec["n_det_missed"]), flush=True)

        with ThreadPoolExecutor(max_workers=max(1, args.workers // 4)) as ex:
            list(ex.map(work, picked))
    fh.close()
    print("\nDONE in %.1f min -> %s" % ((time.time() - t0) / 60, args.out))


if __name__ == "__main__":
    main()
