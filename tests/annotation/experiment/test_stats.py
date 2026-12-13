"""Stats sampler and ETA (Task 1.3).

Written first (TDD RED): ``experiment.stats`` does not exist yet. The
sampler is exercised through injected fakes only - a fake clock, a fake
probe and a real bounded ``queue.Queue`` - so no test starts a thread or
sleeps.
"""

import json
import queue
import sys
from datetime import datetime, timezone

from conftest import REPO

sys.path.insert(0, str(REPO / "scripts" / "annotation"))

GPU = {"util_pct": 87, "mem_used_mb": 15234, "mem_total_mb": 24564,
       "temp_c": 71, "power_w": 220.4}

WALL = datetime(2026, 12, 9, 14, 3, 22, tzinfo=timezone.utc)

RUN_ID = "20261209T140322Z__A3__pilot__ab12cd"

RUN_META = {
    "experiment_id": "exp-20261209-1",
    "arm": "A3",
    "config_sha256": "a" * 64,
    "git_sha": "b" * 40,
    "split": "pilot",
    "frames": ["20260907_010840__3391786.jpg"],
    "benchmark_lock_sha256": "c" * 64,
    "services": {"detector": "yolo11l@9090"},
    "started_at": "2026-12-09T14:03:22Z",
    "host": "ws-01",
}


class FakeClock:
    """Injected clock: fixed monotonic and wall time."""

    def __init__(self, mono=100.0, wall=WALL):
        self.mono = mono
        self.wall_time = wall

    def monotonic(self):
        return self.mono

    def wall(self):
        return self.wall_time


class FakeProbe:
    """Injected probe; ``gpu=None`` models NVML being unavailable."""

    def __init__(self, gpu=GPU, cpu=35.2, ram=(18234, 32768)):
        self._gpu = gpu
        self._cpu = cpu
        self._ram = ram

    def gpu(self):
        return self._gpu

    def cpu_pct(self):
        return self._cpu

    def ram(self):
        return self._ram


# --- The plan's three tests, verbatim ---------------------------------------

def test_eta_uses_median_of_recent_durations():
    from experiment.stats import eta

    assert eta(remaining=10, recent=[1.0, 3.0, 1.0]) == 10 * 1.0


def test_eta_is_none_before_two_frames():
    from experiment.stats import eta

    assert eta(remaining=10, recent=[]) is None
    assert eta(remaining=10, recent=[2.0]) == 20.0


def test_sample_row_has_required_keys():
    from experiment.stats import sample

    row = sample(seq=1, probe=FakeProbe(), frame_idx=0, frames_total=10,
                 stage="detect")

    assert set(row) >= {"seq", "ts", "mono_s", "gpu", "cpu_pct",
                        "ram_used_mb", "elapsed_s", "eta_s"}


# --- Additional behavior ----------------------------------------------------

def test_eta_with_a_single_duration():
    """One finished frame is enough for an estimate (the plan's test)."""
    from experiment.stats import eta

    assert eta(remaining=3, recent=[2.5]) == 7.5


def test_gpu_unavailable_passes_through_as_none():
    from experiment.stats import sample

    row = sample(seq=1, probe=FakeProbe(gpu=None), frame_idx=0,
                 frames_total=10, stage="detect")

    assert row["gpu"] is None


def test_wall_timestamp_comes_from_injected_clock():
    from experiment.stats import sample

    wall = datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
    clock = FakeClock(mono=42.5, wall=wall)

    row = sample(seq=1, probe=FakeProbe(), frame_idx=0, frames_total=10,
                 stage="detect", clock=clock)

    assert row["ts"] == "2026-01-02T03:04:05Z"
    assert row["mono_s"] == 42.5


def test_sampler_drops_the_oldest_row_on_overflow():
    from experiment.stats import SamplerThread

    rows = queue.Queue(maxsize=2)
    sampler = SamplerThread(probe=FakeProbe(), queue=rows,
                            clock=FakeClock(), interval=2.0)

    returned = [sampler._sample_once() for _ in range(3)]

    assert [row["seq"] for row in returned] == [1, 2, 3]
    assert rows.qsize() == 2
    kept = [rows.get_nowait(), rows.get_nowait()]
    assert [row["seq"] for row in kept] == [2, 3]


def test_sampled_row_is_accepted_by_run_store(tmp_path):
    from experiment.record import RunStore
    from experiment.stats import sample

    store = RunStore.create(tmp_path / "runs", RUN_ID, dict(RUN_META))
    clock = FakeClock(mono=112.5)

    store.append_stats(sample(
        seq=1, probe=FakeProbe(), frame_idx=0, frames_total=10,
        stage="detect", clock=clock, started_mono=100.0, eta_s=12.0))
    store.append_stats(sample(
        seq=2, probe=FakeProbe(gpu=None), frame_idx=1, frames_total=10,
        stage="detect", clock=clock, started_mono=100.0, eta_s=None))

    lines = (store.run_dir / "stats.jsonl").read_text(
        encoding="utf-8").splitlines()
    rows = [json.loads(line) for line in lines]
    assert [row["seq"] for row in rows] == [1, 2]
    assert rows[0]["elapsed_s"] == 12.5
    assert rows[0]["eta_s"] == 12.0
    assert rows[1]["gpu"] is None


# --- Review fixes: races, probe failures and the default queue --------------

def test_eta_gets_a_snapshot_of_the_live_window(monkeypatch):
    """The frame loop may append while eta runs: never hand it the deque."""
    from experiment import stats

    seen = {}

    def spy(remaining, recent):
        seen["recent"] = recent
        return None

    monkeypatch.setattr(stats, "eta", spy)
    sampler = stats.SamplerThread(probe=FakeProbe(), queue=queue.Queue(),
                                  clock=FakeClock())
    sampler.record_frame(1.5)

    sampler._sample_once()

    assert seen["recent"] == [1.5]
    assert type(seen["recent"]) is list


class RaceQueue:
    """put_nowait finds the queue full once; get_nowait finds it empty."""

    def __init__(self):
        self.puts = 0
        self.gets = 0

    def put_nowait(self, row):
        self.puts += 1
        if self.puts == 1:
            raise queue.Full

    def get_nowait(self):
        self.gets += 1
        raise queue.Empty


def test_overflow_race_does_not_kill_the_sampler():
    """A consumer draining between put and get must not raise Empty."""
    from experiment.stats import SamplerThread

    rows = RaceQueue()
    sampler = SamplerThread(probe=FakeProbe(), queue=rows,
                            clock=FakeClock())

    sampler._sample_once()

    assert rows.gets == 1
    assert rows.puts == 2  # the retry after the empty get


def test_probe_error_does_not_stop_sampling():
    """A transient probe failure is swallowed; the next tick samples."""
    from experiment.stats import SamplerThread

    class FlakyProbe(FakeProbe):
        def __init__(self):
            super().__init__()
            self.calls = 0

        def gpu(self):
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError("driver reset")
            return GPU

    rows = queue.Queue()
    probe = FlakyProbe()
    sampler = SamplerThread(probe=probe, queue=rows, clock=FakeClock())

    sampler._tick()  # the error is swallowed
    sampler._tick()  # and sampling continues

    assert probe.calls == 2
    assert rows.qsize() == 1
    assert sampler.errors == 1


def test_sampler_defaults_to_a_bounded_queue():
    from experiment.stats import QUEUE_MAXSIZE, SamplerThread

    sampler = SamplerThread(probe=FakeProbe(), clock=FakeClock())

    assert isinstance(sampler.queue, queue.Queue)
    assert sampler.queue.maxsize == QUEUE_MAXSIZE


def test_recorded_frame_duration_reaches_eta_s():
    from experiment.stats import SamplerThread

    sampler = SamplerThread(probe=FakeProbe(), queue=queue.Queue(),
                            clock=FakeClock(), frames_total=10)
    sampler.set_frame(frame_idx=2, frames_total=10, stage="verify")
    sampler.record_frame(2.0)
    sampler.record_frame(4.0)

    row = sampler._sample_once()

    # median(2, 4) = 3 s per frame, 8 frames left (10 - 2)
    assert row["eta_s"] == 24.0
