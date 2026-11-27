"""Allowlisted, dashboard-local settings store (Plan B1).

The only file this module ever writes is dashboard/settings.json. Defaults come
from config.py and the real CLI flags in scripts/verify_crops.py and
scripts/annotation/propose.py; a client may only override allowlisted fields
with allowlisted values.
"""

import copy
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

from dashboard import config

SETTINGS_PATH = config.DASHBOARD_DIR / "settings.json"

ALLOWED_ROOTS = (
    config.REPO / "Datasets",
    config.REPORTS,
    config.REPO / "configs",
    config.DASHBOARD_DIR,
)

# Each tuple below is either a config key or a real CLI flag's documented set.
VLLM_URLS = (config.SERVER_URL + "/v1",)          # verify_crops.py DEFAULT_VLLM_URL
MODELS = ("qwen3-vl-verification",)                # verify_crops.py DEFAULT_MODEL
PROMPT_MODES = ("strict", "lenient", "file")      # --lenient / --prompt-file / default
RESAMPLE = ("NEAREST", "BILINEAR", "BICUBIC", "LANCZOS")  # --resample + Pillow names
BOX_RULES = ("none", "whole")                      # propose.py BOX_RULES
DISCRIMINATORS = ("current", "sharpened")          # configs/discriminators_*.yaml wording
DATASETS = ("telehandler_all_all_20261107_122637",)  # propose.py --dataset default
METRIC_COLUMNS = ("AP_PR_AUC", "AP_delta_vs_baseline")
BASELINE_LABELS = ("current baseline",)


@dataclass(frozen=True)
class Field:
    kind: str
    default: object
    choices: tuple = ()
    minimum: object = None
    maximum: object = None
    nullable: bool = False


FIELDS = {
    "crop-verification": {
        "annotations": Field("path", "reports/annotation/telehandler/annotations.json"),
        "crops_dir": Field("path", "reports/annotation/telehandler/staged"),
        "vllm_url": Field("choice", VLLM_URLS[0], VLLM_URLS),
        "model": Field("choice", MODELS[0], MODELS),
        "classes": Field("list", list(config.CLASSES), config.CLASSES),
        "prompt_mode": Field("choice", "strict", PROMPT_MODES),
        "prompt_file": Field("path", None, nullable=True),
        "manifest": Field("path", None, nullable=True),
        "limit": Field("int", 0, minimum=0, maximum=100000),
        "output": Field("path", "reports/annotation/verification/verifications.json"),
    },
    "annotation": {
        "dataset": Field("choice", DATASETS[0], DATASETS),
        "frames": Field("int", 20, minimum=0, maximum=100000),
        "images": Field("text", ""),
        "workers": Field("int", 10, minimum=1, maximum=64),
        "size": Field("int", 1024, minimum=64, maximum=8192),
        "overlap": Field("float", 0.2, minimum=0.0, maximum=0.9),
        "upscale": Field("int", 2, minimum=1, maximum=4),
        "resample": Field("choice", "NEAREST", RESAMPLE),
        "max_tokens": Field("int", 8192, minimum=1, maximum=100000),
        "discriminators": Field("choice", "sharpened", DISCRIMINATORS),
        "box_rule": Field("choice", "whole", BOX_RULES),
        "expand": Field("float", 0.0, minimum=0.0, maximum=1.0),
        "out": Field("path", "reports/annotation/telehandler/raw_propose_dashboard.jsonl"),
    },
    "classifier": {
        "score_files": Field("list", sorted(config.SCORES_FILES), tuple(sorted(config.SCORES_FILES))),
        "curve_files": Field("list", sorted(config.CURVE_FILES), tuple(sorted(config.CURVE_FILES))),
        "metric_columns": Field("list", list(METRIC_COLUMNS), METRIC_COLUMNS),
        "baseline_label": Field("choice", BASELINE_LABELS[0], BASELINE_LABELS),
    },
    "inference": {
        "image": Field("path", ""),
        "vllm_url": Field("choice", VLLM_URLS[0], VLLM_URLS),
        "model": Field("choice", MODELS[0], MODELS),
        "classes": Field("list", list(config.CLASSES), config.CLASSES),
        "prompt_mode": Field("choice", "strict", PROMPT_MODES),
        "score": Field("float", None, minimum=0.0, maximum=1.0, nullable=True),
        "box_rule": Field("choice", "whole", BOX_RULES),
        "discriminators": Field("choice", "sharpened", DISCRIMINATORS),
        "max_tokens": Field("int", 512, minimum=1, maximum=100000),
    },
}

WORKFLOWS = tuple(FIELDS)


def _workflow_or_raise(workflow):
    if workflow not in FIELDS:
        raise ValueError(f"workflow {workflow!r} is not allowlisted")


def _allowed_path(value):
    if not isinstance(value, str) or not value:
        raise ValueError("path must be a non-empty repo-relative string")
    path = Path(value)
    # On Windows Path("/etc/passwd").is_absolute() is False; reject
    # root-relative POSIX paths too so absolute paths fail on every platform.
    if (path.is_absolute() or value.startswith(("/", "\\"))
            or ".." in path.parts or re.match(r"^[A-Za-z]:", value)):
        raise ValueError(f"path {value!r} is not allowlisted")
    absolute = (config.REPO / path).resolve()
    for root in ALLOWED_ROOTS:
        root = root.resolve()
        if absolute == root or root in absolute.parents:
            return absolute, absolute.relative_to(config.REPO).as_posix()
    raise ValueError(f"path {value!r} escapes the allowlisted roots")


def resolve_path(value):
    """Absolute repo path for an allowlisted relative value (server use only)."""
    absolute, _ = _allowed_path(value)
    return absolute


def _coerce(key, value, field):
    if value is None and field.nullable:
        return None
    if field.kind == "choice":
        if not isinstance(value, str) or value not in field.choices:
            raise ValueError(f"{key} {value!r} is not allowlisted")
        return value
    if field.kind == "list":
        if (not isinstance(value, list)
                or any(not isinstance(v, str) or v not in field.choices for v in value)):
            raise ValueError(f"{key} {value!r} is not allowlisted")
        return list(value)
    if field.kind == "int":
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"{key} {value!r} must be an integer")
        if field.minimum is not None and value < field.minimum:
            raise ValueError(f"{key} {value!r} is below its allowlisted minimum")
        if field.maximum is not None and value > field.maximum:
            raise ValueError(f"{key} {value!r} is above its allowlisted maximum")
        return value
    if field.kind == "float":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{key} {value!r} must be a number")
        number = float(value)
        if field.minimum is not None and number < field.minimum:
            raise ValueError(f"{key} {value!r} is below its allowlisted minimum")
        if field.maximum is not None and number > field.maximum:
            raise ValueError(f"{key} {value!r} is above its allowlisted maximum")
        return number
    if field.kind == "name":
        if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,100}", value):
            raise ValueError(f"{key} {value!r} is not an allowlisted name")
        return value
    if field.kind == "text":
        if (not isinstance(value, str) or len(value) > 2000
                or not re.fullmatch(r"[A-Za-z0-9._, \t-]*", value)):
            raise ValueError(f"{key} must be a short single-line string")
        return value
    if field.kind == "path":
        _, normalised = _allowed_path(value)
        return normalised
    raise ValueError(f"unknown field kind {field.kind!r}")


def defaults(workflow):
    _workflow_or_raise(workflow)
    return {key: copy.deepcopy(field.default)
            for key, field in FIELDS[workflow].items()}


def _read_store():
    if not SETTINGS_PATH.is_file():
        return {}
    try:
        data = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def get_settings(workflow):
    """Read only allowlisted fields; a corrupted stored value never overrides config."""
    _workflow_or_raise(workflow)
    result = defaults(workflow)
    stored = _read_store().get(workflow)
    if isinstance(stored, dict):
        for key, value in stored.items():
            if key not in result:
                continue
            try:
                result[key] = _coerce(key, value, FIELDS[workflow][key])
            except ValueError:
                continue
    return result


def effective(workflow, overrides=None):
    """Validate client overrides over config-derived defaults/saved values."""
    base = get_settings(workflow)
    if overrides is None:
        return base
    if not isinstance(overrides, dict):
        raise ValueError("options must be a dict")
    for key, value in overrides.items():
        if key not in base:
            raise ValueError(f"field {key!r} is not allowlisted for {workflow}")
        base[key] = _coerce(key, value, FIELDS[workflow][key])
    return base


def save_settings(workflow, values):
    merged = effective(workflow, values)
    store = _read_store()
    store[workflow] = merged
    tmp = SETTINGS_PATH.with_name(SETTINGS_PATH.name + ".tmp")
    tmp.write_text(json.dumps(store, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, SETTINGS_PATH)
    return merged
