"""run_arm CLI: plan, run and record one arm on benchmark frames (Task 1.4).

Written first (TDD RED): ``run_arm`` does not exist yet. Every fixture lives
in ``tmp_path`` -- the real gold set is never opened for writing -- and the
stage registry is a dict of fake callables, so no service is touched.
"""

import hashlib
import json
import sys
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import pytest

from conftest import REPO

sys.path.insert(0, str(REPO / "scripts" / "annotation"))

WALL = datetime(2026, 12, 9, 14, 3, 22, tzinfo=timezone.utc)
SEED = 20261209
RUN_ID = "20261209T140322Z__A1__pilot__ab12cd"
CLASSES = ("person", "telehandler", "mixer")
GIT_SHA = "b" * 40

ARM = {
    "arm": "A1",
    "name": "toy_detector",
    "seed": 0,
    "stages": [
        {"stage": "detect", "service": "fake", "params": {"conf": 0.25}},
        {"stage": "fuse", "params": {"rule": "all"}},
    ],
}


# --- Fakes: no thread, no sleep, no service, no image -----------------------

class FakeClock:
    """Injected clock: every read advances by ``step`` seconds."""

    def __init__(self, mono=100.0, wall=WALL, step=0.25):
        self.mono = mono
        self.wall_time = wall
        self.step = step

    def monotonic(self):
        self.mono += self.step
        return self.mono

    def wall(self):
        return self.wall_time


class FakeProbe:
    """Injected probe; ``gpu=None`` models NVML being unavailable."""

    def __init__(self, gpu=None, cpu=35.2, ram=(18234.0, 32768.0),
                 fail=False):
        self._gpu = gpu
        self._cpu = cpu
        self._ram = ram
        self._fail = fail

    def gpu(self):
        if self._fail:
            raise RuntimeError("probe exploded")
        return self._gpu

    def cpu_pct(self):
        return self._cpu

    def ram(self):
        return self._ram

    def close(self):
        """The real probe releases NVML at exit; the fake has nothing to release."""


def _detect(ctx, boxes):
    from run_arm import Box

    return [Box("person", (1.0, 2.0, 3.0, 4.0), 0.9, ("detect",))]


def _fuse(ctx, boxes):
    return boxes


FAKE_REGISTRY = {"detect": _detect, "fuse": _fuse}


def _fake_size(path):
    return (640, 480)


# --- Benchmark fixture: 30 frames, valid lock, manifest in a known order ----

def _manifest_frames():
    frames = []
    for i in range(15):
        frames.append({
            "image": f"shared_{i:02d}.jpg",
            "sets": ["shared"],
            "states": {cls: "present" for cls in CLASSES},
        })
    for i in range(15):
        frames.append({
            "image": f"person_{i:02d}.jpg",
            "sets": ["person"],
            "states": {
                "person": "present",
                "telehandler": "present" if i < 6 else "verified absent",
                "mixer": "verified absent",
            },
        })
    return frames


@dataclass
class Bench:
    gold_dir: Path
    lock: Path
    manifest: Path
    frame_index: Path
    images: dict
    manifest_names: list
    pilot: list
    sealed: list


@pytest.fixture
def bench(tmp_path):
    from lock_benchmark import write_lock

    gold = tmp_path / "gold_set"
    gold.mkdir()
    frames = _manifest_frames()
    payloads = {
        "gold_annotation.json": {"schema_version": 1, "frames": [],
                                 "boxes": []},
        "gold_manifest.json": {"schema_version": 1, "frames": frames},
        "gold_references.json": {"schema_version": 1, "person": {},
                                 "telehandler": {}, "mixer": {}},
    }
    for name, payload in payloads.items():
        (gold / name).write_text(
            json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    lock = gold / "benchmark.lock.json"
    write_lock(gold, lock, seed=SEED)

    images = {}
    for frame in frames:
        path = tmp_path / "images" / frame["image"]
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(b"fake-jpeg")
        images[frame["image"]] = path
    frame_index = gold / "frame_index.json"
    frame_index.write_text(json.dumps({
        "schema": 1,
        "frames": {name: str(path) for name, path in images.items()},
    }), encoding="utf-8")

    split = json.loads(lock.read_text(encoding="utf-8"))["split"]
    return Bench(
        gold_dir=gold, lock=lock, manifest=gold / "gold_manifest.json",
        frame_index=frame_index, images=images,
        manifest_names=[frame["image"] for frame in frames],
        pilot=split["pilot"], sealed=split["sealed"])


def _manifest_order(names, wanted):
    wanted = set(wanted)
    return [name for name in names if name in wanted]


def _write_arm(tmp_path, payload=None):
    path = tmp_path / "arm.json"
    path.write_text(
        json.dumps(ARM if payload is None else payload, indent=2) + "\n",
        encoding="utf-8")
    return path


def _run(tmp_path, bench, *, arm=None, registry=FAKE_REGISTRY,
         frames_file=None, size_probe=_fake_size,
         out_root=None, **overrides):
    from run_arm import run_arm

    kwargs = dict(
        split="pilot",
        out_root=out_root or (tmp_path / "runs"),
        run_id=RUN_ID,
        registry=registry,
        clock=FakeClock(),
        probe=FakeProbe(),
        git_sha=GIT_SHA,
        size_probe=size_probe,
        lock_path=bench.lock,
        gold_dir=bench.gold_dir,
        frame_index_path=bench.frame_index,
        manifest_path=bench.manifest,
    )
    kwargs.update(overrides)
    return run_arm(arm or _write_arm(tmp_path), frames_file=frames_file,
                   **kwargs)


def _jsonl(path):
    return [json.loads(line) for line in
            path.read_text(encoding="utf-8").splitlines()]


def _summary(result):
    return json.loads(
        (result.run_dir / "summary.json").read_text(encoding="utf-8"))


# --- Dry run ---------------------------------------------------------------

def test_dry_run_cli_prints_dag_and_frames_and_creates_nothing(
        tmp_path, bench, capsys, monkeypatch):
    import run_arm

    monkeypatch.setattr(run_arm, "DEFAULT_LOCK", bench.lock)
    monkeypatch.setattr(run_arm, "DEFAULT_GOLD_DIR", bench.gold_dir)
    monkeypatch.setattr(run_arm, "DEFAULT_FRAME_INDEX", bench.frame_index)
    monkeypatch.setattr(run_arm, "DEFAULT_MANIFEST", bench.manifest)
    monkeypatch.setattr(run_arm, "load_registry", _no_registry)
    out_root = tmp_path / "runs"

    code = run_arm.main([
        "--arm", str(_write_arm(tmp_path)), "--split", "pilot",
        "--out-root", str(out_root), "--dry-run"])

    assert code == 0
    printed = capsys.readouterr().out
    assert "detect -> fuse" in printed
    expected = _manifest_order(bench.manifest_names, bench.pilot)
    for name in expected:
        assert name in printed
    assert not out_root.exists()


def _no_registry(registry=None):
    raise AssertionError("dry run must not load the registry")


# --- A successful two-frame run --------------------------------------------

def test_two_frame_run_writes_predictions_summary_and_stats(tmp_path, bench):
    from experiment.record import (
        validate_prediction, validate_stats, validate_summary)

    pilot = _manifest_order(bench.manifest_names, bench.pilot)
    frames_file = tmp_path / "frames.txt"
    frames_file.write_text(f"{pilot[3]}\n{pilot[1]}\n", encoding="utf-8")

    result = _run(tmp_path, bench, frames_file=frames_file)

    assert result.exit_status == "ok"
    assert result.exit_code == 0
    assert result.frames_done == 2
    assert result.frames_total == 2

    predictions = _jsonl(result.run_dir / "predictions.jsonl")
    assert [row["frame"] for row in predictions] == [pilot[3], pilot[1]]
    for row in predictions:
        validate_prediction(row)
        assert [box["sources"] for box in row["boxes"]] == [["detect"]]
    meta = json.loads(
        (result.run_dir / "run.json").read_text(encoding="utf-8"))
    assert meta["split"] == "custom"  # --frames-file overrides --split

    summary = _summary(result)
    validate_summary(summary)
    assert summary["exit_status"] == "ok"
    assert summary["exit_code"] == 0
    assert summary["frames_total"] == 2
    assert summary["frames_done"] == 2

    stats = _jsonl(result.run_dir / "stats.jsonl")
    assert stats
    for row in stats:
        validate_stats(row)


# --- A failing run --------------------------------------------------------

def _boom(ctx, boxes):
    raise RuntimeError("boom in detect")


def test_stage_exception_marks_run_failed_with_traceback(tmp_path, bench):
    from experiment.record import validate_summary

    result = _run(tmp_path, bench, registry={"detect": _boom, "fuse": _fuse})

    assert result.exit_status == "failed"
    assert result.exit_code == 1
    assert result.frames_done == 0
    summary = _summary(result)
    validate_summary(summary)
    assert summary["exit_status"] == "failed"
    assert summary["exit_code"] == 1

    events = _jsonl(result.run_dir / "events.jsonl")
    messages = [event["message"] for event in events]
    assert any("Traceback (most recent call last)" in message and
               "RuntimeError: boom in detect" in message
               for message in messages)
    assert any(event["level"] == "error" and event["stage"] == "detect"
               for event in events)
    assert _jsonl(result.run_dir / "predictions.jsonl") == []


@pytest.mark.parametrize("exc, expected_code", [
    (KeyboardInterrupt(), 130),
    (SystemExit(3), 3),
])
def test_interrupt_fails_the_summary_and_propagates(
        tmp_path, bench, exc, expected_code):
    """An interrupt must never leave summary.json claiming success."""

    def _interrupt(ctx, boxes):
        raise exc

    with pytest.raises(type(exc)):
        _run(tmp_path, bench,
             registry={"detect": _interrupt, "fuse": _fuse})

    run_dir = tmp_path / "runs" / RUN_ID
    summary = json.loads(
        (run_dir / "summary.json").read_text(encoding="utf-8"))
    assert summary["exit_status"] == "failed"
    assert summary["exit_code"] == expected_code
    assert summary["frames_done"] == 0
    events = _jsonl(run_dir / "events.jsonl")
    assert any(event["level"] == "error" for event in events)


def test_failure_on_the_second_frame_keeps_the_first_prediction(
        tmp_path, bench):
    from run_arm import Box

    frames_file = tmp_path / "frames.txt"
    frames_file.write_text(f"{bench.pilot[0]}\n{bench.pilot[1]}\n",
                           encoding="utf-8")
    calls = []

    def _fail_second(ctx, boxes):
        calls.append(ctx.frame_path)
        if len(calls) == 2:
            raise RuntimeError("boom on the second frame")
        return [Box("person", (1.0, 2.0, 3.0, 4.0), 0.9, ("detect",))]

    result = _run(tmp_path, bench, frames_file=frames_file,
                  registry={"detect": _fail_second, "fuse": _fuse})

    assert result.exit_status == "failed"
    predictions = _jsonl(result.run_dir / "predictions.jsonl")
    assert len(predictions) == 1
    assert predictions[0]["frame"] == bench.pilot[0]
    summary = _summary(result)
    assert summary["frames_done"] == 1
    assert summary["frames_total"] == 2


def test_cli_exits_nonzero_when_a_stage_raises(tmp_path, bench, monkeypatch):
    import run_arm

    monkeypatch.setattr(run_arm, "DEFAULT_LOCK", bench.lock)
    monkeypatch.setattr(run_arm, "DEFAULT_GOLD_DIR", bench.gold_dir)
    monkeypatch.setattr(run_arm, "DEFAULT_FRAME_INDEX", bench.frame_index)
    monkeypatch.setattr(run_arm, "DEFAULT_MANIFEST", bench.manifest)
    monkeypatch.setattr(run_arm, "SystemProbe", FakeProbe)
    # The service bundle is not this test's subject (see the service tests);
    # the arm's fake service name would otherwise be refused before the run.
    monkeypatch.setattr(
        run_arm, "build_services", lambda config, **kwargs: ({}, {}))
    monkeypatch.setattr(
        run_arm, "load_registry",
        lambda registry=None, **_kwargs: {"detect": _boom, "fuse": _fuse})
    out_root = tmp_path / "runs"

    code = run_arm.main([
        "--arm", str(_write_arm(tmp_path)), "--split", "pilot",
        "--out-root", str(out_root), "--run-id", RUN_ID])

    assert code == 1
    summary = json.loads(
        (out_root / RUN_ID / "summary.json").read_text(encoding="utf-8"))
    assert summary["exit_status"] == "failed"
    assert summary["exit_code"] == 1


def test_cli_exits_2_on_a_bad_arm_config(tmp_path, capsys):
    import run_arm

    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")

    code = run_arm.main(["--arm", str(bad), "--dry-run"])

    assert code == 2
    assert "run_arm:" in capsys.readouterr().err


# --- Benchmark lock gate ---------------------------------------------------

def test_benchmark_lock_failure_aborts_before_creating_run_dir(
        tmp_path, bench):
    from run_arm import BenchmarkLockError

    victim = bench.gold_dir / "gold_annotation.json"
    victim.write_text(
        victim.read_text(encoding="utf-8") + " ", encoding="utf-8")

    with pytest.raises(BenchmarkLockError):
        _run(tmp_path, bench)
    assert not (tmp_path / "runs").exists()


# --- Frame resolution ------------------------------------------------------

@pytest.mark.parametrize("split", ["pilot", "sealed", "all"])
def test_resolve_frames_follows_manifest_order(tmp_path, bench, split):
    from run_arm import resolve_frames

    frames = resolve_frames(
        split=split, lock_path=bench.lock,
        frame_index_path=bench.frame_index, manifest_path=bench.manifest)

    wanted = (bench.pilot + bench.sealed if split == "all"
              else getattr(bench, split))
    expected = _manifest_order(bench.manifest_names, wanted)
    assert [frame.name for frame in frames] == expected
    assert [frame.path for frame in frames] == [
        bench.images[name] for name in expected]
    if split == "pilot":
        assert len(frames) == 10
    if split == "sealed":
        assert len(frames) == 20


def test_frames_file_overrides_split_and_keeps_file_order(tmp_path, bench):
    from run_arm import resolve_frames

    pilot = _manifest_order(bench.manifest_names, bench.pilot)
    first, second = pilot[1], pilot[0]
    explicit = bench.images[bench.sealed[0]]
    frames_file = tmp_path / "frames.txt"
    # utf-8-sig: a BOM (PowerShell's default) must not corrupt the first name.
    frames_file.write_text(
        f"{first}\n\n{second}\n{explicit}\n", encoding="utf-8-sig")

    frames = resolve_frames(
        split="sealed", frames_file=frames_file, lock_path=bench.lock,
        frame_index_path=bench.frame_index, manifest_path=bench.manifest)

    assert [frame.name for frame in frames] == [
        first, second, bench.sealed[0]]
    assert frames[-1].path == explicit


def test_frames_file_unknown_basename_names_the_frame(tmp_path, bench):
    from run_arm import resolve_frames

    frames_file = tmp_path / "frames.txt"
    frames_file.write_text("nope_000.jpg\n", encoding="utf-8")
    with pytest.raises(ValueError, match="nope_000.jpg"):
        resolve_frames(
            split="pilot", frames_file=frames_file, lock_path=bench.lock,
            frame_index_path=bench.frame_index,
            manifest_path=bench.manifest)


def test_frames_file_duplicate_frame_is_rejected(tmp_path, bench):
    """One prediction line per frame: a repeated frame would write two."""
    from run_arm import resolve_frames

    name = bench.pilot[0]
    frames_file = tmp_path / "frames.txt"
    frames_file.write_text(f"{name}\n{name}\n", encoding="utf-8")

    with pytest.raises(ValueError, match=name):
        resolve_frames(
            split="pilot", frames_file=frames_file, lock_path=bench.lock,
            frame_index_path=bench.frame_index,
            manifest_path=bench.manifest)


def test_frames_file_with_non_utf8_encoding_names_the_file(
        tmp_path, bench):
    """PowerShell writes UTF-16 by default: never a bare codec error."""
    from run_arm import resolve_frames

    frames_file = tmp_path / "frames.txt"
    frames_file.write_text(f"{bench.pilot[0]}\n", encoding="utf-16")

    with pytest.raises(ValueError, match="frames.txt"):
        resolve_frames(
            split="pilot", frames_file=frames_file, lock_path=bench.lock,
            frame_index_path=bench.frame_index,
            manifest_path=bench.manifest)


def test_frame_index_with_non_utf8_encoding_names_the_file(
        tmp_path, bench):
    from run_arm import resolve_frames

    bench.frame_index.write_text(
        json.dumps({"frames": {}}), encoding="utf-16")

    with pytest.raises(ValueError, match="frame_index.json"):
        resolve_frames(
            split="pilot", lock_path=bench.lock,
            frame_index_path=bench.frame_index,
            manifest_path=bench.manifest)


# --- run.json metadata -----------------------------------------------------

def test_run_json_has_the_required_metadata(tmp_path, bench):
    from experiment.record import RUN_FIELDS_V2

    arm = _write_arm(tmp_path)
    result = _run(
        tmp_path, bench, arm=arm, service_labels={"detector": "fake@1"})

    meta = json.loads(
        (result.run_dir / "run.json").read_text(encoding="utf-8"))
    assert set(meta) == set(RUN_FIELDS_V2)
    assert meta["schema"] == 2
    assert meta["experiment_id"].startswith("exp-")
    assert meta["run_id"] == RUN_ID
    assert meta["arm"] == "A1"
    assert meta["config_sha256"] == hashlib.sha256(
        arm.read_bytes()).hexdigest()
    assert meta["git_sha"] == GIT_SHA
    assert meta["split"] == "pilot"
    assert meta["frames"] == _manifest_order(
        bench.manifest_names, bench.pilot)
    assert meta["benchmark_lock_sha256"] == hashlib.sha256(
        bench.lock.read_bytes()).hexdigest()
    assert meta["services"] == {"detector": "fake@1"}
    assert meta["started_at"] == "2026-12-09T14:03:22Z"
    assert meta["host"]


# --- Experiment record attachment (design 4.4) ------------------------------

def test_run_creates_and_points_at_an_experiment_record(tmp_path, bench):
    from experiment.experiments import load_experiments

    out_root = tmp_path / "runs"
    result = _run(tmp_path, bench, out_root=out_root)

    from run_arm import local_date

    records = load_experiments(out_root)
    assert len(records) == 1
    assert records[0]["split"] == "pilot"
    # FakeClock's WALL, in the host's local date (the same conversion).
    assert records[0]["date"] == local_date(WALL)
    assert records[0]["label"] == "Experiment 1"
    meta = json.loads(
        (result.run_dir / "run.json").read_text(encoding="utf-8"))
    assert meta["experiment_id"] == records[0]["experiment_id"]


def test_a_second_run_the_same_day_attaches_to_the_same_experiment(
        tmp_path, bench):
    from experiment.experiments import load_experiments

    out_root = tmp_path / "runs"
    first = _run(tmp_path, bench, out_root=out_root)
    second = _run(
        tmp_path, bench, out_root=out_root,
        run_id="20261209T150000Z__A1__pilot__ffff01")

    assert len(load_experiments(out_root)) == 1
    first_meta = json.loads(
        (first.run_dir / "run.json").read_text(encoding="utf-8"))
    second_meta = json.loads(
        (second.run_dir / "run.json").read_text(encoding="utf-8"))
    assert first_meta["experiment_id"] == second_meta["experiment_id"]


def test_explicit_experiment_refuses_a_split_mismatch_unless_allowed(
        tmp_path, bench):
    from experiment.experiments import create_experiment

    out_root = tmp_path / "runs"
    record = create_experiment(
        out_root, date="2026-12-09", split="sealed", label="Sealed batch",
        now=WALL)

    with pytest.raises(ValueError, match="allow-split-mix"):
        _run(tmp_path, bench, out_root=out_root,
             experiment=record["experiment_id"])

    result = _run(
        tmp_path, bench, out_root=out_root,
        experiment=record["experiment_id"], allow_split_mix=True)
    meta = json.loads(
        (result.run_dir / "run.json").read_text(encoding="utf-8"))
    assert meta["experiment_id"] == record["experiment_id"]


def test_date_override_creates_the_record_for_that_date(tmp_path, bench):
    from experiment.experiments import load_experiments

    out_root = tmp_path / "runs"
    _run(tmp_path, bench, out_root=out_root, experiment_date="2026-12-01")

    records = load_experiments(out_root)
    assert [record["experiment_id"] for record in records] == [
        "exp-20261201-1"]
    assert records[0]["date"] == "2026-12-01"


# --- Ordering, timing, sampler errors, registry, laziness, determinism ------

def test_predictions_are_written_in_manifest_order(tmp_path, bench):
    result = _run(tmp_path, bench)

    predictions = _jsonl(result.run_dir / "predictions.jsonl")
    assert [row["frame"] for row in predictions] == _manifest_order(
        bench.manifest_names, bench.pilot)


def test_stage_timings_are_recorded_per_stage_and_total(tmp_path, bench):
    frames_file = tmp_path / "frames.txt"
    frames_file.write_text(
        f"{bench.pilot[0]}\n", encoding="utf-8")

    result = _run(tmp_path, bench, frames_file=frames_file)

    row = _jsonl(result.run_dir / "predictions.jsonl")[0]
    # FakeClock advances 0.25 s per read: one start + one end per stage.
    assert row["timing_ms"]["detect"] == 250.0
    assert row["timing_ms"]["fuse"] == 250.0
    assert row["timing_ms"]["total"] == 500.0
    assert set(row["stages"]) == {"detect", "fuse"}
    assert row["stages"]["detect"] == {"in": 0, "out": 1}


def test_run_frame_announces_each_stage_in_order():
    """The sampler's stage must follow the stage actually executing."""
    from experiment.config import validate_arm_config
    from run_arm import FrameContext, run_frame

    stages = validate_arm_config(ARM).stages
    announced = []
    ctx = FrameContext(Path("frame.jpg"), (640, 480), "A1", 0, None)

    boxes, timing, counts = run_frame(
        ctx, stages, FAKE_REGISTRY, FakeClock(),
        on_stage=announced.append)

    assert announced == ["detect", "fuse"]
    assert set(timing) == {"detect", "fuse", "total"}
    assert set(counts) == {"detect", "fuse"}


def test_arm_name_outside_the_run_id_allowlist_is_rejected(tmp_path, bench):
    """A '.' would make the store's run-id allowlist fail obscurely."""
    arm = _write_arm(tmp_path, {**ARM, "arm": "A1.2"})

    with pytest.raises(ValueError, match="A1.2"):
        _run(tmp_path, bench, arm=arm)
    assert not (tmp_path / "runs").exists()


def test_sampler_errors_are_surfaced_as_an_event(tmp_path, bench):
    frames_file = tmp_path / "frames.txt"
    frames_file.write_text(f"{bench.pilot[0]}\n{bench.pilot[1]}\n",
                           encoding="utf-8")

    result = _run(tmp_path, bench, frames_file=frames_file,
                  probe=FakeProbe(fail=True))

    assert result.sampler_errors == 2
    events = _jsonl(result.run_dir / "events.jsonl")
    assert any(event["level"] == "warning" and
               "probe error" in event["message"] for event in events)
    assert _jsonl(result.run_dir / "stats.jsonl") == []


def test_background_sampler_writes_stats_and_stops(tmp_path, bench):
    """The CLI's real-run path: thread start, drain and clean join."""
    from experiment.record import validate_stats

    sampled = threading.Event()

    class SignalingProbe(FakeProbe):
        def gpu(self):
            sampled.set()
            return super().gpu()

    def _wait_for_sampler(ctx, boxes):
        # The sampler thread samples immediately; wait for that first row
        # instead of racing a fast fake frame loop.
        assert sampled.wait(timeout=5.0)
        return boxes

    frames_file = tmp_path / "frames.txt"
    frames_file.write_text(f"{bench.pilot[0]}\n{bench.pilot[1]}\n",
                           encoding="utf-8")

    result = _run(
        tmp_path, bench, frames_file=frames_file,
        registry={"detect": _wait_for_sampler, "fuse": _fuse},
        probe=SignalingProbe(), background_sampler=True)

    assert result.exit_status == "ok"
    stats = _jsonl(result.run_dir / "stats.jsonl")
    assert stats
    for row in stats:
        validate_stats(row)


def test_missing_stage_in_registry_is_rejected_before_the_run_dir(
        tmp_path, bench):
    with pytest.raises(ValueError, match="fuse"):
        _run(tmp_path, bench, registry={"detect": _detect})
    assert not (tmp_path / "runs").exists()


@pytest.mark.parametrize("missing", [
    "experiment.arms.registry", "experiment.arms", "experiment"])
def test_load_registry_explains_the_missing_real_registry(
        monkeypatch, missing):
    import run_arm

    def _missing():
        raise ModuleNotFoundError(
            f"No module named {missing!r}", name=missing)

    monkeypatch.setattr(run_arm, "_real_registry", _missing)
    with pytest.raises(RuntimeError, match="registry"):
        run_arm.load_registry()
    assert run_arm.load_registry(FAKE_REGISTRY) is FAKE_REGISTRY


def test_load_registry_builds_the_real_registry_from_config_and_services():
    """The real-registry path, called directly with a config and a bundle."""
    import run_arm
    from experiment.config import validate_arm_config

    class FakeDetector:
        def detect(self, image_path):
            return []

    config = validate_arm_config({
        "arm": "A1", "name": "toy", "seed": 0,
        "stages": [
            {"stage": "detect", "service": "yolo"},
            {"stage": "fuse", "params": {"rule": "all"}},
        ]})
    registry = run_arm.load_registry(
        None, config=config,
        services={"yolo": FakeDetector(),
                  "cropper": lambda frame_path, tile: frame_path})

    assert list(registry) == ["detect", "fuse"]
    assert all(callable(stage) for stage in registry.values())


def test_load_registry_does_not_mask_inner_import_errors(monkeypatch):
    """A missing dependency inside an existing registry is a real error."""
    import run_arm

    def _broken():
        raise ModuleNotFoundError("No module named 'httpx'", name="httpx")

    monkeypatch.setattr(run_arm, "_real_registry", _broken)
    with pytest.raises(ModuleNotFoundError, match="httpx"):
        run_arm.load_registry()


def test_frame_context_matches_the_section_6_2_shape():
    """Positional: (frame_path, image_size, arm, seed, services)."""
    from run_arm import FrameContext, Stage

    ctx = FrameContext(Path("frame.jpg"), (640, 480), "A1", 3, None)
    assert ctx.frame_path == Path("frame.jpg")
    assert ctx.image_size == (640, 480)
    assert (ctx.arm, ctx.seed, ctx.services) == ("A1", 3, None)
    assert Stage is not None  # the Section 6.2 callable alias is exported


def test_image_size_is_computed_eagerly_from_the_probe(tmp_path, bench):
    seen = {}
    calls = []

    def _read_size(ctx, boxes):
        seen["size"] = ctx.image_size
        return boxes

    def _size(path):
        calls.append(path)
        return (1280, 720)

    frames_file = tmp_path / "frames.txt"
    frames_file.write_text(f"{bench.pilot[0]}\n", encoding="utf-8")
    _run(tmp_path, bench, frames_file=frames_file,
         registry={"detect": _read_size, "fuse": _fuse}, size_probe=_size)

    assert seen == {"size": (1280, 720)}
    assert calls == [bench.images[bench.pilot[0]]]


def test_predictions_are_deterministic_across_runs(tmp_path, bench):
    frames_file = tmp_path / "frames.txt"
    frames_file.write_text(f"{bench.pilot[0]}\n{bench.pilot[1]}\n",
                           encoding="utf-8")
    first = _run(tmp_path, bench, frames_file=frames_file,
                 out_root=tmp_path / "runs_a")
    second = _run(tmp_path, bench, frames_file=frames_file,
                  out_root=tmp_path / "runs_b")

    assert (first.run_dir / "predictions.jsonl").read_bytes() == (
        second.run_dir / "predictions.jsonl").read_bytes()


# --- Stage provenance sidecars --------------------------------------------

def _verify_arm(tmp_path):
    """The toy arm plus a verify entry, so a recording stage can run."""
    return _write_arm(tmp_path, {
        **ARM,
        "stages": [
            {"stage": "detect", "service": "fake", "params": {"conf": 0.25}},
            {"stage": "verify", "service": "fake", "params": {}},
            {"stage": "fuse", "params": {"rule": "all"}},
        ],
    })


def test_no_sidecars_when_no_stage_records(tmp_path, bench):
    result = _run(tmp_path, bench)

    assert not (result.run_dir / "verify_boxes.jsonl").exists()
    assert not (result.run_dir / "tiles.jsonl").exists()


def test_a_recording_stage_writes_its_sidecar_without_changing_predictions(
        tmp_path, bench):
    from run_arm import Box

    frames_file = tmp_path / "frames.txt"
    frames_file.write_text(f"{bench.pilot[0]}\n", encoding="utf-8")
    arm = _verify_arm(tmp_path)

    def _plain(ctx, boxes):
        return [Box("person", (1.0, 2.0, 3.0, 4.0), 0.9, ("detect",))]

    def _recording(ctx, boxes):
        ctx.provenance.record_verify(
            cls="person", xyxy=(1.0, 2.0, 3.0, 4.0), score=0.9,
            decision="kept", reason="yes", reply='{"boom": true}')
        return _plain(ctx, boxes)

    plain = _run(
        tmp_path, bench, arm=arm, frames_file=frames_file,
        registry={"detect": _detect, "verify": _plain, "fuse": _fuse},
        out_root=tmp_path / "runs_plain")
    recorded = _run(
        tmp_path, bench, arm=arm, frames_file=frames_file,
        registry={"detect": _detect, "verify": _recording, "fuse": _fuse},
        out_root=tmp_path / "runs_recorded")

    assert (plain.run_dir / "predictions.jsonl").read_bytes() == (
        recorded.run_dir / "predictions.jsonl").read_bytes()
    assert not (plain.run_dir / "verify_boxes.jsonl").exists()
    assert _jsonl(recorded.run_dir / "verify_boxes.jsonl") == [{
        "frame": bench.pilot[0],
        "class": "person",
        "box_xyxy": [1.0, 2.0, 3.0, 4.0],
        "score": 0.9,
        "decision": "kept",
        "reason": "yes",
        "reply": '{"boom": true}',
    }]


def test_a_failing_frame_still_flushes_its_recorded_rows(tmp_path, bench):
    frames_file = tmp_path / "frames.txt"
    frames_file.write_text(f"{bench.pilot[0]}\n", encoding="utf-8")
    arm = _verify_arm(tmp_path)

    def _record_then_fail(ctx, boxes):
        ctx.provenance.record_verify(
            cls="person", xyxy=(1.0, 2.0, 3.0, 4.0), score=0.9,
            decision="kept", reason="yes")
        raise RuntimeError("vlm exploded")

    result = _run(
        tmp_path, bench, arm=arm, frames_file=frames_file,
        registry={"detect": _detect, "verify": _record_then_fail,
                  "fuse": _fuse})

    assert result.exit_status == "failed"
    rows = _jsonl(result.run_dir / "verify_boxes.jsonl")
    assert [row["reason"] for row in rows] == ["yes"]


def test_box_record_uses_the_fixed_serialization_mapping():
    from experiment.record import BOX_FIELDS
    from run_arm import Box, box_to_record

    record = box_to_record(
        Box("mixer", (1.5, 2.5, 3.5, 4.5), 0.75, ("detect", "verify")))

    assert set(record) == set(BOX_FIELDS)
    assert record == {
        "class": "mixer",
        "box_xyxy": [1.5, 2.5, 3.5, 4.5],
        "score": 0.75,
        "sources": ["detect", "verify"],
    }


def test_run_id_follows_the_plan_format():
    from run_arm import make_run_id

    assert make_run_id("A3", "pilot", wall=WALL, suffix="ab12cd") == (
        "20261209T140322Z__A3__pilot__ab12cd")
    generated = make_run_id("A3", "pilot", wall=WALL).split("__")
    assert generated[:3] == ["20261209T140322Z", "A3", "pilot"]
    assert len(generated[3]) == 6


# --- CLI service bundle (Task 7.1 prerequisite) ----------------------------

class _FakeProbe:
    """The CLI constructs SystemProbe for a real run; tests touch no hardware."""

    def close(self):
        pass


def _fake_result(tmp_path):
    from run_arm import RunResult

    return RunResult(
        run_id="r1", run_dir=tmp_path, exit_status="ok", exit_code=0,
        frames_total=1, frames_done=1, sampler_errors=0, summary={})


def test_cli_builds_the_service_bundle_and_registry_for_a1(
        tmp_path, monkeypatch):
    """main() wires the real A1 config to a detector + tile cropper."""
    import run_arm as cli

    captured = {}

    def fake_run_arm(arm_path, **kwargs):
        captured["arm_path"] = arm_path
        captured.update(kwargs)
        return _fake_result(tmp_path)

    monkeypatch.setattr(cli, "SystemProbe", lambda: _FakeProbe())
    monkeypatch.setattr(cli, "run_arm", fake_run_arm)

    code = cli.main([
        "--arm", str(REPO / "configs" / "experiments" / "a1_detector.json"),
        "--split", "pilot", "--out-root", str(tmp_path / "runs"),
        "--run-id", "r1", "--detector-url", "http://detector.test:1234",
        "--sam3-url", "http://sam3.test:5678",
    ])

    assert code == 0
    from experiment.services.detector import DetectorClient
    services = captured["services"]
    try:
        assert isinstance(services["yolo11l"], DetectorClient)
        assert services["yolo11l"].base_url == "http://detector.test:1234"
        # A1 needs no SAM3: only what the arm names is built.
        assert "sam3" not in services
        assert callable(services["cropper"])
        assert captured["service_labels"] == {
            "yolo11l": "http://detector.test:1234"}
        # The bundle is exactly what the real registry needs for A1.
        config, _sha256 = cli.load_arm_config(captured["arm_path"])
        registry = cli.load_registry(None, config=config, services=services)
        assert list(registry) == ["tile", "detect", "nms", "fuse"]
    finally:
        services["cropper"].close()


def test_cli_refuses_an_arm_service_with_no_client(
        tmp_path, monkeypatch, capsys):
    """A service name nothing wires is a clear error, never a silent None."""
    import run_arm as cli

    monkeypatch.setattr(cli, "SystemProbe", lambda: _FakeProbe())
    arm = _write_arm(tmp_path, {
        "arm": "A0", "name": "vlm_only", "seed": 0,
        "stages": [
            {"stage": "detect", "service": "vlm_propose", "params": {}},
            {"stage": "fuse", "params": {"rule": "all"}},
        ],
    })

    code = cli.main([
        "--arm", str(arm), "--split", "pilot",
        "--out-root", str(tmp_path / "runs")])

    assert code == 2
    err = capsys.readouterr().err
    assert "vlm_propose" in err
    assert "A0" in err
    assert "no wired client" in err


def test_tile_cropper_writes_a_jpeg_of_the_tile(tmp_path):
    from PIL import Image

    from run_arm import TileCropper

    frame = tmp_path / "frame.png"
    Image.new("RGB", (8, 6), (10, 20, 30)).save(frame)
    cropper = TileCropper()
    try:
        tile = cropper(frame, (2, 1, 6, 4))
        with Image.open(tile) as image:
            assert image.format == "JPEG"
            assert image.size == (4, 3)
    finally:
        cropper.close()
    assert not tile.exists()
