"""TELEHANDLER VERIFICATION STAGE.

Takes the telehandler proposals from the 20-frame class test, crops each one at
NATIVE resolution, and runs a forced choice over the telehandler's own
confusable set (from configs/classes.yaml) -- the same shape that removed
100% of the mixer's wrong-class false accepts.

The point of the test: does the verification stage make the telehandler
training set safe, and at what human cost?

Truth per proposal (the human's full-frame review is the reference):
  good   - matches a human-'good' box      (it IS a telehandler)
  bad    - matches a human-'bad' box       (a real object, wrong class)
  unlab  - matches nothing the human boxed (human rejected that object)
"""
import argparse
import base64
import io
import json
import os
import sys
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import yaml
from PIL import Image

REPO = r"G:\Project\Insite\Auto_annotate"
sys.path.insert(0, os.path.join(REPO, "scripts"))
sys.path.insert(0, os.path.join(REPO, ".scratch"))
from stage import sha256_text  # noqa: E402
from full_annotate_measure import iou  # noqa: E402

DATASETS = os.path.join(REPO, "Datasets")
SERVER = "http://192.168.55.23:9013/v1/chat/completions"
MODEL = "qwen3-vl-verification"
_lock = threading.Lock()

# The telehandler's own written definition, condensed into discriminators.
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

CHOICE_PROMPT = (
    "You are grading one crop taken from a construction site.\n"
    "Look at the machine in the crop and choose EXACTLY ONE label from this list:\n"
    "{options}\n"
    "Choose the label that best describes what the machine actually IS.\n"
    "Pay attention to what distinguishes them:\n"
    "{discriminators}\n"
    "Reply with JSON only: {{\"label\": \"<one label from the list>\", "
    "\"confidence\": <0.0-1.0>, \"reason\": \"<one short sentence>\"}}"
)


def call(image_b64, prompt, max_tokens=256, timeout=300):
    body = {"model": MODEL, "temperature": 0.0, "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
            "chat_template_kwargs": {"enable_thinking": False},
            "messages": [{"role": "user", "content": [
                {"type": "image_url",
                 "image_url": {"url": "data:image/jpeg;base64," + image_b64}},
                {"type": "text", "text": prompt}]}]}
    req = urllib.request.Request(SERVER, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        out = json.loads(r.read())
    return out, time.time() - t0


def crop_b64(im, box):
    x1, y1, x2, y2 = [int(round(v)) for v in box]
    x1 = max(0, min(x1, im.width - 1))
    y1 = max(0, min(y1, im.height - 1))
    x2 = max(x1 + 1, min(x2, im.width))
    y2 = max(y1 + 1, min(y2, im.height))
    c = im.crop((x1, y1, x2, y2))
    buf = io.BytesIO()
    c.save(buf, format="JPEG", quality=92)
    return base64.b64encode(buf.getvalue()).decode(), (c.width, c.height)


def norm(s):
    return (s or "").strip().lower().replace(" ", "_")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default="telehandler_all_all_20261107_122637")
    ap.add_argument("--target", default="telehandler")
    ap.add_argument("--proposals",
                    default=os.path.join(REPO, "reports", "annotation", "telehandler",
                                         "raw_proposals.jsonl"))
    ap.add_argument("--workers", type=int, default=10)
    ap.add_argument("--out",
                    default=os.path.join(REPO, "reports", "annotation", "telehandler",
                                         "raw_verification.jsonl"))
    args = ap.parse_args()

    cfg = yaml.safe_load(open(os.path.join(REPO, "configs", "classes.yaml"),
                              encoding="utf-8").read())
    cc = cfg["classes"][args.target]
    options = [args.target] + list(cc["confusable"]) + ["other"]
    options = list(dict.fromkeys(options))
    prompt = CHOICE_PROMPT.format(
        options="\n".join("  - " + o for o in options),
        discriminators=DISCRIMINATORS)
    print("forced-choice prompt sha256=%s (%d chars), %d labels"
          % (sha256_text(prompt)[:16], len(prompt), len(options)), flush=True)

    ann = json.load(open(os.path.join(DATASETS, args.dataset, "annotations.json"),
                         encoding="utf-8"))
    base = os.path.join(DATASETS, args.dataset)
    byimg = {e["image"]: e for e in ann}

    rows = [json.loads(l) for l in open(args.proposals, encoding="utf-8") if l.strip()]
    rows = [r for r in rows if r.get("pred")]
    print("proposal rows with boxes: %d" % len(rows), flush=True)

    done = set()
    if os.path.exists(args.out):
        for l in open(args.out, encoding="utf-8"):
            try:
                done.add(json.loads(l)["key"])
            except Exception:
                pass
    fh = open(args.out, "a", encoding="utf-8")
    t0 = time.time()
    agg = {}

    def work(r):
        entry = byimg[r["image"]]
        good = [b["box_xyxy"] for b in entry["boxes"] if b["status"] == "good"]
        bad = [b["box_xyxy"] for b in entry["boxes"] if b["status"] == "bad"]
        im = Image.open(os.path.join(base, r["image"])).convert("RGB")
        for k, p in enumerate(r["pred"]):
            key = "%s|%s|%d" % (r["image"], r["config"], k)
            if key in done:
                continue
            truth = "unlab"
            if any(iou(p, g) >= 0.5 for g in good):
                truth = "good"
            elif any(iou(p, b) >= 0.5 for b in bad):
                truth = "bad"
            b64, cs = crop_b64(im, p)
            rec = {"key": key, "image": r["image"], "config": r["config"],
                   "box": p, "truth": truth, "crop": list(cs)}
            try:
                out, dt = call(b64, prompt)
                txt = out["choices"][0]["message"]["content"]
                try:
                    j = json.loads(txt)
                except Exception:
                    j = {}
                rec["label"] = j.get("label")
                rec["confidence"] = j.get("confidence")
                rec["reason"] = j.get("reason")
                rec["seconds"] = dt
            except Exception as e:
                rec["label"] = "ERROR"
                rec["error"] = repr(e)[:200]
            with _lock:
                fh.write(json.dumps(rec) + "\n")
                fh.flush()
                a = agg.setdefault(r["config"], {})
                t = truth
                a[t] = a.get(t, 0) + 1
                if norm(rec.get("label")) == args.target:
                    a["accepted"] = a.get("accepted", 0) + 1
                    a["acc_true"] = a.get("acc_true", 0) + (truth == "good")
                    a["acc_false"] = a.get("acc_false", 0) + (truth != "good")

    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        list(ex.map(work, rows))
    fh.close()
    print("DONE in %.1f min" % ((time.time() - t0) / 60))
    print(json.dumps(agg, indent=2))


if __name__ == "__main__":
    main()
