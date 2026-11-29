import hashlib
import json
import os
import re
import subprocess

from dashboard import config
from dashboard.events import append_event, now

COMMANDS = {
    "launch_gpu": ["powershell", "-NoProfile", "-File", "scripts/launch_gpu.ps1"],
    "release_gpu": ["powershell", "-NoProfile", "-File", "scripts/release_gpu.ps1", "-StopTasks"],
    "gpu_status": ["powershell", "-NoProfile", "-File", "scripts/gpu_status.ps1"],
    # Read-only telemetry commands for the two named hosts. Host and user are
    # baked server-side; no client value can reach ssh.
    "gpu_status_megabeast": ["powershell", "-NoProfile", "-File",
                             "scripts/gpu_status.ps1", "-SshHost", "192.168.55.23",
                             "-SshUser", "muja"],
    "gpu_status_bigbeast": ["powershell", "-NoProfile", "-File",
                            "scripts/gpu_status.ps1", "-SshHost", "192.168.55.22",
                            "-SshUser", "miraz"],
    "start_annotate": ["powershell", "-NoProfile", "-Command",
                       "Start-ScheduledTask -TaskName annotate_full"],
    "stop_annotate": ["powershell", "-NoProfile", "-Command",
                      "Stop-ScheduledTask -TaskName annotate_full"],
    "cancel": ["powershell", "-NoProfile", "-Command",
               "Stop-ScheduledTask -TaskName annotate_full -ErrorAction SilentlyContinue; "
               "Stop-ScheduledTask -TaskName annotate_verify150 -ErrorAction SilentlyContinue"],
    "resume_last_frame": ["powershell", "-NoProfile", "-Command",
                          "Start-ScheduledTask -TaskName annotate_full"],
}
# open_gate is deliberately NOT in COMMANDS: it has no command, only a path to display.
DISPLAY_ONLY_ACTIONS = ("open_gate",)


def _digest(body):
    """SHA-256 over the canonical JSON form of a preview body."""
    return hashlib.sha256(
        json.dumps(body, sort_keys=True).encode("utf-8")).hexdigest()


def _refuse(events_path, action, digest, message):
    """Audit a rejected execute attempt, then raise a client-safe ValueError."""
    append_event(events_path, {"action": "execute", "target": action,
                               "preview_sha256": digest,
                               "result": "refused", "reason": message,
                               "returncode": None, "argv": None,
                               "stdout": "", "stderr": ""})
    raise ValueError(message)


def preview(action, options=None, events_path=config.EVENTS_PATH, extra_checks=None):
    if options is None:
        options = {}
    elif isinstance(options, (str, os.PathLike)):
        # Backward compatibility: legacy callers pass events_path as the second
        # positional argument. Only path-like values mean the audit path;
        # dict-like mappings must never be misrouted into that slot.
        events_path, options = options, {}
    if action not in COMMANDS and action not in DISPLAY_ONLY_ACTIONS:
        raise ValueError(f"action {action!r} is not allowlisted")
    options = dict(options or {})
    for field, allowed in (("stage", config.STAGES), ("class", config.CLASSES),
                           ("gate", config.GATES)):
        value = options.get(field)
        if value is not None and value not in allowed:
            raise ValueError(f"{field} {value!r} is not allowlisted")
    payload = {
        "action": action, "ts": now(),
        "argv": list(COMMANDS[action]) if action in COMMANDS else None,
        "options": {k: options.get(k) for k in ("stage", "class", "gate")},
        "checks": {"gpus": list(config.ALLOWED_GPUS),
                   "forbidden_gpus": list(config.FORBIDDEN_GPUS),
                   "maxlen_frame": config.MAXLEN_FRAME,
                   "maxlen_crop": config.MAXLEN_CROP,
                   "port": config.SERVER_PORT},
        "answer_file": None,
    }
    payload["checks"].update(extra_checks or {})
    if action == "open_gate":
        cls, gate = options.get("class"), options.get("gate")
        if not cls or not gate:
            raise ValueError("open_gate requires class and gate")
        answer = (config.REPORTS / config.EXPERIMENT / cls / "gates" / gate / "answers.txt")
        root = (config.REPORTS / config.EXPERIMENT).resolve()
        if root not in answer.resolve().parents:
            raise ValueError("gate answer path escapes reports root")
        # as_posix(): the API path is platform-neutral (and tests assert '/').
        payload["answer_file"] = answer.relative_to(config.REPO).as_posix()
        payload["answer_file_exists"] = answer.is_file()
        payload["checks"].update({"display_only": True,
                                  "never_writes_answer": True,
                                  "never_advances_gate": True})
    payload["preview_sha256"] = _digest(payload)
    append_event(events_path, {"action": "preview", "target": action,
                               "preview_sha256": payload["preview_sha256"]})
    return payload


def execute(preview_payload, confirm, events_path=config.EVENTS_PATH, timeout=300):
    # Validate the client payload so malformed input yields 400, never 500.
    if not isinstance(preview_payload, dict):
        _refuse(events_path, None, None, "preview_payload must be a dict")
    if confirm is not True:
        _refuse(events_path, preview_payload.get("action"),
                preview_payload.get("preview_sha256"),
                "execute requires explicit confirm=true")
    action = preview_payload.get("action")
    if not isinstance(action, str) or (action not in COMMANDS
                                       and action not in DISPLAY_ONLY_ACTIONS):
        _refuse(events_path, action, preview_payload.get("preview_sha256"),
                f"action {action!r} is not allowlisted")
    digest = preview_payload.get("preview_sha256")
    if not (isinstance(digest, str) and re.fullmatch(r"[0-9a-fA-F]{64}", digest)):
        _refuse(events_path, action, digest,
                "preview_sha256 must be a 64-character hex string")
    body = {k: v for k, v in preview_payload.items() if k != "preview_sha256"}
    if _digest(body) != digest:
        _refuse(events_path, action, digest, "preview hash mismatch - refuse to execute")

    # The command always comes from the server-side allowlist, never from the
    # client payload. The hash check above is only defense-in-depth: it is
    # unkeyed and can be recomputed by a caller, so it must not select argv.
    if action in DISPLAY_ONLY_ACTIONS:
        record = {"action": "execute", "target": action,
                  "preview_sha256": digest, "result": "displayed",
                  "returncode": None, "argv": None,
                  "answer_file": preview_payload.get("answer_file"),
                  "stdout": "", "stderr": ""}
        append_event(events_path, record)
        return record
    argv = COMMANDS[action]
    try:
        result = subprocess.run(argv, capture_output=True, text=True,
                                timeout=timeout, cwd=str(config.REPO))
    except (subprocess.SubprocessError, OSError, UnicodeError) as exc:
        record = {"action": "execute", "target": action,
                  "preview_sha256": digest, "result": "error",
                  "error": type(exc).__name__, "returncode": None,
                  "argv": list(argv), "stdout": "", "stderr": ""}
        append_event(events_path, record)
        return record

    stdout = getattr(result, "stdout", "") or ""
    stderr = getattr(result, "stderr", "") or ""
    record = {"action": "execute", "target": action,
              "preview_sha256": digest,
              "result": "ok" if result.returncode == 0 else "failed",
              "returncode": result.returncode,
              "argv": list(argv),
              "stdout": stdout[-2000:], "stderr": stderr[-2000:]}
    append_event(events_path, record)
    return record
