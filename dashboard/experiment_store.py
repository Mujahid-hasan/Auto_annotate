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

Tailing: ``stats.jsonl`` and ``events.jsonl`` are seq streams read through
byte-offset tailers (``JsonlTailer`` / ``StatsTailer``). Their seqs start
differently - stats at 1 (the sampler owns seq 1 upward), events at 0 (the
runner's first event is seq 0) - so an ``events?since=`` endpoint must
default to ``-1``, never ``0``, or it silently drops the first event.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

RUN_FILE = "run.json"
SUMMARY_FILE = "summary.json"
STATS_FILE = "stats.jsonl"

# The lifecycle states a run directory can express (P1 chips minus the
# controller-only "queued" and "dropped").
STATUS_RUNNING = "running"
STATUS_DONE = "done"
STATUS_FAILED = "failed"

# Bytes read from the end of a stats file to find its last complete row.
TAIL_CHUNK = 8192


# --- Small tolerant readers -------------------------------------------------

def _read_json_object(path: Path) -> dict | None:
    """One JSON object, or None when it is missing, unreadable or not one.

    ``utf-8-sig``: a BOM is tolerated (the repo convention for files that may
    be edited or produced by Windows tools); JSON written by the run store has
    none.
    """
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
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
    """One run directory as the dashboard sees it (a P1 table row).

    ``run_id`` is the directory name - the run's identity on disk, which is
    what a request maps back to a directory - not the copy stored in
    ``run.json``.
    """

    run_id: str
    run_dir: Path
    arm: str
    split: str
    status: str                     # one of STATUS_*
    started_at: str | None
    frames_done: int
    frames_total: int
    elapsed_s: float | None
    eta_s: float | None
    stage: str | None
    exit_code: int | None


def _last_line(path: Path) -> bytes | None:
    """The last newline-terminated line of a file, read from its end.

    Reads one bounded ``TAIL_CHUNK`` window and grows it only when that
    window holds no full line (a pathologically long line), so a large log
    costs a few KB, not a full parse. Returns None for a missing file or a
    file with no complete line.
    """
    try:
        with open(path, "rb") as handle:
            handle.seek(0, os.SEEK_END)
            size = handle.tell()
            window = min(TAIL_CHUNK, size)
            while window:
                start = size - window
                handle.seek(start)
                data = handle.read(window)
                end = data.rfind(b"\n")
                if end >= 0:
                    begin = data.rfind(b"\n", 0, end)
                    if begin >= 0:
                        return data[begin + 1:end]
                    if start == 0:
                        return data[:end]
                if start == 0:
                    return None
                window = min(window * 2, size)
    except OSError:
        return None
    return None


def last_jsonl_row(path: Path | str) -> dict | None:
    """The last complete JSON object line, read from a bounded tail.

    Shared by the stats and predictions streams: a torn last line (the writer
    is mid-append) is ignored, and only a file with no complete line in the
    tail falls back to the tolerant forward scan of ``JsonlTailer``.
    """
    path = Path(path)
    line = _last_line(path)
    if line is not None:
        try:
            row = json.loads(line.decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            row = None
        if isinstance(row, dict):
            return row
    rows = JsonlTailer(path).read()
    return rows[-1] if rows else None


def _last_stats_row(run_dir: Path) -> dict | None:
    """The last complete stats row, without reading the whole file."""
    return last_jsonl_row(run_dir / STATS_FILE)


def _status(summary: dict | None) -> str:
    """The P1 status; only an explicit ``ok`` summary is ``done``.

    The run store's enum is ok|failed and ``score_arm.py`` gates on exactly
    ``ok``, so a summary with a failed, missing or unknown exit_status never
    shows a done chip.
    """
    if summary is None:
        return STATUS_RUNNING
    return STATUS_DONE if summary.get("exit_status") == "ok" else STATUS_FAILED


def read_run(run_dir: Path | str) -> RunInfo | None:
    """Read one run directory; None when it is not a run (no usable run.json).

    A summary, when present, wins over the live stats row and the stats file
    is not read at all: the summary carries the final counts and exit code.
    While the run is still writing, the last stats row supplies frames
    done/total, elapsed, ETA and current stage. A summary that exists but
    cannot be read is reported ``failed``: the run ended, but nothing claims
    it succeeded.
    """
    run_dir = Path(run_dir)
    meta = _read_json_object(run_dir / RUN_FILE)
    if meta is None:
        return None
    summary_path = run_dir / SUMMARY_FILE
    summary = _read_json_object(summary_path)
    summary_unreadable = summary is None and summary_path.exists()
    last = {} if summary is not None else (_last_stats_row(run_dir) or {})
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
        status=STATUS_FAILED if summary_unreadable else _status(summary),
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
    across two writes is still read correctly; ``\\r\\n`` endings and a BOM are
    tolerated (``utf-8-sig`` per line).

    Assumes the file only grows. The run store may repair a torn tail by
    truncating it (``record._repair_tail``): if that happens after this
    tailer consumed the torn bytes, the buffered fragment never completes
    and the one row it would have become is lost - the stream does not
    repeat or corrupt later rows. Not thread-safe: keep one tailer per
    poller (one per SSE client or request loop).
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
                row = json.loads(raw.decode("utf-8-sig"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue
            if isinstance(row, dict):
                rows.append(row)
        return rows


class StatsTailer:
    """Stats rows with ``seq`` greater than ``since``, read via byte offsets.

    Wraps one :class:`JsonlTailer` over ``stats.jsonl``: a poller keeps the
    object and each ``read`` returns only rows appended since the last one,
    filtered by the run store's seq semantics (strictly increasing per run,
    starting at 1). ``since`` defaults to -1 so every row is returned.

    For the ``stats?since=`` endpoint (Task 6.3): keep one StatsTailer per
    run (per poller) in the router and read it on each request, instead of
    calling :func:`read_stats_since` - that helper starts at byte 0 every
    time. One tailer per poller, never shared (see JsonlTailer).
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
    """All stats rows with ``seq`` greater than ``seq`` (one-shot read).

    Re-reads the file from byte 0, so it is for one-off requests only: the
    polling endpoint must hold a :class:`StatsTailer` per run instead (see
    its docstring).
    """
    return StatsTailer(run_dir, since=seq).read()


def last_stats_row(run_dir: Path | str) -> dict | None:
    """The last complete stats row, read from a bounded tail (one-shot).

    Public because the run-detail endpoint needs exactly one row; reading the
    whole stream for it would repeat the bounded-tail logic.
    """
    return _last_stats_row(Path(run_dir))
