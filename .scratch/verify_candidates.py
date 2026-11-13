"""DO WE STILL NEED VERIFICATION?  (measured, not asserted)

Takes the from-scratch VLM proposals from full_annotate_measure.py, crops each
one at NATIVE resolution, and runs the EXISTING production verification prompt
(rendered by scripts/stage.py render_prompt, arm A: definition only) over them.

Ground truth per proposal:
  good   - the proposal matches a human-'good' box      (it IS a mixer truck)
  bad    - the proposal matches a human-'bad' box       (a real object, wrong
                                                          class -> pump truck etc)
  unlab  - the proposal matches nothing the human boxed (truth unknown: could
                                                          be a human miss)

Then:
  false accept on 'bad'   = verifier said good on a known wrong-class object
                            -> this is the number that poisons a training set
  false reject on 'good'  = verifier said bad on a real mixer truck
  verifier 'good' on 'unlab' -> either a genuine human miss or a false accept
"""
import argparse
import base64
import io
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import yaml
from PIL import Image

REPO = r"G:\Project\Insite\Auto_annotate"
sys.path.insert(0, os.path.join(REPO, "scripts"))
from stage import render_prompt, sha256_text  # noqa: E402

DATASETS = os.path.join(REPO, "Datasets")
SERVER = "http://192.168.55.23:9013/v1/chat/completions"
MODEL = "qwen3-vl-verification"
MAX_TOKENS = 512
TEMPERATURE = 0.0
MAX_CROP_PX = 16_777_216  # model image cap; crops are far below this normally
_lock = threading.Lock()


def call(image_b64, prompt, max_tokens=MAX_TOKENS, timeout=300):
    body = {
        "model": MODEL, "temperature": TEMPERATURE, "max_tokens": max_tokens,
        "response_format": {"type": "json_object"},
        "chat_template_kwargs": {"enable_thinking": False},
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


import urllib.request  # noqa: E402


def crop_b64(im, box):
    x1, y1, x2, y2 = [int(round(v)) for v in box]
    x1 = max(0, min(x1, im.width - 1))
    y1 = max(0, min(y1, im.height - 1))
    x2 = max(x1 + 1, min(x2, im.width))
    y2 = max(y1 + 1, min(y2, im.height))
    c = im.crop((x1, y1, x2, y2))
    if c.width * c.height > MAX_CROP_PX:
        sc = (MAX_CROP_PX / (c.width * c.height)) ** 0.5
        c = c.resize((max(1, int(c.width * sc)), max(1, int(c.height * sc))),
                     Image.LANCZOS)
    buf = io.BytesIO()
    c.save(buf, format="JPEG", quality=92)
    return base64.b64encode(buf.getvalue()).decode(), (c.width, c.height)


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
    ap.add_argument("--annotate", default=os.path.join(REPO, ".scratch", "annotate_full.jsonl"))
    ap.add_argument("--dataset", default="concrete_mixer_truck_all_all_20261103_172908")
    ap.add_argument("--class", default="concrete_mixer_truck")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--limit-frames", type=int, default=0)
    ap.add_argument("--out", default=os.path.join(REPO, ".scratch", "verify_candidates.jsonl"))
    args = ap.parse_args()

    cfg = yaml.safe_load(open(os.path.join(REPO, "configs", "classes.yaml"),
                              encoding="utf-8").read())
    class_cfg = cfg["classes"][args.__dict__["class"]]
    prompt = render_prompt(class_cfg, cfg["templates"], None)
    psha = sha256_text(prompt)
    print("production verification prompt rendered, sha256=%s (%d chars)"
          % (psha[:16], len(prompt)), flush=True)

    ann = json.load(open(os.path.join(DATASETS, args.dataset, "annotations.json"),
                         encoding="utf-8"))
    base = os.path.join(DATASETS, args.dataset)
    byimg = {e["image"]: e for e in ann}

    rows = [json.loads(l) for l in open(args.annotate, encoding="utf-8") if l.strip()]
    rows = [r for r in rows if r.get("pred")]
    if args.limit_frames:
        rows = rows[:args.limit_frames]
    print("frames with proposals: %d" % len(rows), flush=True)

    done = set()
    if os.path.exists(args.out):
        for line in open(args.out, encoding="utf-8"):
            try:
                done.add(json.loads(line)["key"])
            except Exception:
                pass
    fh = open(args.out, "a", encoding="utf-8")
    stats = {"good": 0, "bad": 0, "unlab": 0, "v_good": 0, "v_bad": 0,
             "v_unc": 0, "fa_on_bad": 0, "fr_on_good": 0}
    t0 = time.time()

    def work(row):
        entry = byimg[row["image"]]
        good = [b["box_xyxy"] for b in entry["boxes"] if b["status"] == "good"]
        bad = [b["box_xyxy"] for b in entry["boxes"] if b["status"] == "bad"]
        im = Image.open(os.path.join(base, row["image"])).convert("RGB")
        for k, p in enumerate(row["pred"]):
            key = "%s|%d" % (row["image"], k)
            if key in done:
                continue
            truth = "unlab"
            if any(iou(p, g) >= 0.5 for g in good):
                truth = "good"
            elif any(iou(p, b) >= 0.5 for b in bad):
                truth = "bad"
            b64, csize = crop_b64(im, p)
            rec = {"key": key, "image": row["image"], "box": p,
                   "truth": truth, "crop": list(csize)}
            try:
                out, dt = call(b64, prompt)
                txt = out["choices"][0]["message"]["content"]
                rec["raw"] = txt[:800]
                try:
                    j = json.loads(txt)
                except Exception:
                    j = {}
                rec["verdict"] = j.get("verdict")
                rec["confidence"] = j.get("confidence")
                rec["seen_class"] = j.get("seen_class")
                rec["reason"] = j.get("reason")
                rec["seconds"] = dt
            except Exception as e:
                rec["verdict"] = "ERROR"
                rec["error"] = repr(e)[:200]
            with _lock:
                fh.write(json.dumps(rec) + "\n")
                fh.flush()
                stats["v_good"] += rec["verdict"] == "good"
                stats["v_bad"] += rec["verdict"] == "bad"
                stats["v_unc"] += rec["verdict"] == "uncertain"
                if truth == "bad" and rec["verdict"] == "good":
                    stats["fa_on_bad"] += 1
                if truth == "good" and rec["verdict"] == "bad":
                    stats["fr_on_good"] += 1
                stats[truth] += 1
        return row

    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        list(ex.map(work, rows))
    fh.close()
    print("DONE in %.1f min" % ((time.time() - t0) / 60))
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
