#!/usr/bin/env python3
"""
Verify crops using Qwen3-VL via vLLM OpenAI-compatible API.
Compares predictions against human baseline (good/bad labels).

Crop naming (verified against the 2026-11-03 export):
    crops/<status>/<class>/<image-stem>__<box-index>.jpg

where <image-stem> is the source image filename without its extension
(e.g. `2025-12-11T02-08-53Z_1641431`) and <box-index> is the position of the
box in that image's `boxes` array in annotations.json.
"""

import argparse
import base64
import hashlib
import json
import os
from io import BytesIO
from pathlib import Path

from openai import OpenAI
from PIL import Image

# Configuration
DEFAULT_VLLM_URL = "http://192.168.55.23:9013/v1"
DEFAULT_MODEL = "qwen3-vl-verification"
MAX_SIDE = 1024

# Strict: valid detection means the crop really shows the predicted class.
# Other construction vehicles (pump trucks, rollers, cranes) are "bad".
VERIFICATION_PROMPT = """You are an expert construction vehicle annotator verifying one crop from an
automatic detector. The detector's only class is: {predicted_class}
(detector confidence: {confidence}).

Decide whether this crop is a valid detection of a {predicted_class}.

Rules:
- "good" ONLY if the crop clearly and unambiguously shows a {predicted_class}
  (the vehicle with a large rotating mixing drum on its back).
- "bad" if the crop shows any other vehicle type (concrete pump truck with a
  boom, dump truck, crane, excavator, car, etc.), or a non-vehicle, or only a
  tiny/unrecognizable fragment, or the main object is cut off.

Respond as JSON only:
{{
  "validity": "good" or "bad",
  "predicted_class": "what you actually see (or null)",
  "confidence": 0.0-1.0,
  "reason": "one sentence"
}}"""

LENIENT_PROMPT = """You are an expert construction vehicle annotator. Your task is to verify whether a cropped image contains a valid vehicle detection.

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


def load_annotations(annotations_path):
    """Load annotations.json and extract one record per box (crop)."""
    with open(annotations_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    crops = []
    for entry in data:
        for idx, box in enumerate(entry.get("boxes", [])):
            crops.append({
                "image_path": entry["image"],
                "source": entry["source"],
                "group": entry["group"],
                "width": entry["width"],
                "height": entry["height"],
                "crop_index": idx,
                "class": box["class"],
                "label": box["label"],
                "status": box.get("status", "unknown"),  # human baseline
                "drawn": box.get("drawn", False),
                "box_xyxy": box.get("box_xyxy"),
                "score": box.get("score"),
                "key": box["key"],
            })
    return crops


def crop_path(crops_dir, crop):
    """crops/<status>/<class>/<image-stem>__<box-index>.jpg"""
    status = crop["status"] if crop["status"] in ("good", "bad") else "bad"
    stem = Path(crop["image_path"]).stem
    name = f"{stem}__{crop['crop_index']}.jpg"
    return Path(crops_dir) / status / crop["class"] / name


def load_crop_image(path):
    """Base64-encode a crop. Original bytes are sent when no resize is needed."""
    if not path.exists():
        return None
    with Image.open(path) as img:
        if max(img.size) <= MAX_SIDE:
            return base64.b64encode(path.read_bytes()).decode("utf-8")
        img = img.convert("RGB")
        img.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
        buf = BytesIO()
        img.save(buf, format="JPEG", quality=92)
        return base64.b64encode(buf.getvalue()).decode("utf-8")


def verify_crop(client, model, crop_base64, metadata, classes, prompt_template):
    """Send crop to Qwen3-VL for verification."""
    prompt = prompt_template.format(
        predicted_class=metadata["class"],
        confidence=metadata["score"] if metadata["score"] is not None else "unknown",
        classes=", ".join(classes),
    )

    try:
        response = client.chat.completions.create(
            model=model,
            messages=[{
                "role": "user",
                "content": [
                    {"type": "image_url",
                     "image_url": {"url": f"data:image/jpeg;base64,{crop_base64}"}},
                    {"type": "text", "text": prompt},
                ],
            }],
            max_tokens=512,
            temperature=0.1,
            response_format={"type": "json_object"},
            extra_body={"chat_template_kwargs": {"enable_thinking": False}},
        )
        raw = response.choices[0].message.content
        try:
            result = json.loads(raw)
        except json.JSONDecodeError:
            start, end = raw.find("{"), raw.rfind("}")
            if start == -1 or end <= start:
                raise
            result = json.loads(raw[start:end + 1])
        return {"success": True, "prediction": result, "error": None}
    except Exception as e:  # noqa: BLE001 - one bad crop must not kill the run
        return {"success": False, "prediction": None, "error": str(e)}


def parse_prediction(result):
    """Normalise a verification result into the fields we score."""
    try:
        pred = result["prediction"]
        return {
            "validity": str(pred.get("validity", "unknown")).lower(),
            "predicted_class": pred.get("predicted_class"),
            "confidence": pred.get("confidence", 0.0),
            "reason": pred.get("reason", ""),
        }
    except (KeyError, TypeError):
        return {
            "validity": "parse_error",
            "predicted_class": None,
            "confidence": 0.0,
            "reason": f"Failed to parse: {result}",
        }


def evaluate_accuracy(rows):
    """Compare predictions against human labels (only rows with a prediction)."""
    scored = [r for r in rows if r["prediction"] and r["prediction"]["validity"] != "parse_error"]
    parse_errors = sum(1 for r in rows
                       if r["prediction"] and r["prediction"]["validity"] == "parse_error")

    correct_validity = sum(1 for r in scored
                           if r["prediction"]["validity"] == r["baseline"]["status"])
    good_rows = [r for r in scored if r["baseline"]["status"] == "good"]
    correct_class = sum(1 for r in good_rows
                        if r["prediction"]["validity"] == "good"
                        and r["prediction"]["predicted_class"] == r["baseline"]["class"])

    n = len(scored)
    return {
        "total": len(rows),
        "scored": n,
        "missing": sum(1 for r in rows if r["error"] == "Crop image not found"),
        "errors": sum(1 for r in rows if r["error"] and r["error"] != "Crop image not found"),
        "parse_errors": parse_errors,
        "validity_accuracy": correct_validity / n if n else 0.0,
        "class_accuracy": correct_class / len(good_rows) if good_rows else 0.0,
        "agreement_rate": correct_validity / n if n else 0.0,
    }


def main():
    parser = argparse.ArgumentParser(description="Verify crops using Qwen3-VL")
    parser.add_argument("--annotations", type=str, required=True,
                        help="Path to annotations.json")
    parser.add_argument("--crops-dir", type=str, required=True,
                        help="Path to crops directory (contains good/ and bad/)")
    parser.add_argument("--vllm-url", type=str, default=DEFAULT_VLLM_URL,
                        help=f"vLLM API URL (default: {DEFAULT_VLLM_URL})")
    parser.add_argument("--model", type=str, default=DEFAULT_MODEL,
                        help=f"Model name (default: {DEFAULT_MODEL})")
    parser.add_argument("--output", type=str, default="verifications.json",
                        help="Output file for verification results")
    parser.add_argument("--limit", type=int, default=None,
                        help="Limit number of crops to verify (for testing)")
    parser.add_argument("--classes", type=str, nargs="+",
                        default=["concrete_mixer_truck"], help="Vehicle classes")
    parser.add_argument("--lenient", action="store_true",
                        help="Use the old prompt that treats wrong-class vehicles as good")
    parser.add_argument("--prompt-file", type=Path, default=None,
                        help="Class-specific prompt template (overrides --lenient)")
    parser.add_argument("--manifest", type=Path, default=None,
                        help="JSONL of frozen crop_key values to send, one per line")
    args = parser.parse_args()

    client = OpenAI(base_url=args.vllm_url, api_key="not-needed", timeout=180)
    if args.prompt_file:
        prompt_template = args.prompt_file.read_text(encoding="utf-8")
    else:
        prompt_template = LENIENT_PROMPT if args.lenient else VERIFICATION_PROMPT
    prompt_hash = hashlib.sha256(prompt_template.encode("utf-8")).hexdigest()
    print(f"prompt_sha256: {prompt_hash}")

    print(f"Loading annotations from {args.annotations}...")
    crops = load_annotations(args.annotations)
    if args.manifest:
        wanted = [json.loads(line)["crop_key"] for line in
                  args.manifest.read_text(encoding="utf-8").splitlines() if line.strip()]
        by_key = {c["key"]: c for c in crops}
        missing = [k for k in wanted if k not in by_key]
        if missing:
            raise SystemExit(f"FATAL: {len(missing)} manifest keys not found in annotations")
        crops = [by_key[k] for k in wanted]
    elif args.limit:
        crops = crops[:args.limit]
    print(f"Loaded {len(crops)} crops")

    rows = []
    for i, crop in enumerate(crops, 1):
        path = crop_path(args.crops_dir, crop)
        crop_base64 = load_crop_image(path)

        if crop_base64 is None:
            row = {"crop_key": crop["key"], "crop_path": str(path),
                   "success": False, "error": "Crop image not found",
                   "prediction": None, "baseline": crop}
        else:
            result = verify_crop(client, args.model, crop_base64, crop,
                                 args.classes, prompt_template)
            row = {
                "crop_key": crop["key"],
                "crop_path": str(path),
                "success": result["success"],
                "error": result["error"],
                "prediction": parse_prediction(result) if result["success"] else None,
                "baseline": crop,
            }
        rows.append(row)

        if i % 10 == 0 or i == len(crops):
            done = sum(1 for r in rows if r["prediction"])
            print(f"  {i}/{len(crops)}  predicted={done}  missing="
                  f"{sum(1 for r in rows if r['error'] == 'Crop image not found')}",
                  flush=True)

    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(rows, f, indent=2)
    print(f"\nResults saved to {args.output}")

    m = evaluate_accuracy(rows)
    print("\n=== Accuracy Report ===")
    print(f"Total crops:      {m['total']}")
    print(f"Scored:           {m['scored']}")
    print(f"Missing crops:    {m['missing']}")
    print(f"Request errors:   {m['errors']}")
    print(f"Parse errors:     {m['parse_errors']}")
    print(f"Validity accuracy (good/bad): {m['validity_accuracy']:.2%}")
    print(f"Class accuracy (good crops):  {m['class_accuracy']:.2%}")
    print(f"Overall agreement rate:       {m['agreement_rate']:.2%}")

    if m["validity_accuracy"] >= 0.90:
        print("\n[OK] Target achieved: >90% accuracy!")
    else:
        print("\n[WARN] Below 90% target - may need model tuning or human review")


if __name__ == "__main__":
    main()
