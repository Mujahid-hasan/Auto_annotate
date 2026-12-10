"""Read-only experiment run store for the dashboard (Task 6.1).

One run directory under ``reports/experiments`` holds the immutable artifacts
written by ``scripts/annotation/experiment/record.py``: ``run.json`` (written
once), the append-only ``predictions.jsonl`` / ``stats.jsonl`` /
``events.jsonl`` streams, and the final ``summary.json``. This module reads
that layout for the dashboard and never writes to a run directory - plan 7.1
fixes one data path: the dashboard only reads run artifacts.

Status vocabulary (``RunInfo.status``): a run directory without a
``summary.json`` is ``running``; a summary whose ``exit_status`` is ``ok`` is
``done``; any other summary is ``failed`` (the run store's enum is
``ok | failed``, and ``score_arm.py`` gates on exactly ``ok``). ``queued`` and
``dropped`` from the P1 chip list are controller states that a run directory
cannot express.

Ordering: runs are listed newest first by the ``started_at`` recorded in
``run.json`` - never by directory mtime - with ties broken by run id
descending, so the order is deterministic.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

RUN_FILE = "run.json"
SUMMARY_FILE = "summary.json"
STATS_FILE = "stats.jsonl"

# The lifecycle states a run directory can express (P1 chips minus the
# controller-only "queued" and "dropped").
RUN_STATUSES = ("running", "done", "failed")


# --- Small tolerant readers -------------------------------------------------

def _read_json_object(path: Path) -> dict | None:
    """One JSON object, or None when it is missing, unreadable or not one."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def _integer(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _text(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _moment(value: str | None) -> datetime | None:
    """Parse an ISO-8601 timestamp; naive values are taken as UTC."""
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


# --- Runs -------------------------------------------------------------------

@dataclass(frozen=True)
class RunInfo:
    """One run directory as the dashboard sees it (a P1 table row)."""

    run_id: str
    run_dir: Path
    arm: str
    split: str
    status: str                     # one of RUN_STATUSES
    started_at: str | None
    frames_done: int
    frames_total: int
    elapsed_s: float | None
    eta_s: float | None
    stage: str | None
    exit_code: int | None


def _last_stats_row(run_dir: Path) -> dict | None:
    """The last complete stats row, or None; a torn tail is ignored."""
    rows = JsonlTailer(run_dir / STATS_FILE).read()
    return rows[-1] if rows else None


def _status(summary: dict | None) -> str:
    if summary is None:
        return "running"
    return "done" if summary.get("exit_status") == "ok" else "failed"


def read_run(run_dir: Path | str) -> RunInfo | None:
    """Read one run directory; None when it is not a run (no usable run.json).

    A summary, when present, wins over the live stats row: it carries the
    final counts and the exit code. While the run is still writing, the last
    stats row supplies frames done/total, elapsed, ETA and current stage.
    """
    run_dir = Path(run_dir)
    meta = _read_json_object(run_dir / RUN_FILE)
    if meta is None:
        return None
    summary = _read_json_object(run_dir / SUMMARY_FILE)
    last = _last_stats_row(run_dir) or {}
    frames = meta.get("frames")

    frames_total = len(frames) if isinstance(frames, list) else 0
    frames_done = 0
    elapsed_s = eta_s = stage = exit_code = None

    index = _integer(last.get("frame_idx"))
    if index is not None:
        # The sampler ticks before a frame runs, so frame_idx is the number
        # of frames already finished.
        frames_done = index
    total = _integer(last.get("frames_total"))
    if total is not None:
        frames_total = total
    elapsed_s = _number(last.get("elapsed_s"))
    eta_s = _number(last.get("eta_s"))
    stage = _text(last.get("stage"))

    if summary is not None:
        done = _integer(summary.get("frames_done"))
        if done is not None:
            frames_done = done
        total = _integer(summary.get("frames_total"))
        if total is not None:
            frames_total = total
        elapsed_s = _number(summary.get("wall_s_total"))
        eta_s = None
        stage = None
        exit_code = _integer(summary.get("exit_code"))

    return RunInfo(
        run_id=run_dir.name,
        run_dir=run_dir,
        arm=_text(meta.get("arm")) or "",
        split=_text(meta.get("split")) or "",
        status=_status(summary),
        started_at=_text(meta.get("started_at")),
        frames_done=frames_done,
        frames_total=frames_total,
        elapsed_s=elapsed_s,
        eta_s=eta_s,
        stage=stage,
        exit_code=exit_code,
    )


def _sort_key(info: RunInfo) -> tuple[bool, datetime, str]:
    """Newest first; unparseable timestamps last; run id descending on ties."""
    started = _moment(info.started_at)
    return (
        started is not None,
        started or datetime.min.replace(tzinfo=timezone.utc),
        info.run_id,
    )


def list_runs(out_root: Path | str) -> list[RunInfo]:
    """Every run under ``out_root``, newest first.

    Only directories with a readable ``run.json`` are runs; a missing root,
    stray files and half-created directories are skipped, never fatal.
    """
    root = Path(out_root)
    if not root.is_dir():
        return []
    runs = [info for info in (read_run(child) for child in root.iterdir()
                             if child.is_dir())
            if info is not None]
    return sorted(runs, key=_sort_key, reverse=True)


# --- JSONL tailing ----------------------------------------------------------

class JsonlTailer:
    """Byte-offset tailer over one append-only JSONL file (read-only).

    ``read`` returns the JSON objects of every complete line appended since
    the previous call and advances ``offset`` past them. A last line without
    its newline is a torn write: it stays buffered and is retried on the next
    read, so it is returned once complete. A newline-terminated line that is
    not valid JSON is skipped instead of failing the whole stream. Lines are
    decoded only after being completed, so a multi-byte character split
    across two writes is still read correctly.
    """

    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.offset = 0
        self._buffer = b""

    def read(self) -> list[dict]:
        """New complete JSON object rows; never raises on a bad line."""
        try:
            with open(self.path, "rb") as handle:
                handle.seek(self.offset)
                chunk = handle.read()
        except OSError:
            return []  # the stream does not exist (yet)
        if not chunk:
            return []
        self.offset += len(chunk)
        lines = (self._buffer + chunk).split(b"\n")
        self._buffer = lines.pop()  # the unfinished tail, if any
        rows = []
        for raw in lines:
            if not raw.strip():
                continue
            try:
                row = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue
            if isinstance(row, dict):
                rows.append(row)
        return rows


class StatsTailer:
    """Stats rows with ``seq`` greater than ``since``, read via byte offsets.

    Wraps one :class:`JsonlTailer` over ``stats.jsonl``: a poller keeps the
    object and each ``read`` returns only rows appended since the last one,
    filtered by the run store's seq semantics (strictly increasing per run).
    """

    def __init__(self, run_dir: Path | str, since: int = -1):
        self.run_dir = Path(run_dir)
        self.since = since
        self._tailer = JsonlTailer(self.run_dir / STATS_FILE)

    @property
    def offset(self) -> int:
        """Bytes of stats.jsonl consumed so far."""
        return self._tailer.offset

    def read(self) -> list[dict]:
        rows = []
        for row in self._tailer.read():
            seq = _integer(row.get("seq"))
            if seq is not None and seq > self.since:
                rows.append(row)
        return rows


def read_stats_since(run_dir: Path | str, seq: int) -> list[dict]:
    """All stats rows with ``seq`` greater than ``seq`` (one-shot read)."""
    return StatsTailer(run_dir, since=seq).read()
