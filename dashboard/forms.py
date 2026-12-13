"""The three workflow forms, formatted once on the server (slice 6).

Crop Verification, Full-image Annotation and Single-image Inference used to
render their own field lists in JavaScript: 10-13 ungrouped controls with no
defaults, units or help, and result columns full of placeholders
(``NO RUN``, ``null``, ``not_measured``). This module builds exactly what those
pages render - labels, help lines, units, groups, defaults, the plain-word
"what will run" summary, result views, history rows and every state string - so
the renderer maps payload to DOM and formats nothing.

It is pure over plain dicts: the settings payload and the built-in defaults
(``dashboard.settings``), the preview payload (``dashboard.workflows``), the
execute record, derived run rows (``dashboard.runs``) and artifact specs. No
file is read or written here.

Rules, enforced by unit tests:

* Every allowlisted setting of a workflow appears exactly once - either in one
  of the (at most three) visible decisions or in an Advanced group. A setting
  cannot silently vanish.
* Unknown values are omitted. The literal placeholders ``null``,
  ``not_measured``, ``NaN`` and ``undefined`` are never emitted as text.
* A default is labelled a default only when the effective value equals the
  real built-in default; the module never invents one.
* Units come from the real CLI semantics (frames, px, tokens, crops,
  fraction, ...), not from decoration.
"""

from __future__ import annotations

import math
import re

from dashboard import format as fmt

WORKFLOWS = ("crop-verification", "annotation", "inference")

# The words a user must never read as a value (review §5.1). "none" is not
# banned: it is a real allowlisted value for the box rule, shown as "No box".
BANNED = ("null", "not_measured", "nan", "undefined")

PAGE = {
    "crop-verification": {
        "title": "Verify crops",
        "job": ("Check staged crops against the vision model and measure how "
                "often its verdict agrees with the baseline label."),
    },
    "annotation": {
        "title": "Annotate images",
        "job": ("Run the vision model over a dataset and write raw box "
                "proposals to a JSONL file."),
    },
    "inference": {
        "title": "Inspect one image",
        "job": ("Send one image to the vision model and read the verdict or "
                "the boxes it returns."),
    },
}

ACTIONS = {
    "crop-verification": {"preview": "Preview what will run",
                          "confirm": "Run verification",
                          "confirm_hint": "Preview first - the run uses exactly the previewed settings."},
    "annotation": {"preview": "Preview what will run", "confirm": "Run annotation",
                   "confirm_hint": "Preview first - the run uses exactly the previewed settings."},
    "inference": {"preview": "Preview request", "confirm": "Send request",
                  "confirm_hint": "Preview first: the request sends exactly the previewed options."},
}

# --- field catalogue --------------------------------------------------------
# label + one-line help per setting, in the user's words. Units are the real
# CLI unit (propose.py --frames is a frame count, --size is pixels, ...).

FIELD_SPECS = {
    "crop-verification": {
        "annotations": {
            "label": "Annotations file",
            "help": "The dataset export that lists every crop and its baseline label."},
        "crops_dir": {
            "label": "Crops folder",
            "help": "Staged crop images, one sub-folder per class."},
        "vllm_url": {
            "label": "Model server",
            "help": "The vLLM endpoint that answers the verification calls."},
        "model": {
            "label": "Model",
            "help": "The vision-language model name the server expects."},
        "classes": {
            "label": "Classes",
            "help": "Only crops of the ticked classes are verified."},
        "prompt_mode": {
            "label": "Prompt mode",
            "help": ("Strict checks class and validity; lenient accepts partial "
                     "vehicles; file uses your own prompt.")},
        "prompt_file": {
            "label": "Prompt file",
            "help": "Only used when prompt mode is file.",
            "placeholder": "Not set - the built-in prompt is used"},
        "manifest": {
            "label": "Manifest",
            "help": "Optional JSONL of crop keys to verify.",
            "placeholder": "Not set - every crop is verified"},
        "limit": {
            "label": "Limit", "unit": "crops",
            "help": "Verify at most this many crops; 0 means all of them."},
        "output": {
            "label": "Results file",
            "help": "Where the verification results are written, inside the project."},
    },
    "annotation": {
        "dataset": {
            "label": "Dataset",
            "help": "The labelled frame set to annotate."},
        "frames": {
            "label": "Frames", "unit": "frames",
            "help": "How many frames to annotate; 0 means every frame."},
        "images": {
            "label": "Explicit images",
            "help": ("Comma-separated frame names; when set it overrides the "
                     "frame count."),
            "placeholder": "Empty - use the frame count"},
        "workers": {
            "label": "Workers", "unit": "parallel requests",
            "help": "How many model requests run at once."},
        "size": {
            "label": "Tile size", "unit": "px",
            "help": "Each frame is cut into tiles of this size for the model."},
        "overlap": {
            "label": "Tile overlap", "unit": "fraction (0-0.9)",
            "help": "How much neighbouring tiles share, as a fraction."},
        "upscale": {
            "label": "Upscale", "unit": "×",
            "help": "Enlarge each tile before inference."},
        "resample": {
            "label": "Resample",
            "help": "How pixels are resampled when a tile is upscaled."},
        "max_tokens": {
            "label": "Max tokens", "unit": "tokens",
            "help": "Upper bound on the model's answer length per request."},
        "discriminators": {
            "label": "Discriminator wording",
            "help": "Which wording block the prompt uses for look-alike vehicles."},
        "box_rule": {
            "label": "Box rule",
            "help": "What a returned box covers."},
        "expand": {
            "label": "Box expand", "unit": "fraction per side",
            "help": ("Grow every kept box by this fraction of its size on each "
                     "side; 0 is off.")},
        "out": {
            "label": "Output file",
            "help": ("The JSONL of raw proposals; existing rows are kept and "
                     "new ones appended.")},
    },
    "inference": {
        "image": {
            "label": "Image",
            "help": ("A repo-relative image path. Images under Datasets/ can be "
                     "previewed after the request preview."),
            "placeholder": "No image chosen"},
        "vllm_url": {
            "label": "Model server",
            "help": "The vLLM endpoint that answers the request."},
        "model": {
            "label": "Model",
            "help": "The vision-language model name the server expects."},
        "classes": {
            "label": "Classes",
            "help": "Which vehicle classes the model may report."},
        "prompt_mode": {
            "label": "Prompt mode",
            "help": "Strict checks class and validity; lenient accepts partial objects."},
        "score": {
            "label": "Detector score floor", "unit": "0-1",
            "help": "Optional minimum detector score; empty keeps every box.",
            "placeholder": "Not set - keep every box"},
        "box_rule": {
            "label": "Box rule",
            "help": "What a returned box covers."},
        "discriminators": {
            "label": "Discriminator wording",
            "help": "Which wording block the prompt uses."},
        "max_tokens": {
            "label": "Max tokens", "unit": "tokens",
            "help": "Upper bound on the model's answer length."},
        "save_crops": {
            "label": "Save per-box crops",
            "help": ("Write one image per returned box under "
                     "reports/annotation/inference_crops/.")},
    },
}

# Choices per field, with the words a user reads. The value itself is the
# allowlisted backend value; only its label changes.
CHOICE_LABELS = {
    ("crop-verification", "prompt_mode"): {"strict": "Strict", "lenient": "Lenient",
                                           "file": "Own prompt file"},
    ("annotation", "box_rule"): {"none": "No box", "whole": "Whole object"},
    ("annotation", "discriminators"): {"current": "Current wording",
                                       "sharpened": "Sharpened wording"},
    ("inference", "box_rule"): {"none": "No box", "whole": "Whole object"},
    ("inference", "discriminators"): {"current": "Current wording",
                                      "sharpened": "Sharpened wording"},
}

# The visible decisions: at most three, each one real question.
DECISIONS = {
    "crop-verification": [
        {"legend": "What to verify",
         "help": "Pick the dataset export and the folder of staged crops.",
         "fields": ("annotations", "crops_dir")},
        {"legend": "Which classes",
         "help": "Only crops of the ticked classes are sent to the model.",
         "fields": ("classes",)},
        {"legend": "How strictly to judge",
         "help": ("Strict checks class and validity; lenient accepts partial "
                  "vehicles; file uses your own prompt."),
         "fields": ("prompt_mode",)},
    ],
    "annotation": [
        {"legend": "Dataset",
         "help": "The frame set to annotate; its annotations drive frame selection.",
         "fields": ("dataset",)},
        {"legend": "How many frames",
         "help": "0 annotates every frame. Listing explicit images overrides this.",
         "fields": ("frames",)},
        {"legend": "Where results go",
         "help": "Raw box proposals are appended to this JSONL file.",
         "fields": ("out",)},
    ],
    "inference": {
        "crop": [
            {"legend": "Image", "help": "The one image to judge.",
             "fields": ("image",)},
            {"legend": "Class", "help": "Crop inference judges exactly one class.",
             "fields": ("classes",)},
            {"legend": "Prompt", "help": "How strict the model's judgement is.",
             "fields": ("prompt_mode",)},
        ],
        "full": [
            {"legend": "Image", "help": "The one image to scan.",
             "fields": ("image",)},
            {"legend": "Classes", "help": "Which vehicle classes the model may report.",
             "fields": ("classes",)},
            {"legend": "How boxes are worded",
             "help": ("Box rule decides what a box covers; wording changes the "
                      "prompt's clues."),
             "fields": ("box_rule", "discriminators")},
        ],
    },
}

ADVANCED = {
    "crop-verification": [
        {"legend": "Model", "fields": ("vllm_url", "model")},
        {"legend": "Scope", "fields": ("manifest", "limit")},
        {"legend": "Prompt file", "fields": ("prompt_file",)},
        {"legend": "Output", "fields": ("output",)},
    ],
    "annotation": [
        {"legend": "Frame selection", "fields": ("images",)},
        {"legend": "Tiling", "fields": ("size", "overlap", "upscale", "resample")},
        {"legend": "Throughput", "fields": ("workers", "max_tokens")},
        {"legend": "Detector wording", "fields": ("discriminators", "box_rule", "expand")},
    ],
    # The Model block (server + model) is shared by both inference tabs, so it
    # is built once at page level (``MODEL_FIELDS``); each tab keeps only the
    # options its own request accepts.
    "inference": {
        "crop": [
            {"legend": "Sampling", "fields": ("score", "max_tokens")},
        ],
        "full": [
            {"legend": "Output and limits", "fields": ("max_tokens", "save_crops")},
        ],
    },
}

# Settings that are the same request for both inference tabs: one page-level
# Model disclosure instead of one per tab.
MODEL_FIELDS = ("vllm_url", "model")

# Synthetic request fields that are not part of the settings store.
EXTRA_FIELDS = {"inference": {"save_crops": {"kind": "bool"}}}

# How a setting's kind is rendered. The inference crop form judges exactly one
# class, so its list becomes a single select.
KIND_OVERRIDES = {("inference", "crop", "classes"): "one"}

# One field can mean something narrower for one target: crop inference judges
# one class, so it reads "Class", not "Classes".
LABEL_OVERRIDES = {("inference", "crop", "classes"): "Class"}

# --- formatters -------------------------------------------------------------


def _finite(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value))


def humanise(value):
    """``box_rule`` -> ``Box rule``; the exact words of an allowlisted value."""
    words = str(value).replace("_", " ").strip()
    return words[:1].upper() + words[1:] if words else ""


def _enum(value):
    """An enum value as display text, or None when it is a placeholder."""
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.lower() in BANNED:
        return None
    return text


def choice_label(workflow, key, value):
    """The user's word for an allowlisted choice; the value is never hidden."""
    labels = CHOICE_LABELS.get((workflow, key), {})
    if value in labels:
        return labels[value]
    return str(value)


def _number(value, unit=None):
    """A finite number with an optional unit, or None."""
    if not _finite(value):
        return None
    text = fmt.fmt_count(value)
    return f"{text} {unit}" if unit else text


def default_text(value, unit=None):
    """One honest line about the real built-in default, or None."""
    if value is None:
        return "Default: not set"
    if isinstance(value, bool):
        return "Default: " + ("on" if value else "off")
    if isinstance(value, list):
        return "Default: " + (", ".join(str(v) for v in value) if value else "none")
    if value == "":
        return "Default: empty"
    text = _number(value, unit) if _finite(value) else str(value)
    return f"Default: {text}" if text else None


def _choice_options(workflow, key, values, selected):
    return [{"value": value, "label": choice_label(workflow, key, value),
             "selected": value in selected} for value in values]


# --- form view --------------------------------------------------------------


def _layout(workflow, target):
    if workflow == "inference":
        return DECISIONS[workflow][target], ADVANCED[workflow][target]
    return DECISIONS[workflow], ADVANCED[workflow]


def _kind(workflow, key, target, field_kind, spec):
    override = KIND_OVERRIDES.get((workflow, target, key))
    if override:
        return override
    if key in EXTRA_FIELDS.get(workflow, {}):
        return EXTRA_FIELDS[workflow][key]["kind"]
    return {"path": "path", "choice": "choice", "list": "list", "int": "int",
            "float": "float", "text": "text"}.get(field_kind, "text")


def _field(workflow, key, value, default, field_kind, spec, choices, target,
           minimum=None, maximum=None, nullable=False):
    kind = _kind(workflow, key, target, field_kind, spec)
    view = {"key": key, "id": f"f-{target + '-' if target else ''}{key}",
            "kind": kind,
            "label": LABEL_OVERRIDES.get((workflow, target, key), spec["label"]),
            "nullable": bool(nullable)}
    if spec.get("help"):
        view["help"] = spec["help"]
    if spec.get("unit"):
        view["unit"] = spec["unit"]
    if spec.get("placeholder"):
        view["placeholder"] = spec["placeholder"]

    if kind in ("list", "one"):
        selected = [v for v in (value or []) if isinstance(v, str)]
        view["choices"] = _choice_options(workflow, key, choices, selected)
        if kind == "one":
            chosen = selected[0] if selected else (choices[0] if choices else None)
            if chosen is not None:
                view["value"] = chosen
    elif kind == "choice":
        view["choices"] = _choice_options(workflow, key, choices, [value])
        if value is not None:
            view["value"] = str(value)
    elif kind == "bool":
        view["value"] = bool(value)
    elif value is not None:
        view["value"] = value if kind in ("int", "float") else str(value)

    if kind in ("int", "float"):
        if field_kind == "int":
            view["step"] = 1
        else:
            view["step"] = 0.1
    text = default_text(default, spec.get("unit"))
    if text:
        view["default_text"] = text
    view["is_default"] = value == default

    for bound, limit in (("min", minimum), ("max", maximum)):
        if _finite(limit):
            view[bound] = limit
    return view


def form_view(workflow, settings_payload, defaults_payload, target=None,
              class_choices=()):
    """One complete form: three decisions, then a collapsed Advanced block."""
    if workflow not in WORKFLOWS:
        raise ValueError(f"workflow {workflow!r} is not allowlisted")
    settings_payload = settings_payload or {}
    defaults_payload = defaults_payload or {}
    target = target or ("crop" if workflow == "inference" else None)
    decisions_spec, advanced_spec = _layout(workflow, target)

    field_specs = FIELD_SPECS[workflow]
    from dashboard import settings as settings_mod

    def render(key):
        if key in EXTRA_FIELDS.get(workflow, {}):
            field = None
            default = False
            value = False
        else:
            field = settings_mod.FIELDS[workflow].get(key)
            if field is None:
                raise ValueError(f"{workflow!r} has no setting {key!r}")
            default = defaults_payload.get(key, field.default)
            value = settings_payload.get(key, default)
        spec = field_specs[key]
        if key == "classes":
            choices = list(class_choices)
        elif field is not None and field.choices:
            choices = list(field.choices)
        else:
            choices = []
        return _field(workflow, key, value, default,
                      field.kind if field is not None else "bool",
                      spec, choices, target,
                      minimum=field.minimum if field is not None else None,
                      maximum=field.maximum if field is not None else None,
                      nullable=field.nullable if field is not None else False)

    decisions = [{"legend": entry["legend"], "help": entry["help"],
                  "fields": [render(key) for key in entry["fields"]]}
                 for entry in decisions_spec]
    groups = []
    count = 0
    for entry in advanced_spec:
        fields = [render(key) for key in entry["fields"]]
        count += len(fields)
        groups.append({"legend": entry["legend"], "fields": fields})
    advanced = {"legend": "Advanced settings",
                "summary": f"Advanced settings ({count})",
                "groups": groups}
    view = {"target": target,
            "title": PAGE[workflow]["title"], "job": PAGE[workflow]["job"],
            "decisions": decisions, "advanced": advanced,
            "actions": ACTIONS[workflow]}
    if workflow == "inference":
        model_fields = [render(key) for key in MODEL_FIELDS]
        view["model"] = {"legend": "Model",
                         "summary": f"Model settings ({len(model_fields)})",
                         "groups": [{"legend": "Model",
                                     "fields": model_fields}]}
    return view


# --- what will run ----------------------------------------------------------

FLAG_LABELS = {
    "--dataset": "Dataset", "--frames": "Frames", "--images": "Explicit images",
    "--workers": "Workers", "--size": "Tile size", "--overlap": "Tile overlap",
    "--upscale": "Upscale", "--resample": "Resample",
    "--max-tokens": "Max tokens", "--discriminators": "Discriminator wording",
    "--box-rule": "Box rule", "--expand": "Box expand", "--out": "Output file",
    "--annotations": "Annotations", "--crops-dir": "Crops folder",
    "--vllm-url": "Model server", "--model": "Model", "--classes": "Classes",
    "--output": "Results file", "--limit": "Limit", "--manifest": "Manifest",
    "--prompt-file": "Prompt file", "--lenient": "Prompt",
}

FLAG_UNITS = {"--frames": "frames", "--workers": "parallel requests",
              "--size": "px", "--max-tokens": "tokens"}

CHECK_LABELS = {
    "allowed_roots": "Allowed folders", "classes": "Allowed classes",
    "stages": "Stages", "gates": "Gates", "allowed_gpus": "Usable GPUs",
    "forbidden_gpus": "Forbidden GPUs", "maxlen_frame": "Max frame tokens",
    "maxlen_crop": "Max crop tokens", "vllm_urls": "Model servers",
    "models": "Models", "prompt_modes": "Prompt modes",
    "box_rules": "Box rules", "discriminators": "Wording blocks",
    "resample": "Resample filters",
}


def argv_map(argv):
    """``--flag value...`` -> ``{flag: [values]}`` (values run to the next flag)."""
    out = {}
    current = None
    for token in argv or []:
        text = str(token)
        if text.startswith("--"):
            current = text
            out.setdefault(current, [])
        elif current is not None:
            out[current].append(text)
        # positionals before the first flag (interpreter, script) are ignored
    return out


def _flag_fact(flag, values):
    label = FLAG_LABELS.get(flag, humanise(flag.lstrip("-")))
    if flag == "--lenient":
        return {"k": label, "v": "Lenient"}
    if not values:
        return None
    unit = FLAG_UNITS.get(flag)
    if flag == "--frames" and values[0].isdigit():
        count = int(values[0])
        return {"k": label, "v": "every frame" if count == 0 else f"{count} frames"}
    if flag == "--overlap" and _float(values[0]) is not None:
        return {"k": label, "v": f"{round(_float(values[0]) * 100)}%"}
    if flag == "--expand" and _float(values[0]) is not None:
        value = _float(values[0])
        return {"k": label, "v": "off" if value == 0 else f"{round(value * 100)}% per side"}
    if flag == "--limit" and values[0].isdigit() and int(values[0]) == 0:
        return None  # 0 is "no limit": the argv omits it anyway
    text = ", ".join(values)
    if unit:
        text = f"{text} {unit}"
    return {"k": label, "v": text}


def _float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def check_rows(checks):
    """The allowlist evidence as readable rows; unknown keys are humanised."""
    rows = []
    for key, value in (checks or {}).items():
        if isinstance(value, (list, tuple)):
            text = ", ".join(str(item) for item in value)
        elif isinstance(value, bool):
            text = "yes" if value else "no"
        elif value is None:
            continue
        else:
            text = str(value)
        if not text:
            continue
        rows.append({"k": CHECK_LABELS.get(key, humanise(key)), "v": text})
    return rows


def _preview_headline(workflow, flags):
    if workflow == "annotation":
        dataset = (flags.get("--dataset") or ["the dataset"])[0]
        if flags.get("--images"):
            return f"Annotate the listed images of {dataset} with the vision model."
        frames = (flags.get("--frames") or [None])[0]
        if frames == "0":
            return f"Annotate every frame of {dataset} with the vision model."
        if frames:
            return f"Annotate {frames} frames of {dataset} with the vision model."
        return f"Annotate {dataset} with the vision model."
    if workflow == "crop-verification":
        classes = flags.get("--classes")
        who = ", ".join(classes) if classes else "the selected classes"
        return f"Verify {who} crops against the model."
    return "Review the request."


# Order in which the flags are read back, so the summary reads like a sentence.
FACT_ORDER = {
    "annotation": ("--dataset", "--frames", "--images", "--workers", "--size",
                   "--overlap", "--upscale", "--resample", "--max-tokens",
                   "--discriminators", "--box-rule", "--expand", "--out"),
    "crop-verification": ("--annotations", "--crops-dir", "--classes",
                          "--lenient", "--prompt-file", "--manifest", "--limit",
                          "--model", "--vllm-url", "--output"),
}


def preview_summary(workflow, payload):
    """The plain-word "what will run" view of a preview payload."""
    payload = payload or {}
    argv = [str(token) for token in payload.get("argv") or []]
    flags = argv_map(argv)
    facts = []
    if workflow == "crop-verification" and "--lenient" not in flags \
            and "--prompt-file" not in flags:
        facts.append({"k": "Prompt", "v": "Strict"})
    for flag in FACT_ORDER.get(workflow, ()):
        if flag not in flags:
            continue
        fact = _flag_fact(flag, flags.get(flag) or [])
        if fact:
            facts.append(fact)
    view = {"headline": _preview_headline(workflow, flags), "facts": facts}
    details = {}
    if argv:
        details["argv"] = " ".join(argv)
    checks = check_rows(payload.get("checks"))
    if checks:
        details["checks"] = checks
    digest = payload.get("preview_sha256")
    if isinstance(digest, str) and re.fullmatch(r"[0-9a-fA-F]{64}", digest):
        details["fingerprint"] = {"short": digest[:12], "full": digest}
    if details:
        view["details"] = details
    return view


# --- results ----------------------------------------------------------------


OUTCOME_WORDS = {"ok": "Succeeded", "failed": "Failed", "error": "Failed",
                 "refused": "Refused", "displayed": "Shown"}


def _outcome(result):
    if not isinstance(result, str) or not result.strip():
        return None
    return OUTCOME_WORDS.get(result.strip().lower(), humanise(result))


def _fingerprint(value):
    """A SHA-256 as a short label plus the full value, or None."""
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", value):
        return None
    return {"short": value[:12], "full": value}


def _provenance(stdout):
    """The hashes propose.py prints, read from the real stdout text."""
    out = {}
    for name, key in (("prompt_sha256", "Prompt fingerprint"),
                      ("discriminators_sha256", "Wording fingerprint")):
        match = re.search(name + r"=([0-9a-fA-F]{64})", stdout or "")
        if match:
            out[key] = match.group(1)
    return out


def _crop_rows(rows):
    table = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        cells = []
        verdict = _enum(row.get("verdict"))
        if verdict:
            cells.append({"k": "Verdict", "v": humanise(verdict)})
        predicted = _enum(row.get("predicted_class"))
        if predicted:
            cells.append({"k": "Predicted", "v": predicted})
        confidence = row.get("confidence")
        if _finite(confidence):
            cells.append({"k": "Confidence", "v": f"{float(confidence):.2f}"})
        baseline = _enum(row.get("baseline_status"))
        if baseline:
            cells.append({"k": "Baseline", "v": humanise(baseline)})
        crop = _enum(row.get("crop_key"))
        if crop:
            cells.insert(0, {"k": "Crop", "v": crop})
        if cells:
            table.append({"cells": cells})
    return table


def _agreement(summary):
    """Agreement as a percentage, with the count it was computed over."""
    rows = summary.get("rows") if isinstance(summary, dict) else None
    scored = [row for row in rows or [] if isinstance(row, dict)
              and row.get("verdict") not in (None, "parse_error")]
    rate = summary.get("agreement_rate") if isinstance(summary, dict) else None
    if not scored or not _finite(rate):
        return None
    correct = sum(1 for row in scored if row.get("verdict") == row.get("baseline_status"))
    return {"value": f"{float(rate) * 100:.1f}%",
            "detail": (f"{correct} of {len(scored)} scored crops match the "
                       "baseline label")}


def result_view(workflow, record):
    """A workflow execute record as the result panel: summary, never placeholders."""
    record = record or {}
    result = record.get("result")
    word = _outcome(result)
    state = {"ok": "ok", "failed": "failed", "refused": "refused",
             "error": "error"}.get((result or "").lower(), "recorded")
    view = {"state": state,
            "headline": {"ok": "The run finished.", "failed": "The run failed.",
                         "refused": "The run was refused.",
                         "error": "The run could not start.",
                         "recorded": "The run was recorded."}[state]}
    facts = []
    if word:
        facts.append({"k": "Outcome", "v": word})
    code = record.get("returncode")
    if isinstance(code, int) and not isinstance(code, bool):
        facts.append({"k": "Exit code", "v": str(code)})
    stderr = (record.get("stderr") or "").strip()
    if stderr:
        facts.append({"k": "Error output", "v": stderr[-400:]})
    reason = _enum(record.get("reason"))
    if reason:
        facts.append({"k": "Reason", "v": reason})
    stdout = record.get("stdout") or ""

    view["facts"] = facts
    if workflow == "crop-verification":
        summary = record.get("summary") if isinstance(record.get("summary"), dict) else {}
        agreement = _agreement(summary)
        if agreement:
            view["agreement"] = agreement
        else:
            view["empty"] = {
                "title": "No agreement was measured",
                "what": ("Agreement compares each crop verdict with its baseline "
                         "label."),
                "why": ("The run returned no scored crops." if not summary.get("rows")
                        else "Every returned crop was unscored (parse errors)."),
            }
        rows = _crop_rows(summary.get("rows"))
        if rows:
            view["rows"] = rows
        fingerprint = _fingerprint(summary.get("prompt_sha256"))
        if fingerprint:
            view["prompt"] = fingerprint
        source = _enum(summary.get("source"))
        if source:
            view["output"] = {"path": source}
    elif workflow == "annotation":
        provenance = _provenance(stdout)
        if provenance:
            view["fingerprints"] = [
                {"k": key, "sha": _fingerprint(value)}
                for key, value in provenance.items()]
        view["note"] = ("The run endpoint returns no proposal rows - read the "
                        "output file for them. None are invented here.")
    else:
        view["note"] = "The request was sent once; nothing is retried."
    return view


# --- inference --------------------------------------------------------------


def inference_summary(target, options, prompt, digest, image_path, mounts=(),
                      image_exists=None):
    """What the request will send, in plain words, before the user confirms."""
    options = options or {}
    facts = []
    image = _enum(options.get("image"))
    if image:
        facts.append({"k": "Image", "v": image})
    classes = options.get("classes") or []
    if classes:
        facts.append({"k": "Classes", "v": ", ".join(classes)})
    model = _enum(options.get("model"))
    if model:
        facts.append({"k": "Model", "v": model})
    if target == "crop":
        mode = _enum(options.get("prompt_mode"))
        if mode:
            facts.append({"k": "Prompt mode", "v": choice_label("inference", "prompt_mode", mode)})
        score = options.get("score")
        if _finite(score):
            facts.append({"k": "Detector score floor", "v": f"{float(score):.2f}"})
    else:
        rule = _enum(options.get("box_rule"))
        if rule:
            facts.append({"k": "Box rule", "v": choice_label("inference", "box_rule", rule)})
        wording = _enum(options.get("discriminators"))
        if wording:
            facts.append({"k": "Discriminator wording",
                          "v": choice_label("inference", "discriminators", wording)})
        facts.append({"k": "Save per-box crops",
                      "v": "Yes" if options.get("save_crops") else "No"})
    tokens = options.get("max_tokens")
    if _finite(tokens):
        facts.append({"k": "Max tokens", "v": f"{int(tokens)} tokens"})
    view = {
        "headline": ("Ask the model to judge this crop." if target == "crop"
                     else "Ask the model to find vehicles in this image."),
        "facts": facts,
        "prompt": {"short": digest[:12], "full": digest, "text": prompt},
    }
    preview = image_preview(image, mounts, exists=image_exists)
    if preview:
        view["image"] = preview
    return view


MOUNT_NOTE = ("Preview unavailable: the dashboard serves images only under "
              "Datasets/ and the gold-set folder.")
MISSING_NOTE = "No file at this path - nothing to preview."


def image_preview(path, mounts=(), exists=None):
    """A servable URL for a repo-relative image, or an honest note.

    ``mounts`` is the list of existing static mounts as
    ``{"url": "/Datasets", "root": "Datasets"}``; only a real mount can serve
    the file, so no URL is ever invented. ``exists`` is the server's file check:
    when it is False the page says so instead of a broken image.
    """
    text = _enum(path)
    if not text:
        return None
    if exists is False:
        return {"note": MISSING_NOTE}
    normalised = text.replace("\\", "/").lstrip("./")
    best = None
    for mount in mounts:
        root = str(mount.get("root") or "").replace("\\", "/").strip("/")
        if not root:
            continue
        if normalised == root or normalised.startswith(root + "/"):
            if best is None or len(root) > len(best["root"]):
                best = mount
    if best is None:
        return {"note": MOUNT_NOTE}
    root = str(best["root"]).replace("\\", "/").strip("/")
    rest = normalised[len(root):].lstrip("/")
    url = str(best["url"]).rstrip("/") + ("/" + rest if rest else "")
    return {"src": url, "alt": f"Input image {normalised}"}


def inference_result_view(target, response):
    """The inference response as display rows: unknown cells are omitted."""
    response = response or {}
    ok = response.get("status") == "ok"
    warning = _enum(response.get("warning"))
    rows = response.get("rows") if isinstance(response.get("rows"), list) else []
    view = {"state": "ok" if ok else "failed",
            "headline": "Inference finished." if ok else "Inference failed."}
    if warning:
        view["reason"] = warning
    facts = []
    if rows and isinstance(rows[0], dict):
        first = rows[0]
        model = _enum(first.get("model"))
        if model:
            facts.append({"k": "Model", "v": model})
        endpoint = _enum(first.get("endpoint"))
        if endpoint:
            facts.append({"k": "Server", "v": endpoint})
        prompt = _fingerprint(first.get("prompt_sha256"))
        if prompt:
            view["prompt"] = prompt
    view["facts"] = facts

    table = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        cells = []
        if target == "crop":
            validity = _enum(row.get("validity"))
            if validity:
                cells.append({"k": "Verdict", "v": humanise(validity),
                              "tone": "ok" if validity == "good" else "error"})
            predicted = _enum(row.get("predicted_class"))
            if predicted:
                cells.append({"k": "Predicted", "v": predicted})
            confidence = row.get("confidence")
            if _finite(confidence):
                cells.append({"k": "Confidence", "v": f"{float(confidence):.2f}"})
            reason = _enum(row.get("reason"))
            if reason:
                cells.append({"k": "Reason", "v": reason})
            status = _enum(row.get("status"))
            if status and status != "measured":
                cells.append({"k": "Status", "v": humanise(status)})
        else:
            box = row.get("bbox_2d")
            if isinstance(box, (list, tuple)) and box:
                cells.append({"k": "Box", "v": "[" + ", ".join(str(v) for v in box) + "]"})
            label = _enum(row.get("label"))
            if label:
                cells.append({"k": "Label", "v": label})
            crop = _enum(row.get("crop_path"))
            if crop:
                cells.append({"k": "Saved crop", "v": crop})
            status = _enum(row.get("status"))
            if status and status != "measured":
                cells.append({"k": "Status", "v": humanise(status)})
        if cells:
            table.append({"cells": cells})
    if table:
        view["rows"] = table
    elif ok:
        view["empty"] = {
            "title": "The model returned no boxes" if target == "full"
            else "The model returned no verdict",
            "what": "Each returned result would be listed here.",
            "why": "The answer contained nothing that could be measured.",
        }
    else:
        view["empty"] = {
            "title": "No measurement was returned",
            "what": "A failed request produces no verdict or boxes.",
            "why": warning or "The model server did not answer.",
        }
    return view


# --- last result and history ------------------------------------------------


def _artifact_links(artifacts):
    links = []
    for artifact in artifacts or []:
        if not isinstance(artifact, dict) or not artifact.get("download"):
            continue
        label = artifact.get("label") or artifact.get("kind") or "File"
        size = artifact.get("size_label")
        links.append({"label": f"{label} ({size})" if size else label,
                      "href": artifact["download"],
                      "kind": artifact.get("kind") or "file"})
    return links


def _event_detail(workflow, events):
    detail = []
    for event in events or []:
        if not isinstance(event, dict):
            continue
        for key, label in (("model", "Model"), ("endpoint", "Server"),
                           ("target", "Target")):
            value = _enum(event.get(key))
            if value:
                detail.append({"k": label, "v": value})
        rows = event.get("rows")
        if _finite(rows):
            detail.append({"k": "Rows", "v": fmt.fmt_count(rows)})
        fingerprint = _fingerprint(event.get("prompt_sha256"))
        if fingerprint:
            detail.append({"k": "Prompt fingerprint", "v": fingerprint["short"]})
        summary = event.get("summary")
        if isinstance(summary, dict):
            agreement = _agreement(summary)
            if agreement:
                detail.append({"k": "Agreement", "v": agreement["value"]})
            if isinstance(summary.get("rows"), list) and summary["rows"]:
                detail.append({"k": "Crops", "v": fmt.fmt_count(len(summary["rows"]))})
            prompt = _fingerprint(summary.get("prompt_sha256"))
            if prompt:
                detail.append({"k": "Prompt fingerprint", "v": prompt["short"]})
        status = _enum(event.get("status"))
        if status:
            detail.append({"k": "Status", "v": humanise(status)})
        reason = _enum(event.get("reason"))
        if reason:
            detail.append({"k": "Reason", "v": reason})
    unique, seen = [], set()
    for row in detail:
        key = (row["k"], row["v"])
        if key not in seen:
            seen.add(key)
            unique.append(row)
    return unique[:10]


def last_result(workflow, entry, artifacts=()):
    """The newest run of this workflow, or the teaching empty state."""
    if not entry:
        host = {"annotation": "#run-form", "crop-verification": "#cv-form-host",
                "inference": "#crop-form-host"}[workflow]
        return {
            "empty": {
                "title": "No result yet",
                "why": "No run of this workflow is recorded in the audit log.",
                "action": {"label": "Run the form above", "href": host},
            }
        }
    row = entry.get("row") or {}
    events = entry.get("events") or []
    view = {"title": f"Last run {row.get('id')}" if row.get("id") else "Last run"}
    if row.get("status_label"):
        view["status"] = {"label": row["status_label"],
                          "tone": row.get("status_tone") or "neutral"}
    facts = []
    for key, label in (("when_label", "When"), ("duration_label", "Duration"),
                       ("action_label", "Action")):
        value = _enum(row.get(key))
        if value:
            facts.append({"k": label, "v": value})
    for number in row.get("numbers") or []:
        label = _enum(number.get("label"))
        value = _enum(number.get("value"))
        if label and value:
            facts.append({"k": humanise(label), "v": value})
    detail = _event_detail(workflow, events)
    if detail:
        view["detail"] = detail
    links = []
    if row.get("id"):
        links.append({"label": "Open run report", "href": f"/runs?run={row['id']}",
                      "kind": "report"})
    artifact_links = _artifact_links(artifacts)
    links += artifact_links
    if links:
        view["links"] = links
    if not artifact_links and row:
        view["links_note"] = "No output file was recorded for this run."
    view["facts"] = facts
    return view


def history_view(workflow, entries, limit=8):
    """Recent runs of one workflow, newest first, as readable rows."""
    rows = []
    for entry in (entries or [])[:limit]:
        row = entry.get("row") or {}
        if not row.get("id"):
            continue
        item = {"id": row["id"], "href": row.get("href") or f"/runs?run={row['id']}"}
        for key in ("when_label", "status_label", "action_label", "duration_label"):
            value = _enum(row.get(key))
            if value:
                item[key] = value
        item["tone"] = row.get("status_tone") or "neutral"
        numbers = [n for n in row.get("numbers") or []
                   if _enum(n.get("label")) and _enum(n.get("value"))]
        if numbers:
            item["numbers"] = [{"k": humanise(n.get("label")),
                                "v": str(n.get("value"))} for n in numbers]
        detail = _event_detail(workflow, entry.get("events"))
        if detail:
            item["detail"] = detail
        rows.append(item)
    view = {"legend": "History", "rows": rows,
            "summary": (f"{fmt.fmt_count(len(rows))} recent "
                        f"{'run' if len(rows) == 1 else 'runs'} of this workflow"
                        if rows else None)}
    if not rows:
        view["empty"] = ("No runs of this workflow are recorded in the audit "
                         "log yet.")
    if view["summary"] is None:
        view.pop("summary")
    return view


# --- the page payload -------------------------------------------------------


def page_view(workflow, settings_payload, defaults_payload, entries=(),
              artifacts=(), target=None, class_choices=()):
    """Everything one workflow page renders on load.

    ``entries`` are the workflow's runs, newest first, as
    ``{"row": run_row, "events": [raw event dicts]}``; ``artifacts`` are the
    artifact specs of the newest run (``dashboard.runs.collect_artifacts``).
    """
    if workflow not in WORKFLOWS:
        raise ValueError(f"workflow {workflow!r} is not allowlisted")
    entries = list(entries)
    if workflow == "inference":
        forms = [form_view(workflow, settings_payload, defaults_payload,
                           target=name, class_choices=class_choices)
                 for name in ("crop", "full")]
        for form, name in zip(forms, ("crop", "full")):
            form["tab"] = "Crop" if name == "crop" else "Full image"
    else:
        forms = [form_view(workflow, settings_payload, defaults_payload,
                           class_choices=class_choices)]
    return {
        "workflow": workflow,
        "title": PAGE[workflow]["title"],
        "job": PAGE[workflow]["job"],
        "forms": forms,
        "last": last_result(workflow, entries[0] if entries else None, artifacts),
        "history": history_view(workflow, entries),
        "empty_note": ("Nothing has run yet - the form is ready, the result "
                       "panel fills after the first run."),
    }
