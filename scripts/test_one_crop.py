#!/usr/bin/env python3
"""Run the Qwen3-VL verification model on a single crop and report good/bad.

This is a small, self-contained smoke test for the auto-annotation
verification server. It does NOT depend on annotations.json or on the
crop-name mapping used by verify_crops.py.

Usage:
  python scripts/test_one_crop.py --crop path/to/crop.jpg --label good
  python scripts/test_one_crop.py --auto          # one good + one bad crop
"""

import argparse
import base64
import io
import json
import sys
from pathlib import Path

from PIL import Image
from openai import OpenAI

DEFAULT_URL = "http://192.168.55.23:9013/v1"
DEFAULT_MODEL = "qwen3-vl-verification"
DEFAULT_CLASS = "concrete_mixer_truck"
MAX_SIDE = 1024

PROMPT = """You are an expert construction vehicle annotator. Your task is to verify whether a cropped image contains a valid vehicle detection.

The pipeline predicted this crop as: {predicted_class} (confidence: {confidence})

Analyze the image and answer:
1. Is this a valid detection? (good/bad)
2. If good, what vehicle class is it? Choose from: {classes}
3. What is your confidence? (0.0-1.0)
4. Brief reason for your decision.

Format your response as JSON:
{{
  "validity": "good" or "bad",
  "predicted_class": "class name or null if bad",
  "confidence": 0.0-1.0,
  "reason": "brief explanation"
}}

Be strict: if the object is not clearly a vehicle, mark as "bad". If it's a vehicle but wrong class, mark as "good" with correct class."""

STRICT_PROMPT = """You are an expert construction vehicle annotator verifying one crop from an
automatic detector. The detector's only class is: {predicted_class}
(detector confidence: {confidence}).

Decide whether this crop is a valid detection of a {predicted_class}.

Rules:
- "good" ONLY if the crop clearly and unambiguously shows a {predicted_class}
  (the vehicle with a large rotating mixing drum on its back).
- "bad" if the crop shows any other vehicle type (concrete pump truck with a
  boom, dump truck, crane, excavator, car, etc.), or a non-vehicle, or only a
  tiny/unrecognizable fragment, or the main object is cut off.
- Do not assume it is a mixer just because it is a construction vehicle.
  A boom, a flat bed, or a tipping body means it is NOT a mixer.

Respond as JSON only:
{{
  "validity": "good" or "bad",
  "predicted_class": "what you actually see (or null)",
  "confidence": 0.0-1.0,
  "reason": "one sentence"
}}"""


def encode(path: Path) -> tuple[str, tuple[int, int], tuple[int, int]]:
    with Image.open(path) as img:
        original = img.size
        img = img.convert("RGB")
        if max(img.size) > MAX_SIDE:
            img.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=92)
        return (
            base64.b64encode(buf.getvalue()).decode("utf-8"),
            original,
            img.size,
        )


def verify(client, model, b64, predicted_class, score, classes, strict=False):
    template = STRICT_PROMPT if strict else PROMPT
    prompt = template.format(
        predicted_class=predicted_class,
        confidence="unknown" if score is None else score,
        classes=", ".join(classes),
    )
    resp = client.chat.completions.create(
        model=model,
        messages=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/jpeg;base64,{b64}"},
                    },
                    {"type": "text", "text": prompt},
                ],
            }
        ],
        max_tokens=512,
        temperature=0.1,
        response_format={"type": "json_object"},
        extra_body={"chat_template_kwargs": {"enable_thinking": False}},
    )
    raw = resp.choices[0].message.content
    try:
        return json.loads(raw), raw
    except json.JSONDecodeError:
        start, end = raw.find("{"), raw.rfind("}")
        if start != -1 and end > start:
            return json.loads(raw[start : end + 1]), raw
        raise


def run_one(client, model, crop: Path, label, predicted_class, score, classes,
            strict=False):
    b64, original, sent = encode(crop)
    print(f"\n=== {crop.name} ===")
    print(f"human label : {label or '(unknown)'}")
    print(f"image size  : {original[0]}x{original[1]} -> sent {sent[0]}x{sent[1]}")
    result, raw = verify(client, model, b64, predicted_class, score, classes, strict)
    print("model JSON  :", json.dumps(result, indent=2))
    validity = str(result.get("validity", "")).lower()
    if label:
        print(f"VERDICT     : model={validity!r} human={label!r} -> "
              f"{'AGREE' if validity == label.lower() else 'DISAGREE'}")
    return result, raw


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--crop", help="Path to one crop image")
    ap.add_argument("--label", choices=["good", "bad"], help="Human label")
    ap.add_argument("--auto", action="store_true",
                    help="Run one known-good and one known-bad crop from the dataset")
    ap.add_argument("--url", default=DEFAULT_URL)
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--predicted-class", default=DEFAULT_CLASS)
    ap.add_argument("--score", type=float, default=None)
    ap.add_argument("--classes", nargs="+", default=[DEFAULT_CLASS])
    ap.add_argument("--strict", action="store_true",
                    help="Require the exact predicted class (reject other vehicle types)")
    args = ap.parse_args()

    client = OpenAI(base_url=args.url, api_key="not-needed", timeout=180)

    jobs = []
    if args.auto:
        root = Path(__file__).resolve().parent.parent / \
            "Datasets" / "concrete_mixer_truck_all_all_20261103_172908" / "crops"
        for label in ("good", "bad"):
            crops = sorted((root / label / DEFAULT_CLASS).glob("*.jpg"))
            if crops:
                jobs.append((crops[0], label))
    elif args.crop:
        jobs.append((Path(args.crop), args.label))
    else:
        ap.error("pass --crop PATH [--label good|bad] or --auto")

    ok = True
    for crop, label in jobs:
        if not crop.exists():
            print(f"missing crop: {crop}", file=sys.stderr)
            ok = False
            continue
        try:
            run_one(client, args.model, crop, label,
                    args.predicted_class, args.score, args.classes, args.strict)
        except Exception as e:  # noqa: BLE001 - smoke test, report anything
            print(f"ERROR: {type(e).__name__}: {e}", file=sys.stderr)
            ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
