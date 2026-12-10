"""Server-side workflow registry: allowlisted actions, preview/hash/execute, no SSH.

Control actions are delegated to the untouched dashboard.actions module. Run
actions build argv from allowlisted settings fields and never trust client argv.
"""

import hashlib
import json
import re
import subprocess
import sys

from dashboard import actions, config, settings
from dashboard.events import append_event, now

DISPLAY_ONLY = actions.DISPLAY_ONLY_ACTIONS
CONTROL_ACTIONS = tuple(actions.COMMANDS) + DISPLAY_ONLY
WORKFLOWS = {
    "crop-verification": ("verify_crops",),
    "annotation": ("propose",),
    "controls": CONTROL_ACTIONS,
    "classifier": (),
    "inference": (),
}
RUN_ACTIONS = ("verify_crops", "propose")


def _digest(body):
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode("utf-8")).hexdigest()


def _refuse(events_path, workflow, action, digest, message):
    append_event(events_path, {"action": "workflow_execute", "target": action,
                               "workflow": workflow, "preview_sha256": digest,
                               "result": "refused", "reason": message,
                               "returncode": None, "argv": None,
                               "stdout": "", "stderr": ""})
    raise ValueError(message)


def _check_workflow_action(workflow, action):
    if workflow not in WORKFLOWS:
        raise ValueError(f"workflow {workflow!r} is not allowlisted")
    if action not in WORKFLOWS[workflow]:
        raise ValueError(f"action {action!r} is not allowlisted for {workflow}")


def _verify_crops_argv(options):
    argv = [sys.executable, "scripts/verify_crops.py",
            "--annotations", options["annotations"],
            "--crops-dir", options["crops_dir"],
            "--vllm-url", options["vllm_url"],
            "--model", options["model"],
            "--classes", *options["classes"],
            "--output", options["output"]]
    if options["prompt_mode"] == "lenient":
        argv.append("--lenient")
    elif options["prompt_mode"] == "file":
        argv += ["--prompt-file", options["prompt_file"]]
    if options["manifest"] is not None:
        argv += ["--manifest", options["manifest"]]
    if options["limit"]:
        argv += ["--limit", str(options["limit"])]
    return argv


def _propose_argv(options):
    argv = [sys.executable, "scripts/annotation/propose.py",
            "--dataset", options["dataset"],
            "--frames", str(options["frames"]),
            "--workers", str(options["workers"]),
            "--size", str(options["size"]),
            "--overlap", str(options["overlap"]),
            "--upscale", str(options["upscale"]),
            "--resample", options["resample"],
            "--max-tokens", str(options["max_tokens"]),
            "--discriminators", options["discriminators"],
            "--box-rule", options["box_rule"],
            "--expand", str(options["expand"]),
            "--out", options["out"]]
    if options["images"]:
        argv += ["--images", options["images"]]
    return argv


def resolve(action, options):
    """Rebuild argv from server-side allowlists; never select argv from client data."""
    if action == "verify_crops":
        return _verify_crops_argv(options)
    if action == "propose":
        return _propose_argv(options)
    return list(actions.COMMANDS[action])


def _checks(workflow, options):
    checks = {
        "allowed_roots": [root.relative_to(config.REPO).as_posix()
                          for root in settings.ALLOWED_ROOTS],
        "classes": list(config.CLASSES),
        "stages": list(config.STAGES),
        "gates": list(config.GATES),
        "allowed_gpus": list(config.ALLOWED_GPUS),
        "forbidden_gpus": list(config.FORBIDDEN_GPUS),
        "maxlen_frame": config.MAXLEN_FRAME,
        "maxlen_crop": config.MAXLEN_CROP,
    }
    if workflow == "crop-verification":
        checks.update({"vllm_urls": list(settings.VLLM_URLS),
                       "models": list(settings.MODELS),
                       "prompt_modes": list(settings.PROMPT_MODES)})
    if workflow == "annotation":
        checks.update({"box_rules": list(settings.BOX_RULES),
                       "discriminators": list(settings.DISCRIMINATORS),
                       "resample": list(settings.RESAMPLE)})
    return checks


def preview(workflow, action, options=None, events_path=config.EVENTS_PATH,
            view_builder=None):
    _check_workflow_action(workflow, action)
    if action in actions.COMMANDS or action in DISPLAY_ONLY:
        return actions.preview(action, options=options, events_path=events_path)
    options = settings.effective(workflow, options)
    payload = {
        "action": action, "workflow": workflow, "ts": now(),
        "argv": resolve(action, options), "options": options,
        "checks": _checks(workflow, options), "answer_file": None,
    }
    # A display-only summary is part of the confirmed payload on purpose: it is
    # derived from argv/options, so it can never describe a different command,
    # and the hash that execute re-validates covers it too.
    if view_builder is not None:
        payload["summary"] = view_builder(workflow, payload)
    payload["preview_sha256"] = _digest(payload)
    append_event(events_path, {"action": "preview", "target": action,
                               "workflow": workflow,
                               "preview_sha256": payload["preview_sha256"]})
    return payload


def _summary(options, stdout):
    """Read the allowlisted output path; unmeasured values stay null (§4 honesty)."""
    summary = {"status": "not_measured", "agreement_rate": None,
               "prompt_sha256": None, "rows": [], "source": options["output"]}
    path = settings.resolve_path(options["output"])
    if not path.is_file():
        return summary
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return summary
    if not isinstance(rows, list):
        return summary
    verdicts = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        prediction = row.get("prediction")
        baseline = row.get("baseline")
        verdicts.append({
            "crop_key": row.get("crop_key"),
            "verdict": prediction.get("validity") if isinstance(prediction, dict) else None,
            "predicted_class": prediction.get("predicted_class") if isinstance(prediction, dict) else None,
            "confidence": prediction.get("confidence") if isinstance(prediction, dict) else None,
            "baseline_status": baseline.get("status") if isinstance(baseline, dict) else None,
        })
    scored = [row for row in verdicts
              if row["verdict"] not in (None, "parse_error")]
    correct = sum(1 for row in scored if row["verdict"] == row["baseline_status"])
    match = re.search(r"prompt_sha256:\s*([0-9a-fA-F]{64})", stdout or "")
    summary.update({
        "status": "measured" if scored else "not_measured",
        "agreement_rate": (correct / len(scored)) if scored else None,
        "prompt_sha256": match.group(1) if match else None,
        "rows": verdicts,
    })
    return summary


def execute(workflow, preview_payload, confirm,
            events_path=config.EVENTS_PATH, timeout=300):
    if not isinstance(preview_payload, dict):
        _refuse(events_path, workflow, None, None, "preview_payload must be a dict")
    if confirm is not True:
        _refuse(events_path, workflow, preview_payload.get("action"),
                preview_payload.get("preview_sha256"),
                "execute requires explicit confirm=true")
    action = preview_payload.get("action")
    try:
        _check_workflow_action(workflow, action)
    except ValueError as exc:
        _refuse(events_path, workflow, action,
                preview_payload.get("preview_sha256"), str(exc))
    if action in actions.COMMANDS or action in DISPLAY_ONLY:
        return actions.execute(preview_payload, confirm,
                               events_path=events_path, timeout=timeout)
    digest = preview_payload.get("preview_sha256")
    if not (isinstance(digest, str) and re.fullmatch(r"[0-9a-fA-F]{64}", digest)):
        _refuse(events_path, workflow, action, digest,
                "preview_sha256 must be a 64-character hex string")
    body = {key: value for key, value in preview_payload.items()
            if key != "preview_sha256"}
    if _digest(body) != digest:
        _refuse(events_path, workflow, action, digest,
                "preview hash mismatch - refuse to execute")
    options = settings.effective(workflow, preview_payload.get("options") or {})
    argv = resolve(action, options)
    try:
        result = subprocess.run(argv, capture_output=True, text=True,
                                timeout=timeout, cwd=str(config.REPO))
    except (subprocess.SubprocessError, OSError, UnicodeError) as exc:
        record = {"action": "workflow_execute", "target": action, "workflow": workflow,
                  "preview_sha256": digest, "result": "error",
                  "error": type(exc).__name__, "returncode": None,
                  "argv": list(argv), "stdout": "", "stderr": ""}
        append_event(events_path, record)
        return record
    stdout = getattr(result, "stdout", "") or ""
    stderr = getattr(result, "stderr", "") or ""
    record = {"action": "workflow_execute", "target": action, "workflow": workflow,
              "preview_sha256": digest,
              "result": "ok" if result.returncode == 0 else "failed",
              "returncode": result.returncode, "argv": list(argv),
              "stdout": stdout[-2000:], "stderr": stderr[-2000:]}
    if action == "verify_crops":
        record["summary"] = _summary(options, stdout)
    append_event(events_path, record)
    return record
