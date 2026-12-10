"""The Overview arrival view: the four questions, formatted once on the server.

Overview is the reference page of the operator console. It answers, in order:

1. *Is anything on fire?*  -> ``attention``: always a state, never a blank.
2. *What is running?*       -> ``job``: one block, known values only.
3. *What did the last runs do?* -> ``runs``: at most three executed actions.
4. *Which GPU can I take?*  -> the global GPU strip (slice 1); the page never
   duplicates the widget or its data.

This module is pure formatting over the existing snapshots (``state.active_job``,
``operators.attention_line``, ``operators.recent_runs``): no I/O. Values that are
unknown are **omitted**, never rendered as ``null`` / ``NaN`` / ``not_measured``.
The renderer only prints what it receives, so it cannot reintroduce a fallback.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone

from dashboard import format as fmt

ALL_CLEAR = "All clear"
ALL_CLEAR_DETAIL = ("No stalled job, stale GPU telemetry or occupied GPU selection.")

RUN_LABELS = {
    "start_annotate": "Started annotation",
    "stop_annotate": "Stopped annotation",
    "cancel": "Cancelled job",
    "resume_last_frame": "Resumed last frame",
    "launch_gpu": "Launched GPU",
    "release_gpu": "Released GPU",
}

# result -> (badge, tone). An unknown result is still shown, as a neutral
# "Recorded" badge: the page never invents success or failure.
OUTCOMES = {
    "ok": ("Succeeded", "ok"),
    "failed": ("Failed", "error"),
    "error": ("Failed", "error"),
    "refused": ("Refused", "warning"),
    "displayed": ("Shown", "neutral"),
}
UNKNOWN_OUTCOME = ("Recorded", "neutral")


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _finite(value) -> bool:
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value))


def percent(done, planned):
    """Whole percent, clamped, or None when either side is unknown."""
    if not _finite(done) or not _finite(planned) or planned <= 0 or done < 0:
        return None
    return max(0, min(100, round(100 * done / planned)))


def run_label(action):
    """A run action in plain words; an unknown action is humanised, never raw."""
    if not isinstance(action, str) or not action.strip():
        return None
    if action in RUN_LABELS:
        return RUN_LABELS[action]
    words = action.replace("_", " ").strip()
    return words[:1].upper() + words[1:]


def run_outcome(result):
    """``{label, tone}`` for a run result, or None when none was recorded."""
    if not isinstance(result, str) or not result.strip():
        return None
    label, tone = OUTCOMES.get(result.strip().lower(), UNKNOWN_OUTCOME)
    return {"label": label, "tone": tone}


def attention_view(attention):
    """Question 1: always a state. Warning items keep the server's one action."""
    if attention:
        href = attention.get("action") or "/"
        if str(href).startswith("#"):
            # A dead in-page anchor is worse than a generic destination: the
            # widget it named lives on Compute now.
            href = "/compute"
        return {
            "tone": "warning",
            "text": attention.get("text") or "Something needs attention.",
            "action": {"label": attention.get("label") or "Open",
                       "href": href},
        }
    return {"tone": "ok", "text": ALL_CLEAR, "detail": ALL_CLEAR_DETAIL}


def _stat(key, value, tone=None):
    if value is None:
        return None
    row = {"key": key, "value": value}
    if tone:
        row["tone"] = tone
    return row


def job_view(job, now_ts=None):
    """Question 2: one job block; every unknown stat is simply absent."""
    job = job or {}
    if job.get("state") != "running":
        return {"state": "idle", "stalled": False,
                "headline": job.get("text") or "Idle \u2014 no job running",
                "stats": []}

    stats = job.get("stats") or {}
    done, planned = stats.get("frames_done"), stats.get("frames_planned")
    progress = None
    if _finite(done):
        label = (f"{fmt.fmt_count(done)} / {fmt.fmt_count(planned)} frames"
                 if _finite(planned) else f"{fmt.fmt_count(done)} frames done")
        progress = {"done": int(done), "label": label}
        if _finite(planned):
            progress["planned"] = int(planned)
        pct = percent(done, planned)
        if pct is not None:
            progress["pct"] = pct

    errors = stats.get("errors")
    rows = [row for row in (
        _stat("ETA", fmt.fmt_eta(stats.get("eta_s"))),
        _stat("Throughput", fmt.fmt_tokens_per_s(stats.get("tokens_per_s"))),
        _stat("Errors", fmt.fmt_count(errors),
              "warning" if _finite(errors) and errors > 0 else "ok"),
        _stat("Updated", fmt.fmt_age(stats.get("last_update"), now_ts)),
    ) if row]

    stalled = bool(job.get("stalled"))
    view = {"state": "running", "stalled": stalled,
            "headline": "Annotation is stalled" if stalled else "Annotating frames",
            "stats": rows}
    if progress:
        view["progress"] = progress
    return view


def runs_view(runs, now_ts=None):
    """Question 3: newest first, at most three, labels and outcomes in words."""
    rows = []
    for run in reversed(list(runs or [])):
        if not isinstance(run, dict):
            continue
        label = run_label(run.get("action"))
        if not label:
            continue
        row = {"label": label, "href": run.get("href") or "/controls"}
        when = fmt.fmt_age(run.get("ts"), now_ts)
        if when:
            row["when"] = when
        outcome = run_outcome(run.get("result"))
        if outcome:
            row["outcome"] = outcome
        rows.append(row)
    return rows[:3]


def overview_payload(job, attention, runs, now_ts=None):
    """Everything the Overview page renders, in arrival order."""
    now_ts = now_ts or now()
    return {"attention": attention_view(attention),
            "job": job_view(job, now_ts),
            "runs": runs_view(runs, now_ts)}
