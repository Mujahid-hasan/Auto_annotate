"""VERIFICATION STAGE - does the candidate really deserve the name?

The verifier never sees the detector's claim and never sees the proposal
stage's label as an assertion; it is handed a crop of the frame and a
question. Two question shapes are tested:

  menu    - "choose EXACTLY ONE label from this list" (the forced choice that
            the mixer measurement liked and the telehandler measurement did
            not).  The model must PLACE the object in a slot.
  feature - "answer these OBSERVABLE questions".  The model reports what it
            can see; the VERDICT is computed here, from the feature answers,
            so the model never has to affirm the target class.  The owner's
            own suggested questions ("is the boom attached to a visible
            vehicle?", "is the chassis visible?") are questions 2 and 1.

And two crop shapes, because what the verifier is given matters more than how
big it is (design doc 2.14): production crops are TIGHT, so the verifier has
never seen a machine's surroundings.  Padding adds real context; zoom only
adds pixels.

Every arm is scored against the owner's adjudication answer key, so no
variant has to be guessed.

Usage:
    python scripts/annotation/verify.py \
        --candidates reports/annotation/telehandler/raw_choice_proposal_v3.jsonl \
        --arms menu_current_pad50,menu_sharp_pad100,feat_pad50,feat_pad100 \
        --out reports/annotation/telehandler/raw_verify_v4.jsonl
"""
import argparse
import json
import os
import sys
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import selection  # noqa: E402
from vlm import (ROOT, call_vlm, crop_b64, iou, parse_json_object,  # noqa: E402
                 read_jsonl, sha256_text, write_jsonl)

DATASETS = os.path.join(ROOT, "Datasets")
# Top-level config keys that are not arm wording blocks.
RESERVED_KEYS = {"labels", "meta", "feature_question", "feature_rule"}


class ImageCropCache:
    """Bounded set of decoded frames shared by the verify workers.

    These frames are ~255 MB each when decoded; `convert("RGB")` makes a
    second full-size copy, so opening one per candidate box exhausts memory.
    Cropping is serialized under a lock with at most `max_images` frames
    resident; only the small crop is encoded. The VLM call afterwards remains
    parallel, so throughput is not tied to the cache size.
    """

    def __init__(self, base, max_images=1):
        self.base = base
        self.max_images = max(1, max_images)
        self._images = OrderedDict()
        self._lock = threading.Lock()

    def crop_b64(self, image, box, pad=0.0, zoom=1, resample="NEAREST"):
        with self._lock:
            src = self._images.get(image)
            if src is None:
                while len(self._images) >= self.max_images:
                    self._images.popitem(last=False)
                src = Image.open(os.path.join(self.base, image))
                self._images[image] = src
            else:
                self._images.move_to_end(image)
            return crop_b64(src, box, zoom=zoom, pad=pad, resample=resample)


def menu_prompt(labels, wording):
    return (
        "You are grading one crop taken from a construction site.\n"
        "Look at the machine in the crop and choose EXACTLY ONE label from this list:\n"
        + "\n".join("  - " + o for o in labels) + "\n"
        "Choose the label that best describes what the machine actually IS.\n"
        "Pay attention to what distinguishes them:\n"
        + wording + "\n"
        "Reply with JSON only: {\"label\": \"<one label from the list>\", "
        "\"confidence\": <0.0-1.0>, \"reason\": \"<one short sentence>\"}"
    )


def feature_prompt(question):
    return (
        "You are grading one crop taken from a construction site.\n"
        + question
    )


def verdict_from_features(feat, rule):
    """The verdict is computed HERE, from the model's own feature answers."""
    if not feat:
        return None
    for k in rule.get("require_all", []):
        if feat.get(k) is not True:
            return False
    for k in rule.get("veto_flags", []):
        if feat.get(k) is True:
            return False
    tip = (feat.get("tip") or "").strip().lower()
    for veto in rule.get("veto_tips", []):
        if veto.lower() in tip:
            return False
    allowed = rule.get("allowed_tips")
    if allowed is not None and tip not in [a.lower() for a in allowed]:
        return False
    return True


def parse_menu(text, labels):
    obj, status = parse_json_object(text)
    if obj is None:
        return None, status, None
    lab = (obj.get("label") or "").strip().lower().replace(" ", "_")
    if not lab:
        return None, "unparseable", None
    if lab not in labels:
        return lab, "off_menu", obj.get("confidence")
    return lab, "ok", obj.get("confidence")


def feature_keys(rule):
    """Boolean keys the selected config's rule actually asks about."""
    keys = list(rule.get("require_all", [])) + list(rule.get("veto_flags", []))
    return list(dict.fromkeys(keys))


def parse_features(text, rule):
    """Parse the selected class's feature question, not a hard-coded menu."""
    obj, status = parse_json_object(text)
    if obj is None:
        return None, status
    feats = {}
    for k in feature_keys(rule):
        v = obj.get(k)
        feats[k] = True if v is True else (False if v is False else None)
    feats["tip"] = (obj.get("tip") or "").strip().lower()
    return feats, "ok"


def collect_candidates(path, target, all_labels=False):
    """Pull proposals out of a proposal run.

    all_labels=False -> only the proposals that CLAIM the target class.
    all_labels=True  -> every proposal of every label.  This is the RESCUE
    set: a real telehandler that the proposal stage named `other` or
    `skid_steer` never becomes a candidate, so the verification stage has to
    look at those boxes too or the naming error is permanent.
    """
    items = []
    for r in read_jsonl(path):
        if "all" in r:
            if all_labels:
                props = list(r["all"])
            else:
                props = [a for a in r["all"] if a.get("label") == target]
        else:
            props = [{"box": b, "label": target} for b in r.get("pred", [])]
        for p in props:
            items.append({"image": r["image"], "box": list(p["box"]),
                          "label": p.get("label", target),
                          "truth": None, "kind": "candidate"})
    return items


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default="telehandler_all_all_20261107_122637")
    ap.add_argument("--candidates", required=True)
    ap.add_argument("--arms", required=True,
                    help="comma list of arm names, e.g. menu_current_pad50")
    ap.add_argument("--workers", type=int, default=10)
    ap.add_argument("--all-labels", action="store_true",
                    help="verify EVERY proposal, not only the target-class "
                         "ones (the rescue pass)")
    ap.add_argument("--expand", type=float, default=0.0,
                    help="expand every box by this fraction of its size on each "
                         "side before cutting the crop (the box-size fix)")
    ap.add_argument("--out", required=True)
    selection.add_args(ap)
    args = ap.parse_args()
    selection_ctx = selection.from_args(args)

    spec = selection_ctx.spec
    labels = spec["labels"]
    rule = spec["feature_rule"]
    disc_hash = selection_ctx.discriminator_hash

    # arm name -> (question kind, wording key, pad fraction, zoom)
    def build_arm(name):
        parts = name.split("_")
        kind = parts[0]
        pad = 0.0
        zoom = 1
        wkey = "current"
        for p in parts[1:]:
            if p.startswith("pad"):
                pad = float(p[3:]) / 100.0
            elif p.startswith("zoom"):
                zoom = int(p[4:])
            elif p in spec and p not in RESERVED_KEYS and isinstance(spec[p], str):
                wkey = p
        if kind == "menu":
            pr = menu_prompt(labels, selection_ctx.wording(wkey))
        elif kind == "feat":
            pr = feature_prompt(spec["feature_question"])
        else:
            raise SystemExit("unknown arm kind: %s" % kind)
        return {"kind": kind, "wording": wkey, "pad": pad, "zoom": zoom,
                "prompt": pr, "hash": sha256_text(pr)}

    arms = {}
    for name in [a.strip() for a in args.arms.split(",") if a.strip()]:
        arms[name] = build_arm(name)
        print("arm %-28s kind=%-5s wording=%-9s pad=%.2f zoom=%d"
              % (name, arms[name]["kind"], arms[name]["wording"],
                 arms[name]["pad"], arms[name]["zoom"]), flush=True)

    base = os.path.join(DATASETS, args.dataset)
    image_cache = ImageCropCache(base)
    items = collect_candidates(args.candidates, args.target, args.all_labels)
    print("candidates: %d%s" % (len(items),
                                "  (ALL labels - rescue pass)"
                                if args.all_labels else ""), flush=True)

    done = set()
    for r in read_jsonl(args.out):
        try:
            done.add((r["arm"], r["image"], tuple(r["box"])))
        except Exception:
            pass
    fh = open(args.out, "a", encoding="utf-8")
    t0 = time.time()

    def work(task):
        name, it = task
        arm = arms[name]
        key = (name, it["image"], tuple(it["box"]))
        if key in done:
            return
        box = it["box"]
        if args.expand:
            w = (box[2] - box[0]) * args.expand
            h = (box[3] - box[1]) * args.expand
            box = [box[0] - w, box[1] - h, box[2] + w, box[3] + h]
        b64 = image_cache.crop_b64(it["image"], box, pad=arm["pad"],
                                   zoom=arm["zoom"], resample="NEAREST")
        rec = {"arm": name, "image": it["image"], "box": it["box"],
               "kind": it["kind"], "pad": arm["pad"], "zoom": arm["zoom"],
               "wording": arm["wording"], "question": arm["kind"],
               "expand": args.expand,
               "prompt_sha256": arm["hash"], "discriminators_sha256": disc_hash,
               "crop_px": [box[2] - box[0], box[3] - box[1]]}
        try:
            out, dt = call_vlm(b64, arm["prompt"], max_tokens=768)
        except Exception as e:
            rec.update({"error": str(e), "label": None, "features": None,
                        "verdict": None, "status": "error", "seconds": 0})
            write_jsonl(fh, rec)
            return
        content = out["choices"][0]["message"]["content"]
        rec["seconds"] = round(dt, 2)
        rec["reply"] = (content or "")[:600]
        if arm["kind"] == "menu":
            lab, st, conf = parse_menu(content, labels)
            rec.update({"label": lab, "status": st, "confidence": conf,
                        "features": None, "verdict": (lab == args.target)})
        else:
            feats, st = parse_features(content, rule)
            rec.update({"label": None, "status": st, "features": feats,
                        "verdict": verdict_from_features(feats, rule),
                        "confidence": None})
        write_jsonl(fh, rec)

    tasks = [(n, it) for n in arms for it in items]
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        list(ex.map(work, tasks))
    fh.close()
    print("done %d sends in %.1f min -> %s"
          % (len(tasks), (time.time() - t0) / 60, args.out))


if __name__ == "__main__":
    main()
