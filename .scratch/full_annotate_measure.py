"""FROM-SCRATCH WHOLE-FRAME ANNOTATION MEASUREMENT.

The VLM is given ONLY the frame and a class definition. No detector boxes, no
crop list, no score. It must produce the complete label set for the frame.

Ground truth = the human-labelled dataset (all boxes, good and bad).
We measure, per frame:
  - recall over human-GOOD boxes (did it find the real objects?)
  - proposals landing on a human-BAD box  (right object, wrong class -> class error)
  - proposals landing on nothing            (pure false positive)
  - the subset the DETECTOR missed         (the money metric)

Writes one JSONL row per frame as it goes, so partial results are readable and
the run is resumable.
"""
import argparse
import base64
import io
import json
import math
import os
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from PIL import Image

ROOT = r"G:\Project\Insite\Auto_annotate"
DATASETS = os.path.join(ROOT, "Datasets")
SERVER = "http://192.168.55.23:9013/v1/chat/completions"
MODEL = "qwen3-vl-verification"

FACTOR = 32
MAX_PIXELS = 16_777_216
MIN_PIXELS = 65_536

REFERING = {
    "concrete_mixer_truck": (
        "a truck with a large rotating mixing drum mounted on the chassis, "
        "usually behind the cab, carried at an angle"
    ),
    "telehandler": (
        "a telehandler: a truck-like vehicle with a telescopic boom "
        "extending forward with a fork or attachment at the end"
    ),
}

PROMPT = (
    "You are an object-detection annotator for construction-site imagery.\n"
    "Locate every instance of: %s (%s).\n"
    "Report every occurrence, including small or distant ones.\n"
    "If there are none, reply with the single word: none.\n"
    "Reply with JSON only: a list of objects, each "
    "{\"bbox_2d\": [x1,y1,x2,y2], \"label\": \"%s\"}.\n"
    "Coordinates are relative to the image, in the range 0-1000."
)

_lock = threading.Lock()


def smart_resize(h, w):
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
    im = Image.open(path).convert("RGB")
    ow, oh = im.size
    sh, sw = smart_resize(oh, ow)
    if (sw, sh) != (ow, oh):
        im = im.resize((sw, sh), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=quality)
    return base64.b64encode(buf.getvalue()).decode(), ow, oh, sw, sh


def call_vlm(image_b64, prompt, max_tokens=2048, timeout=600):
    body = {
        "model": MODEL, "temperature": 0.0, "max_tokens": max_tokens,
        "messages": [{"role": "user", "content": [
            {"type": "image_url",
             "image_url": {"url": "data:image/jpeg;base64," + image_b64}},
            {"type": "text", "text": prompt}]}],
    }
    req = urllib.request.Request(
        SERVER, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        out = json.loads(r.read())
    return out, time.time() - t0


def parse_boxes(text):
    """Return (boxes, status). status in {ok, empty, truncated, unparseable}.

    A truncated reply must NEVER read as 'empty' - that is a silent failure
    that looks like 'there is nothing here'.
    """
    t = text.strip()
    if not t:
        return [], "unparseable"
    # an explicit "none" is a legitimate zero
    if t.lower().strip(" .!`\"'") in ("none", "there are none", "no instances"):
        return [], "empty"
    body = t
    if body.startswith("```"):
        body = body.split("```")[1] if "```" in body[3:] else body[3:]
        if body.lstrip().lower().startswith("json"):
            body = body.lstrip()[4:]
    body = body.strip()
    i, j = body.find("["), body.rfind("]")
    cand = body[i:j + 1] if (i != -1 and j > i) else body

    boxes = []
    truncated = False
    # brace-matched extraction: survives a truncated tail
    depth = 0
    start = None
    obj = None
    for k, ch in enumerate(cand):
        if ch == "{":
            if depth == 0:
                start = k
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0 and start is not None:
                try:
                    obj = json.loads(cand[start:k + 1])
                except Exception:
                    try:
                        import ast
                        obj = ast.literal_eval(cand[start:k + 1])
                    except Exception:
                        obj = None
                if isinstance(obj, dict) and "bbox_2d" in obj:
                    boxes.append(obj)
                start = None
    if depth > 0:
        truncated = True
    if boxes:
        return boxes, ("truncated" if truncated else "ok")
    if truncated:
        return [], "truncated"
    # whole-string fallback
    for c in (cand, body):
        try:
            o = json.loads(c)
        except Exception:
            try:
                import ast
                o = ast.literal_eval(c)
            except Exception:
                continue
        if isinstance(o, dict):
            o = [o]
        if isinstance(o, list):
            for x in o:
                if isinstance(x, dict) and "bbox_2d" in x:
                    boxes.append(x)
            if boxes:
                return boxes, "ok"
    return [], "unparseable"


def to_pixels(b, ow, oh):
    x1, y1, x2, y2 = b
    return [x1 / 1000 * ow, y1 / 1000 * oh, x2 / 1000 * ow, y2 / 1000 * oh]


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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default="concrete_mixer_truck_all_all_20261103_172908")
    ap.add_argument("--target", default="concrete_mixer_truck")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--out", default=os.path.join(ROOT, ".scratch", "annotate_full.jsonl"))
    args = ap.parse_args()

    ann = json.load(open(os.path.join(DATASETS, args.dataset, "annotations.json"),
                         encoding="utf-8"))
    base = os.path.join(DATASETS, args.dataset)
    prompt = PROMPT % (args.target,
                       REFERING.get(args.target, args.target.replace("_", " ")),
                       args.target)

    done = set()
    if os.path.exists(args.out):
        for line in open(args.out, encoding="utf-8"):
            try:
                done.add(json.loads(line)["image"])
            except Exception:
                pass

    todo = [e for e in ann if e["image"] not in done]
    if args.limit:
        todo = todo[:args.limit]
    print("frames=%d  already_done=%d  todo=%d  workers=%d"
          % (len(ann), len(done), len(todo), args.workers), flush=True)

    fh = open(args.out, "a", encoding="utf-8")
    counts = {"ok": 0, "empty": 0, "truncated": 0, "unparseable": 0, "error": 0}
    t_start = time.time()

    def work(entry):
        path = os.path.join(base, entry["image"])
        rec = {"image": entry["image"], "group": entry["group"],
               "width": entry["width"], "height": entry["height"]}
        try:
            good = [b["box_xyxy"] for b in entry["boxes"] if b["status"] == "good"]
            bad = [b["box_xyxy"] for b in entry["boxes"] if b["status"] == "bad"]
            drawn = [b["box_xyxy"] for b in entry["boxes"]
                     if b["status"] == "good" and b.get("drawn")]
            det = [b["box_xyxy"] for b in entry["boxes"] if not b.get("drawn")]
            b64, ow, oh, sw, sh = encode_frame(path)
            out, dt = call_vlm(b64, prompt)
            text = out["choices"][0]["message"]["content"]
            usage = out.get("usage", {})
            raw = parse_boxes(text)
            boxes, status = raw
            pred = [to_pixels(list(b["bbox_2d"][:4]), ow, oh) for b in boxes]
            used = set()
            pairs = []
            for i, p in enumerate(pred):
                best, bj = 0.0, -1
                for j, g in enumerate(good):
                    if j in used:
                        continue
                    v = iou(p, g)
                    if v > best:
                        best, bj = v, j
                if best >= 0.5:
                    used.add(bj)
                    pairs.append((i, bj, best))
            found = {j for _, j, _ in pairs}
            on_bad = [i for i, p in enumerate(pred)
                      if i not in {a for a, _, _ in pairs}
                      and any(iou(p, b) >= 0.5 for b in bad)]
            pure = [i for i in range(len(pred))
                    if i not in {a for a, _, _ in pairs} and i not in on_bad]
            missed = [g for g in drawn
                      if max([iou(g, d) for d in det] or [0]) < 0.5]
            rec.update({
                "parse_status": status, "seconds": dt,
                "prompt_tokens": usage.get("prompt_tokens"),
                "completion_tokens": usage.get("completion_tokens"),
                "sent": [sw, sh], "n_pred": len(pred),
                "n_good": len(good), "n_bad": len(bad), "n_drawn_missed": len(missed),
                "n_good_found": len(found),
                "n_on_bad": len(on_bad), "n_pure_fp": len(pure),
                "n_missed_found": sum(
                    1 for g in missed if any(iou(g, p) >= 0.5 for p in pred)),
                "ious": sorted([v for _, _, v in pairs], reverse=True),
                "pred": pred, "raw": text[:2000],
            })
        except Exception as e:
            rec.update({"parse_status": "error", "error": repr(e)[:300]})
        with _lock:
            fh.write(json.dumps(rec) + "\n")
            fh.flush()
            counts[rec.get("parse_status", "error")] = \
                counts.get(rec.get("parse_status", "error"), 0) + 1
            n = sum(counts.values())
            if n % 10 == 0:
                el = time.time() - t_start
                print("  %3d/%d  %.1fs elapsed  %.2fs/frame  %s"
                      % (n, len(todo), el, el / max(1, n), counts), flush=True)
        return rec

    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        list(ex.map(work, todo))

    fh.close()
    print("DONE", counts, "in %.1f min" % ((time.time() - t_start) / 60))


if __name__ == "__main__":
    main()
