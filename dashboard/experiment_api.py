"""Experiment API router, mounted by ``dashboard/app.py`` (Task 6.3).

Serves the Section 7.3 API of the whole-frame auto-annotation experiment over
the read-only run store (``dashboard/experiment_store.py``) and the live
hardware probe (``dashboard/system_probe.py``)::

    GET /api/experiment/runs                          run table rows
    GET /api/experiment/runs/{run_id}                  run.json + last stats row + summary
    GET /api/experiment/runs/{run_id}/stats?since=     stats rows with seq > since
    GET /api/experiment/runs/{run_id}/events?since=    event rows with seq > since
    GET /api/experiment/runs/{run_id}/stream           SSE: merged stats + events
    GET /api/experiment/runs/{run_id}/preview/{frame}  PNG overlay final vs gold
    GET /api/experiment/compare                       scored results, one row per run
    GET /api/system/live                              gpu / ram / cpu_pct snapshot

Containment is the point of this module: a request can only ever read inside
``OUT_ROOT``:

* ``run_id`` is allowlisted with ``^[0-9A-Za-z_\\-]+$`` - the same grammar the
  run store enforces when it creates a run (``record.RUN_ID_PATTERN``) - and a
  value that does not match is refused with 400 before any path is built. The
  resolved directory is also checked to stay under ``OUT_ROOT`` (belt and
  braces) and must contain a ``run.json``.
* ``frame`` is only ever a *lookup key*: it must be one of the run's manifest
  frames (``run.json``'s ``frames`` list) and then resolve through the locked
  ``frame_index.json`` entry. User input is never joined onto a path.

Stats tailing: the router is the poller for ``stats?since=``. One
``StatsTailer`` is kept per run directory (protected by a lock, shared by every
request), because the store documents one tailer per poller. A caller that is
behind the rows already delivered is answered from the one-shot
``read_stats_since`` without replacing the shared tailer, so an alternating
``since`` cannot keep resetting its byte offset; every response is still
filtered to exactly ``seq > since``. Events are a low-volume log stream and are
read one-shot with ``JsonlTailer`` instead of keeping a second cache.

``since`` defaults differ per stream because their seqs do: stats start at 1
and default to 0, events start at 0 and default to -1 - a 0 default would
silently drop the first event (documented in ``experiment_store``).

SSE client contract (the client is Task 6.4): the stream emits
``{"type": "stats", "row": ...}`` and ``{"type": "event", "row": ...}`` data
events and always ends with ``{"type": "done"}`` once the run is finalized.
``EventSource`` reconnects when the server closes a stream, so a client must
close on ``done``; without Last-Event-ID resume a reconnect replays the run
from the start, so a client that reconnects must dedupe by ``seq``.

Errors: 404 for an unknown run/frame; the plan's 409 for a still-writing run
is deliberately not used - the detail endpoint is the live view's data source
and reports ``status: "running"`` with ``summary: null`` instead, and
artifacts that only exist after a run finishes (``results.json``) are simply
absent from ``compare``.

Preview: frames are downscaled to ``PREVIEW_MAX_SIDE`` before drawing (a
7571x2619 frame is 20 MP; the overlay is a thumbnail, not a dataset copy) and
the PNG is cached per (frame, image mtime, overlay content). A decompression
bomb is a clean 413. ``full=1`` together with ``plain=1`` is the viewer's Full
detail mode: it streams the recorded frame file itself (native resolution,
original encoding, no cache, no re-render) and refuses ``max``.

The module-level settings (``OUT_ROOT``, ``FRAME_INDEX_PATH``,
``GOLD_REFERENCES_PATH``, ``PROBE``) are attributes so tests can point the
router at a tmp run fixture without touching real runs or hardware.
"""
from __future__ import annotations

import asyncio
import atexit
import io
import json
import logging
import math
import re
import shutil
import threading
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse, Response
from fastapi.sse import EventSourceResponse
from PIL import Image, ImageDraw, ImageFont

from dashboard import (config, experiment_store, experiment_view, format as fmt,
                       outcomes, sidecars)
from dashboard.system_probe import SystemProbe

logger = logging.getLogger(__name__)

# --- Settings (module attributes: tests redirect them to tmp_path) ----------

OUT_ROOT = config.REPORTS / "experiments"
GOLD_DIR = config.REPORTS / "annotation" / "gold_set"
FRAME_INDEX_PATH = GOLD_DIR / "frame_index.json"
GOLD_REFERENCES_PATH = GOLD_DIR / "gold_references.json"
# Box outcomes (dashboard/outcomes.py) read the human labels themselves; both
# files are read-only inputs and are never written back.
GOLD_ANNOTATION_PATH = GOLD_DIR / "gold_annotation.json"
GOLD_MANIFEST_PATH = GOLD_DIR / "gold_manifest.json"
# The VLM checker definitions shown in the run page's panel. Fixed file names:
# no request input ever reaches this path.
DISCRIMINATOR_DIR = config.REPO / "configs"
DISCRIMINATOR_FILES = (
    ("person", "Person", "discriminators_person.yaml"),
    ("telehandler", "Telehandler", "discriminators_telehandler.yaml"),
    ("mixer", "Mixer", "discriminators_mixer.yaml"),
)

# Mirrors scripts/annotation/experiment/record.py RUN_ID_PATTERN: the writer
# and the reader accept the same run-id grammar.
RUN_ID_PATTERN = re.compile(r"^[0-9A-Za-z_\-]+$")

# One SSE poll interval; the UI falls back to 1 s polling without SSE.
STREAM_POLL_SECONDS = 1.0

# Preview thumbnails are capped on their long side: a full-resolution frame is
# tens of megapixels and would cost seconds and tens of MB per request.
PREVIEW_MAX_SIDE = 1600
# Full detail (``full=1``) is the recorded frame itself, streamed unmodified:
# native resolution, original encoding, no re-render. Measured on a 20 MP frame
# of this checkout (7571x2619 JPEG, 1.8 MB): a native PNG re-encode is 17.2 MB
# and 3.2 s, a 4096 px one 6.9 MB and 1 s - the browser already decodes the
# original in milliseconds, so no raster cap is needed and none is invented.
_PREVIEW_CACHE: dict[tuple, bytes] = {}
_PREVIEW_CACHE_LIMIT = 16
_PREVIEW_LOCK = threading.Lock()

# Media types for full detail: the frame is served exactly as recorded.
_IMAGE_MEDIA = {
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
    ".webp": "image/webp", ".bmp": "image/bmp", ".gif": "image/gif",
    ".tif": "image/tiff", ".tiff": "image/tiff",
}


def _image_media_type(path: Path) -> str:
    """The recorded frame's real media type (octet-stream when unknown)."""
    return _IMAGE_MEDIA.get(Path(path).suffix.lower(),
                            "application/octet-stream")


# Class colours for the preview overlay (solid = predicted, dashed = gold).
CLASS_COLORS = {
    "person": (230, 25, 75),
    "telehandler": (60, 180, 75),
    "mixer": (67, 99, 216),
}
UNKNOWN_COLOR = (128, 128, 128)

router = APIRouter()

# One long-lived probe for the process; NVML is released at interpreter exit.
PROBE = SystemProbe()
atexit.register(PROBE.close)


# --- Tolerant readers -------------------------------------------------------

def _read_json(path: Path) -> Any | None:
    """One JSON document, or None when it is missing or unreadable."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None


def _read_jsonl_since(path: Path, since: int) -> list[dict]:
    """JSONL rows with an integer ``seq`` greater than ``since`` (one-shot)."""
    rows = []
    for row in experiment_store.JsonlTailer(path).read():
        seq = row.get("seq")
        if isinstance(seq, int) and not isinstance(seq, bool) and seq > since:
            rows.append(row)
    return rows


# --- Display strings --------------------------------------------------------
# The plan's rule (7.4): the API preformats every number and the UI prints the
# string unchanged, so a value can never look different on two pages. These
# helpers build that display layer with dashboard.format as the one source of
# truth; the raw values stay in the payload untouched (the UI may still need
# them for geometry, e.g. chart point positions).

DASH = "—"


def _finite(value: object) -> float | None:
    """A real finite number, or None (bools, strings and NaN are not numbers)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _non_negative(value: object) -> float | None:
    """Like ``_finite`` but a negative is invalid: the formatters reject it.

    A corrupt artifact (a negative elapsed time, size or count) must degrade
    to the em dash, never raise and take the whole endpoint down.
    """
    number = _finite(value)
    return number if number is not None and number >= 0 else None


def _duration(seconds: object) -> str:
    value = _non_negative(seconds)
    return fmt.fmt_duration(value) if value is not None else DASH


def _seconds(value: object) -> str:
    number = _non_negative(value)
    return f"{number:.1f} s" if number is not None else DASH


def _pct100(percent: object) -> str:
    value = _non_negative(percent)
    return fmt.fmt_pct100(value) if value is not None else DASH


def _pct(fraction: object) -> str:
    value = _non_negative(fraction)
    return fmt.fmt_pct(value) if value is not None else DASH


def _fraction(value: object) -> float | None:
    """A share in [0, 1] (a percentage field is not one), or None."""
    number = _non_negative(value)
    return number if number is not None and number <= 1 else None


def _temp(celsius: object) -> str:
    """Temperatures keep their sign: below zero Celsius is a real reading."""
    value = _finite(celsius)
    return fmt.fmt_temp(value) if value is not None else DASH


def _memory(mb: object) -> str:
    """MiB (the store and probe unit) as a human size: the plan's GB is GiB."""
    value = _non_negative(mb)
    return fmt.fmt_bytes(value * 1024**2) if value is not None else DASH


def _memory_pair(used_mb: object, total_mb: object) -> str:
    return f"{_memory(used_mb)} / {_memory(total_mb)}"


def _fill(used: object, total: object) -> str:
    """A CSS-ready fill width, clamped; "0.0%" when the values are unknown."""
    used_value, total_value = _finite(used), _finite(total)
    if used_value is None or total_value is None or total_value <= 0:
        return "0.0%"
    return fmt.fmt_pct100(min(100.0, max(0.0, used_value / total_value * 100)))


def _power(watts: object) -> str:
    value = _non_negative(watts)
    return f"{value:.0f} W" if value is not None else DASH


def _temp_level(celsius: object) -> str:
    """The plan's temperature bands: neutral < 70, warning 70-82, error > 82."""
    value = _finite(celsius)
    if value is None:
        return "unknown"
    if value > 82:
        return "error"
    return "warning" if value >= 70 else "neutral"


def _text(value: object) -> str:
    return DASH if value is None or value == "" else str(value)


def _short_sha(value: object, length: int = 8) -> str:
    return value[:length] if isinstance(value, str) and value else DASH


def _disk_usage() -> tuple[float, float] | None:
    """(free, total) MiB of the dashboard's drive, or None when unreadable."""
    try:
        usage = shutil.disk_usage(config.REPO)
    except OSError:
        return None
    return usage.free / 1024**2, usage.total / 1024**2


def _gpu_display(gpu: object) -> dict | None:
    """One GPU reading as display strings; None stays None (never a fake 0)."""
    if not isinstance(gpu, dict):
        return None
    used, total = gpu.get("mem_used_mb"), gpu.get("mem_total_mb")
    return {
        "util": _pct100(gpu.get("util_pct")),
        "vram": _memory_pair(used, total),
        "vram_total": _memory(total),
        "vram_fill": _fill(used, total),
        "temp": _temp(gpu.get("temp_c")),
        "temp_level": _temp_level(gpu.get("temp_c")),
        "power": _power(gpu.get("power_w")),
    }


def _probe_snapshot() -> dict:
    """One probe sample; a probe failure degrades to "unavailable", never 500."""
    try:
        return PROBE.snapshot()
    except Exception:
        logger.warning("hardware probe failed", exc_info=True)
        return {"gpu": None, "ram": {}, "cpu_pct": None}


def _hardware_display(snapshot: dict) -> dict:
    """The live probe as display strings."""
    ram = snapshot.get("ram") if isinstance(snapshot.get("ram"), dict) else {}
    disk = snapshot.get("disk") if isinstance(snapshot.get("disk"), dict) else {}
    free, total = disk.get("free_mb"), disk.get("total_mb")
    disk_used = total - free if free is not None and total is not None else None
    return {
        "gpu": _gpu_display(snapshot.get("gpu")),
        "ram": {
            "text": _memory_pair(ram.get("used_mb"), ram.get("total_mb")),
            "fill": _fill(ram.get("used_mb"), ram.get("total_mb")),
        },
        "cpu": {
            "text": _pct100(snapshot.get("cpu_pct")),
            "fill": _fill(snapshot.get("cpu_pct"), 100),
        },
        "disk": {
            "text": _memory_pair(disk_used, total),
            "free": _memory(free),
            "total": _memory(total),
            "fill": _fill(disk_used, total),
        },
    }


def _run_display(info: experiment_store.RunInfo) -> dict:
    """The P1 row / shared header values, formatted once."""
    return {
        "frames": f"{info.frames_done}/{info.frames_total}",
        "progress_pct": _fill(info.frames_done, info.frames_total),
        "elapsed": _duration(info.elapsed_s),
        "eta": _duration(info.eta_s),
        "stage": info.stage or DASH,
        "exit_code": DASH if info.exit_code is None else str(info.exit_code),
    }


def _run_gpu_s(info: experiment_store.RunInfo) -> float | None:
    """The run's total GPU seconds from its summary (None while running)."""
    summary = _read_json(info.run_dir / experiment_store.SUMMARY_FILE)
    return _finite(summary.get("gpu_s_total")) if isinstance(summary, dict) else None


def _run_row(info: experiment_store.RunInfo) -> dict:
    """One run as the list endpoints print it: raw values + display strings.

    ``stages`` is the recorded stage names (the summary's ``stage_ms`` keys),
    which the run page's stage narrative uses. ``experiment_id`` is the
    schema-2 ``run.json`` pointer to the experiment record (None on a legacy
    run) and ``scored`` says whether ``results.json`` exists - the tree needs
    both without a second read.
    """
    summary = _read_json(info.run_dir / experiment_store.SUMMARY_FILE)
    summary = summary if isinstance(summary, dict) else None
    meta = _read_json(info.run_dir / experiment_store.RUN_FILE)
    meta = meta if isinstance(meta, dict) else {}
    stage_ms = summary.get("stage_ms") if summary else None
    gpu_s = _finite(summary.get("gpu_s_total")) if summary else None
    experiment_id = meta.get("experiment_id")
    return {
        "run_id": info.run_id,
        "experiment_id": (experiment_id
                          if isinstance(experiment_id, str) and experiment_id
                          else None),
        "arm": info.arm,
        "split": info.split,
        "status": info.status,
        "frames_done": info.frames_done,
        "frames_total": info.frames_total,
        "elapsed_s": info.elapsed_s,
        "eta_s": info.eta_s,
        "stage": info.stage,
        "started_at": info.started_at,
        "exit_code": info.exit_code,
        "scored": (info.run_dir / "results.json").is_file(),
        # GPU seconds come from the summary; elapsed_s above is wall time.
        "gpu_s_total": gpu_s,
        "stages": experiment_view.ordered_stages(
            list(stage_ms) if isinstance(stage_ms, dict) else []),
        "display": {**_run_display(info),
                    "started_at": experiment_view.time_label(info.started_at)},
    }


def _stage_view_for_run(info: experiment_store.RunInfo) -> dict:
    """The staged narrative for one run, from its recorded artifacts only."""
    run_dir = info.run_dir
    meta = _run_meta(run_dir)
    summary = _read_json(run_dir / experiment_store.SUMMARY_FILE)
    summary = summary if isinstance(summary, dict) else None
    last_prediction = experiment_store.last_jsonl_row(
        run_dir / "predictions.jsonl")
    read = sidecars.load_run_sidecars(run_dir)
    return experiment_view.build_stage_view(
        stage_ms=(summary or {}).get("stage_ms"),
        frames=info.frames_done,
        last_stages=(_prediction_display(last_prediction) or {}).get("stages"),
        tiles=list(read.tiles.rows),
        verify=list(read.verify.rows),
        services=meta.get("services"),
        definitions=_definition_entries())


def _count(value: object) -> str:
    """An integer count without a decimal tail; anything else as text."""
    number = _finite(value)
    if number is not None and number.is_integer():
        return str(int(number))
    return _text(value)


def _prediction_display(row: dict | None) -> dict | None:
    """The last frame's per-stage counts and timings, formatted once."""
    if not isinstance(row, dict):
        return None
    stages = row.get("stages") if isinstance(row.get("stages"), dict) else {}
    timing = row.get("timing_ms") if isinstance(row.get("timing_ms"), dict) else {}
    rows = []
    for name, counts in stages.items():
        counts = counts if isinstance(counts, dict) else {}
        out_key = next((key for key in ("out", "accepted", "candidates")
                        if key in counts), None)
        extra = {key: value for key, value in counts.items()
                 if key not in ("in", out_key)}
        milliseconds = _finite(timing.get(name))
        rows.append({
            "stage": name,
            "in": _count(counts.get("in")),
            "out": _count(counts.get(out_key)) if out_key else DASH,
            "detail": ", ".join(f"{key} {_count(value)}"
                                for key, value in extra.items()) or DASH,
            "ms": f"{milliseconds:.0f} ms" if milliseconds is not None else DASH,
        })
    return {"frame": _text(row.get("frame")), "stages": rows}


def _stats_display(row: dict | None) -> dict | None:
    """One stats row as the cards' current values."""
    if not isinstance(row, dict):
        return None
    return {
        "ts": _text(row.get("ts")),
        "stage": row.get("stage") or DASH,
        "frame": f"{_text(row.get('frame_idx'))}/{_text(row.get('frames_total'))}",
        "gpu": _gpu_display(row.get("gpu")),
        "cpu": _pct100(row.get("cpu_pct")),
        "ram": _memory_pair(row.get("ram_used_mb"), row.get("ram_total_mb")),
        "elapsed": _duration(row.get("elapsed_s")),
        "eta": _duration(row.get("eta_s")),
    }


def _summary_display(summary: dict) -> dict:
    """The final totals and per-stage averages.

    A machine total is printed only when it was recorded and is positive: a
    fake ``00:00:00`` GPU time or ``0.0 B`` peak VRAM is not a measurement
    (design 3.4). Wall time is the run's own elapsed time and follows the same
    rule.
    """
    stage_ms = summary.get("stage_ms")
    stage_ms = stage_ms if isinstance(stage_ms, dict) else {}
    frames = _finite(summary.get("frames_done"))
    stages = []
    for name, total in stage_ms.items():
        milliseconds = _finite(total)
        if milliseconds is None:
            continue
        per_frame = milliseconds / frames if frames else None
        stages.append({
            "stage": name,
            "total": f"{milliseconds:.0f} ms",
            "per_frame": f"{per_frame:.1f} ms/frame" if per_frame is not None else DASH,
        })
    per_class = summary.get("per_class")
    per_class = per_class if isinstance(per_class, dict) else {}
    gpu_s = _non_negative(summary.get("gpu_s_total"))
    peak_vram = _non_negative(summary.get("peak_vram_mb"))
    wall_s = _non_negative(summary.get("wall_s_total"))
    return {
        "gpu_time": _duration(gpu_s) if gpu_s else "",
        "wall_time": _duration(wall_s) if wall_s else "",
        "peak_vram": _memory(peak_vram) if peak_vram else "",
        "stages": stages,
        "per_class": [
            {"class": name,
             "candidates": _text(metrics.get("candidates")),
             "accepted": _text(metrics.get("accepted"))}
            for name, metrics in per_class.items() if isinstance(metrics, dict)
        ],
    }


def _scored_display(results: object) -> dict:
    """The header's scored line and the Run totals detail lines.

    ``line`` is the compact one-liner (Micro-F1, mIoU, tightness median) the
    header prints; ``lines`` is the full ``experiment_view.scored_result``
    list (precision/recall, per class) for the collapsed details. A run with
    no results.json says so once instead of printing a placeholder.
    """
    detail = experiment_view.scored_result(results)
    if not isinstance(results, dict):
        return {"recorded": False, "line": "Not scored yet",
                "lines": [], "note": detail["note"]}
    parts = []
    micro = results.get("micro")
    micro = micro if isinstance(micro, dict) else {}
    f1 = _fraction(micro.get("f1"))
    if f1 is not None:
        parts.append("Micro-F1 " + _pct(f1))
    mean_iou = _fraction(results.get("mean_iou"))
    if mean_iou is not None:
        parts.append("mIoU " + _pct(mean_iou))
    tightness = results.get("tightness")
    tightness = tightness if isinstance(tightness, dict) else {}
    median = _finite(tightness.get("median"))
    if median is not None:
        parts.append(f"tightness {median:.2f}")
    return {"recorded": detail["recorded"],
            "line": " · ".join(parts) or detail["note"],
            "lines": detail["lines"], "note": detail["note"]}


def _last_error(run_dir: Path) -> dict | None:
    """The run's last error event (the failure line's source), or None."""
    for row in reversed(experiment_store.JsonlTailer(run_dir / "events.jsonl").read()):
        if row.get("level") != "error":
            continue
        return {
            "message": row.get("message") if isinstance(row.get("message"), str) else "",
            "ts": row.get("ts") if isinstance(row.get("ts"), str) else "",
            "stage": row.get("stage") if isinstance(row.get("stage"), str) else "",
        }
    return None


def _score_counts_display(results: object) -> dict:
    """Summed per-class TP/FP/FN from results.json, formatted once.

    A run without scored results (still running, or not scored) shows the em
    dash: the counts are evidence, never a zero.
    """
    per_class = results.get("per_class") if isinstance(results, dict) else None
    totals = {"tp": 0, "fp": 0, "fn": 0}
    counted = False
    if isinstance(per_class, dict):
        for metrics in per_class.values():
            if not isinstance(metrics, dict):
                continue
            for key in totals:
                value = _finite(metrics.get(key))
                if value is not None and value.is_integer() and value >= 0:
                    totals[key] += int(value)
                    counted = True
    if not counted:
        return {"tp": DASH, "fp": DASH, "fn": DASH, "text": DASH}
    return {
        **{key: str(value) for key, value in totals.items()},
        "text": f"TP {totals['tp']} · FP {totals['fp']} · FN {totals['fn']}",
    }


# Human names for the pre-registered gating bars (scripts/annotation/decide.py
# GATING_BARS; B6 is cost, recorded but never gated). The experiment pages never
# show a bare "B1": the id stays for traceability, the name says what it means.
BAR_INFO = {
    "B1": ("Recall per class",
           "share of the real boxes the pipeline found (proposer side: tiling "
           "coverage, detector threshold, clustering)."),
    "B2": ("Precision per class",
           "share of the reported boxes that are real (verifier side: the "
           "checker must reject false boxes)."),
    "B3": ("Overall F1",
           "pooled quality over both sides; the bar is a micro-F1 of at least "
           "0.82."),
    "B5": ("Box tightness",
           "predicted boxes sit close to the real object size."),
    "B6": ("Cost",
           "recorded, never gated: GPU seconds per frame rank the arms that "
           "pass."),
}


def _bar_entry(name: str, bar: dict) -> dict:
    human, explainer = BAR_INFO.get(name, (name, ""))
    passed = bar.get("pass") is True
    return {
        "id": name,
        "name": human,
        "label": f"{name} - {human}" if human != name else name,
        "explainer": explainer,
        "pass": passed,
        "text": "PASS" if passed else "FAIL",
    }


def _positive(value: object) -> bool:
    """A measured number above zero; None, a bool and 0.0 are not measurements."""
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and value > 0)


def _compare_columns(rows: list[dict]) -> list[str]:
    """The table columns at least one row fills with a real value (design 3.3.3).

    A cost of ``0`` means the run recorded nothing for it (GPU time and peak
    VRAM are not measurable yet), so only a positive value keeps a cost
    column; a quality value is kept when any row has it. The page renders
    exactly this list, in this order, and never a dead column.
    """
    costs = [row["cost"] if isinstance(row.get("cost"), dict) else {}
             for row in rows]
    tightness = [row["tightness"] if isinstance(row.get("tightness"), dict)
                 else {} for row in rows]

    def measured(values: list[dict], key: str) -> bool:
        return any(_positive(value.get(key)) for value in values)

    columns = []
    if any(row.get("split") for row in rows):
        columns.append("split")
    if any(row.get("micro_f1") is not None for row in rows):
        columns.append("micro_f1")
    if any(row.get("mean_iou") is not None for row in rows):
        columns.append("mean_iou")
    if (any(value.get("in_range_share") is not None for value in tightness)
            or any(value.get("median") is not None for value in tightness)):
        columns.append("tightness")
    if measured(costs, "gpu_s_per_frame"):
        columns.append("gpu_s_per_frame")
    if measured(costs, "wall_s_per_frame"):
        columns.append("wall_s_per_frame")
    if measured(costs, "peak_vram_mb"):
        columns.append("peak_vram")
    if measured(costs, "usd_per_1k_frames"):
        columns.append("usd_per_1k_frames")
    return columns


def _compare_display(row: dict) -> dict:
    """The P3 table cells and recall bars, formatted once."""
    per_class = row.get("per_class")
    per_class = per_class if isinstance(per_class, dict) else {}
    tightness = row.get("tightness")
    tightness = tightness if isinstance(tightness, dict) else {}
    cost = row.get("cost")
    cost = cost if isinstance(cost, dict) else {}
    bars = row.get("bars")
    bars = bars if isinstance(bars, dict) else {}
    interval = row.get("micro_f1_ci")
    interval_text = (f"[{_pct(interval[0])}, {_pct(interval[1])}]"
                     if isinstance(interval, list) and len(interval) == 2 else DASH)
    median = _finite(tightness.get("median"))
    usd = _finite(cost.get("usd_per_1k_frames"))
    return {
        "micro_f1": _pct(row.get("micro_f1")),
        "micro_f1_ci": interval_text,
        "mean_iou": _pct(row.get("mean_iou")),
        "tightness_median": f"{median:.2f}" if median is not None else DASH,
        "tightness_in_range": _pct(tightness.get("in_range_share")),
        "gpu_s_per_frame": _seconds(cost.get("gpu_s_per_frame")),
        "wall_s_per_frame": _seconds(cost.get("wall_s_per_frame")),
        "peak_vram": _memory(cost.get("peak_vram_mb")),
        "usd_per_1k_frames": fmt.fmt_rate(usd) if usd is not None else DASH,
        "per_class": {
            name: {"precision": _pct(metrics.get("precision")),
                   "recall": _pct(metrics.get("recall")),
                   "recall_fill": _fill(metrics.get("recall"), 1),
                   "f1": _pct(metrics.get("f1"))}
            for name, metrics in per_class.items() if isinstance(metrics, dict)
        },
        "bars": [_bar_entry(name, bar)
                 for name, bar in sorted(bars.items()) if isinstance(bar, dict)],
    }


# --- Containment ------------------------------------------------------------

def _run_dir(run_id: str) -> Path:
    """Resolve an allowlisted run id to its directory, or refuse it.

    The allowlist runs first (400), so no separator or dot segment can ever
    reach a path expression. ``relative_to`` repeats the run store's
    belt-and-braces escape check, and an unknown run is a 404.
    """
    if not RUN_ID_PATTERN.fullmatch(run_id):
        raise HTTPException(
            status_code=400,
            detail=f"run_id: expected to match {RUN_ID_PATTERN.pattern!r}, "
                   f"got {run_id!r}")
    root = Path(OUT_ROOT).resolve()
    run_dir = (root / run_id).resolve()
    try:
        run_dir.relative_to(root)
    except ValueError:
        raise HTTPException(status_code=404, detail="unknown run") from None
    if not (run_dir / "run.json").is_file():
        raise HTTPException(
            status_code=404, detail=f"unknown run {run_id!r}")
    return run_dir


def _run_meta(run_dir: Path) -> dict:
    """The run's run.json; an unreadable one is an unknown run."""
    payload = _read_json(run_dir / "run.json")
    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=404, detail=f"unknown run {run_dir.name!r}")
    return payload


def _frame_image(frame: str, run_meta: dict) -> tuple[Path | None, str]:
    """Resolve a manifest frame to its image file, or say why it cannot be.

    ``frame`` is a lookup key, never a path fragment: it must be listed in the
    run's manifest and then have an entry in the frame index. Returns
    ``(path, "")`` or ``(None, reason)``; the reason is the 404 detail the
    preview raises.
    """
    frames = run_meta.get("frames")
    if not isinstance(frames, list) or frame not in frames:
        return None, f"frame {frame!r} is not part of this run"
    index = _read_json(Path(FRAME_INDEX_PATH))
    entries = index.get("frames") if isinstance(index, dict) else None
    if not isinstance(entries, dict):
        return None, "frame index is unavailable"
    entry = entries.get(frame)
    if not isinstance(entry, str) or not entry:
        return None, f"frame {frame!r} is not in the frame index"
    path = Path(entry)
    if not path.is_file():
        return None, f"frame {frame!r} image is missing"
    return path, ""


def _frame_path(frame: str, run_meta: dict) -> Path:
    """The image path of a manifest frame, or a 404 with the reason."""
    path, reason = _frame_image(frame, run_meta)
    if path is None:
        raise HTTPException(status_code=404, detail=reason)
    return path


# --- Stats poller (one tailer per run, guarded by a lock) -------------------

class _StatsPoller:
    """One run's stats tailer and the highest seq it has delivered."""

    def __init__(self, run_dir: Path, since: int):
        self.run_dir = run_dir
        self.tailer = experiment_store.StatsTailer(run_dir, since=since)
        self.last_seq = since

    def read(self, since: int) -> list[dict]:
        if since < self.last_seq:
            # The caller is behind what this tailer already delivered. A
            # tailer cannot rewind, so answer one-shot without touching the
            # shared tailer (replacing it would re-read the file from byte 0
            # on every alternating request).
            return experiment_store.read_stats_since(self.run_dir, since)
        rows = self.tailer.read()
        for row in rows:
            seq = row.get("seq")
            if isinstance(seq, int) and not isinstance(seq, bool):
                self.last_seq = max(self.last_seq, seq)
        # The tailer filters by its creation seq; ``since`` is the request's
        # contract, so keep the strict filter here as well.
        return [row for row in rows
                if isinstance(row.get("seq"), int)
                and not isinstance(row.get("seq"), bool)
                and row["seq"] > since]


_POLLERS: dict[str, _StatsPoller] = {}
_POLLERS_LOCK = threading.Lock()


def _stats_since(run_dir: Path, since: int) -> list[dict]:
    """Rows with ``seq > since``, reusing this run's tailer when it can."""
    key = str(run_dir)
    with _POLLERS_LOCK:
        poller = _POLLERS.get(key)
        if poller is None:
            poller = _StatsPoller(run_dir, since)
            _POLLERS[key] = poller
        return poller.read(since)


# --- Experiment endpoints ---------------------------------------------------

@router.get("/api/experiment/runs")
def api_runs() -> list[dict]:
    """The run table rows, newest first (RunInfo already owns the ordering).

    Every number is still here raw (the page sums ``gpu_s_total`` for its
    GPU-hours card - GPU time, not wall time) and the ``display`` block
    carries the formatted strings the table and chips print.
    """
    return [_run_row(info) for info in experiment_store.list_runs(OUT_ROOT)]


def _experiment_records() -> list:
    """The identity registry's records, or none before the registry lands.

    ``experiment_store.list_experiments`` is the registry reader (one record
    per experiment file); without it the tree keeps the legacy arm·split
    grouping, so this module works on both sides of that change.
    """
    reader = getattr(experiment_store, "list_experiments", None)
    if reader is None:
        return []
    try:
        return reader(OUT_ROOT) or []
    except OSError:
        logger.warning("experiment registry could not be read", exc_info=True)
        return []


def _experiment_tree() -> dict:
    """The tree over every run, from the registry records when present."""
    rows = [_run_row(info) for info in experiment_store.list_runs(OUT_ROOT)]
    return experiment_view.build_experiment_tree(_experiment_records(), rows)


@router.get("/api/experiment/experiments")
def api_experiments() -> dict:
    """The experiment TREE: experiments -> arms -> versions, plus unassigned.

    Each experiment is one dated batch (the explicit registry record, or the
    legacy arm·split group when no record exists), each arm holds its runs as
    chronological versions, and a version is the row that opens the run page.
    """
    return _experiment_tree()


def _gallery_for_run(meta: dict) -> dict:
    """Every manifest frame as a gallery item, with its image servability.

    The frame index is read once for the whole manifest (it is the same
    lookup ``_frame_image`` does per frame) and a frame is servable when its
    entry is a real file. The model, its labels and its note are built by
    ``experiment_view.build_frame_gallery``.
    """
    frames = meta.get("frames")
    frames = frames if isinstance(frames, list) else []
    index = _read_json(Path(FRAME_INDEX_PATH))
    entries = index.get("frames") if isinstance(index, dict) else None
    entries = entries if isinstance(entries, dict) else {}
    servable = {}
    for frame in frames:
        if not isinstance(frame, str):
            continue
        entry = entries.get(frame)
        servable[frame] = bool(isinstance(entry, str) and entry
                              and Path(entry).is_file())
    return experiment_view.build_frame_gallery(
        frames, selected=frames[0] if frames else None, servable=servable)


@router.get("/api/experiment/runs/{run_id}/stats")
def api_run_stats(run_id: str,
                  since: int = Query(
                      0, description="return stats rows with seq > since")) -> list[dict]:
    return _stats_since(_run_dir(run_id), since)


@router.get("/api/experiment/runs/{run_id}/events")
def api_run_events(run_id: str,
                   since: int = Query(
                       -1, description="return events with seq > since "
                                      "(-1 includes the first event, seq 0)")) -> list[dict]:
    run_dir = _run_dir(run_id)
    return _read_jsonl_since(run_dir / "events.jsonl", since)


def _run_dir_dependency(run_id: str) -> Path:
    """Resolve the run before the SSE response starts, so 400/404 stay HTTP."""
    return _run_dir(run_id)


def _stream_tailers(
        run_dir: Path) -> tuple[experiment_store.JsonlTailer,
                               experiment_store.JsonlTailer]:
    """Fresh per-connection tailers (one tailer per poller, never shared)."""
    return (experiment_store.JsonlTailer(run_dir / "stats.jsonl"),
            experiment_store.JsonlTailer(run_dir / "events.jsonl"))


def _drain_sync(stats: experiment_store.JsonlTailer,
                events: experiment_store.JsonlTailer) -> list[dict]:
    """Everything appended since the last drain, stats first, tagged by kind.

    Stats payloads also carry the row's formatted ``display`` block so the
    live cards print API strings, exactly like the one-shot endpoints.
    """
    payloads = [{"type": "stats", "row": row, "display": _stats_display(row)}
                for row in stats.read()]
    payloads.extend({"type": "event", "row": row} for row in events.read())
    return payloads


async def _drain_async(stats: experiment_store.JsonlTailer,
                       events: experiment_store.JsonlTailer) -> list[dict]:
    """Drain in a worker thread: the tailers' reads are blocking file I/O."""
    return await asyncio.to_thread(_drain_sync, stats, events)


@router.get("/api/experiment/runs/{run_id}/stream",
            response_class=EventSourceResponse)
async def api_run_stream(
        run_dir: Path = Depends(_run_dir_dependency)) -> AsyncIterator[dict]:
    """SSE: merged stats + events until the run is finalized, then ``done``.

    Each connection owns its tailers (the tailer contract is one per poller).
    The final ``{"type": "done"}`` event is the client's signal to close:
    ``EventSource`` reconnects whenever the server ends a stream, and without
    Last-Event-ID resume a reconnect replays the run from the start.
    """
    stats, events = _stream_tailers(run_dir)
    while True:
        for payload in await _drain_async(stats, events):
            yield payload
        if (run_dir / "summary.json").is_file():
            # The summary is written after every append; one more drain closes
            # the race with a row appended just before it.
            for payload in await _drain_async(stats, events):
                yield payload
            yield {"type": "done"}
            return
        await asyncio.sleep(STREAM_POLL_SECONDS)


@router.get("/api/experiment/runs/{run_id}/preview/{frame:path}")
def api_run_preview(run_id: str, frame: str, plain: bool = False,
                    full: bool = False,
                    max_side: int | None = Query(
                        None, alias="max", ge=64, le=PREVIEW_MAX_SIDE,
                        description="thumbnail long side in pixels "
                                    "(full detail is native)")) -> Response:
    """PNG of the frame with predicted boxes (solid) and gold boxes (dashed).

    ``plain=1`` serves the bare thumbnail: the frame viewer draws its own
    classified overlay in SVG, so a second box layer under it would double
    every box and show a legend that contradicts the page's one legend.
    ``max`` bounds the thumbnail's long side (the gallery asks for small
    thumbnails; the viewer keeps the default). ``full=1`` (only with
    ``plain=1``) serves the recorded frame file unmodified - native
    resolution and original encoding - for the viewer's Full detail mode;
    ``max`` does not apply to it.
    """
    run_dir = _run_dir(run_id)
    image_path = _frame_path(frame, _run_meta(run_dir))
    if full:
        if not plain:
            raise HTTPException(
                status_code=400,
                detail="full detail serves the unmodified frame: add plain=1 "
                       "(the page draws the boxes itself)")
        if max_side is not None:
            raise HTTPException(
                status_code=400,
                detail="full detail is the frame's native resolution: max "
                       "does not apply")
        return FileResponse(image_path,
                            media_type=_image_media_type(image_path))
    limit = max_side if max_side is not None else PREVIEW_MAX_SIDE
    predictions = [] if plain else _predictions_for_frame(run_dir, frame)
    gold = [] if plain else _gold_boxes(frame)
    try:
        png = _preview_png(image_path, predictions, gold, limit)
    except Image.DecompressionBombError as exc:
        # Not an OSError/ValueError: without this it would escape as a 500.
        raise HTTPException(
            status_code=413,
            detail=f"frame {frame!r} image is too large to preview") from exc
    except (OSError, ValueError) as exc:
        raise HTTPException(
            status_code=404,
            detail=f"frame {frame!r} image is unreadable") from exc
    return Response(content=png, media_type="image/png")


@router.get("/api/experiment/runs/{run_id}/sidecars/{frame:path}")
def api_run_sidecars(
        run_id: str, frame: str,
        class_: str = Query("", alias="class", max_length=200,
                            description="only verify boxes of this class"),
        reason: str = Query("", max_length=200,
                            description="only verify boxes with this reason")) -> dict:
    """The frame's tiling windows and kept/dropped verify boxes, formatted.

    The read is allowlisted exactly like the preview: ``run_id`` through the
    run-store grammar and containment, ``frame`` as a manifest lookup key.
    The sidecars are optional artifacts, so a run without them is a 200 with
    "not recorded" notes - never a 404 and never an empty stage.
    """
    run_dir = _run_dir(run_id)
    meta = _run_meta(run_dir)
    frames = meta.get("frames")
    frames = frames if isinstance(frames, list) else []
    if frame not in frames:
        raise HTTPException(
            status_code=404,
            detail=f"frame {frame!r} is not part of this run")
    image_path, _ = _frame_image(frame, meta)
    preview_url = (f"/api/experiment/runs/{run_id}/preview/"
                   f"{quote(frame)}?plain=1") if image_path is not None else ""
    return sidecars.build_frame_view(
        run_id, frame, manifest_frames=frames, run_dir=run_dir,
        image_path=image_path, preview_url=preview_url,
        class_filter=class_, reason_filter=reason)


@router.get("/api/experiment/runs/{run_id}/outcomes/{frame:path}")
def api_run_outcomes(
        run_id: str, frame: str,
        class_: str = Query("", alias="class", max_length=200,
                            description="only boxes of this class"),
        reason: str = Query("", max_length=200,
                            description="only boxes with this verify reason")) -> dict:
    """Per-box outcomes for one frame: TP/FP against gold, plus missed gold.

    The read is allowlisted like the sidecar view: ``run_id`` through the run
    store grammar and containment, ``frame`` as a manifest lookup key. Gold
    labels are module settings (tests redirect them), never request input, so
    no browser value can reach a gold path and nothing is ever written there.
    """
    run_dir = _run_dir(run_id)
    meta = _run_meta(run_dir)
    frames = meta.get("frames")
    frames = frames if isinstance(frames, list) else []
    if frame not in frames:
        raise HTTPException(
            status_code=404,
            detail=f"frame {frame!r} is not part of this run")
    sidecar_read = sidecars.load_run_sidecars(run_dir)
    verify_rows = sidecar_read.verify_by_frame.get(frame, [])
    predictions = _predictions_for_frame(run_dir, frame)
    gold = outcomes.gold_from_payloads(
        _read_json(Path(GOLD_ANNOTATION_PATH)),
        _read_json(Path(GOLD_MANIFEST_PATH)), frame)
    view = outcomes.build_outcome_view(
        run_id, frame,
        predictions=predictions,
        verify_rows=verify_rows,
        gold=gold,
        class_filter=class_, reason_filter=reason)
    # The viewer's two tabs need mapped geometry: resolve the canvas exactly
    # like the sidecar view (served image first, then the recorded tiling size).
    image_path, _ = _frame_image(frame, meta)
    tile_row = sidecar_read.tile_by_frame.get(frame)
    image_size = sidecars.image_dimensions(image_path)
    canvas = sidecars.resolve_canvas(image_size, tile_row)
    source_size = (tuple(tile_row["image_size"]) if tile_row is not None
                   else image_size)
    view["match"] = outcomes.build_match_view(
        run_id=run_id, frame=frame, predictions=predictions,
        verify_rows=verify_rows, gold=gold,
        source_size=source_size,
        canvas_size=((canvas["width"], canvas["height"])
                     if canvas is not None else None),
        tile_row=tile_row)
    # The stage strip above the image: the run's pipeline with each stage's
    # real output for this frame (counts/timings always, boxes where recorded).
    summary = _read_json(run_dir / experiment_store.SUMMARY_FILE)
    summary = summary if isinstance(summary, dict) else None
    last_prediction = experiment_store.last_jsonl_row(
        run_dir / "predictions.jsonl")
    view["stage_tabs"] = experiment_view.build_stage_tabs(
        stage_ms=(summary or {}).get("stage_ms"),
        last_stages=(_prediction_display(last_prediction) or {}).get("stages"),
        frame=frame,
        tile_row=tile_row,
        verify_rows=verify_rows,
        predictions=predictions)
    return view


# --- Checker definitions ----------------------------------------------------

def _rule_text(rule: dict) -> str:
    """One sentence per rule part, so the page prints a server string."""
    parts = []
    required = rule.get("require_all")
    if isinstance(required, list) and required:
        parts.append("Requires all of: " + ", ".join(map(str, required)) + ".")
    veto_flags = rule.get("veto_flags")
    if isinstance(veto_flags, list) and veto_flags:
        parts.append("Vetoes: " + ", ".join(map(str, veto_flags)) + ".")
    veto_tips = rule.get("veto_tips")
    if isinstance(veto_tips, list) and veto_tips:
        parts.append("Vetoed tips: " + ", ".join(map(str, veto_tips)) + ".")
    allowed = rule.get("allowed_tips")
    if isinstance(allowed, list) and allowed:
        parts.append("Allowed tips: " + ", ".join(map(str, allowed)) + ".")
    return " ".join(parts)


def _definition_entry(cls: str, label: str, filename: str) -> dict:
    """One discriminator config as display strings; a bad file is a note."""
    entry = {"class": cls, "label": label, "file": filename,
             "config_class": "", "labels": [], "feature_question": "",
             "rule": {}, "rule_text": "", "sharpened": "", "note": ""}
    path = Path(DISCRIMINATOR_DIR) / filename
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        entry["note"] = "the file could not be read."
        return entry
    try:
        import yaml
        payload = yaml.safe_load(text)
    except ImportError:
        entry["note"] = "the YAML reader is not installed."
        return entry
    except Exception as exc:  # yaml.YAMLError is not imported without yaml
        entry["note"] = f"the file is not valid YAML ({exc})."
        return entry
    if not isinstance(payload, dict):
        entry["note"] = "the file is not a YAML object."
        return entry
    meta = payload.get("meta")
    if isinstance(meta, dict) and isinstance(meta.get("class"), str):
        entry["config_class"] = meta["class"]
    labels = payload.get("labels")
    if isinstance(labels, list):
        entry["labels"] = [str(value) for value in labels]
    for key in ("feature_question", "sharpened"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            entry[key] = value.strip()
        else:
            entry["note"] = (entry["note"] + " " if entry["note"] else "") + \
                f"{key} is not recorded."
    rule = payload.get("feature_rule")
    if isinstance(rule, dict):
        entry["rule"] = rule
        entry["rule_text"] = _rule_text(rule)
    else:
        entry["note"] = (entry["note"] + " " if entry["note"] else "") + \
            "feature_rule is not recorded."
    return entry


def _definition_entries() -> list[dict]:
    """The three checker definitions, read from their fixed config files."""
    return [_definition_entry(*item) for item in DISCRIMINATOR_FILES]


@router.get("/api/experiment/definitions")
def api_definitions() -> dict:
    """The VLM checker's questions per class, from the local config files.

    Read-only and fixed: the three file names are module settings, so no
    request can choose a file. A missing or malformed config becomes a note.
    """
    entries = _definition_entries()
    return {
        "classes": entries,
        "notes": [f"{entry['file']}: {entry['note']}"
                  for entry in entries if entry["note"]],
    }


# ``{run_id:path}`` so an encoded traversal ("..%2F..%2Fetc") reaches the
# allowlist and gets its documented 400 instead of a routing 404. Registered
# after every more-specific /runs/... route so it never shadows them.
@router.get("/api/experiment/runs/{run_id:path}")
def api_run(run_id: str) -> dict:
    """One run: run.json, the last stats row and the summary when finished.

    Machine telemetry is gated on a live run (design 5.4): ``last_stats`` and
    ``display.hardware`` are null, and the live header fields (eta, stage,
    progress) are absent, once the run is finished - a finished run shows its
    outcome, never a stale sample.
    """
    run_dir = _run_dir(run_id)
    info = experiment_store.read_run(run_dir)
    if info is None:
        raise HTTPException(
            status_code=404, detail=f"unknown run {run_id!r}")
    running = info.status == experiment_store.STATUS_RUNNING
    meta = _run_meta(run_dir)
    summary = _read_json(run_dir / "summary.json")
    summary = summary if isinstance(summary, dict) else None
    results = _read_json(run_dir / "results.json")
    results = results if isinstance(results, dict) else None
    # Bounded tail reads: the detail needs one row of each stream, not the
    # whole file. The predictions row carries the last frame's stage counts.
    last_stats = experiment_store.last_stats_row(run_dir) if running else None
    last_prediction = experiment_store.last_jsonl_row(
        run_dir / "predictions.jsonl")
    stages = _stage_view_for_run(info)
    # Where this run sits in the experiment tree: the breadcrumb and the
    # previous/next run links inside its arm.
    experiment = experiment_view.experiment_block(info.run_id,
                                                  _experiment_tree())
    display = {
        "config_sha": _short_sha(meta.get("config_sha256")),
        "git_sha": _short_sha(meta.get("git_sha")),
        "started_at": experiment_view.time_label(info.started_at),
        **_run_display(info),
        # The probe is not even sampled for a finished run.
        "hardware": _hardware_display(_probe_snapshot()) if running else None,
        "last_prediction": _prediction_display(last_prediction),
        "summary": _summary_display(summary) if summary else None,
        "score_counts": _score_counts_display(results),
        "scored": _scored_display(results),
    }
    if not running:
        for key in ("eta", "stage", "progress_pct"):
            display.pop(key, None)
    return {
        "run_id": info.run_id,
        "arm": info.arm,
        "split": info.split,
        "status": info.status,
        "started_at": info.started_at,
        "frames_done": info.frames_done,
        "frames_total": info.frames_total,
        "elapsed_s": info.elapsed_s,
        "eta_s": info.eta_s,
        "stage": info.stage,
        "exit_code": info.exit_code,
        "experiment": experiment,
        "last_error": _last_error(run_dir),
        "run": meta,
        "last_stats": last_stats,
        "last_prediction": last_prediction,
        "summary": summary,
        "results": results,
        "stages": stages,
        "gallery": _gallery_for_run(meta),
        "display": display,
    }


@router.get("/api/experiment/compare")
def api_compare() -> list[dict]:
    """Scored runs joined per arm: the P3 table and Pareto inputs.

    One row per run with a results.json (pilot and sealed both appear; the
    ``split`` field lets the page filter). Runs are numbered per arm, oldest
    first, as ``v1..vN``; an arm with one scored run keeps its bare name
    (design 3.3.3). Each row's display also carries ``columns``: the table
    columns that have a real value in at least one row.
    """
    scored: list[tuple[experiment_store.RunInfo, dict]] = []
    for info in experiment_store.list_runs(OUT_ROOT):
        results = _read_json(info.run_dir / "results.json")
        if not isinstance(results, dict):
            continue
        micro = results.get("micro")
        micro = micro if isinstance(micro, dict) else {}
        ci = micro.get("ci")
        f1_ci = ci.get("f1") if isinstance(ci, dict) else {}
        f1_ci = f1_ci if isinstance(f1_ci, dict) else {}
        row = {
            "run_id": info.run_id,
            "arm": info.arm,
            "split": info.split,
            "status": info.status,
            "micro_f1": micro.get("f1"),
            "micro_f1_ci": f1_ci.get("interval"),
            "mean_iou": results.get("mean_iou"),
            "tightness": results.get("tightness"),
            "per_class": results.get("per_class"),
            "cost": results.get("cost"),
            "bars": results.get("bars"),
        }
        row["display"] = _compare_display(row)
        scored.append((info, row))

    by_arm: dict[str, list[tuple[experiment_store.RunInfo, dict]]] = {}
    for info, row in scored:
        by_arm.setdefault(row["arm"], []).append((info, row))
    rows = []
    for arm in sorted(by_arm):
        entries = sorted(
            by_arm[arm],
            key=lambda entry: (entry[0].started_at is None,
                               entry[0].started_at or "", entry[0].run_id))
        for index, (_, row) in enumerate(entries):
            row["version"] = index + 1
            row["label"] = (f"{arm} v{index + 1}" if len(entries) > 1 else arm)
            rows.append(row)

    columns = _compare_columns(rows)
    for row in rows:
        row["display"]["columns"] = list(columns)
    return rows


@router.get("/api/system/live")
def api_system_live() -> dict:
    """The current hardware snapshot (gpu may be None: never a fake 0)."""
    snapshot = _probe_snapshot()
    disk = _disk_usage()
    if disk is not None:
        snapshot["disk"] = {"free_mb": disk[0], "total_mb": disk[1]}
    snapshot["display"] = _hardware_display(snapshot)
    return snapshot


# --- Preview rendering ------------------------------------------------------

def _box(value: object, size: tuple[int, int]) -> tuple[int, int, int, int] | None:
    """An ordered integer rectangle from an xyxy list, clamped to ``size``.

    Clamping is what bounds drawing: a human-edited coordinate like ``1e15``
    would otherwise make the dashed loop iterate for hours. PIL clips drawing
    at the canvas anyway, so nothing visible is lost.
    """
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        return None
    try:
        x0, y0, x1, y1 = (float(part) for part in value)
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(part) for part in (x0, y0, x1, y1)):
        return None
    if x1 < x0:
        x0, x1 = x1, x0
    if y1 < y0:
        y0, y1 = y1, y0
    width, height = size

    def clamp(part: float, limit: int) -> int:
        return min(max(int(round(part)), 0), limit)

    return (clamp(x0, width), clamp(y0, height),
            clamp(x1, width), clamp(y1, height))


def _scaled_box(value: object, scale: tuple[float, float],
                size: tuple[int, int]) -> tuple[int, int, int, int] | None:
    """Clamp a box to the source size, then map it onto the thumbnail."""
    xy = _box(value, size)
    if xy is None:
        return None
    sx, sy = scale
    return (int(round(xy[0] * sx)), int(round(xy[1] * sy)),
            int(round(xy[2] * sx)), int(round(xy[3] * sy)))


def _dashed_rectangle(draw: ImageDraw.ImageDraw, xy, *, color,
                      width: int = 3, dash: int = 8) -> None:
    x0, y0, x1, y1 = xy
    for x in range(x0, x1, dash * 2):
        draw.line([(x, y0), (min(x + dash, x1), y0)], fill=color, width=width)
        draw.line([(x, y1), (min(x + dash, x1), y1)], fill=color, width=width)
    for y in range(y0, y1, dash * 2):
        draw.line([(x0, y), (x0, min(y + dash, y1))], fill=color, width=width)
        draw.line([(x1, y), (x1, min(y + dash, y1))], fill=color, width=width)


def _draw_legend(draw: ImageDraw.ImageDraw, classes: list[str]) -> None:
    font = ImageFont.load_default()
    entries = [(name, CLASS_COLORS.get(name, UNKNOWN_COLOR)) for name in classes]
    entries.append(("gold (dashed)", (255, 255, 255)))
    line_height = 14
    pad = 6
    text_width = max(draw.textbbox((0, 0), text, font=font)[2]
                     for text, _ in entries)
    width = text_width + 34
    height = line_height * len(entries) + pad
    draw.rectangle([(pad, pad), (pad + width, pad + height)], fill=(20, 20, 20))
    for index, (text, color) in enumerate(entries):
        y = pad * 2 + index * line_height
        draw.rectangle([(pad * 2, y + 2), (pad * 2 + 10, y + 10)], fill=color)
        draw.text((pad * 2 + 16, y), text, fill=(240, 240, 240), font=font)


def _render_preview(image_path: Path, predictions: list[dict],
                    gold: list[dict], max_side: int = PREVIEW_MAX_SIDE) -> bytes:
    """Draw both box sets on a bounded thumbnail and encode it as PNG."""
    with Image.open(image_path) as source:
        original = source.size
        # JPEGs decode at a reduced scale when the driver supports it, so a
        # 20 MP frame never becomes a 60 MB RGB copy just to be thumbnailed.
        source.draft("RGB", (max_side, max_side))
        image = source.convert("RGB")
    if max(image.size) > max_side:
        image.thumbnail((max_side, max_side),
                        Image.Resampling.LANCZOS)
    scale = (image.width / original[0], image.height / original[1])
    draw = ImageDraw.Draw(image)
    for box in predictions:
        xy = _scaled_box(box.get("box_xyxy"), scale, original)
        if xy is None:
            continue
        draw.rectangle(xy, outline=CLASS_COLORS.get(box.get("class"),
                                                   UNKNOWN_COLOR), width=4)
    for box in gold:
        xy = _scaled_box(box.get("box_xyxy"), scale, original)
        if xy is None:
            continue
        _dashed_rectangle(draw, xy,
                          color=CLASS_COLORS.get(box.get("class"),
                                                 UNKNOWN_COLOR))
    classes = sorted({box["class"] for box in predictions + gold
                      if isinstance(box.get("class"), str)})
    _draw_legend(draw, classes)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _preview_png(image_path: Path, predictions: list[dict],
                 gold: list[dict],
                 max_side: int = PREVIEW_MAX_SIDE) -> bytes:
    """Render once per (frame, image mtime, overlay content, size), bounded FIFO."""
    try:
        mtime = image_path.stat().st_mtime_ns
    except OSError:
        mtime = None
    key = (str(image_path), mtime, max_side,
           json.dumps(predictions, sort_keys=True),
           json.dumps(gold, sort_keys=True))
    with _PREVIEW_LOCK:
        cached = _PREVIEW_CACHE.get(key)
    if cached is not None:
        return cached
    png = _render_preview(image_path, predictions, gold, max_side)
    with _PREVIEW_LOCK:
        if len(_PREVIEW_CACHE) >= _PREVIEW_CACHE_LIMIT:
            _PREVIEW_CACHE.pop(next(iter(_PREVIEW_CACHE)))
        _PREVIEW_CACHE[key] = png
    return png


def _predictions_for_frame(run_dir: Path, frame: str) -> list[dict]:
    """The final boxes of one frame, from predictions.jsonl (empty if none).

    The run store writes one line per frame; should a frame appear twice, the
    last line wins - it is the latest state, which is what "final" means.
    """
    boxes: list[dict] = []
    for row in experiment_store.JsonlTailer(
            run_dir / "predictions.jsonl").read():
        if row.get("frame") == frame and isinstance(row.get("boxes"), list):
            boxes = [box for box in row["boxes"] if isinstance(box, dict)]
    return boxes


def _gold_boxes(frame: str) -> list[dict]:
    """Human gold boxes for a frame: status good, not a merged detector box.

    The dashboard cannot import scripts/, so this restates the filter of
    ``score_arm.load_gold_references``; keep the two in sync. A missing or
    malformed references file draws no gold rather than failing the preview.
    """
    payload = _read_json(Path(GOLD_REFERENCES_PATH))
    boxes: list[dict] = []
    if not isinstance(payload, dict):
        return boxes
    for cls, section in payload.items():
        entries = section.get(frame) if isinstance(section, dict) else None
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            if entry.get("status") != "good":
                continue
            if entry.get("drawn", True) is not True:
                continue
            boxes.append({"class": cls, "box_xyxy": entry.get("box_xyxy")})
    return boxes
