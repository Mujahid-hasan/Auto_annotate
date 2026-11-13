"""WHOLE-FRAME GROUNDING PROBE (exploratory, read-only against the dataset).

Question: can Qwen3-VL ground the class directly on a full 15k x 5.5k frame,
and does it find the objects the detector MISSED?

Method
  1. pick frames from a dataset that have human boxes
  2. send the WHOLE frame (downscaled to the model's 16,777,216 px cap) to
     /v1/chat/completions with a grounding prompt
  3. parse the JSON box list, map 0-1000 relative coords back to original pixels
  4. match predicted boxes to human boxes (IoU >= 0.5) and report:
       - recall over human 'good' boxes
       - how many of those the DETECTOR missed   <-- the money metric
       - precision: predicted boxes with no human-good match

Nothing is written back into Datasets/. Results go to stdout + a JSON report.
"""
import argparse
import base64
import io
import json
import math
import os
import re
import time
import urllib.request

from PIL import Image

ROOT = r"G:\Project\Insite\Auto_annotate"
DATASETS = os.path.join(ROOT, "Datasets")
SERVER = "http://192.168.55.23:9013/v1/chat/completions"
MODEL = "qwen3-vl-verification"

# Qwen3-VL processor: patch_size 16, merge_size 2 -> 32x32 px per visual token.
# preprocessor_config.json: size.longest_edge = 16,777,216 (max pixels),
#                          size.shortest_edge = 65,536 (min pixels)
FACTOR = 32
MAX_PIXELS = 16_777_216
MIN_PIXELS = 65_536

# Stand-in for the 21-class roadmap taxonomy. The target class is always in it.
WIDE_CLASSES = [
    "excavator", "bulldozer", "wheel loader", "skid steer loader",
    "motor grader", "road roller", "telehandler", "forklift",
    "mobile crane", "crawler crane", "concrete mixer truck",
    "concrete pump truck", "dump truck", "flatbed truck", "tanker truck",
    "truck-mounted crane", "boom lift", "scissor lift", "backhoe loader",
    "asphalt paver", "water truck",
]

REFERING = {
    "concrete_mixer_truck": (
        "a truck with a large rotating mixing drum mounted on the chassis, "
        "usually behind the cab, carried at an angle"
    ),
    "telehandler": (
        "a telehandler: a truck-like vehicle with a telescopic boom "
        "extending forward and a fork or attachment at the end"
    ),
}


def smart_resize(h, w):
    """Qwen-style smart resize to a 32-px grid, clamped to the pixel budget."""
    hb = max(FACTOR, round(h / FACTOR) * FACTOR)
    wb = max(FACTOR, round(w / FACTOR) * FACTOR)
    if hb * wb > MAX_PIXELS:
        beta = math.sqrt((h * w) / MAX_PIXELS)
        hb = max(FACTOR, math.floor(h / beta / FACTOR) * FACTOR)
        wb = max(FACTOR, math.floor(w / beta / FACTOR) * FACTOR)
    elif hb * wb < MIN_PIXELS:
        beta = math.sqrt(MIN_PIXELS / (h * w))
        hb = math.ceil(h * beta / FACTOR) * FACTOR
        wb = math.ceil(w * beta / FACTOR) * FACTOR
    return hb, wb


def encode_frame(path, quality=90):
    """Return (b64_jpeg, orig_w, orig_h, sent_w, sent_h)."""
    im = Image.open(path)
    im = im.convert("RGB")
    ow, oh = im.size
    sh, sw = smart_resize(oh, ow)
    if (sw, sh) != (ow, oh):
        im = im.resize((sw, sh), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=quality)
    return base64.b64encode(buf.getvalue()).decode(), ow, oh, sw, sh


def call_vlm(image_b64, prompt, max_tokens=2048, timeout=300):
    body = {
        "model": MODEL,
        "temperature": 0.0,
        "max_tokens": max_tokens,
        "messages": [{
            "role": "user",
            "content": [
                {"type": "image_url",
                 "image_url": {"url": "data:image/jpeg;base64," + image_b64}},
                {"type": "text", "text": prompt},
            ],
        }],
    }
    req = urllib.request.Request(
        SERVER, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        out = json.loads(r.read())
    return out, time.time() - t0


def parse_boxes(text):
    """Model output -> list of {bbox_2d, label}. Tolerates fences."""
    t = text.strip()
    t = re.sub(r"^```(?:json)?|```$", "", t, flags=re.MULTILINE).strip()
    obj = None
    for cand in (t, t[t.find("["):t.rfind("]") + 1] if "[" in t and "]" in t else None):
        if not cand:
            continue
        try:
            obj = json.loads(cand)
            break
        except Exception:
            pass
        try:
            import ast
            obj = ast.literal_eval(cand)
            break
        except Exception:
            continue
    if obj is None:
        return []
    if isinstance(obj, dict):
        obj = [obj]
    boxes = []
    for o in obj:
        if not isinstance(o, dict):
            continue
        b = o.get("bbox_2d") or o.get("bbox") or o.get("box")
        if not b or len(b) < 4:
            continue
        try:
            b = [float(v) for v in b[:4]]
        except Exception:
            continue
        boxes.append({"bbox_2d": b, "label": str(o.get("label", ""))})
    return boxes


def to_pixels(b, ow, oh):
    """0-1000 relative -> original pixels."""
    x1, y1, x2, y2 = b
    return [x1 / 1000 * ow, y1 / 1000 * oh, x2 / 1000 * ow, y2 / 1000 * oh]


def iou(a, b):
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0:
        return 0.0
    aa = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
    ab = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
    return inter / (aa + ab - inter)


def match(pred, gt, thr=0.5):
    """Greedy best-IoU matching. Returns list of (pred_idx, gt_idx, iou)."""
    pairs = []
    for i, p in enumerate(pred):
        for j, g in enumerate(gt):
            v = iou(p, g)
            if v >= thr:
                pairs.append((v, i, j))
    pairs.sort(reverse=True)
    up, ug, out = set(), set(), []
    for v, i, j in pairs:
        if i in up or j in ug:
            continue
        up.add(i)
        ug.add(j)
        out.append((i, j, v))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default="concrete_mixer_truck_all_all_20261103_172908")
    ap.add_argument("--target", default="concrete_mixer_truck")
    ap.add_argument("--n-api", type=int, default=3)
    ap.add_argument("--n-cv2", type=int, default=3)
    ap.add_argument("--wide", action="store_true",
                    help="also run the 21-category prompt")
    ap.add_argument("--out", default=os.path.join(ROOT, ".scratch", "ground_probe.json"))
    args = ap.parse_args()

    ann_path = os.path.join(DATASETS, args.dataset, "annotations.json")
    ann = json.load(open(ann_path, encoding="utf-8"))
    base = os.path.join(DATASETS, args.dataset)

    # frames grouped by source group
    by_group = {}
    for e in ann:
        by_group.setdefault(e["group"], []).append(e)

    def pick(group_key, n):
        cands = [e for e in by_group.get(group_key, [])
                 if any(b["status"] == "good" for b in e["boxes"])]
        # spread across the group, prefer frames with the most human-good boxes
        cands.sort(key=lambda e: -sum(1 for b in e["boxes"] if b["status"] == "good"))
        step = max(1, len(cands) // max(1, n))
        return cands[::step][:n]

    groups = sorted(by_group.keys())
    api_key = next((g for g in groups if g.startswith("api/")), groups[0])
    cv2_key = next((g for g in groups if g.startswith("cv2")), groups[-1])

    picks = [("api", e) for e in pick(api_key, args.n_api)] + \
            [("cv2", e) for e in pick(cv2_key, args.n_cv2)]

    ref = REFERING.get(args.target, args.target.replace("_", " "))
    single_prompt = (
        "You are an object-detection annotator for construction-site imagery.\n"
        "Locate every instance of: %s (%s).\n"
        "Report every occurrence, including small or distant ones.\n"
        "Reply with JSON only: a list of objects, each {\"bbox_2d\": [x1,y1,x2,y2], "
        "\"label\": \"%s\"}.\n"
        "Coordinates are relative to the image, in the range 0-1000."
        % (args.target, ref, args.target)
    )
    wide_prompt = (
        "You are an object-detection annotator for construction-site imagery.\n"
        "Locate every instance of any of these categories: %s.\n"
        "Report every occurrence, including small or distant ones.\n"
        "Reply with JSON only: a list of objects, each {\"bbox_2d\": [x1,y1,x2,y2], "
        "\"label\": \"<one of the categories above>\"}.\n"
        "Coordinates are relative to the image, in the range 0-1000."
        % ", ".join(WIDE_CLASSES)
    )

    report = {"dataset": args.dataset, "class": args.target,
              "max_pixels": MAX_PIXELS, "runs": []}

    for tag, entry in picks:
        img_rel = entry["image"]
        img_path = os.path.join(base, img_rel)
        if not os.path.exists(img_path):
            print("MISSING", img_path)
            continue
        human_good = [b["box_xyxy"] for b in entry["boxes"] if b["status"] == "good"]
        human_bad = [b["box_xyxy"] for b in entry["boxes"] if b["status"] == "bad"]
        # detector proposals = model-predicted boxes only; drawn:true = a human
        # added it, which is exactly the "the detector missed this" signal.
        detector_all = [b["box_xyxy"] for b in entry["boxes"] if not b.get("drawn")]
        human_drawn = [b["box_xyxy"] for b in entry["boxes"]
                       if b["status"] == "good" and b.get("drawn")]

        print("\n" + "=" * 72)
        print("FRAME %s  %s  %dx%d" % (tag, os.path.basename(img_rel),
                                        entry["width"], entry["height"]))
        print("  human-good=%d  detector-boxes=%d  human-drawn(missed)=%d"
              % (len(human_good), len(detector_all), len(human_drawn)))

        b64, ow, oh, sw, sh = encode_frame(img_path)
        print("  sent %dx%d (orig %dx%d, %.2f Mpx, b64 %.1f MB)"
              % (sw, sh, ow, oh, sw * sh / 1e6, len(b64) / 1e6))

        for mode, prompt in ([("single", single_prompt)] +
                             ([("wide", wide_prompt)] if args.wide else [])):
            try:
                out, dt = call_vlm(b64, prompt)
            except Exception as e:
                print("  [%s] REQUEST FAILED: %s" % (mode, e))
                continue
            text = out["choices"][0]["message"]["content"]
            usage = out.get("usage", {})
            boxes = parse_boxes(text)
            pred = [to_pixels(b["bbox_2d"], ow, oh) for b in boxes]
            m = match(pred, human_good)
            found = {j for _, j, _ in m}
            # of the human-good boxes the detector missed, how many did the VLM find?
            missed_by_det = [g for g in human_drawn
                             if max([iou(g, d) for d in detector_all] or [0]) < 0.5]
            found_missed = [g for g in missed_by_det
                            if g in human_good and
                            any(iou(g, p) >= 0.5 for p in pred)]
            # precision split: a predicted box that lands on a human-'bad' box is a
            # REAL object of another class (wrong class); one that lands on nothing
            # is a pure false positive (nothing there, or something too small).
            matched_pred = {i for i, _, _ in m}
            on_bad = [i for i, p in enumerate(pred)
                      if i not in matched_pred and
                      any(iou(p, b) >= 0.5 for b in human_bad)]
            pure_fp = [i for i in range(len(pred))
                       if i not in matched_pred and i not in on_bad]
            ious = [v for _, _, v in m]
            labels = {}
            for b in boxes:
                labels[b["label"]] = labels.get(b["label"], 0) + 1
            print("  [%s] %d boxes in %.1fs  prompt_tokens=%s out=%s"
                  % (mode, len(boxes), dt, usage.get("prompt_tokens"),
                     usage.get("completion_tokens")))
            print("       labels: %s" % (labels if labels else "-"))
            print("       human-good found by VLM: %d/%d  (IoU %s)"
                  % (len(found), len(human_good),
                     " ".join("%.2f" % v for v in sorted(ious, reverse=True)) or "-"))
            print("       detector proposed %d box(es); human drew %d that the "
                  "detector missed" % (len(detector_all), len(missed_by_det)))
            print("       >>> VLM found %d of the %d the detector MISSED"
                  % (len(found_missed), len(missed_by_det)))
            print("       predicted not matching any human-good: %d (of which "
                  "%d land on a human-'bad' real object, %d on nothing)"
                  % (len(pred) - len(found), len(on_bad), len(pure_fp)))
            print("       raw output head: %s"
                  % text[:220].replace("\n", " "))
            report["runs"].append({
                "frame": img_rel, "group": tag, "mode": mode,
                "orig": [ow, oh], "sent": [sw, sh],
                "seconds": dt, "prompt_tokens": usage.get("prompt_tokens"),
                "completion_tokens": usage.get("completion_tokens"),
                "n_pred": len(boxes), "labels": labels,
                "human_good": len(human_good),
                "human_good_found": len(found),
                "match_ious": sorted(ious, reverse=True),
                "detector_proposed": len(detector_all),
                "detector_missed_human": len(missed_by_det),
                "detector_missed_found_by_vlm": len(found_missed),
                "n_on_human_bad": len(on_bad),
                "n_pure_fp": len(pure_fp),
                "pred": pred, "raw": text,
            })

    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print("\nwrote %s" % args.out)


if __name__ == "__main__":
    main()
