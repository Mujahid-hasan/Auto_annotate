"""Stats sampler: one stats.jsonl row every 2 s, plus the ETA estimate.

The sampler runs beside the frame loop, so it reads hardware only through
the ``Probe`` protocol and time only through the ``Clock`` protocol; the
concrete NVML/psutil probe lives in ``dashboard/system_probe.py`` (Task 6.2)
and tests inject fakes. Rows go to a bounded queue: on overflow the oldest
row is dropped, because a stale sample is worth less than the newest one and
the frame loop must never block on the writer.
"""
from __future__ import annotations

import statistics
import threading
import time
from collections import deque
from datetime import datetime, timezone
from queue import Empty, Full, Queue
from typing import Protocol, Sequence

# Finished-frame durations the ETA median looks at (plan 7.4).
RECENT_FRAMES = 20

# Sampler cadence and queue depth (plan 7.4: 2 s, bounded).
DEFAULT_INTERVAL_S = 2.0
QUEUE_MAXSIZE = 64


class Clock(Protocol):
    """Time source: monotonic for durations, wall for display only."""

    def monotonic(self) -> float:
        """Seconds from an arbitrary start; never goes backwards."""

    def wall(self) -> datetime:
        """Current wall time; only the ``ts`` field uses it."""


class SystemClock:
    """The real clock (plan 7.4: all durations use ``time.monotonic``)."""

    def monotonic(self) -> float:
        return time.monotonic()

    def wall(self) -> datetime:
        return datetime.now(timezone.utc)


class Probe(Protocol):
    """Hardware readings for one row; the sampler never opens a device."""

    def gpu(self) -> dict | None:
        """GPU metrics, or None when NVML is unavailable (never fake 0)."""

    def cpu_pct(self) -> float:
        """CPU load percentage."""

    def ram(self) -> tuple[float, float]:
        """(used, total) RAM in mebibytes (MiB: bytes / 1024**2)."""


def iso_z(moment: datetime) -> str:
    """Format wall time as the plan's timestamp: 2026-12-09T14:03:22Z."""
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def eta(remaining: int, recent: Sequence[float]) -> float | None:
    """Seconds left: median of recent frame durations times remaining.

    ``recent`` holds finished-frame durations in seconds; the sampler keeps
    the last ``RECENT_FRAMES``. None when no frame has finished yet, and
    ``remaining`` is clamped at zero.

    Note: plan section 7.4 says ETA is null "until two frames finished",
    but the plan's own executable test expects one duration to be enough
    (``eta(remaining=10, recent=[2.0]) == 20.0``). The test is
    authoritative, so this returns a value once one frame has finished.
    """
    if not recent:
        return None
    return statistics.median(recent) * max(remaining, 0)


def sample(seq, probe, frame_idx, frames_total, stage, *,
           clock=None, started_mono=None, eta_s=None) -> dict:
    """Assemble one stats.jsonl row (Section 6.1) from a probe and a clock.

    ``seq`` must strictly increase across a run; the caller owns it.
    ``elapsed_s`` is measured from ``started_mono`` on the monotonic clock
    (0.0 when no start is given), and ``eta_s`` is passed through as
    computed by ``eta``. ``gpu`` is the probe's value unchanged: None when
    NVML is unavailable, never a fabricated 0.
    """
    clock = SystemClock() if clock is None else clock
    mono_s = clock.monotonic()
    elapsed_s = 0.0 if started_mono is None else mono_s - started_mono
    gpu = probe.gpu()
    ram_used_mb, ram_total_mb = probe.ram()
    return {
        "seq": seq,
        "ts": iso_z(clock.wall()),
        "mono_s": mono_s,
        "frame_idx": frame_idx,
        "frames_total": frames_total,
        "stage": stage,
        "gpu": None if gpu is None else dict(gpu),
        "cpu_pct": probe.cpu_pct(),
        "ram_used_mb": ram_used_mb,
        "ram_total_mb": ram_total_mb,
        "elapsed_s": elapsed_s,
        "eta_s": eta_s,
    }


class SamplerThread(threading.Thread):
    """Daemon thread that queues one sample every ``interval`` seconds.

    ``frame_idx`` is the 0-based index of the frame in progress, so
    ``frames_total - frame_idx`` frames are still to finish. Tests never
    start the thread: they call ``_sample_once`` directly, which is the
    whole per-tick behavior.

    ``seq`` starts at 1 for every sampler and cannot be seeded: runs are
    never resumed in this experiment. A run directory is single-shot and
    immutable (``RunStore`` refuses appends once finalized), so a new
    sampler always starts a new run.
    """

    def __init__(self, probe, queue=None, clock=None,
                 interval=DEFAULT_INTERVAL_S, frames_total=0, stage=""):
        super().__init__(name="stats-sampler", daemon=True)
        self.probe = probe
        self.queue = Queue(maxsize=QUEUE_MAXSIZE) if queue is None else queue
        self.clock = SystemClock() if clock is None else clock
        self.interval = interval
        self.frame_idx = 0
        self.frames_total = frames_total
        self.stage = stage
        self.started_mono = self.clock.monotonic()
        self.seq = 0
        self.errors = 0
        self._recent = deque(maxlen=RECENT_FRAMES)
        self._stop = threading.Event()

    def set_frame(self, frame_idx, frames_total, stage) -> None:
        """Publish the frame the next sample should report."""
        self.frame_idx = frame_idx
        self.frames_total = frames_total
        self.stage = stage

    def record_frame(self, duration_s) -> None:
        """Add one finished frame duration to the ETA window."""
        self._recent.append(duration_s)

    def _remaining(self) -> int:
        """Frames still to finish, counting the one in progress."""
        return max(self.frames_total - self.frame_idx, 0)

    def _sample_once(self) -> dict:
        """Take one sample and enqueue it; on overflow drop the oldest row."""
        self.seq += 1
        row = sample(
            seq=self.seq, probe=self.probe, frame_idx=self.frame_idx,
            frames_total=self.frames_total, stage=self.stage,
            clock=self.clock, started_mono=self.started_mono,
            # Snapshot: the frame loop appends to the deque concurrently
            # and statistics.median sorts what it gets; a live deque can
            # raise "deque mutated during iteration".
            eta_s=eta(self._remaining(), list(self._recent)))
        try:
            self.queue.put_nowait(row)
        except Full:
            # The newest sample matters more than a stale one, and the
            # frame loop must never block on the writer.
            try:
                self.queue.get_nowait()
            except Empty:
                # The consumer drained it between the two calls.
                pass
            try:
                self.queue.put_nowait(row)
            except Full:
                # A concurrent producer refilled it; the newest row is
                # lost, which is preferable to blocking or crashing.
                pass
        return row

    def _tick(self) -> None:
        """One guarded sampling step: a probe error never kills the thread.

        Hardware probes can fail transiently (driver reset, psutil
        error). The error is swallowed and counted in ``errors``; the next
        tick samples again, so an hours-long run keeps its stats stream.
        """
        try:
            self._sample_once()
        except Exception:
            self.errors += 1

    def stop(self) -> None:
        """Ask the thread to exit after the current wait."""
        self._stop.set()

    def run(self) -> None:
        while not self._stop.is_set():
            self._tick()
            self._stop.wait(self.interval)
