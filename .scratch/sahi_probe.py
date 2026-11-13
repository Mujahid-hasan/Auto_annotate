"""SAHI-STYLE SLICED GROUNDING WITH THE VLM AS THE PROBER.
Implements the shape recorded in docs/verification/CONFIRMATION-PLAN.md §11
("slice the panorama into overlapping tiles, detect per tile, merge boxes, then
crop") -- but the per-tile prober is Qwen3-VL grounding, not YOLO.

Slices are cut at NATIVE resolution and sent unscaled, so the model sees the
original pixels. Slice size and overlap are pilot parameters (the plan
deliberately did not fix them).

For every frame it reports, side by side:
  - whole-frame pass  (1 downscaled call)  vs
  - sliced pass       (N native calls)
on recall, false positives, requests and prompt tokens, so the trade is
measured rather than argued.

Usage:
  python .scratch\sahi_probe.py --slice 2048 --overlap 0.2 --frames 20
  python .scratch\sahi_probe.py --slice 0    --overlap 0.12 --frames 20   # minimal grid at native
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
                                   parse_boxes, to_pixels, iou)  # noqa: E402

DATASETS = os.path.join(REPO, "Datasets")
_lock = threading.Lock()


def slices_sahi(W, H, slice_px, overlap):
    """SAHI-style slicing.

    slice_px > 0 : fixed slice size, step = slice_px * (1 - overlap)
    slice_px == 0: smallest grid whose tiles all fit under the model's pixel
                   cap, i.e. as few native-resolution tiles as possible
    """
    if slice_px and slice_px > 0:
        step = max(1, int(slice_px * (1.0 - overlap)))
        out = []
        y = 0
        while y < H:
            x = 0
            while x < W:
                out.append((x, y, min(W, x + slice_px), min(H, y + slice_px)))
                x += step
            y += step
        return out

    best = None
    for rows in range(1, 9):
        for cols in range(1, 13):
            tw = math.ceil(W / cols)
            th = math.ceil(H / rows)
            if tw * th <= MAX_PIXELS:
                if best is None or cols * rows < best[0] * best[1]:
                    best = (cols, rows, tw, th)
    if best is None:
        raise RuntimeError("cannot tile %dx%d under the pixel cap" % (W, H))
    cols, rows, tw, th = best
    ox, oy = int(tw * overlap), int(th * overlap)
    out = []
    for r in range(rows):
        for c in range(cols):
            out.append((max(0, c * tw - ox), max(0, r * th - oy),
                        min(W, (c + 1) * tw + ox), min(H, (r + 1) * th + oy)))
    return out


def nms(boxes, thr=0.5):
    keep = []
    for p in boxes:
        if all(iou(p, q) < thr for q in keep):
            keep.append(p)
    return keep


def score(pred, good, bad):
    used, found = set(), []
    for p in pred:
        best, bj = 0.0, -1
        for j, g in enumerate(good):
            if j in used:
                continue
            v = iou(p, g)
            if v > best:
                best, bj = v, j
        if best >= 0.5:
            used.add(bj)
            found.append((bj, best))
    matched = {a for a, _ in found}
    on_bad = sum(1 for i, p in enumerate(pred)
                 if i not in matched and any(iou(p, b) >= 0.5 for b in bad))
    return {"n_pred": len(pred), "n_good": len(good), "n_good_found": len(found),
            "n_on_bad": on_bad, "n_pure_fp": len(pred) - len(found) - on_bad,
            "ious": sorted([round(v, 3) for _, v in found], reverse=True)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default="concrete_mixer_truck_all_all_20261103_172908")
    ap.add_argument("--target", default="concrete_mixer_truck")
    ap.add_argument("--slice", type=int, default=2048)
    ap.add_argument("--overlap", type=float, default=0.2)
    ap.add_argument("--frames", type=int, default=20)
    ap.add_argument("--workers", type=int, default=10)
    ap.add_argument("--hardest", action="store_true",
                    help="pick frames with the SMALLEST human boxes")
    ap.add_argument("--out", default=os.path.join(REPO, ".scratch", "sahi_probe.jsonl"))
    args = ap.parse_args()

    ann = json.load(open(os.path.join(DATASETS, args.dataset, "annotations.json"),
                         encoding="utf-8"))
    base = os.path.join(DATASETS, args.dataset)
    prompt = PROMPT % (args.target,
                       REFERING.get(args.target, args.target.replace("_", " ")),
                       args.target)

    # whole-frame baseline, for the A/B
    wf = {}
    wf_path = os.path.join(REPO, ".scratch", "annotate_full.jsonl")
    if os.path.exists(wf_path):
        for line in open(wf_path, encoding="utf-8"):
            try:
                r = json.loads(line)
                wf[r["image"]] = r
            except Exception:
                pass

    def min_short(e):
        s = [min(b["box_xyxy"][2] - b["box_xyxy"][0],
                 b["box_xyxy"][3] - b["box_xyxy"][1])
             for b in e["boxes"] if b["status"] == "good"]
        return min(s) if s else 10 ** 9

    cands = sorted(ann, key=min_short) if args.hardest else list(ann)
    if args.hardest:
        picked = cands[:args.frames]
    else:
        # prefer frames the whole-frame pass already has, so the A/B is on the
        # same frames, spread across the dataset
        withwf = [e for e in cands if e["image"] in wf]
        picked = withwf[:args.frames] if withwf else cands[:args.frames]

    # resume: skip frames already recorded in the output file
    if os.path.exists(args.out):
        done = set()
        for line in open(args.out, encoding="utf-8"):
            try:
                done.add(json.loads(line)["image"])
            except Exception:
                pass
        before = len(picked)
        picked = [e for e in picked if e["image"] not in done]
        print("resume: %d already done, %d remaining" % (before - len(picked),
                                                         len(picked)), flush=True)

    print("slice=%s overlap=%.2f  frames=%d" % (args.slice, args.overlap, len(picked)),
          flush=True)
    fh = open(args.out, "a", encoding="utf-8")
    t0 = time.time()
    agg = {"req": 0, "tok": 0, "pred": 0, "good": 0, "found": 0,
           "on_bad": 0, "pure": 0, "wf_found": 0, "wf_good": 0, "wf_pred": 0}

    def work(entry):
        path = os.path.join(base, entry["image"])
        W, H = entry["width"], entry["height"]
        good = [b["box_xyxy"] for b in entry["boxes"] if b["status"] == "good"]
        bad = [b["box_xyxy"] for b in entry["boxes"] if b["status"] == "bad"]
        sl = slices_sahi(W, H, args.slice, args.overlap)
        im = Image.open(path).convert("RGB")
        pred, ntok, nbad = [], 0, 0

        def one(t):
            nonlocal ntok, nbad
            x0, y0, x1, y1 = t
            c = im.crop((x0, y0, x1, y1))
            if c.width * c.height > MAX_PIXELS:
                sc = math.sqrt(MAX_PIXELS / (c.width * c.height))
                c = c.resize((max(1, int(c.width * sc)), max(1, int(c.height * sc))),
                             Image.LANCZOS)
            buf = io.BytesIO()
            c.save(buf, format="JPEG", quality=90)
            b64 = base64.b64encode(buf.getvalue()).decode()
            try:
                out, dt = call_vlm(b64, prompt)
            except Exception:
                return []
            txt = out["choices"][0]["message"]["content"]
            ntok += out.get("usage", {}).get("prompt_tokens", 0)
            boxes, status = parse_boxes(txt)
            if status in ("truncated", "unparseable"):
                nbad += 1
            cw, ch = c.size
            res = []
            for b in boxes:
                gx1, gy1, gx2, gy2 = to_pixels(list(b["bbox_2d"][:4]), cw, ch)
                res.append([x0 + gx1, y0 + gy1, x0 + gx2, y0 + gy2])
            return res

        with ThreadPoolExecutor(max_workers=args.workers) as ex:
            for r in ex.map(one, sl):
                pred.extend(r)

        kept = nms(pred)
        s = score(kept, good, bad)
        w = wf.get(entry["image"])
        rec = {"image": entry["image"], "slice": args.slice,
               "overlap": args.overlap, "n_slices": len(sl),
               "n_bad_status": nbad, "prompt_tokens": ntok,
               "n_pred_raw": len(pred), **s}
        if w:
            rec["wf"] = {"n_pred": w["n_pred"], "n_good_found": w["n_good_found"],
                         "n_good": w["n_good"]}
        with _lock:
            fh.write(json.dumps(rec) + "\n")
            fh.flush()
            agg["req"] += len(sl)
            agg["tok"] += ntok
            agg["pred"] += s["n_pred"]
            agg["good"] += s["n_good"]
            agg["found"] += s["n_good_found"]
            agg["on_bad"] += s["n_on_bad"]
            agg["pure"] += s["n_pure_fp"]
            if w:
                agg["wf_found"] += w["n_good_found"]
                agg["wf_good"] += w["n_good"]
                agg["wf_pred"] += w["n_pred"]
            print("  %-42s slices=%3d tok=%7d pred=%3d found=%2d/%2d  wf=%s/%s"
                  % (os.path.basename(entry["image"])[:42], len(sl), ntok,
                     s["n_pred"], s["n_good_found"], s["n_good"],
                     w["n_good_found"] if w else "-", w["n_good"] if w else "-"),
                  flush=True)
        return rec

    with ThreadPoolExecutor(max_workers=max(1, args.workers // 4)) as ex:
        list(ex.map(work, picked))
    fh.close()
    el = time.time() - t0
    print("\n=== SLICED (VLM prober) ===")
    print("  requests      %d" % agg["req"])
    print("  prompt tokens %d" % agg["tok"])
    print("  recall        %d / %d = %.1f%%" % (agg["found"], agg["good"],
                                                 100 * agg["found"] / max(1, agg["good"])))
    print("  proposals %d -> on_human_bad %d, pure_fp %d (unmatched %.1f%%)"
          % (agg["pred"], agg["on_bad"], agg["pure"],
             100 * (agg["pred"] - agg["found"]) / max(1, agg["pred"])))
    if agg["wf_good"]:
        print("=== WHOLE-FRAME (same frames) ===")
        print("  recall        %d / %d = %.1f%%" % (agg["wf_found"], agg["wf_good"],
                                                     100 * agg["wf_found"] / agg["wf_good"]))
        print("  proposals     %d (unmatched %.1f%%)"
              % (agg["wf_pred"],
                 100 * (agg["wf_pred"] - agg["wf_found"]) / max(1, agg["wf_pred"])))
    print("  wall %.1f s (%.1f s/frame)" % (el, el / max(1, len(picked))))


if __name__ == "__main__":
    main()
