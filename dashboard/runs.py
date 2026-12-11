"""The Runs page and run report: run history derived from the audit log.

A run is one execution of a workflow - annotation, crop verification,
inference or export - with inputs, artifacts, metrics and an audit trail. The
only durable record of executions is the append-only audit log
(``dashboard/events.jsonl``); this module turns it into runs, deterministically,
and formats everything the two pages print. The renderer maps the payload to
HTML and formats nothing, so it cannot reintroduce a ``null`` fallback.

Derivation rules (each one unit-tested):

* **Which events are runs.** Only executed events: ``execute`` rows whose
  ``target`` is a control action (``start_annotate`` / ``stop_annotate`` /
  ``cancel`` / ``resume_last_frame``), the legacy direct-action shape,
  ``workflow_execute`` rows for ``propose`` / ``verify_crops``, ``infer`` and
  ``export`` rows. Previews, GPU probes, host connect/disconnect and GPU
  selection are not executions of a workflow and never become runs.
* **Pairing.** A start/resume opens an annotation run; the next stop/cancel
  closes it. A new start while one is open closes the previous as stale
  (superseded); a close with no open run stays as its own single-event run.
  Workflow executes, inference and export are single-event runs.
* **Status** is the fixed vocabulary ``running / succeeded / failed /
  cancelled / stale``: a recorded failure wins, then cancel, then a normal
  close is succeeded (finished without a recorded failure - not a quality
  claim), an open run is running only while the job really is, and everything
  with no end or outcome is stale.
* **ID** is ``<prefix>-<start date>-<4 hex>`` from a hash of the workflow, the
  start timestamp and the ordinal among runs with that same start, so it never
  changes when later events arrive and two runs never share one.

Unknown values are omitted, never printed as ``null`` / ``not_measured`` /
``NaN``; a run that is not found or a section with no data says so in plain
words.
"""

from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dashboard import config, format as fmt, settings
from dashboard.state import read_jsonl

# --- vocabulary -------------------------------------------------------------

WORKFLOWS = (
    ("annotation", "Annotation"),
    ("crop-verification", "Crop verification"),
    ("inference", "Inference"),
    ("export", "Export"),
)
WORKFLOW_LABELS = dict(WORKFLOWS)
PREFIXES = {"annotation": "AN", "crop-verification": "CV",
            "inference": "IN", "export": "EX"}

STATUSES = (
    ("running", "Running"),
    ("succeeded", "Succeeded"),
    ("failed", "Failed"),
    ("cancelled", "Cancelled"),
    ("stale", "Stale"),
)
STATUS_LABELS = dict(STATUSES)
STATUS_TONES = {"running": "live", "succeeded": "ok", "failed": "error",
                "cancelled": "warning", "stale": "neutral"}
STATUS_LEGEND = (
    "Running: still open and the job is running · Succeeded: finished with no "
    "recorded failure · Failed: an event recorded an error · Cancelled: closed "
    "by cancel · Stale: no end or outcome recorded")

RANGES = (
    ("24h", "Last 24 hours"),
    ("7d", "Last 7 days"),
    ("30d", "Last 30 days"),
    ("all", "All time"),
)
RANGE_HOURS = {"24h": 24, "7d": 168, "30d": 720, "all": None}
RANGE_SENTENCE = {"24h": "the last 24 hours", "7d": "the last 7 days",
                  "30d": "the last 30 days", "all": "all time"}
DEFAULT_RANGE = "24h"

CONTROL_OPEN = ("start_annotate", "resume_last_frame")
CONTROL_CLOSE = ("stop_annotate", "cancel")
CONTROL_ACTIONS = CONTROL_OPEN + CONTROL_CLOSE
EXECUTED_WORKFLOWS = {"propose": "annotation", "verify_crops": "crop-verification"}

ACTION_LABELS = {
    "start_annotate": "Started annotation",
    "resume_last_frame": "Resumed last frame",
    "stop_annotate": "Stopped annotation",
    "cancel": "Cancelled job",
    "propose": "Proposed boxes",
    "verify_crops": "Verified crops",
    "infer": "Inference",
    "export": "Export",
}

# argv flag -> the label a reader understands (the raw flag stays in the log).
INPUT_LABELS = {
    "-TaskName": "Scheduled task",
    "--dataset": "Dataset", "--frames": "Frames", "--images": "Images",
    "--workers": "Workers", "--size": "Tile size", "--overlap": "Overlap",
    "--upscale": "Upscale", "--resample": "Resample", "--max-tokens": "Max tokens",
    "--discriminators": "Discriminators", "--box-rule": "Box rule",
    "--expand": "Expand", "--out": "Output", "--annotations": "Annotations",
    "--crops-dir": "Crops dir", "--vllm-url": "Server", "--model": "Model",
    "--classes": "Classes", "--output": "Output", "--manifest": "Manifest",
    "--limit": "Limit", "--prompt-file": "Prompt file", "--lenient": "Lenient prompt",
}
MAX_INPUTS = 6
LOG_TAIL = 50
DETAIL_LIMIT = 1500


# --- small helpers ----------------------------------------------------------

def parse_ts(value):
    """ISO timestamp -> aware datetime, or None when it is unusable."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _finite(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value))


def clock_label(moment):
    """``2026-12-10 07:10 UTC`` - one absolute time, no locale guessing."""
    if not isinstance(moment, datetime):
        return None
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def short_clock(moment):
    """``07:10:22`` for log rows and timeline marks."""
    if not isinstance(moment, datetime):
        return None
    return moment.astimezone(timezone.utc).strftime("%H:%M:%S")


def duration_label(seconds):
    """Seconds -> the shortest honest human duration ('4 min 12 s')."""
    if not _finite(seconds) or seconds < 0:
        return None
    seconds = int(round(seconds))
    if seconds < 1:
        return "< 1 s"
    if seconds < 60:
        return f"{seconds} s"
    minutes, secs = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes} min {secs:02d} s" if secs else f"{minutes} min"
    hours, mins = divmod(minutes, 60)
    if hours < 24:
        return f"{hours} h {mins:02d} min" if mins else f"{hours} h"
    days, hrs = divmod(hours, 24)
    return f"{days} d {hrs} h" if hrs else f"{days} d"


MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun",
          "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def date_label(moment):
    """A datetime -> ``27 Nov 2026`` (deterministic, no locale)."""
    if not isinstance(moment, datetime):
        return None
    return f"{moment.day} {MONTHS[moment.month - 1]} {moment.year}"


def recorded_version(run):
    """The first run version the run's events really record, or None.

    Only a ``version`` / ``run_version`` event field or an argv
    ``--version <value>`` counts. A ``schema_version`` is a file format, not a
    run version, and is never printed as one.
    """
    for item in run.get("events") or []:
        raw = item.get("raw") or {}
        for key in ("version", "run_version"):
            value = raw.get(key)
            if (isinstance(value, (str, int, float))
                    and not isinstance(value, bool) and str(value).strip()):
                return str(value).strip()
        argv = item.get("argv") or []
        for index, token in enumerate(argv):
            if token == "--version" and index + 1 < len(argv):
                value = str(argv[index + 1]).strip()
                if value and not value.startswith("--"):
                    return value
    return None


def _moment(value):
    """A datetime or an ISO string -> aware datetime (None when unusable)."""
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return parse_ts(value)


def run_name_for(workflow_label, started=None, last=None, version=None,
                 subject=None):
    """``<Workflow> run · [subject ·] <date> · v<version>`` - deterministic.

    The date is the run's start date (UTC) when recorded, else its last event
    date prefixed with ``last data``. The version is appended only when the
    caller has a version the data really records - never invented.
    """
    parts = [f"{workflow_label} run"]
    if subject:
        parts.append(str(subject))
    moment = _moment(started)
    qualifier = ""
    if moment is None:
        moment = _moment(last)
        qualifier = "last data " if moment is not None else ""
    label = date_label(moment)
    if label:
        parts.append(f"{qualifier}{label}")
    if version not in (None, ""):
        parts.append(f"v{version}")
    return " · ".join(parts)


def run_name(run):
    """The human name of one derived run (the rule above)."""
    return run_name_for(WORKFLOW_LABELS[run["workflow"]],
                        started=run.get("started"), last=run.get("last_event"),
                        version=recorded_version(run))


def count_label(count, noun="run"):
    count = int(count or 0)
    return f"{fmt.fmt_count(count)} {noun}" + ("" if count == 1 else "s")


def _humanize(value):
    words = str(value or "").replace("_", " ").replace("-", " ").strip()
    return words[:1].upper() + words[1:] if words else ""


def _nice_ticks(high, target=4):
    """Round tick values from 0 to at least ``high`` (1/2/2.5/5 x 10^k steps)."""
    high = float(high) if _finite(high) else 0.0
    if high <= 0:
        return [0.0]
    raw = high / target
    magnitude = 10 ** math.floor(math.log10(raw))
    step = next(multiple * magnitude for multiple in (1, 2, 2.5, 5, 10)
                if multiple * magnitude >= raw)
    top = math.ceil(high / step) * step
    ticks, value = [], 0.0
    while value <= top + step / 2:
        ticks.append(round(value, 10))
        value += step
    return ticks


# --- event normalisation ----------------------------------------------------

def outcome_of(item):
    """A run event's recorded outcome: succeeded / failed / None (not recorded)."""
    value = item.get("result") or item.get("status")
    if not isinstance(value, str):
        return None
    value = value.strip().lower()
    if value in ("ok", "displayed", "succeeded", "complete"):
        return "succeeded"
    if value in ("failed", "error", "backend_error", "refused"):
        return "failed"
    return None


def run_items(events):
    """Normalise audit rows into run events (previews kept only for pairing).

    Both recorded shapes are accepted: the action gateway's
    ``{"action": "execute", "target": ...}`` and the legacy direct-action row.
    Rows with no usable timestamp are skipped - they cannot be dated or ordered.
    """
    items = []
    for event in events or []:
        if not isinstance(event, dict):
            continue
        ts = parse_ts(event.get("ts"))
        if ts is None:
            continue
        action = event.get("action")
        target = event.get("target") if isinstance(event.get("target"), str) else None
        workflow = kind = run_action = None
        if action == "preview":
            kind, run_action = "preview", target
        elif action == "execute" and target in CONTROL_ACTIONS:
            workflow, kind, run_action = "annotation", "control", target
        elif action in CONTROL_ACTIONS:
            workflow, kind, run_action = "annotation", "control", action
        elif action == "workflow_execute" and target in EXECUTED_WORKFLOWS:
            workflow, kind, run_action = EXECUTED_WORKFLOWS[target], "workflow", target
        elif action == "infer":
            workflow, kind, run_action = "inference", "infer", "infer"
        elif action == "export":
            workflow, kind, run_action = "export", "export", "export"
        else:
            continue
        if kind == "infer" and target in ("crop", "full"):
            label = "Crop inference" if target == "crop" else "Full-image inference"
        elif kind == "preview":
            label = None
        else:
            label = ACTION_LABELS.get(run_action) or _humanize(run_action)
        items.append({
            "ts": ts, "ts_iso": ts.isoformat(), "workflow": workflow, "kind": kind,
            "action": run_action, "label": label,
            "result": event.get("result"), "status": event.get("status"),
            "reason": event.get("reason"), "sha": event.get("preview_sha256"),
            "argv": event.get("argv") if isinstance(event.get("argv"), list) else None,
            "stdout": event.get("stdout"), "stderr": event.get("stderr"),
            "rows": event.get("rows"), "summary": event.get("summary"),
            "destination": event.get("destination"),
            "source": event.get("source"), "format": event.get("format"),
            "model": event.get("model"), "target": target, "raw": event,
        })
    return items


# --- run identity -----------------------------------------------------------

def make_id(workflow, started, ordinal):
    """``AN-2026-12-10-3f2a``: stable for the same start, unique per ordinal."""
    seed = f"{workflow}|{started.isoformat()}|{int(ordinal)}"
    digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:4]
    return f"{PREFIXES[workflow]}-{started:%Y-%m-%d}-{digest}"


# --- pairing ----------------------------------------------------------------

def _new_run(item, seen):
    key = (item["workflow"], item["ts"].isoformat())
    ordinal = seen.get(key, 0)
    seen[key] = ordinal + 1
    return {
        "id": make_id(item["workflow"], item["ts"], ordinal),
        "workflow": item["workflow"],
        "events": [item],
        "started": item["ts"],
        "previewed": bool(item.get("_previewed")),
    }


def _output_paths(events):
    """Files a run named as its output (export destination, --out/--output)."""
    paths = []
    for item in events:
        if item.get("destination"):
            paths.append(str(item["destination"]))
        argv = item.get("argv") or []
        for index, token in enumerate(argv):
            if token in ("--out", "--output") and index + 1 < len(argv):
                paths.append(str(argv[index + 1]))
    unique, seen = [], set()
    for path in paths:
        if path and path not in seen:
            seen.add(path)
            unique.append(path)
    return unique


def _finish(run, status, ended=None):
    run["status"] = status
    run["status_label"] = STATUS_LABELS[status]
    run["status_tone"] = STATUS_TONES[status]
    run["ended"] = ended
    run["output_paths"] = _output_paths(run["events"])
    run["last_event"] = run["events"][-1]["ts"]
    return run


def derive_runs(items, now_ts=None, job_running=False):
    """Pair normalised events into runs, newest first (rules in the module doc)."""
    now = parse_ts(now_ts) or datetime.now(timezone.utc)
    seen = {}
    runs = []
    pending = None
    previewed = set()

    def close(run, closer=None, superseded=False):
        if closer is not None:
            run["events"].append(closer)
        if superseded:
            status = "stale"
        elif any(outcome_of(event) == "failed" for event in run["events"]):
            status = "failed"
        elif closer is not None and closer["action"] == "cancel":
            status = "cancelled"
        elif closer is not None and outcome_of(closer) in (None, "succeeded"):
            status = "succeeded"
        elif closer is not None:
            status = "failed"
        else:
            # A start timestamped in the future (clock skew) is never claimed
            # as running: the rule needs a real start before now.
            status = ("running" if job_running and run["started"] <= now
                      else "stale")
        ended = None
        if closer is not None:
            ended = closer["ts"]
        elif status == "failed":
            ended = run["events"][-1]["ts"]
        return _finish(run, status, ended)

    for item in items:
        if item["kind"] == "preview":
            if item.get("sha"):
                previewed.add(item["sha"])
            continue
        item["_previewed"] = item.get("sha") in previewed
        if item["kind"] == "control" and item["action"] in CONTROL_OPEN:
            if pending is not None:
                runs.append(close(pending, superseded=True))
                pending = None
            pending = _new_run(item, seen)
            if outcome_of(item) == "failed":
                runs.append(close(pending))
                pending = None
        elif item["kind"] == "control" and item["action"] in CONTROL_CLOSE:
            if pending is not None:
                runs.append(close(pending, closer=item))
                pending = None
            else:
                single = _new_run(item, seen)
                runs.append(_finish(single, outcome_of(item) or "stale",
                                    ended=item["ts"]))
        else:
            single = _new_run(item, seen)
            runs.append(_finish(single, outcome_of(item) or "stale",
                                ended=item["ts"]))
    if pending is not None:
        runs.append(close(pending))
    runs.sort(key=lambda run: (run["started"], run["id"]), reverse=True)
    return runs


def build_runs(events, now_ts=None, job_running=False):
    """Audit rows -> runs (the one entry point the app and exporters use)."""
    return derive_runs(run_items(events), now_ts=now_ts, job_running=job_running)


def find_run(runs, run_id):
    """Case-insensitive ID lookup; the stored ID is never rewritten."""
    wanted = str(run_id or "").strip().lower()
    for run in runs or []:
        if run["id"].lower() == wanted:
            return run
    return None


def audit_events(events_path=None):
    """Every audit row, in file order (the whole history, not a tail)."""
    return read_jsonl(Path(events_path or config.EVENTS_PATH))


def known_ids(events=None):
    """IDs of every run the audit log currently derives - the export allowlist."""
    return {run["id"] for run in build_runs(
        audit_events() if events is None else events)}


# --- per-run facts ----------------------------------------------------------

def run_numbers(run):
    """At most two key numbers the run really recorded (never a placeholder)."""
    numbers = []

    def add(label, value):
        if value is None or len(numbers) >= 2:
            return
        if any(existing["label"] == label for existing in numbers):
            return
        numbers.append({"label": label, "value": value})

    for item in run["events"]:
        summary = item.get("summary") if isinstance(item.get("summary"), dict) else {}
        rate = summary.get("agreement_rate")
        if _finite(rate):
            add("Agreement", f"{rate * 100:.1f}%")
        verdicts = summary.get("rows")
        if isinstance(verdicts, list) and verdicts:
            add("Crops", fmt.fmt_count(len(verdicts)))
        rows = item.get("rows")
        if _finite(rows) and run["workflow"] in ("inference", "export"):
            add("Rows", fmt.fmt_count(rows))
    return numbers


def artifact_specs(run):
    """Every artifact the run can serve: its log, then named output files."""
    specs = [{
        "id": "log", "kind": "log", "label": "Run log",
        "filename": f"{run['id']}.jsonl",
        "download": f"/api/runs/{run['id']}/artifacts/log",
    }]
    for index, path in enumerate(run.get("output_paths") or []):
        specs.append({
            "id": f"output-{index}", "kind": "output",
            "label": Path(path).name, "path": str(path), "filename": Path(path).name,
            "download": f"/api/runs/{run['id']}/artifacts/output-{index}",
        })
    return specs


def log_text(run):
    """The run's audit events as JSONL - the downloadable log artifact."""
    return "".join(json.dumps(item["raw"], sort_keys=True, ensure_ascii=False) + "\n"
                   for item in run["events"])


def allowed_path(value, roots=None):
    """Resolve a run-named path only inside the allowlisted roots, or None."""
    if not isinstance(value, str) or not value.strip():
        return None
    path = Path(value)
    if not path.is_absolute():
        path = config.REPO / path
    try:
        absolute = path.resolve()
    except OSError:
        return None
    for root in tuple(roots or settings.ALLOWED_ROOTS):
        try:
            root = Path(root).resolve()
        except OSError:
            continue
        if absolute == root or root in absolute.parents:
            return absolute
    return None


def artifact_path(run, artifact_id):
    """The output file behind an artifact id, re-derived from the run itself."""
    for index, path in enumerate(run.get("output_paths") or []):
        if artifact_id == f"output-{index}":
            return allowed_path(path)
    return None


def collect_artifacts(run, file_size=None):
    """Artifact specs with sizes: the log always, outputs only when they exist."""
    out = []
    for spec in artifact_specs(run):
        if spec["kind"] == "log":
            spec["size_label"] = fmt.fmt_bytes(len(log_text(run).encode("utf-8")))
            out.append(spec)
            continue
        size = file_size(spec["path"]) if file_size else None
        if not _finite(size) or size < 0:
            continue
        spec["size_label"] = fmt.fmt_bytes(size)
        out.append(spec)
    return out


def artifact_indicator(run, file_size=None):
    """The list column: how many artifacts can be downloaded, and which kinds."""
    present = collect_artifacts(run, file_size)
    if not present:
        return None
    kinds = []
    if any(artifact["kind"] == "log" for artifact in present):
        kinds.append("log")
    if any(artifact["kind"] == "output" for artifact in present):
        kinds.append("output")
    return {"count": len(present),
            "label": count_label(len(present), "file"),
            "kinds": kinds}


# --- the list page ----------------------------------------------------------

def normalize_filters(filters):
    """Validate the URL filters once; unknown values are a 400, never ignored."""
    filters = filters or {}
    range_key = str(filters.get("range") or DEFAULT_RANGE)
    if range_key not in RANGE_HOURS:
        raise ValueError(f"range must be one of {list(RANGE_HOURS)}")
    workflow = str(filters.get("workflow") or "")
    if workflow and workflow not in WORKFLOW_LABELS:
        raise ValueError(f"workflow must be one of {list(WORKFLOW_LABELS)}")
    status = str(filters.get("status") or "")
    if status and status not in STATUS_LABELS:
        raise ValueError(f"status must be one of {list(STATUS_LABELS)}")
    q = str(filters.get("q") or "").strip()[:200]
    return {"range": range_key, "workflow": workflow, "status": status, "q": q}


def _search_text(run):
    return " ".join([run["id"], WORKFLOW_LABELS[run["workflow"]],
                     run["events"][0]["label"] or ""] + list(run["output_paths"]))


def filter_runs(runs, filters, now_ts=None):
    """Apply range, workflow, status and the ID/path search, in that order."""
    now = parse_ts(now_ts) or datetime.now(timezone.utc)
    hours = RANGE_HOURS[filters["range"]]
    floor = None if hours is None else now - timedelta(hours=hours)
    needle = (filters.get("q") or "").lower()
    out = []
    for run in runs:
        if floor is not None and run["started"] < floor:
            continue
        if filters.get("workflow") and run["workflow"] != filters["workflow"]:
            continue
        if filters.get("status") and run["status"] != filters["status"]:
            continue
        if needle and needle not in _search_text(run).lower():
            continue
        out.append(run)
    return out


def _run_duration(run, now):
    if run["ended"] is not None:
        return (run["ended"] - run["started"]).total_seconds()
    if run["status"] == "running":
        return (now - run["started"]).total_seconds()
    return None


def run_row(run, now, filters=None, file_size=None):
    """One list row: id, workflow, started/duration, status, numbers, artifacts."""
    duration = _run_duration(run, now)
    if duration is None:
        duration_text = "No end recorded"
    elif run["status"] == "running":
        duration_text = f"for {duration_label(duration)}"
    else:
        duration_text = duration_label(duration)
    query = {key: value for key, value in (filters or {}).items()
             if value and key != "range"}
    if (filters or {}).get("range") and filters["range"] != DEFAULT_RANGE:
        query["range"] = filters["range"]
    query["run"] = run["id"]
    href = "/runs?" + "&".join(
        f"{key}={quote(value)}" for key, value in query.items())
    return {
        "id": run["id"],
        "name": run_name(run),
        "href": href,
        "workflow": run["workflow"],
        "workflow_label": WORKFLOW_LABELS[run["workflow"]],
        "action_label": run["events"][0]["label"] or "",
        "when_label": fmt.fmt_age(run["started"].isoformat(), now.isoformat()),
        "started_label": clock_label(run["started"]),
        "duration_label": duration_text,
        "status": run["status"],
        "status_label": run["status_label"],
        "status_tone": run["status_tone"],
        "numbers": run_numbers(run),
        "artifacts": artifact_indicator(run, file_size),
    }


def quote(value):
    """Minimal query-string quoting for the links this module builds."""
    from urllib.parse import quote as url_quote
    return url_quote(str(value), safe="")


def filter_options(filters):
    """The filter controls, with the current value marked."""
    return {
        "range": {"value": filters["range"], "options": [
            {"value": key, "label": label, "selected": key == filters["range"]}
            for key, label in RANGES]},
        "workflow": {"value": filters["workflow"], "options": [
            {"value": "", "label": "All workflows", "selected": not filters["workflow"]}]
            + [{"value": key, "label": label, "selected": key == filters["workflow"]}
               for key, label in WORKFLOWS]},
        "status": {"value": filters["status"], "options": [
            {"value": "", "label": "All statuses", "selected": not filters["status"]}]
            + [{"value": key, "label": label, "selected": key == filters["status"]}
               for key, label in STATUSES]},
        "q": filters["q"],
    }


def empty_view(filters, total, in_range):
    """The teaching empty state: what a run is, why it is empty, what fills it."""
    what = ("A run is one execution of a workflow - annotation, crop "
            "verification, inference or export - with its inputs, artifacts "
            "and audit trail.")
    if total == 0:
        return {
            "title": "No runs recorded yet",
            "what": what,
            "why": "The audit log has no executed run events.",
            "actions": [{"label": "Start annotation from Controls",
                         "href": "/controls"},
                        {"label": "Run a workflow", "href": "/annotation"}],
        }
    if in_range == 0:
        return {
            "title": f"No runs in {RANGE_SENTENCE[filters['range']]}",
            "what": what,
            "why": f"{count_label(total)} recorded outside this range.",
            "actions": [{"label": "Show all time", "href": "/runs?range=all"}],
        }
    return {
        "title": "No runs match these filters",
        "what": what,
        "why": f"{count_label(in_range)} in {RANGE_SENTENCE[filters['range']]} "
               "with other filters.",
        "actions": [{"label": "Clear filters",
                     "href": f"/runs?range={filters['range']}"}],
    }


def runs_page(events, filters=None, now_ts=None, job_running=False, file_size=None):
    """Everything the Runs list renders (rows, filters, empty state)."""
    now = parse_ts(now_ts) or datetime.now(timezone.utc)
    filters = normalize_filters(filters)
    all_runs = build_runs(events, now_ts=now.isoformat(), job_running=job_running)
    shown = filter_runs(all_runs, filters, now.isoformat())
    in_range = filter_runs(all_runs, dict(filters, workflow="", status="", q=""),
                           now.isoformat())
    view = {
        "runs": [run_row(run, now, filters, file_size) for run in shown],
        "count": len(shown),
        "count_label": count_label(len(shown)),
        "total": len(all_runs),
        "in_range": len(in_range),
        "range_label": f"Showing {RANGE_SENTENCE[filters['range']]}",
        "filters": filter_options(filters),
        "status_legend": STATUS_LEGEND,
    }
    if not shown:
        view["empty"] = empty_view(filters, len(all_runs), len(in_range))
    return view


# --- the run report ---------------------------------------------------------

def input_rows(run):
    """Inputs as a readable summary - never the raw form or full argv."""
    rows = []

    def add(key, value):
        if value is None or value == "" or len(rows) >= MAX_INPUTS:
            return
        if any(row["key"] == key for row in rows):
            return
        rows.append({"key": key, "value": str(value)})

    for item in run["events"]:
        if item["kind"] == "control":
            argv = item.get("argv") or []
            for index, token in enumerate(argv):
                if token == "-TaskName" and index + 1 < len(argv):
                    add("Scheduled task", argv[index + 1])
        elif item["kind"] == "workflow":
            argv = item.get("argv") or []
            index = 0
            while index < len(argv) and len(rows) < MAX_INPUTS:
                token = argv[index]
                if token.startswith("--") and index + 1 < len(argv) \
                        and not argv[index + 1].startswith("--"):
                    add(INPUT_LABELS.get(token, _humanize(token.lstrip("-"))),
                        argv[index + 1])
                    index += 2
                else:
                    index += 1
        elif item["kind"] == "infer":
            add("Target", "Crop" if item.get("target") == "crop" else "Full image")
            add("Model", item.get("model"))
        elif item["kind"] == "export":
            add("Source", _humanize(item.get("source")))
            add("Format", str(item.get("format") or "").upper())
            if item.get("filter_field"):
                add(_humanize(item.get("filter_field")), item.get("filter_value"))
    return rows


def run_header(run, now):
    """The report header: identity, status, times, duration and how it started."""
    duration = _run_duration(run, now)
    if run["status"] == "running":
        duration_value = (f"for {duration_label(duration)}"
                          if duration is not None else None)
    else:
        duration_value = duration_label(duration) if duration is not None else None
    facts = [
        {"key": "Started", "value": clock_label(run["started"])},
        {"key": "Ended", "value": clock_label(run["ended"]) if run["ended"] else "No end recorded"},
        {"key": "Duration", "value": duration_value},
        {"key": "Last event", "value": fmt.fmt_age(run["last_event"].isoformat(),
                                                   now.isoformat())},
        {"key": "Started by", "value": ("Requested from the dashboard"
                                       if run.get("previewed") else
                                       "Recorded in the audit log")},
    ]
    return {
        "id": run["id"],
        "name": run_name(run),
        "workflow": run["workflow"],
        "workflow_label": WORKFLOW_LABELS[run["workflow"]],
        "action_label": run["events"][0]["label"] or "",
        "status": run["status"], "status_label": run["status_label"],
        "status_tone": run["status_tone"],
        "facts": [fact for fact in facts if fact["value"]],
    }


def _metric(label, key, current, previous, kind, formatter):
    if current is None:
        return None
    row = {"key": key, "label": label, "value": formatter(current)}
    if previous is not None:
        delta = _delta(current, previous, kind)
        if delta:
            row["delta"] = delta
    return row


def _delta(current, previous, kind):
    diff = current - previous
    if kind == "duration":
        text = duration_label(abs(diff)) or ""
        if diff == 0:
            return {"text": "no change", "direction": "same"}
        return {"text": ("+" if diff > 0 else "-") + text,
                "direction": "longer" if diff > 0 else "shorter"}
    if kind == "count":
        if diff == 0:
            return {"text": "no change", "direction": "same"}
        return {"text": f"{'+' if diff > 0 else '-'}{fmt.fmt_count(abs(diff))}",
                "direction": "more" if diff > 0 else "fewer"}
    if kind == "points":
        if diff == 0:
            return {"text": "no change", "direction": "same"}
        return {"text": f"{diff * 100:+.1f} points",
                "direction": "higher" if diff > 0 else "lower"}
    return None


def _raw_rows(run):
    total = 0
    measured = False
    for item in run["events"]:
        if _finite(item.get("rows")):
            total += int(item["rows"])
            measured = True
    return total if measured else None


def _agreement(run):
    for item in run["events"]:
        summary = item.get("summary")
        if isinstance(summary, dict) and _finite(summary.get("agreement_rate")):
            return float(summary["agreement_rate"])
    return None


def metrics_view(run, previous, now):
    """Summary metrics with deltas vs the previous run of the same workflow."""
    duration = _run_duration(run, now)
    prev_duration = None
    if previous is not None and previous["ended"] is not None:
        prev_duration = (previous["ended"] - previous["started"]).total_seconds()
    rows = _raw_rows(run)
    prev_rows = _raw_rows(previous) if previous is not None else None
    agreement = _agreement(run)
    prev_agreement = _agreement(previous) if previous is not None else None
    metrics = [
        _metric("Duration", "duration", duration, prev_duration, "duration",
                duration_label),
        _metric("Audit events", "events", len(run["events"]),
                len(previous["events"]) if previous is not None else None,
                "count", fmt.fmt_count),
        _metric("Rows", "rows", rows, prev_rows, "count", fmt.fmt_count),
        _metric("Agreement", "agreement", agreement, prev_agreement, "points",
                lambda value: f"{value * 100:.1f}%"),
    ]
    view = {"rows": [row for row in metrics if row]}
    if previous is None:
        view["note"] = "No earlier run of this workflow to compare with."
    else:
        view["previous"] = previous["id"]
    return view


def previous_run(runs, run):
    """The run of the same workflow that started right before this one."""
    earlier = [other for other in runs
               if other["workflow"] == run["workflow"]
               and (other["started"], other["id"]) < (run["started"], run["id"])]
    earlier.sort(key=lambda other: (other["started"], other["id"]))
    return earlier[-1] if earlier else None


def _placeholder(chart_id, question, note):
    return {"id": chart_id, "question": question,
            "placeholder": "Not enough data yet", "note": note}


def timeline_chart(run):
    """The run's own events on a time-proportional track (2+ events only)."""
    question = "What happened during this run?"
    events = run["events"]
    if len(events) < 2:
        return _placeholder(question=question, chart_id="timeline",
                            note="One event recorded - a timeline needs at least two.")
    start, end = events[0]["ts"], events[-1]["ts"]
    span = max((end - start).total_seconds(), 1.0)
    marks = []
    for item in events:
        left = (item["ts"] - start).total_seconds() / span * 100
        outcome = outcome_of(item)
        tone = "error" if outcome == "failed" else (
            "warning" if outcome is None else "ok")
        outcome_word = {"succeeded": "Succeeded", "failed": "Failed"}.get(
            outcome, "No outcome recorded")
        marks.append({
            "left_pct": round(left, 1),
            "label": item["label"] or "",
            "time_label": short_clock(item["ts"]),
            "tone": tone,
            "tip": f"{short_clock(item['ts'])} · {item['label']} · {outcome_word}",
        })
    return {
        "id": "timeline", "kind": "timeline", "question": question,
        "caption": f"{count_label(len(events), 'event')} over "
                   f"{duration_label(span)}",
        "start_label": short_clock(start), "end_label": short_clock(end),
        "marks": marks,
    }


def _line_chart(chart_id, question, caption, x_label, x_min, x_max, x_ticks,
                x_formatter, y_label, y_ticks, y_formatter, series):
    return {
        "id": chart_id, "kind": "line", "question": question, "caption": caption,
        "x": {"label": x_label, "min": x_min, "max": x_max,
              "ticks": [{"value": value, "label": x_formatter(value)}
                        for value in x_ticks if x_min <= value <= x_max + 1e-9]},
        "y": {"label": y_label, "min": 0,
              "max": y_ticks[-1] if y_ticks else 0,
              "ticks": [{"value": value, "label": y_formatter(value)}
                        for value in y_ticks]},
        "series": series,
        "legend": [{"label": item["label"], "tone": item["tone"]}
                   for item in series],
    }


def progress_chart(run, progress_rows):
    """Cumulative frames over time from timestamped progress rows, or why not."""
    question = "How far did the run get over time?"
    if not any(item["kind"] == "control" for item in run["events"]):
        # A proposal or verification run does not write the live progress log.
        return None
    end = run["ended"] or run["last_event"]
    samples = []
    for row in progress_rows or []:
        if not isinstance(row, dict):
            continue
        ts = parse_ts(row.get("ts"))
        if ts is None or ts < run["started"] or ts > end:
            continue
        samples.append(ts)
    if len(samples) < 2:
        return _placeholder(
            chart_id="progress", question=question,
            note="The annotation progress log records no per-frame timestamps.")
    samples.sort()
    points = []
    for index, ts in enumerate(samples, start=1):
        minutes = round((ts - samples[0]).total_seconds() / 60, 1)
        points.append({"x": minutes, "y": index,
                       "tip": f"{short_clock(ts)} · {fmt.fmt_count(index)} frames"})
    ticks = _nice_ticks(points[-1]["x"] or 1)
    return _line_chart(
        "progress", question,
        f"Cumulative frames from {len(samples)} timestamped rows",
        "Minutes into the run", 0, max(points[-1]["x"], 1), ticks,
        lambda value: fmt.fmt_count(value), "Frames done",
        _nice_ticks(len(samples)), lambda value: fmt.fmt_count(value),
        [{"label": "Frames done", "tone": "accent", "points": points}])


def latency_chart(run):
    """Latency is not in the run's records: an honest placeholder, never a dial."""
    return _placeholder(
        chart_id="latency", question="Was the run slow?",
        note="The audit log and the progress log record no latency for this run.")


def gpu_memory_chart(run, gpu_samples, now):
    """Peak VRAM per stored sample inside the run window, when two exist."""
    question = "How much GPU memory was in use during this run?"
    end = run["ended"] or now
    points = []
    for sample in gpu_samples or []:
        if not isinstance(sample, dict):
            continue
        ts = parse_ts(sample.get("ts"))
        if ts is None or ts < run["started"] or ts > end:
            continue
        used = [card.get("used_mib", card.get("mib"))
                for card in sample.get("gpus") or [] if isinstance(card, dict)]
        used = [float(value) for value in used if _finite(value)]
        if not used:
            continue
        points.append({"ts": ts, "mib": max(used)})
    if len(points) < 2:
        return _placeholder(
            chart_id="gpu", question=question,
            note=("No GPU samples were stored during this run."
                  if not points else "Only one GPU sample in this run's window."))
    points.sort(key=lambda point: point["ts"])
    first = points[0]["ts"]
    span = max((points[-1]["ts"] - first).total_seconds() / 60, 1.0)
    peak = max(point["mib"] for point in points)
    ticks = _nice_ticks(peak)
    series_points = [{
        "x": round((point["ts"] - first).total_seconds() / 60, 1),
        "y": point["mib"],
        "tip": f"{short_clock(point['ts'])} · {fmt.fmt_bytes(point['mib'] * 1024 * 1024)} used",
    } for point in points]
    chart = _line_chart(
        "gpu", question,
        f"Peak card memory per stored sample · peak {fmt.fmt_bytes(peak * 1024 * 1024)}",
        "Minutes into the run", 0, round(span, 1), _nice_ticks(span),
        lambda value: fmt.fmt_count(value), "GPU memory",
        ticks, lambda value: fmt.fmt_bytes(value * 1024 * 1024),
        [{"label": "Peak card memory", "tone": "violet", "points": series_points}])
    return chart


def charts_view(run, gpu_samples=(), progress_rows=(), now=None):
    """The report's charts: only the ones the data supports, each with a reason."""
    now = now or datetime.now(timezone.utc)
    charts = [timeline_chart(run)]
    for chart in (progress_chart(run, progress_rows), latency_chart(run),
                  gpu_memory_chart(run, gpu_samples, now)):
        if chart:
            charts.append(chart)
    return charts


def level_of(item):
    """Log level from the event's own record: Error, Warning or Info."""
    if item.get("result") == "refused" or item.get("status") == "refused":
        return ("Warning", "warning")
    outcome = outcome_of(item)
    if outcome == "failed":
        return ("Error", "error")
    if outcome is None:
        return ("Warning", "warning")
    return ("Info", "info")


def _summary_line(item):
    parts = []
    outcome = outcome_of(item)
    parts.append({"succeeded": "Succeeded", "failed": "Failed"}.get(
        outcome, "No outcome recorded"))
    if item.get("reason"):
        parts.append(str(item["reason"])[:160])
    if _finite(item.get("rows")):
        parts.append(f"{fmt.fmt_count(item['rows'])} rows")
    if _finite(item.get("raw", {}).get("returncode")):
        parts.append(f"exit code {item['raw']['returncode']}")
    return " · ".join(parts)


def _detail(item):
    text = json.dumps(item["raw"], indent=1, ensure_ascii=False, sort_keys=True)
    if len(text) > DETAIL_LIMIT:
        text = text[:DETAIL_LIMIT] + "\n… (full event in the downloaded log)"
    return text


def log_view(run, tail=LOG_TAIL):
    """The run's events with levels, bounded details and the full-log download."""
    events = run["events"]
    shown = events[-tail:]
    rows = []
    for item in shown:
        word, tone = level_of(item)
        rows.append({
            "ts": short_clock(item["ts"]),
            "level": word, "tone": tone,
            "what": f"{item['label'] or ''} · {_summary_line(item)}",
            "detail": _detail(item),
        })
    return {
        "rows": rows,
        "note": (f"Last {len(shown)} of {count_label(len(events), 'event')}"
                 if len(shown) < len(events) else f"All {count_label(len(events), 'event')}"),
        "download": {"label": "Download run log",
                     "href": f"/api/runs/{run['id']}/artifacts/log",
                     "filename": f"{run['id']}.jsonl"},
    }


def export_view(run):
    """The export options for this run - the server builds them, not the page."""
    return {
        "title": "Export this run",
        "note": ("Writes the run's audit events as JSON under reports/exports/ "
                 "after a preview and a confirm."),
        "options": {"source": "run", "filter_field": "run_id",
                    "filter_value": run["id"], "format": "json"},
        "preview_path": "/api/export/preview",
        "write_path": "/api/export",
    }


def run_report(run, all_runs, now_ts=None, gpu_samples=(), progress_rows=(),
               file_size=None):
    """Everything the run report renders, built once on the server."""
    now = parse_ts(now_ts) or datetime.now(timezone.utc)
    previous = previous_run(all_runs, run)
    return {
        "run": run_header(run, now),
        "inputs": input_rows(run),
        "metrics": metrics_view(run, previous, now),
        "charts": charts_view(run, gpu_samples, progress_rows, now),
        "artifacts": collect_artifacts(run, file_size),
        "log": log_view(run),
        "export": export_view(run),
        "status_legend": STATUS_LEGEND,
    }


# --- export source ----------------------------------------------------------

EXPORT_COLUMNS = ("ts", "workflow", "action", "target", "result", "status", "reason")


def export_rows(run_id, events=None):
    """The run's events as flat export rows (the `run` export source)."""
    runs = build_runs(audit_events() if events is None else events)
    run = find_run(runs, run_id)
    if run is None:
        return []
    return [{
        "ts": item["ts_iso"], "workflow": item["workflow"],
        "action": item["action"], "target": item.get("target"),
        "result": item.get("result"), "status": item.get("status"),
        "reason": item.get("reason"),
    } for item in run["events"]]
