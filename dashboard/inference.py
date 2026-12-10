"""Ad-hoc single-image inference through the configured vLLM endpoint (Plan C1).

Client input is reduced to allowlisted option values by dashboard.settings and
repo-rooted path containment. No command, URL, model or class is trusted.
Every blocking call is made by a worker thread in the route handler.
"""

import base64
import hashlib
import json

from fastapi import HTTPException
from openai import OpenAI
from PIL import Image

from dashboard import config, settings
from dashboard.events import append_event

CROP_PROMPTS = {
    "strict": (
        "You are an expert construction vehicle annotator. Decide whether the crop is a valid "
        "detection. Reply as JSON with validity (good|bad), predicted_class, confidence (0-1) "
        "and reason. Choose predicted_class from: {classes}."
    ),
    "lenient": (
        "Inspect the crop and reply as JSON with validity (good|bad), predicted_class, "
        "confidence (0-1) and reason. Be permissive about partial objects. Classes: {classes}."
    ),
}
FULL_PROMPTS = {
    "current": (
        'Report each construction vehicle as {"bbox_2d": [x1,y1,x2,y2], "label": class}. '
        "Classes: {classes}."
    ),
    "sharpened": (
        "Use the sharpened discriminator wording: check boom, chassis, forks and competing "
        'structures, then report {"bbox_2d": [x1,y1,x2,y2], "label": class}. Classes: {classes}.'
    ),
}

CROP_FIELDS = ("image", "vllm_url", "model", "classes", "prompt_mode", "score", "max_tokens")
FULL_FIELDS = ("image", "vllm_url", "model", "classes", "box_rule",
              "discriminators", "max_tokens", "save_crops")


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _refuse(reason):
    append_event(config.EVENTS_PATH, {"action": "infer", "result": "refused", "reason": reason})
    raise HTTPException(status_code=400, detail=reason)


def _supplied(payload, allowed):
    if not isinstance(payload, dict):
        _refuse("payload must be an object")
    if payload.get("confirm") is not True:
        _refuse("confirm must be true")
    values = payload.get("options")
    if not isinstance(values, dict):
        _refuse("options must be an object")
    extra = set(values) - set(allowed)
    if extra:
        _refuse("option not allowlisted: " + sorted(extra)[0])
    return dict(values)


def _prompt(options, target):
    classes = ", ".join(options["classes"])
    wording = CROP_PROMPTS[options["prompt_mode"]] if target == "crop" else FULL_PROMPTS[options["discriminators"]]
    # Prompt wording holds literal JSON braces, so format() would treat them as
    # replacement fields. Substitute only the allowlisted class list.
    return wording.replace("{classes}", classes)


def validate(values, allowed, target):
    """Allowlist and bounds-check inference options without auditing or calling.

    Returns ``(options, prompt, prompt_sha256, image_path)``. Raises ValueError
    with a client-safe message: the request-preview endpoint renders that
    message, while :func:`prepare` audits it exactly as before.
    """
    if not isinstance(values, dict):
        raise ValueError("options must be an object")
    values = dict(values)
    extra = set(values) - set(allowed)
    if extra:
        raise ValueError("option not allowlisted: " + sorted(extra)[0])
    save_crops = values.pop("save_crops", False)
    if not isinstance(save_crops, bool):
        raise ValueError("save_crops must be a boolean")
    # Resolve the image path through settings.resolve_path (the single
    # repo-rooted allowlist check) before handing the remaining options to
    # settings.effective.
    image = values.pop("image", "")
    image_path = settings.resolve_path(image)
    options = settings.effective("inference", values)
    options["image"] = image
    if target == "crop" and options["prompt_mode"] == "file":
        raise ValueError("prompt mode file is not allowlisted for inference")
    if target == "crop" and len(options["classes"]) != 1:
        raise ValueError("crop inference expects exactly one class")
    if not options["classes"]:
        raise ValueError("at least one class is required")
    options["save_crops"] = save_crops
    prompt = _prompt(options, target)
    return options, prompt, _sha(prompt), image_path


def prepare(payload, allowed, target):
    """Validate a request and return (options, prompt, prompt_sha256, image_path)."""
    values = _supplied(payload, allowed)
    try:
        return validate(values, allowed, target)
    except ValueError as exc:
        _refuse(str(exc))


def call(options, prompt, image_path):
    """One OpenAI-compatible chat call. Called only through asyncio.to_thread."""
    encoded = base64.b64encode(image_path.read_bytes()).decode("ascii")
    client = OpenAI(base_url=options["vllm_url"], api_key="not-needed", timeout=30)
    response = client.chat.completions.create(
        model=options["model"],
        messages=[{"role": "user", "content": [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + encoded}},
        ]}],
        temperature=0.0,
        max_tokens=options["max_tokens"],
    )
    return json.loads(response.choices[0].message.content)


def provenance(options, prompt_sha256):
    return {"model": options["model"], "endpoint": options["vllm_url"],
            "prompt_sha256": prompt_sha256}


def rows(target, raw, provenance_fields):
    if target == "crop":
        validity = raw.get("validity") if isinstance(raw, dict) else None
        measured = validity in ("good", "bad")
        return [{"validity": validity if measured else None,
                 "predicted_class": raw.get("predicted_class") if measured else None,
                 "confidence": raw.get("confidence") if measured else None,
                 "reason": raw.get("reason") if measured else None,
                 "status": "measured" if measured else "not_measured",
                 **provenance_fields}]
    boxes = raw.get("boxes") if isinstance(raw, dict) else None
    if not isinstance(boxes, list):
        boxes = []
    return [{"bbox_2d": box.get("bbox_2d") if isinstance(box, dict) else None,
             "label": box.get("label") if isinstance(box, dict) else None,
             "status": ("measured" if isinstance(box, dict) and box.get("bbox_2d") is not None
                        else "not_measured"),
             **provenance_fields} for box in boxes]


def save_crops(result_rows, image_path, digest):
    """Write optional per-box crops under reports/annotation/inference_crops/<digest[:12]>."""
    root = config.REPO / "reports" / "annotation" / "inference_crops" / digest[:12]
    root.mkdir(parents=True, exist_ok=True)
    with Image.open(image_path) as image:
        width, height = image.size
    for index, row in enumerate(result_rows):
        box = row.get("bbox_2d")
        if not isinstance(box, list) or len(box) != 4:
            continue
        x1, y1, x2, y2 = (max(0, int(value)) for value in box)
        if x2 <= x1 or y2 <= y1:
            continue
        name = "crop_%d.jpg" % index
        with Image.open(image_path) as image:
            image.crop((x1, y1, min(x2, width), min(y2, height))).save(root / name, quality=90)
        row["crop_path"] = (root / name).relative_to(config.REPO).as_posix()


def failure(target, options, prompt_sha256, reason):
    fields = provenance(options, prompt_sha256)
    if target == "crop":
        result_rows = [{"validity": None, "predicted_class": None, "confidence": None,
                        "reason": None, "status": "not_measured", **fields}]
    else:
        result_rows = [{"bbox_2d": None, "label": None, "status": "not_measured", **fields}]
    record(target, options, prompt_sha256, "backend_error", len(result_rows), reason)
    return {"status": "backend_error", "rows": result_rows, "warning": reason}


def record(target, options, prompt_sha256, status, count, reason=None):
    event = {"action": "infer", "target": target, "status": status,
             "model": options["model"], "endpoint": options["vllm_url"],
             "prompt_sha256": prompt_sha256, "rows": count}
    if reason is not None:
        event["reason"] = reason
    append_event(config.EVENTS_PATH, event)
