import hashlib
import json
import re
import subprocess

from dashboard import config
from dashboard.events import append_event, now

COMMANDS = {
    "launch_gpu": ["powershell", "-NoProfile", "-File", "scripts/launch_gpu.ps1"],
    "release_gpu": ["powershell", "-NoProfile", "-File", "scripts/release_gpu.ps1", "-StopTasks"],
    "gpu_status": ["powershell", "-NoProfile", "-File", "scripts/release_gpu.ps1", "-CheckOnly"],
    "start_annotate": ["powershell", "-NoProfile", "-Command",
                       "Start-ScheduledTask -TaskName annotate_full"],
    "stop_annotate": ["powershell", "-NoProfile", "-Command",
                      "Stop-ScheduledTask -TaskName annotate_full"],
}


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


def preview(action, events_path=config.EVENTS_PATH):
    if action not in COMMANDS:
        raise ValueError(f"action {action!r} is not allowlisted")
    payload = {"action": action, "ts": now(), "argv": COMMANDS[action],
               "checks": {"gpus": list(config.ALLOWED_GPUS),
                          "forbidden_gpus": list(config.FORBIDDEN_GPUS),
                          "maxlen_frame": config.MAXLEN_FRAME,
                          "maxlen_crop": config.MAXLEN_CROP,
                          "port": config.SERVER_PORT}}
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
    if not isinstance(action, str) or action not in COMMANDS:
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
