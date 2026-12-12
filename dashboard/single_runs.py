"""Single-image full-pipeline runs: the data layer behind ``/experiment/single``.

``scripts/annotation/run_single.py`` runs one image through the whole stage DAG
and writes ``reports/single/<UTC stamp>/`` with ``stages.json`` (the per-stage
trace), ``overlay.png``, ``panels.png``, ``summary.md`` and the optional
``tiles.jsonl`` / ``verify_boxes.jsonl`` sidecars. This module is the dashboard's
read-only view of those directories plus the one write path: a run started from
the page.

Containment is the same discipline as the experiment API:

* ``run_id`` must match ``RUN_ID_PATTERN`` before any path is built, and the
  resolved directory must stay under ``SINGLE_ROOT``.
* ``artifact_id`` is an allowlisted key into a fixed server-side table - the
  browser never supplies a file name.
* An uploaded image is stored under ``UPLOAD_ROOT`` under a server-generated
  token (UTC stamp + content hash + the extension of the *detected* format);
  the client's file name is display text only. ``upload_path`` re-validates the
  token grammar and the containment before serving it.
* ``arm`` is a file name that must be one of the real arm configs discovered in
  ``ARMS_DIR`` (a JSON object with an ``arm`` string and a ``stages`` list).

The job manager starts ``run_single.py`` with an argument list (never a shell
string) and reads it on a daemon thread, so no HTTP request ever waits for the
minutes-long run. Subprocess output is captured line by line into a bounded
in-memory tail and a log file under ``JOB_LOG_DIR``; the CLI's ``run_single:``
error and ``run_single: hint:`` lines become the job's ``error`` / ``hint``.

Every path root is a module attribute so tests can point the module at a
``tmp_path`` without touching real runs, uploads or jobs.
"""
from __future__ import annotations

import hashlib
import io
import json
import math
import os
import re
import subprocess
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, UnidentifiedImageError

from dashboard import config, format as fmt

# --- Settings (module attributes: tests redirect them) ----------------------

SINGLE_ROOT = config.REPORTS / "single"
# Dashboard-owned: an uploaded image never lands in a user-chosen directory.
UPLOAD_ROOT = config.DASHBOARD_DIR / "uploads" / "single"
# The runner's stdout/stderr log for a job started from the page.
JOB_LOG_DIR = config.DASHBOARD_DIR / "single_jobs"
ARMS_DIR = config.REPO / "configs" / "experiments"
RUNNER = config.SCRIPTS / "annotation" / "run_single.py"

RUN_ID_PATTERN = re.compile(r"^[0-9A-Za-z_\-]+$")
ARM_FILE_PATTERN = re.compile(r"^[A-Za-z0-9_\-]+\.json$")
UPLOAD_TOKEN_PATTERN = re.compile(
    r"^[0-9]{8}T[0-9]{6}Z__[0-9a-f]{12}\.(jpg|png|webp|bmp|tif)$")

# 64 MiB is generous for a frame (a 15k-wide JPEG is a few MB) and still
# bounds what one request can write to disk.
MAX_UPLOAD_BYTES = 64 * 1024**2
# PIL's format name -> the extension stored on disk. Anything else is refused.
ALLOWED_FORMATS = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp",
                   "BMP": ".bmp", "TIFF": ".tif"}

# Rows sent per drill-down table; the page says how many were cut.
ROW_LIMIT = 400
# Job lines kept in memory and shown in the page's log tail.
JOB_LINE_LIMIT = 400
JOB_TAIL = 40

DASH = "—"

# The server-side artifact table: id -> (file name, media type, label). A
# request can only ever name one of these ids.
ARTIFACT_FILES = (
    ("overlay", "overlay.png", "image/png", "Final-box overlay"),
    ("panels", "panels.png", "image/png", "Stage panels"),
    ("summary", "summary.md", "text/markdown; charset=utf-8", "Summary"),
    ("tiles", "tiles.jsonl", "application/x-ndjson", "Tile sidecar"),
    ("verify_boxes", "verify_boxes.jsonl", "application/x-ndjson",
     "Verify sidecar"),
)


# --- Tolerant readers and small formatters ---------------------------------

def _read_json(path):
    """One JSON document, or None when it is missing or unreadable."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None


def _read_text(path, limit=30000):
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return text if len(text) <= limit else text[:limit] + "\n… (truncated)"


def _finite(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _count_text(value):
    number = _finite(value)
    if number is None:
        return DASH if value is None else str(value)
    return fmt.fmt_count(number) or DASH


def _score_text(value):
    number = _finite(value)
    return f"{number:.3f}" if number is not None else DASH


def _box_text(value):
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        return DASH
    try:
        parts = [float(part) for part in value]
    except (TypeError, ValueError):
        return DASH
    if not all(math.isfinite(part) for part in parts):
        return DASH
    return ", ".join(f"{part:.1f}" for part in parts)


def _short(value, limit=200):
    text = " ".join(str(value).split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


def _latency(milliseconds):
    """Stage milliseconds, keeping sub-millisecond stages visible.

    ``fmt.fmt_latency`` is the shared seconds formatter, but it rounds a
    0.14 ms NMS stage to "0 ms"; a stage trace must not claim no time passed.
    """
    number = _finite(milliseconds)
    if number is None:
        return DASH
    if number >= 1000:
        return f"{number / 1000:.1f} s"
    if number >= 1:
        return f"{number:.0f} ms"
    return f"{number:.2f} ms"


def _fraction_text(value):
    """A small fraction exactly as recorded (0.25, not the count's 0.2)."""
    number = _finite(value)
    return f"{number:g}" if number is not None else DASH


def _local_time(value):
    """An ISO timestamp in the browser's server-local time, or the raw text."""
    parsed = fmt.parse_ts(value)
    if parsed is None:
        return str(value) if value else DASH
    return parsed.astimezone().strftime("%Y-%m-%d %H:%M")


def humanise(value):
    words = str(value).replace("_", " ").strip()
    return words[:1].upper() + words[1:] if words else ""


def _stamp(moment=None):
    return (moment or datetime.now(timezone.utc)).astimezone(
        timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _now_iso():
    return datetime.now(timezone.utc).isoformat()


# --- Containment ------------------------------------------------------------

def run_dir(run_id):
    """Resolve an allowlisted run id to its directory, or refuse it.

    ``ValueError`` for a malformed id (the API's 400), ``FileNotFoundError``
    for an id that is not a run directory under the root (the API's 404).
    """
    if not isinstance(run_id, str) or not RUN_ID_PATTERN.fullmatch(run_id):
        raise ValueError(
            f"run_id: expected to match {RUN_ID_PATTERN.pattern!r}, "
            f"got {run_id!r}")
    root = Path(SINGLE_ROOT).resolve()
    path = (root / run_id).resolve()
    try:
        path.relative_to(root)
    except ValueError:
        raise FileNotFoundError(f"unknown run {run_id!r}") from None
    if not path.is_dir():
        raise FileNotFoundError(f"unknown run {run_id!r}")
    return path


def artifact_path(run_id, artifact_id):
    """(path, media type, label) of one allowlisted artifact, or raise."""
    directory = run_dir(run_id)
    for name, filename, media_type, label in ARTIFACT_FILES:
        if name != artifact_id:
            continue
        path = directory / filename
        if not path.is_file():
            raise FileNotFoundError(
                f"run {run_id!r} has no {filename}")
        return path, media_type, label
    raise ValueError(f"artifact {artifact_id!r} is not allowlisted")


# --- Run listing and one run's view -----------------------------------------

def _run_row(directory):
    """One listed run: raw facts plus the display strings the list prints."""
    payload = _read_json(directory / "stages.json")
    row = {"run_id": directory.name, "status": "unreadable",
           "generated_at": None, "image": None, "arm": None,
           "wall_s": None, "boxes": None, "error": None,
           "display": {"when": DASH, "wall": DASH, "boxes": DASH,
                       "arm": DASH, "status": "unreadable"}}
    if not isinstance(payload, dict):
        return row
    image = payload.get("image") if isinstance(payload.get("image"), dict) else {}
    arm = payload.get("arm") if isinstance(payload.get("arm"), dict) else {}
    final = payload.get("final_boxes")
    error = payload.get("error") if isinstance(payload.get("error"), dict) else None
    status = payload.get("status")
    row.update({
        "status": status if isinstance(status, str) else "unknown",
        "generated_at": payload.get("generated_at"),
        "image": image.get("name"),
        "arm": arm.get("arm"),
        "wall_s": payload.get("wall_s"),
        "boxes": len(final) if isinstance(final, list) else None,
        "error": None if error is None else _short(
            error.get("message") or "", 300),
    })
    wall = _finite(payload.get("wall_s"))
    row["display"] = {
        "when": _local_time(payload.get("generated_at")),
        "wall": fmt.fmt_duration(max(wall, 0.0)) if wall is not None else DASH,
        "boxes": (_count_text(row["boxes"]) if row["boxes"] is not None
                  else DASH),
        "arm": str(arm.get("arm") or DASH),
        "status": row["status"],
    }
    return row


def list_runs(root=None):
    """Every run directory under the root, newest first (the id is a stamp)."""
    root = Path(SINGLE_ROOT if root is None else root)
    if not root.is_dir():
        return []
    rows = []
    try:
        children = list(root.iterdir())
    except OSError:
        return []
    for child in children:
        try:
            if not child.is_dir() or not RUN_ID_PATTERN.fullmatch(child.name):
                continue
            if not (child / "stages.json").is_file():
                continue
        except OSError:
            continue
        rows.append(_run_row(child))
    rows.sort(key=lambda row: row["run_id"], reverse=True)
    return rows


def _table(table_id, title, columns, rows, empty=None):
    """One bounded drill-down table; rows are already display strings."""
    rows = [list(row) for row in rows]
    return {
        "id": table_id, "title": title, "columns": list(columns),
        "rows": rows[:ROW_LIMIT],
        "total": len(rows),
        "truncated": len(rows) > ROW_LIMIT,
        "empty": empty if not rows else None,
    }


def _param_rows(params):
    rows = []
    for key, value in (params or {}).items():
        text = value if isinstance(value, str) else json.dumps(
            value, sort_keys=True)
        rows.append([humanise(key), _short(text, 300)])
    return rows


def _stage_detail(entry):
    """One plain sentence per stage, like the CLI's summary table."""
    name = entry.get("stage")
    counts = entry.get("counts") if isinstance(entry.get("counts"), dict) else {}
    error = entry.get("error")
    if isinstance(error, dict):
        return _short(error.get("message") or "the stage failed", 200)
    if name == "tile":
        tile = entry.get("tile") if isinstance(entry.get("tile"), dict) else {}
        return (f"{len(tile.get('windows') or [])} windows · tile "
                f"{_count_text(tile.get('tile_size'))} px · overlap "
                f"{_fraction_text(tile.get('overlap'))}")
    if name == "detect":
        rows = entry.get("detections") or []
        kept = sum(1 for row in rows if isinstance(row, dict) and row.get("kept"))
        return (f"{len(rows)} raw detections · {kept} kept · "
                f"below conf {_count_text(counts.get('below_conf'))}")
    if name == "nms":
        return (f"{len(entry.get('kept') or [])} kept · "
                f"{len(entry.get('suppressed') or [])} suppressed")
    if name == "verify":
        rows = entry.get("boxes") or []
        dropped = sum(1 for row in rows
                      if isinstance(row, dict) and row.get("decision") == "dropped")
        skipped = _finite(counts.get("skipped"))
        tail = f" · {_count_text(skipped)} skipped" if skipped else ""
        return f"{len(rows)} evaluated · {dropped} dropped{tail}"
    if name == "tighten":
        rows = entry.get("boxes") or []
        failed = sum(1 for row in rows
                     if isinstance(row, dict) and row.get("reason") == "tighten_failed")
        return f"{len(rows)} boxes · {failed} failed"
    if name == "find_all":
        return (f"{len(entry.get('candidates') or [])} candidates · "
                f"{_count_text(counts.get('below_min_score'))} below min score · "
                f"{_count_text(counts.get('duplicates'))} duplicates · "
                f"{_count_text(counts.get('added'))} added")
    if name == "track":
        return (f"matched {_count_text(counts.get('matched'))} · propagated "
                f"{_count_text(counts.get('propagated'))} · unanchored "
                f"{_count_text(counts.get('unanchored'))}")
    if name == "fuse":
        return (f"rule dropped {_count_text(counts.get('rule_dropped'))} · "
                f"merged {_count_text(counts.get('merged'))}")
    return " · ".join(f"{humanise(key)} {_count_text(value)}"
                      for key, value in counts.items()) or DASH


def _stage_summary(entry):
    counts = entry.get("counts") if isinstance(entry.get("counts"), dict) else {}
    error = entry.get("error")
    return {
        "stage": entry.get("stage") or "pipeline",
        "service": entry.get("service") or "local",
        "state": "failed" if isinstance(error, dict) else "ok",
        "in": _count_text(counts.get("in")),
        "out": _count_text(counts.get("out")),
        "counts": [{"k": humanise(key), "v": _count_text(value)}
                   for key, value in counts.items() if key not in ("in", "out")],
        "detail": _stage_detail(entry),
        "elapsed": _latency(entry.get("elapsed_ms")),
    }


def _error_view(error):
    if not isinstance(error, dict):
        return None
    view = {"kind": str(error.get("kind") or "error"),
            "stage": error.get("stage"),
            "message": str(error.get("message") or ""),
            "service": error.get("service"),
            "hint": error.get("hint")}
    trace = error.get("traceback")
    if isinstance(trace, str) and trace:
        view["traceback"] = trace[-8000:]
    return view


def _stage_tables(entry):
    """The stage-specific drill-down tables, all cells display strings."""
    name = entry.get("stage")
    tables = []
    if name == "tile":
        tile = entry.get("tile") if isinstance(entry.get("tile"), dict) else {}
        windows = tile.get("windows") if isinstance(tile.get("windows"), list) else []
        tables.append(_table(
            "tile-windows", "Tile windows", ["#", "x", "y", "width", "height"],
            [[str(index + 1)] + [_count_text(value) for value in window[:4]]
             for index, window in enumerate(windows)
             if isinstance(window, (list, tuple)) and len(window) == 4],
            empty="The arm did not tile this image."))
    elif name == "detect":
        rows = [row for row in entry.get("detections") or []
                if isinstance(row, dict)]
        tables.append(_table(
            "detections", "Raw detections per tile",
            ["Tile", "Class", "Score", "Frame box", "Kept"],
            [[_count_text(row.get("tile_index")), str(row.get("class") or DASH),
              _score_text(row.get("score")), _box_text(row.get("frame_box")),
              "kept" if row.get("kept") else "dropped"] for row in rows],
            empty="No raw detections were recorded."))
    elif name == "nms":
        kept = [box for box in entry.get("kept") or [] if isinstance(box, dict)]
        suppressed = [row for row in entry.get("suppressed") or []
                      if isinstance(row, dict)]
        tables.append(_table(
            "nms-kept", "Survivors", ["#", "Class", "Score", "Box"],
            [[str(index + 1), str(box.get("class") or DASH),
              _score_text(box.get("score")), _box_text(box.get("box_xyxy"))]
             for index, box in enumerate(kept)],
            empty="No box survived NMS."))
        tables.append(_table(
            "nms-suppressed", "Suppressed",
            ["Class", "Score", "Box", "Suppressed by", "IoU"],
            [[str(row.get("class") or DASH), _score_text(row.get("score")),
              _box_text(row.get("box")),
              (str((row.get("suppressed_by") or {}).get("class") or DASH)
               + " " + _box_text((row.get("suppressed_by") or {}).get("box_xyxy"))
               if isinstance(row.get("suppressed_by"), dict)
               else "unattributed"),
              _score_text(row.get("iou"))] for row in suppressed],
            empty="Nothing was suppressed."))
    elif name in ("verify", "tighten"):
        rows = [row for row in entry.get("boxes") or [] if isinstance(row, dict)]
        if name == "verify":
            def cells(row):
                box = row.get("input") if isinstance(row.get("input"), dict) else {}
                return [str(box.get("class") or DASH), _score_text(row.get("score")),
                        str(row.get("decision") or DASH),
                        str(row.get("reason") or DASH),
                        _short(row.get("checker_reply") or "", 160)]
            columns = ["Class", "Score", "Decision", "Reason", "Checker reply"]
        else:
            def cells(row):
                out = row.get("output") if isinstance(row.get("output"), dict) else {}
                return [_score_text(row.get("score")), _box_text(out.get("box_xyxy")),
                        str(row.get("decision") or DASH),
                        str(row.get("reason") or DASH),
                        _latency(row.get("elapsed_ms")),
                        _short(row.get("checker_reply") or "", 160)]
            columns = ["Score", "Output box", "Decision", "Reason", "Time",
                       "Checker reply"]
        tables.append(_table(f"{name}-boxes", "Per-box decisions", columns,
                             [cells(row) for row in rows],
                             empty="No box was evaluated."))
    elif name == "find_all":
        candidates = [row for row in entry.get("candidates") or []
                      if isinstance(row, dict)]
        added = [box for box in entry.get("added") or [] if isinstance(box, dict)]
        tables.append(_table(
            "find-all-candidates", "Client candidates",
            ["Concept", "Class", "Score", "Box", "Error"],
            [[str(row.get("concept") or DASH), str(row.get("class") or DASH),
              _score_text(row.get("score")), _box_text(row.get("box")),
              _short(row.get("error") or "", 160)] for row in candidates],
            empty="The client returned no candidates."))
        tables.append(_table(
            "find-all-added", "Boxes added after the filters",
            ["#", "Class", "Score", "Box"],
            [[str(index + 1), str(box.get("class") or DASH),
              _score_text(box.get("score")), _box_text(box.get("box_xyxy"))]
             for index, box in enumerate(added)],
            empty="No box was added."))
    elif name == "track":
        rows = [box for box in entry.get("propagated") or []
                if isinstance(box, dict)]
        tables.append(_table(
            "track-propagated", "Propagated from the previous frame",
            ["#", "Class", "Score", "Box"],
            [[str(index + 1), str(box.get("class") or DASH),
              _score_text(box.get("score")), _box_text(box.get("box_xyxy"))]
             for index, box in enumerate(rows)],
            empty="A single-image run has no previous frame."))
    elif name == "fuse":
        rows = [box for box in entry.get("final") or [] if isinstance(box, dict)]
        tables.append(_table(
            "fuse-final", "Final boxes", ["#", "Class", "Score", "Box"],
            [[str(index + 1), str(box.get("class") or DASH),
              _score_text(box.get("score")), _box_text(box.get("box_xyxy"))]
             for index, box in enumerate(rows)],
            empty="No box survived the pipeline."))
    else:
        rows = [box for box in entry.get("boxes_out") or []
                if isinstance(box, dict)]
        if rows:
            tables.append(_table(
                "boxes-out", "Boxes out", ["#", "Class", "Score", "Box"],
                [[str(index + 1), str(box.get("class") or DASH),
                  _score_text(box.get("score")), _box_text(box.get("box_xyxy"))]
                 for index, box in enumerate(rows)]))
    return tables


def _stage_drill(entry):
    error = entry.get("error")
    counts = entry.get("counts") if isinstance(entry.get("counts"), dict) else {}
    return {
        "stage": entry.get("stage") or "pipeline",
        "state": "failed" if isinstance(error, dict) else "ok",
        "facts": [
            {"k": "Service", "v": entry.get("service") or "local"},
            {"k": "Time", "v": _latency(entry.get("elapsed_ms"))},
            {"k": "Boxes in", "v": str(len(entry.get("boxes_in") or []))},
            {"k": "Boxes out", "v": str(len(entry.get("boxes_out") or []))},
        ],
        "params": _param_rows(entry.get("params")),
        "counts": [{"k": humanise(key), "v": _count_text(value)}
                   for key, value in counts.items()],
        "tables": _stage_tables(entry),
        "error": _error_view(error) if isinstance(error, dict) else None,
    }


def load_run(run_id):
    """One run's full view: header, stage summaries, drills and artifacts."""
    directory = run_dir(run_id)
    payload = _read_json(directory / "stages.json")
    if not isinstance(payload, dict):
        raise ValueError(
            f"run {run_id!r} has no readable stages.json")
    raw_stages = payload.get("stages")
    stages = [entry for entry in raw_stages if isinstance(entry, dict)] \
        if isinstance(raw_stages, list) else []
    final = [box for box in payload.get("final_boxes") or []
             if isinstance(box, dict)] if isinstance(
        payload.get("final_boxes"), list) else []
    image = payload.get("image") if isinstance(payload.get("image"), dict) else {}
    arm = payload.get("arm") if isinstance(payload.get("arm"), dict) else {}
    services = payload.get("services") if isinstance(
        payload.get("services"), dict) else {}
    wall = _finite(payload.get("wall_s"))

    artifacts = []
    for name, filename, media_type, label in ARTIFACT_FILES:
        exists = (directory / filename).is_file()
        artifacts.append({
            "id": name, "label": label, "filename": filename,
            "media_type": media_type, "exists": exists,
            "url": (f"/api/single/runs/{run_id}/artifact/{name}"
                    if exists else None),
        })

    notes = []
    if not (directory / "overlay.png").is_file():
        notes.append("overlay.png was not written for this run.")
    if not (directory / "panels.png").is_file():
        notes.append("panels.png was not written for this run.")
    if not (directory / "summary.md").is_file():
        notes.append("summary.md was not written for this run.")

    return {
        "run_id": run_id,
        "status": payload.get("status") if isinstance(
            payload.get("status"), str) else "unknown",
        "generated_at": payload.get("generated_at"),
        "generated_at_display": _local_time(payload.get("generated_at")),
        "wall_s": wall,
        "wall": fmt.fmt_duration(max(wall, 0.0)) if wall is not None else DASH,
        "schema": payload.get("schema"),
        "image": {
            "name": image.get("name"),
            "path": image.get("path"),
            "width": image.get("width"),
            "height": image.get("height"),
            "size": (f"{_count_text(image.get('width'))} × "
                     f"{_count_text(image.get('height'))} px"),
        },
        "arm": {
            "arm": arm.get("arm"),
            "name": arm.get("name"),
            "seed": arm.get("seed"),
            "config_path": arm.get("config_path"),
            "config_sha256": arm.get("config_sha256"),
        },
        "services": [{"name": name, "endpoint": str(endpoint)}
                     for name, endpoint in services.items()],
        "error": _error_view(payload.get("error")),
        "stages": [_stage_summary(entry) for entry in stages],
        "drills": [_stage_drill(entry) for entry in stages],
        "final_boxes": [
            {"index": index + 1, "class": str(box.get("class") or DASH),
             "score": _score_text(box.get("score")),
             "box": _box_text(box.get("box_xyxy")),
             "sources": ", ".join(str(source) for source in
                                 (box.get("sources") or [])) or DASH}
            for index, box in enumerate(final)],
        "artifacts": artifacts,
        "summary_md": _read_text(directory / "summary.md"),
        "notes": notes,
    }


# --- Arm allowlist ----------------------------------------------------------

def list_arms(root=None):
    """Real arm configs under ARMS_DIR: a JSON object with arm + stages.

    ``bars.json`` (gates, no stages), a broken file or anything else is not an
    arm and never appears - the allowlist is the discovered data, not a name
    pattern alone.
    """
    root = Path(ARMS_DIR if root is None else root)
    if not root.is_dir():
        return []
    arms = []
    for path in sorted(root.glob("*.json")):
        if not ARM_FILE_PATTERN.fullmatch(path.name):
            continue
        payload = _read_json(path)
        if not isinstance(payload, dict):
            continue
        arm, stages = payload.get("arm"), payload.get("stages")
        if not isinstance(arm, str) or not arm or not isinstance(stages, list):
            continue
        name = payload.get("name")
        arms.append({"file": path.name, "arm": arm,
                     "name": name if isinstance(name, str) else "",
                     "stages": len(stages),
                     "label": f"{arm} · {name}" if name else arm})
    return arms


def arm_path(filename):
    """The resolved config of one allowlisted arm, or raise."""
    if not isinstance(filename, str) or not ARM_FILE_PATTERN.fullmatch(filename):
        raise ValueError(f"arm: expected an arm config file name, got {filename!r}")
    if not any(entry["file"] == filename for entry in list_arms()):
        raise ValueError(f"arm {filename!r} is not an allowlisted arm config")
    root = Path(ARMS_DIR).resolve()
    path = (root / filename).resolve()
    try:
        path.relative_to(root)
    except ValueError:
        raise FileNotFoundError(f"arm {filename!r} is not stored") from None
    if not path.is_file():
        raise FileNotFoundError(f"arm {filename!r} is not stored")
    return path


# --- Uploads ----------------------------------------------------------------

def upload_limits():
    return {"max_bytes": MAX_UPLOAD_BYTES,
            "max_label": fmt.fmt_bytes(MAX_UPLOAD_BYTES),
            "formats": sorted(ALLOWED_FORMATS)}


def _display_name(filename):
    name = Path(str(filename or "")).name
    return (name[:200] or "image")


def save_upload(filename, data):
    """Validate one uploaded image with PIL and store it under UPLOAD_ROOT.

    The stored name is server-generated (stamp + content hash + detected
    format); ``filename`` is only echoed as display text. Returns the token
    the page sends back when starting a run.
    """
    if not isinstance(data, (bytes, bytearray)) or not data:
        raise ValueError("the uploaded file is empty")
    data = bytes(data)
    if len(data) > MAX_UPLOAD_BYTES:
        raise ValueError(
            f"the image is larger than {fmt.fmt_bytes(MAX_UPLOAD_BYTES)}")
    try:
        with Image.open(io.BytesIO(data)) as image:
            image_format = image.format
            image.verify()
        with Image.open(io.BytesIO(data)) as image:
            width, height = image.size
    except Image.DecompressionBombError as exc:
        raise ValueError("the image is too large to open safely") from exc
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ValueError("the file is not a readable image") from exc
    extension = ALLOWED_FORMATS.get(image_format)
    if extension is None:
        raise ValueError(
            f"image format {image_format!r} is not allowlisted "
            f"({', '.join(sorted(ALLOWED_FORMATS))})")
    if width <= 0 or height <= 0:
        raise ValueError("the image has no pixels")
    digest = hashlib.sha256(data).hexdigest()[:12]
    token = f"{_stamp()}__{digest}{extension}"
    root = Path(UPLOAD_ROOT)
    root.mkdir(parents=True, exist_ok=True)
    target = root / token
    temporary = target.with_name(target.name + ".tmp")
    temporary.write_bytes(data)
    os.replace(temporary, target)
    return {"token": token, "name": _display_name(filename),
            "format": image_format, "width": width, "height": height,
            "size": len(data), "size_label": fmt.fmt_bytes(len(data)),
            "dimensions": f"{width} × {height} px"}


def upload_path(token):
    """The stored file of one upload token, or raise (grammar + containment)."""
    if not isinstance(token, str) or not UPLOAD_TOKEN_PATTERN.fullmatch(token):
        raise ValueError(
            f"upload: expected a stored image token, got {token!r}")
    root = Path(UPLOAD_ROOT).resolve()
    path = (root / token).resolve()
    try:
        path.relative_to(root)
    except ValueError:
        raise FileNotFoundError(f"upload {token!r} is not stored") from None
    if not path.is_file():
        raise FileNotFoundError(f"upload {token!r} is not stored")
    return path


# --- The background job -----------------------------------------------------

class JobBusy(ValueError):
    """A second run was started while one is still in flight."""


_JOB_LOCK = threading.Lock()
_JOB = None
_JOB_PROCESS = None


def _spawn(argv, cwd):
    """The one subprocess call: argv list, merged output, no shell."""
    return subprocess.Popen(
        argv, cwd=str(cwd), stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace", bufsize=1)


def _unique_path(base):
    candidate = base
    index = 2
    while candidate.exists():
        candidate = base.with_name(f"{base.name.rsplit('.', 1)[0]}_{index}"
                                   + (f".{base.name.rsplit('.', 1)[1]}"
                                      if "." in base.name else ""))
        index += 1
    return candidate


def _outcome(lines, code):
    """The CLI's own last error and hint lines, or an exit-code fallback."""
    error = hint = None
    for line in lines:
        text = str(line).strip()
        if text.startswith("run_single: hint: "):
            hint = text[len("run_single: hint: "):]
        elif text.startswith("run_single: "):
            error = text[len("run_single: "):]
    if code != 0 and error is None:
        error = (f"the runner exited with code {code}"
                 if isinstance(code, int)
                 else "the runner's exit status could not be read")
    return error, hint


def _watch(job, process):
    """Drain the process output (bounded memory + a log file), then record it."""
    lines = job["lines"]
    try:
        with Path(job["log_path"]).open("w", encoding="utf-8",
                                       newline="\n") as log:
            stream = getattr(process, "stdout", None)
            if stream is not None:
                for line in stream:
                    text = str(line).rstrip("\r\n")
                    with _JOB_LOCK:
                        lines.append(text)
                        if len(lines) > JOB_LINE_LIMIT:
                            del lines[:len(lines) - JOB_LINE_LIMIT]
                    log.write(text + "\n")
                    log.flush()
    except OSError:
        pass
    try:
        code = process.wait()
    except Exception:
        code = None
    error, hint = _outcome(list(lines), code)
    with _JOB_LOCK:
        job["exit_code"] = code if isinstance(code, int) else None
        job["ended_at"] = _now_iso()
        job["state"] = "done" if code == 0 else "failed"
        job["error"], job["hint"] = error, hint


def start_job(*, image, arm_path, out_dir=None, spawn=None):
    """Spawn ``run_single.py`` for one image and arm; returns the job view.

    Only one job runs at a time (one GPU box, one pipeline). The browser never
    supplies argv: the out directory is computed here and the image/arm paths
    were already resolved through their allowlists.
    """
    global _JOB, _JOB_PROCESS
    image, arm = Path(image), Path(arm_path)
    if not image.is_file():
        raise ValueError(f"image: not a file: {image}")
    if not arm.is_file():
        raise ValueError(f"arm: not a file: {arm}")
    root = Path(SINGLE_ROOT)
    out = Path(out_dir) if out_dir is not None else _unique_path(
        root / f"{_stamp()}__gui_{arm.stem}")
    if out.exists():
        raise ValueError(
            f"out: {out} already exists; a single-image run never overwrites "
            "an earlier one")
    argv = [sys.executable, str(Path(RUNNER)), "--image", str(image),
            "--arm", str(arm), "--out", str(out)]
    with _JOB_LOCK:
        if _JOB is not None and _JOB.get("state") == "running":
            raise JobBusy("a single-image run is already running")
        log_dir = Path(JOB_LOG_DIR)
        log_dir.mkdir(parents=True, exist_ok=True)
        log_path = _unique_path(log_dir / f"{_stamp()}__{arm.stem}.log")
        try:
            process = (spawn or _spawn)(argv, Path(config.REPO))
        except OSError as exc:
            raise ValueError(f"the runner could not be started: {exc}") from exc
        job = {"state": "running", "argv": argv, "image": str(image),
               "arm": str(arm), "out_dir": str(out),
               "run_id": out.name, "started_at": _now_iso(), "ended_at": None,
               "exit_code": None, "error": None, "hint": None,
               "lines": [], "log_path": str(log_path)}
        _JOB, _JOB_PROCESS = job, process
    threading.Thread(target=_watch, args=(job, process), daemon=True,
                     name="single-run").start()
    return job_view()


def _stages_seen(out_dir):
    """The stages the run directory proves were reached, in pipeline order."""
    seen = []
    if (out_dir / "tiles.jsonl").is_file():
        seen.append({"stage": "tile + detect",
                     "evidence": "tiles.jsonl was written"})
    if (out_dir / "verify_boxes.jsonl").is_file():
        seen.append({"stage": "verify",
                     "evidence": "verify_boxes.jsonl was written"})
    if (out_dir / "stages.json").is_file():
        payload = _read_json(out_dir / "stages.json")
        status = payload.get("status") if isinstance(payload, dict) else None
        seen.append({"stage": "trace recorded",
                     "evidence": f"stages.json is written (status {status or 'unknown'})"})
    return seen


def _elapsed_seconds(started_at):
    started = fmt.parse_ts(started_at)
    if started is None:
        return None
    return max((datetime.now(timezone.utc) - started).total_seconds(), 0.0)


def job_view():
    """The current (or last) job as the page prints it; never a raw process."""
    with _JOB_LOCK:
        if _JOB is None:
            return {"state": "idle", "state_word": "Idle",
                    "text": "No single-image run has been started from this "
                            "dashboard in this session.",
                    "started_at": None, "ended_at": None, "elapsed_s": None,
                    "elapsed": DASH, "exit_code": None, "run_id": None,
                    "out_dir": None, "out_dir_display": DASH, "log_path": None,
                    "log_path_display": DASH, "error": None, "hint": None,
                    "stages_seen": [], "tail": [], "argv": []}
        job = dict(_JOB)
        job["lines"] = list(_JOB["lines"])
    elapsed = _elapsed_seconds(job.get("started_at"))
    if job.get("ended_at"):
        started = fmt.parse_ts(job.get("started_at"))
        ended = fmt.parse_ts(job.get("ended_at"))
        if started and ended:
            elapsed = max((ended - started).total_seconds(), 0.0)
    out_dir = Path(job["out_dir"]) if job.get("out_dir") else None
    try:
        out_display = (out_dir.relative_to(config.REPO).as_posix()
                       if out_dir is not None else DASH)
    except ValueError:
        out_display = str(out_dir) if out_dir is not None else DASH
    log_path = job.get("log_path")
    try:
        log_display = (Path(log_path).relative_to(config.REPO).as_posix()
                       if log_path else DASH)
    except ValueError:
        log_display = str(log_path) if log_path else DASH
    state = job.get("state") or "idle"
    return {
        "state": state,
        "state_word": {"running": "Running", "done": "Finished",
                       "failed": "Failed"}.get(state, humanise(state)),
        "text": {"running": "The runner is working through the stages.",
                 "done": "The runner finished; the run directory is ready "
                         "to view.",
                 "failed": "The runner stopped before finishing."}.get(
                     state, ""),
        "started_at": job.get("started_at"), "ended_at": job.get("ended_at"),
        "elapsed_s": elapsed,
        "elapsed": fmt.fmt_duration(elapsed) if elapsed is not None else DASH,
        "exit_code": job.get("exit_code"),
        "run_id": job.get("run_id"),
        "out_dir": job.get("out_dir"), "out_dir_display": out_display,
        "log_path": log_path, "log_path_display": log_display,
        "error": job.get("error"), "hint": job.get("hint"),
        "stages_seen": _stages_seen(out_dir) if out_dir is not None else [],
        "tail": job["lines"][-JOB_TAIL:],
        "argv": list(job.get("argv") or []),
    }


def cancel_job():
    """Terminate the running process (the reader thread records the outcome)."""
    with _JOB_LOCK:
        process = _JOB_PROCESS
        job = _JOB
    if process is None or job is None or job.get("state") != "running":
        raise ValueError("no single-image run is running")
    try:
        process.terminate()
    except Exception as exc:
        raise ValueError(f"the runner could not be stopped: {exc}") from exc
    return job_view()
