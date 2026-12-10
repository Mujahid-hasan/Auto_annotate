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
request), because the store documents one tailer per poller. A tailer cannot
rewind, so a request for an earlier ``since`` than the highest seq already
delivered starts a fresh tailer; every response is still filtered to exactly
``seq > since``. Events are a low-volume log stream and are read one-shot with
``JsonlTailer`` instead of keeping a second cache.

``since`` defaults differ per stream because their seqs do: stats start at 1
and default to 0, events start at 0 and default to -1 - a 0 default would
silently drop the first event (documented in ``experiment_store``).

The module-level settings (``OUT_ROOT``, ``FRAME_INDEX_PATH``,
``GOLD_REFERENCES_PATH``, ``PROBE``) are attributes so tests can point the
router at a tmp run fixture without touching real runs or hardware.
"""
from __future__ import annotations

import asyncio
import atexit
import io
import json
import math
import re
import threading
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from fastapi.sse import EventSourceResponse
from PIL import Image, ImageDraw, ImageFont

from dashboard import config, experiment_store
from dashboard.system_probe import SystemProbe

# --- Settings (module attributes: tests redirect them to tmp_path) ----------

OUT_ROOT = config.REPORTS / "experiments"
GOLD_DIR = config.REPORTS / "annotation" / "gold_set"
FRAME_INDEX_PATH = GOLD_DIR / "frame_index.json"
GOLD_REFERENCES_PATH = GOLD_DIR / "gold_references.json"

# Mirrors scripts/annotation/experiment/record.py RUN_ID_PATTERN: the writer
# and the reader accept the same run-id grammar.
RUN_ID_PATTERN = re.compile(r"^[0-9A-Za-z_\-]+$")

# One SSE poll interval; the UI falls back to 1 s polling without SSE.
STREAM_POLL_SECONDS = 1.0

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


def _frame_path(frame: str, run_meta: dict) -> Path:
    """The image path of a manifest frame, from frame_index.json only.

    ``frame`` is a lookup key, never a path fragment: it must be listed in the
    run's manifest and then have an entry in the frame index.
    """
    frames = run_meta.get("frames")
    if not isinstance(frames, list) or frame not in frames:
        raise HTTPException(
            status_code=404,
            detail=f"frame {frame!r} is not part of this run")
    index = _read_json(Path(FRAME_INDEX_PATH))
    entries = index.get("frames") if isinstance(index, dict) else None
    if not isinstance(entries, dict):
        raise HTTPException(
            status_code=404, detail="frame index is unavailable")
    entry = entries.get(frame)
    if not isinstance(entry, str) or not entry:
        raise HTTPException(
            status_code=404,
            detail=f"frame {frame!r} is not in the frame index")
    path = Path(entry)
    if not path.is_file():
        raise HTTPException(
            status_code=404, detail=f"frame {frame!r} image is missing")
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
            # The caller is behind the rows already delivered: a tailer cannot
            # rewind, so restart it at the requested seq.
            self.tailer = experiment_store.StatsTailer(
                self.run_dir, since=since)
            self.last_seq = since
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
    """The P1 run table, newest first (RunInfo already owns the ordering)."""
    return [
        {
            "run_id": info.run_id,
            "arm": info.arm,
            "split": info.split,
            "status": info.status,
            "frames_done": info.frames_done,
            "frames_total": info.frames_total,
            "elapsed_s": info.elapsed_s,
            "eta_s": info.eta_s,
            "stage": info.stage,
        }
        for info in experiment_store.list_runs(OUT_ROOT)
    ]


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


def _drain(stats: experiment_store.JsonlTailer,
           events: experiment_store.JsonlTailer) -> Iterator[dict]:
    """Everything appended since the last drain, stats first, tagged by kind."""
    for row in stats.read():
        yield {"type": "stats", "row": row}
    for row in events.read():
        yield {"type": "event", "row": row}


@router.get("/api/experiment/runs/{run_id}/stream",
            response_class=EventSourceResponse)
async def api_run_stream(
        run_dir: Path = Depends(_run_dir_dependency)) -> AsyncIterator[dict]:
    """SSE: merged stats + events until the run is finalized, then close.

    Each connection owns its tailers (one tailer per poller); a finished run
    drains everything and closes so clients do not hold an idle stream open.
    """
    stats = experiment_store.JsonlTailer(run_dir / "stats.jsonl")
    events = experiment_store.JsonlTailer(run_dir / "events.jsonl")
    while True:
        for payload in _drain(stats, events):
            yield payload
        if (run_dir / "summary.json").is_file():
            # The summary is written after every append; one more drain closes
            # the race with a row appended just before it.
            for payload in _drain(stats, events):
                yield payload
            return
        await asyncio.sleep(STREAM_POLL_SECONDS)


@router.get("/api/experiment/runs/{run_id}/preview/{frame:path}")
def api_run_preview(run_id: str, frame: str) -> Response:
    """PNG of the frame with predicted boxes (solid) and gold boxes (dashed)."""
    run_dir = _run_dir(run_id)
    image_path = _frame_path(frame, _run_meta(run_dir))
    try:
        png = _render_preview(image_path,
                              _predictions_for_frame(run_dir, frame),
                              _gold_boxes(frame))
    except (OSError, ValueError) as exc:
        raise HTTPException(
            status_code=404,
            detail=f"frame {frame!r} image is unreadable") from exc
    return Response(content=png, media_type="image/png")


# ``{run_id:path}`` so an encoded traversal ("..%2F..%2Fetc") reaches the
# allowlist and gets its documented 400 instead of a routing 404. Registered
# after every more-specific /runs/... route so it never shadows them.
@router.get("/api/experiment/runs/{run_id:path}")
def api_run(run_id: str) -> dict:
    """One run: run.json, the last stats row and the summary when finished."""
    run_dir = _run_dir(run_id)
    info = experiment_store.read_run(run_dir)
    if info is None:
        raise HTTPException(
            status_code=404, detail=f"unknown run {run_id!r}")
    summary = _read_json(run_dir / "summary.json")
    stats_rows = experiment_store.read_stats_since(run_dir, -1)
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
        "run": _run_meta(run_dir),
        "last_stats": stats_rows[-1] if stats_rows else None,
        "summary": summary if isinstance(summary, dict) else None,
    }


@router.get("/api/experiment/compare")
def api_compare() -> list[dict]:
    """Scored runs joined per arm: the P3 table and Pareto inputs.

    One row per run with a results.json (pilot and sealed both appear; the
    ``split`` field lets the page filter), sorted by arm then run id.
    """
    rows = []
    for info in experiment_store.list_runs(OUT_ROOT):
        results = _read_json(info.run_dir / "results.json")
        if not isinstance(results, dict):
            continue
        micro = results.get("micro")
        micro = micro if isinstance(micro, dict) else {}
        ci = micro.get("ci")
        f1_ci = ci.get("f1") if isinstance(ci, dict) else {}
        f1_ci = f1_ci if isinstance(f1_ci, dict) else {}
        rows.append({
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
        })
    rows.sort(key=lambda row: (row["arm"], row["run_id"]))
    return rows


@router.get("/api/system/live")
def api_system_live() -> dict:
    """The current hardware snapshot (gpu may be None: never a fake 0)."""
    return PROBE.snapshot()


# --- Preview rendering ------------------------------------------------------

def _box(value: object) -> tuple[int, int, int, int] | None:
    """A clamped, ordered integer rectangle from an xyxy list, or None."""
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
    return (int(round(x0)), int(round(y0)), int(round(x1)), int(round(y1)))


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
                    gold: list[dict]) -> bytes:
    """Draw both box sets on the frame and encode it as PNG."""
    with Image.open(image_path) as source:
        image = source.convert("RGB")
    draw = ImageDraw.Draw(image)
    for box in predictions:
        xy = _box(box.get("box_xyxy"))
        if xy is None:
            continue
        draw.rectangle(xy, outline=CLASS_COLORS.get(box.get("class"),
                                                   UNKNOWN_COLOR), width=4)
    for box in gold:
        xy = _box(box.get("box_xyxy"))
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


def _predictions_for_frame(run_dir: Path, frame: str) -> list[dict]:
    """The final boxes of one frame, from predictions.jsonl (empty if none)."""
    for row in experiment_store.JsonlTailer(
            run_dir / "predictions.jsonl").read():
        if row.get("frame") == frame and isinstance(row.get("boxes"), list):
            return [box for box in row["boxes"] if isinstance(box, dict)]
    return []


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
