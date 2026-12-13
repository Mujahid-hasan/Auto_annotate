"""Formatted view for the Controls page.

Split out of dashboard/results.py in slice S0: grouped named actions
with their consequences, the danger zone, the option lists only the gate
action needs, the preview/result panels and the summarized history.
"""

from datetime import datetime, timezone

from dashboard import format as fmt
from dashboard.results_shared import formatted, number


# --- Controls ----------------------------------------------------------------

ACTION_META = {
    "launch_gpu": {
        "name": "Launch GPU",
        "group": "gpu",
        "consequence": ("Starts the GPU launch script. It can take a card other "
                        "work needs; the occupancy guard refuses while a "
                        "classifier run or the runner lock is active."),
    },
    "release_gpu": {
        "name": "Release GPU",
        "group": "gpu",
        "danger": True,
        "consequence": ("Stops the GPU tasks and releases the card. Anything "
                        "running on it stops."),
    },
    "gpu_status": {
        "name": "Refresh GPU status",
        "group": "gpu",
        "read_only": True,
        "consequence": "Reads the GPU state once (read-only) and updates the status strip.",
    },
    "gpu_status_megabeast": {
        "name": "Sample megabeast GPU",
        "group": "gpu",
        "read_only": True,
        "consequence": "Runs one read-only GPU probe on megabeast over SSH.",
    },
    "gpu_status_bigbeast": {
        "name": "Sample bigbeast GPU",
        "group": "gpu",
        "read_only": True,
        "consequence": "Runs one read-only GPU probe on bigbeast over SSH.",
    },
    "start_annotate": {
        "name": "Start annotation",
        "group": "annotation",
        "consequence": "Starts the scheduled annotation task on the GPU box.",
    },
    "stop_annotate": {
        "name": "Stop annotation",
        "group": "annotation",
        "danger": True,
        "consequence": ("Stops the scheduled annotation task. The frame being "
                        "worked on may finish first."),
    },
    "cancel": {
        "name": "Cancel",
        "group": "annotation",
        "danger": True,
        "consequence": ("Stops both annotation tasks (annotation and verification) "
                        "if they are running."),
    },
    "resume_last_frame": {
        "name": "Resume last frame",
        "group": "annotation",
        "consequence": ("Starts the annotation task again from the progress file "
                        "it reads at startup."),
    },
    "open_gate": {
        "name": "Open gate",
        "group": "gate",
        "read_only": True,
        "display_only": True,
        "consequence": ("Shows the answer file for the chosen class and gate. "
                        "It never writes the answer or advances the gate."),
    },
}

GROUP_META = (
    ("annotation", "Annotation", "The scheduled annotation workflow."),
    ("gpu", "GPU", "The GPU box and its cards."),
    ("gate", "Gate", "Human-in-the-loop gate answers (display only)."),
)


def action_meta(action):
    """Known metadata for one allowlisted action, or an honest fallback."""
    meta = ACTION_META.get(action)
    if meta:
        return dict(meta)
    words = str(action or "action").replace("_", " ")
    return {"name": words[:1].upper() + words[1:],
            "group": "other",
            "consequence": "No description was recorded for this action."}


def action_view(action, classes=(), gates=()):
    """One action: its name, consequence, danger flag and the fields it needs."""
    meta = action_meta(action)
    needs = []
    if action == "open_gate":
        needs.append({"field": "class", "label": "Class",
                      "options": list(classes)})
        needs.append({"field": "gate", "label": "Gate",
                      "options": list(gates)})
    return {
        "id": action,
        "name": meta["name"],
        "consequence": meta["consequence"],
        "danger": bool(meta.get("danger")),
        "read_only": bool(meta.get("read_only")),
        "display_only": bool(meta.get("display_only")),
        "needs": needs,
    }


def action_groups(commands, display_only, classes=(), gates=()):
    """Every allowlisted action exactly once: safe groups first, danger last."""
    actions = list(commands) + [a for a in display_only if a not in commands]
    views = [action_view(action, classes, gates) for action in actions]
    groups = []
    for group_id, name, intro in GROUP_META:
        members = [view for view in views
                   if action_meta(view["id"]).get("group") == group_id
                   and not view["danger"]]
        if members:
            groups.append({"id": group_id, "name": name, "intro": intro,
                           "danger": False, "actions": members})
    danger = [view for view in views if view["danger"]]
    if danger:
        groups.append({
            "id": "danger", "name": "Danger zone", "danger": True,
            "intro": ("These stop or release something. Each one needs a "
                      "preview and an explicit confirm."),
            "actions": danger,
        })
    other = [view for view in views
             if action_meta(view["id"]).get("group") == "other"]
    if other:
        groups.append({"id": "other", "name": "Other", "danger": False,
                       "intro": "Actions the page has no description for.",
                       "actions": other})
    return groups


CHECK_LABELS = {
    "gpus": "GPUs the launcher may use",
    "forbidden_gpus": "GPUs it must never touch",
    "maxlen_frame": "Max frame prompt length",
    "maxlen_crop": "Max crop prompt length",
    "port": "Model server port",
    "display_only": "Display only",
    "never_writes_answer": "Never writes the answer",
    "never_advances_gate": "Never advances the gate",
}


def _check_value(value):
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (list, tuple)):
        return ", ".join(str(item) for item in value) or "none"
    return str(value)


def _bounded_output(text, limit=1200):
    """The tail of a real stdout/stderr, never a fabricated line."""
    if not isinstance(text, str) or not text.strip():
        return None
    text = text.strip()
    return text if len(text) <= limit else "..." + text[-limit:]


@formatted
def control_preview_view(preview):
    """One preview payload as the page shows it: what will run, in words."""
    preview = preview if isinstance(preview, dict) else {}
    action = preview.get("action")
    meta = action_meta(action)
    argv = preview.get("argv") or []
    checks = []
    for key, value in (preview.get("checks") or {}).items():
        if value is None or isinstance(value, dict):
            continue
        checks.append({"key": CHECK_LABELS.get(key, str(key).replace("_", " ").capitalize()),
                       "value": _check_value(value)})
    danger = bool(meta.get("danger"))
    answer = preview.get("answer_file")
    return {
        "headline": f"Will run: {meta['name']}",
        "argv_text": (" ".join(str(token) for token in argv)
                      if argv else "No command runs - the path is only displayed"),
        "sha256": preview.get("preview_sha256"),
        "sha_label": "Preview SHA-256",
        "checks": checks,
        "checks_title": "Exact command and checks",
        "answer_file": ({"label": "Answer file (display only)", "path": answer}
                        if answer else None),
        "confirm_label": (f"Confirm: {meta['name']}" if danger else "Confirm and run"),
        "danger": danger,
        "read_only": bool(meta.get("read_only")),
    }


@formatted
def control_result_view(record):
    """One execute record as the page shows it: a plain outcome line."""
    record = record if isinstance(record, dict) else {}
    result = record.get("result")
    meta = action_meta(record.get("target"))
    if result == "displayed":
        return {"state": "displayed", "word": "Shown", "tone": "neutral",
                "line": (f"{meta['name']}: the answer file path was shown; "
                         "nothing was written.")}
    if result == "ok":
        return {"state": "ok", "word": "Done", "tone": "ok",
                "line": f"{meta['name']} finished.",
                "output": _bounded_output(record.get("stdout"))}
    return {"state": "failed", "word": "Failed", "tone": "error",
            "line": f"{meta['name']} failed.",
            "output": _bounded_output(record.get("stderr")
                                      or record.get("stdout"))}


@formatted
def controls_page(runs_list, now, commands, display_only, classes=(), gates=()):
    """The Controls view: grouped actions, option lists and summarized history."""
    from dashboard.runs import run_row

    now_dt = fmt.parse_ts(now) or datetime.now(timezone.utc)
    history = []
    for run in (runs_list or [])[:6]:
        row = run_row(run, now_dt)
        history.append({
            "id": row["id"], "href": row["href"],
            "action": row["action_label"] or row["workflow_label"],
            "workflow": row["workflow_label"],
            "status": row["status_label"], "tone": row["status_tone"],
            "when": row["when_label"],
        })
    return {
        "state": "ready",
        "title": "Actions",
        "lead": ("Every action is allowlisted on the server. Preview first: the "
                 "server shows exactly what will run and records its SHA-256; "
                 "then confirm."),
        "groups": action_groups(commands, display_only, classes, gates),
        "options_title": "Action settings",
        "preview_label": "Preview",
        "confirm_label": "Confirm and run",
        "run_label": "Run",
        "refresh_label": "Refresh",
        "preview_title": "Preview",
        "checks_title": "Exact command and checks",
        "state_idle": "No action selected",
        "state_preview": "Preview ready - confirm to run",
        "state_running": "Running...",
        "state_read_only": "Read-only - runs once confirmed",
        "history": {
            "title": "Recent history",
            "rows": history,
            "link": {"label": "All runs", "href": "/runs"},
            "note": ("The last executions from the audit log, derived by the "
                     "Runs page; open a run for its report."),
            "empty": {
                "title": "No actions recorded yet",
                "what": ("Every action you run here is recorded in the audit log "
                         "and appears in this list."),
                "why": "No executed action exists in the audit log.",
            },
        },
    }
