"""FORCED-CHOICE VERIFICATION -- the fix for the 8 false accepts.

The open question "is this a concrete mixer truck?" fails on pump trucks: the
model describes the boom pipeline as "a rotating mixing drum" with 0.85-0.95
confidence. The checklist even has a competing_structure item, and the model
still answers "no competing structure".

Hypothesis: a FORCED CHOICE against the known confusable set is much easier
than an open question, because the model must place the object in one of the
specific slots rather than affirm the target.

Run over every proposal from the from-scratch annotator and compare the
separation against the existing open-question verifier.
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
from stage import render_prompt, sha256_text  # noqa: E402
from verify_candidates import crop_b64, iou  # noqa: E402

DATASETS = os.path.join(REPO, "Datasets")
SERVER = "http://192.168.55.23:9013/v1/chat/completions"
MODEL = "qwen3-vl-verification"
_lock = threading.Lock()

CHOICE_PROMPT = (
    "You are grading one crop taken from a construction site.\n"
    "Look at the vehicle in the crop and choose EXACTLY ONE label from this list:\n"
    "{options}\n"
    "Choose the label that best describes what the vehicle actually IS.\n"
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


DISCRIMINATORS = {
    "concrete_mixer_truck": (
        "concrete_mixer_truck = a truck with a large ROTATING MIXING DRUM on the "
        "chassis, usually behind the cab, carried at an angle, with a chute or "
        "rear discharge opening.\n"
        "concrete_pump_truck = a truck with a long BOOM ARM and a PIPELINE folded "
        "on the deck; it has NO mixing drum, it pumps concrete through the pipe. "
        "A folded boom looks like a row of pipes, not a drum.\n"
        "dump_truck = an open tipping box body.\n"
        "mobile_crane = a lattice or telescopic crane boom on a truck.\n"
        "cement_mixer_truck = a mixing drum, but usually on a rigid truck with a "
        "chassis, not a concrete mixer with a chute.\n"
        "tanker_truck = a smooth cylindrical tank, no drum, no chute.\n"
        "flatbed_truck = a flat deck with cargo.\n"
        "road_roller / excavator / other = self-explanatory, not a mixer."
    ),
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--class", dest="cls", default="concrete_mixer_truck")
    ap.add_argument("--dataset", default="concrete_mixer_truck_all_all_20261103_172908")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--out", default=os.path.join(REPO, ".scratch", "forced_choice.jsonl"))
    args = ap.parse_args()

    cfg = yaml.safe_load(open(os.path.join(REPO, "configs", "classes.yaml"),
                              encoding="utf-8").read())
    cc = cfg["classes"][args.cls]
    options = ["concrete_mixer_truck", "concrete_pump_truck", "dump_truck",
               "mobile_crane", "cement_mixer_truck", "tanker_truck",
               "flatbed_truck", "road_roller", "excavator", "other"]
    prompt = CHOICE_PROMPT.format(
        options="\n".join("  - " + o for o in options),
        discriminators=DISCRIMINATORS.get(args.cls, ""))
    print("forced-choice prompt sha256=%s (%d chars)"
          % (sha256_text(prompt)[:16], len(prompt)), flush=True)

    rows = [json.loads(l) for l in
            open(os.path.join(REPO, ".scratch", "verify_candidates.jsonl"),
                 encoding="utf-8") if l.strip()]
    print("proposals: %d" % len(rows), flush=True)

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
        if r["key"] in done:
            return
        path = os.path.join(DATASETS, args.dataset, r["image"])
        im = Image.open(path).convert("RGB")
        b64, cs = crop_b64(im, r["box"])
        rec = dict(r)
        rec.pop("raw", None)
        try:
            out, dt = call(b64, prompt)
            txt = out["choices"][0]["message"]["content"]
            try:
                j = json.loads(txt)
            except Exception:
                j = {}
            rec["fc_label"] = j.get("label")
            rec["fc_confidence"] = j.get("confidence")
            rec["fc_reason"] = j.get("reason")
            rec["fc_seconds"] = dt
        except Exception as e:
            rec["fc_label"] = "ERROR"
            rec["fc_error"] = repr(e)[:200]
        with _lock:
            fh.write(json.dumps(rec) + "\n")
            fh.flush()
            t = rec["truth"]
            lbl = (rec.get("fc_label") or "").strip().lower().replace(" ", "_")
            agg.setdefault(t, Counter := {})
            agg[t][lbl] = agg[t].get(lbl, 0) + 1

    from concurrent.futures import ThreadPoolExecutor as TPE
    with TPE(max_workers=args.workers) as ex:
        list(ex.map(work, rows))
    fh.close()
    print("DONE in %.1f min" % ((time.time() - t0) / 60))
    print(json.dumps(agg, indent=2, default=str))


if __name__ == "__main__":
    main()
