#!/usr/bin/env python3
"""Run one experiment arm over benchmark frames (Task 1.4).

The runner is the only writer of a run directory: it verifies the benchmark
lock first, resolves the selected frames in gold-manifest order, runs the
arm's stage DAG per frame through an injectable registry, and records
predictions, stats, events and a final summary through
``experiment.record.RunStore``.

Everything external is injectable: ``registry`` (stage name -> callable),
``services`` (the run's service bundle, handed to the real registry and to
the stages), ``clock`` and ``probe``
(the stats sampler's time and hardware sources), ``size_probe`` (image size)
and ``git_sha``. Tests pass fakes; the CLI builds the real service bundle
from the arm config (``build_services``: detector, SAM3, VLM and the tile
cropper, each only when a stage names it) and passes the real registry and
probe.

``summary.json`` follows the run store schema: ``exit_status`` is the
symbolic outcome ("ok" | "failed") and ``exit_code`` the process exit code.

Beside the required artifacts the runner also feeds the optional stage
provenance sidecars (``verify_boxes.jsonl``, ``tiles.jsonl``): each frame is
flushed in a ``finally``, so a crash keeps what the stages already recorded.
They are additive - ``predictions.jsonl`` is unchanged by them.
"""
from __future__ import annotations

import argparse
import atexit
import hashlib
import json
import platform
import shutil
import subprocess
import sys
import tempfile
import traceback
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from queue import Empty
from typing import Callable, Mapping, Sequence

from experiment.config import ArmConfig, StageConfig, validate_arm_config
from experiment.experiments import resolve_experiment
from experiment.record import (
    RUN_ID_PATTERN, ProvenanceRecorder, RunExistsError, RunStore,
    SUMMARY_SCHEMA_VERSION)
from experiment.stages import Box, FrameContext, Stage
from experiment.stats import SamplerThread, SystemClock, iso_z
from lock_benchmark import DEFAULT_BASE as DEFAULT_GOLD_DIR
from lock_benchmark import DEFAULT_OUT as DEFAULT_LOCK
from verify_benchmark import check as check_benchmark

ROOT = Path(__file__).resolve().parents[2]
# This script is launched from scripts/annotation, so the repo root - where
# the dashboard package lives - is not on sys.path; add it for the probe.
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dashboard.system_probe import SystemProbe  # noqa: E402

DEFAULT_FRAME_INDEX = DEFAULT_GOLD_DIR / "frame_index.json"
DEFAULT_MANIFEST = DEFAULT_GOLD_DIR / "gold_manifest.json"
DEFAULT_OUT_ROOT = ROOT / "reports" / "experiments"

SPLITS = ("pilot", "sealed", "all")
# Recorded in run.json when --frames-file overrides the benchmark split.
# "custom" is outside the pilot|sealed|all vocabulary of --split: it labels
# an explicit frame list, not a benchmark split.
CUSTOM_SPLIT = "custom"


class BenchmarkLockError(RuntimeError):
    """The benchmark lock no longer matches the gold set: refuse to run."""


class StageFailed(RuntimeError):
    """A stage raised; carries the stage name for the event log."""

    def __init__(self, stage: str, frame: str, cause: BaseException):
        super().__init__(f"stage {stage!r} failed on frame {frame!r}: {cause}")
        self.stage = stage
        self.frame = frame


# --- Stage interface (plan Section 6.2) --------------------------------------
# Box, FrameContext and Stage live in experiment.stages and are imported at
# the top; the import re-exports them, so ``from run_arm import Box`` keeps
# working for existing callers and tests.

def box_to_record(box: Box) -> dict:
    """Serialize a box with the plan's fixed mapping: cls/xyxy/sources."""
    return {
        "class": box.cls,
        "box_xyxy": list(box.xyxy),
        "score": box.score,
        "sources": list(box.sources),
    }


def _image_size(path: Path) -> tuple[int, int]:
    """(width, height) from the image header; PIL reads no pixels for this."""
    from PIL import Image

    with Image.open(path) as image:
        return image.size


# --- Planning: config, benchmark lock, frames --------------------------------

@dataclass(frozen=True)
class Frame:
    """One resolved benchmark frame: manifest basename + absolute path."""

    name: str
    path: Path


@dataclass(frozen=True)
class Plan:
    """A resolved run, before anything is created or executed.

    ``split`` is the benchmark split (pilot|sealed|all) or "custom" when
    --frames-file overrides it; "custom" is outside that vocabulary and
    only labels an explicit frame list in run.json.
    """

    config: ArmConfig
    config_sha256: str
    split: str
    frames: tuple[Frame, ...]


@dataclass(frozen=True)
class RunResult:
    """What one executed run recorded."""

    run_id: str
    run_dir: Path
    exit_status: str  # "ok" | "failed"
    exit_code: int
    frames_total: int
    frames_done: int
    sampler_errors: int
    summary: dict


def _load_json(path: str | Path) -> dict:
    """Read one JSON object, naming the file in every error."""
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError(f"{path}: cannot read JSON: {exc}") from exc
    except UnicodeDecodeError as exc:
        raise ValueError(f"{path}: not UTF-8 text: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path}: invalid JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise ValueError(
            f"{path}: expected a JSON object, got {type(payload).__name__}")
    return payload


def load_arm_config(path: str | Path) -> tuple[ArmConfig, str]:
    """Read and validate an arm config file; also return its sha256."""
    raw = Path(path).read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"{path}: invalid JSON: {exc}") from exc
    return validate_arm_config(payload), digest


def verify_lock(lock_path: str | Path, gold_dir: str | Path) -> None:
    """Refuse to run unless the benchmark lock matches the gold set."""
    problems = check_benchmark(lock_path, gold_dir)
    if problems:
        detail = "\n".join(f"  - {problem}" for problem in problems)
        raise BenchmarkLockError(
            f"benchmark verification failed for {lock_path}:\n{detail}")


def _frame_index(path: str | Path) -> dict[str, Path]:
    """Read frame_index.json: manifest basename -> absolute image path."""
    payload = _load_json(path)
    frames = payload.get("frames")
    if not isinstance(frames, dict):
        raise ValueError(f"{path}: frames: expected an object, got {frames!r}")
    index: dict[str, Path] = {}
    for name, value in frames.items():
        if not isinstance(value, str) or not value:
            raise ValueError(
                f"{path}: frames.{name}: expected a path string, "
                f"got {value!r}")
        index[name] = Path(value)
    return index


def _split_basenames(lock: dict, split: str, lock_path) -> list[str]:
    """The lock's basenames for one split (pilot + sealed for "all")."""
    section = lock.get("split")
    if not isinstance(section, dict):
        raise ValueError(
            f"{lock_path}: split: expected an object, got {section!r}")
    parts = ("pilot", "sealed") if split == "all" else (split,)
    names: list[str] = []
    for part in parts:
        values = section.get(part)
        if not isinstance(values, list):
            raise ValueError(
                f"{lock_path}: split.{part}: expected a list, got {values!r}")
        for value in values:
            if not isinstance(value, str):
                raise ValueError(
                    f"{lock_path}: split.{part}: expected strings, "
                    f"got {value!r}")
        names.extend(values)
    return names


def _frame(name: str, index: dict[str, Path], frame_index_path) -> Frame:
    path = index.get(name)
    if path is None:
        raise ValueError(f"frame {name!r}: missing from {frame_index_path}")
    return Frame(name=name, path=path)


def _frames_from_file(path: Path, index: dict[str, Path],
                      frame_index_path) -> list[Frame]:
    """One frame per line, basename or path, kept in the file's order.

    A frame listed twice is rejected: run_arm owns the store's
    one-prediction-line-per-frame invariant.
    """
    try:
        # utf-8-sig tolerates the BOM PowerShell writes by default.
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError as exc:
        raise ValueError(f"{path}: cannot read frames file: {exc}") from exc
    except UnicodeDecodeError as exc:
        raise ValueError(f"{path}: not UTF-8 text: {exc}") from exc
    frames: list[Frame] = []
    seen: dict[str, int] = {}
    for lineno, line in enumerate(lines, 1):
        text = line.strip()
        if not text:
            continue
        where = f"{path}:{lineno}"
        candidate = Path(text)
        if candidate.name == text:
            frame = _frame(text, index, frame_index_path)
        elif candidate.is_file():
            frame = Frame(name=candidate.name, path=candidate.resolve())
        else:
            raise ValueError(f"{where}: frame file not found: {candidate}")
        if frame.name in seen:
            raise ValueError(
                f"{where}: duplicate frame {frame.name!r}; already listed "
                f"on line {seen[frame.name]}")
        seen[frame.name] = lineno
        frames.append(frame)
    if not frames:
        raise ValueError(f"{path}: no frames listed")
    return frames


def resolve_frames(*, split: str, lock_path, frame_index_path, manifest_path,
                   frames_file=None) -> list[Frame]:
    """Resolve the frames to run, deterministically and in order.

    Split frames keep the gold manifest's order (the order predictions are
    written in); an explicit frames file keeps its own line order. A bare
    basename resolves through frame_index.json, a path is used as given.
    """
    if split not in SPLITS:
        raise ValueError(
            f"split: expected one of {', '.join(SPLITS)}, got {split!r}")
    index = _frame_index(frame_index_path)
    if frames_file is not None:
        return _frames_from_file(Path(frames_file), index, frame_index_path)

    lock = _load_json(lock_path)
    wanted = set(_split_basenames(lock, split, lock_path))
    manifest = _load_json(manifest_path)
    entries = manifest.get("frames")
    if not isinstance(entries, list):
        raise ValueError(
            f"{manifest_path}: frames: expected a list, got {entries!r}")
    names: list[str] = []
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(
                entry.get("image"), str):
            raise ValueError(
                f"{manifest_path}: frames: expected objects with an "
                f"'image' string, got {entry!r}")
        names.append(entry["image"])
    names = list(dict.fromkeys(names))  # manifest order, no repeats

    missing = sorted(wanted - set(names))
    if missing:
        raise ValueError(
            f"{lock_path}: split {split!r} names frames not in "
            f"{manifest_path}: {', '.join(missing)}")
    return [_frame(name, index, frame_index_path)
            for name in names if name in wanted]


def _check_run_id_token(kind: str, value: str) -> None:
    """Reject a token the run store's run-id allowlist would refuse later."""
    if not RUN_ID_PATTERN.fullmatch(value):
        raise ValueError(
            f"{kind}: {value!r} cannot appear in a run id; expected to "
            f"match {RUN_ID_PATTERN.pattern!r}")


def build_plan(*, arm_path, split="pilot", frames_file=None,
               lock_path=DEFAULT_LOCK, gold_dir=DEFAULT_GOLD_DIR,
               frame_index_path=DEFAULT_FRAME_INDEX,
               manifest_path=DEFAULT_MANIFEST) -> Plan:
    """Load the arm, verify the benchmark lock, then resolve its frames."""
    config, config_sha256 = load_arm_config(arm_path)
    _check_run_id_token("arm", config.arm)
    verify_lock(lock_path, gold_dir)
    frames = resolve_frames(
        split=split, frames_file=frames_file, lock_path=lock_path,
        frame_index_path=frame_index_path, manifest_path=manifest_path)
    recorded_split = CUSTOM_SPLIT if frames_file is not None else split
    return Plan(config=config, config_sha256=config_sha256,
                split=recorded_split, frames=tuple(frames))


def format_plan(plan: Plan) -> list[str]:
    """Dry-run text: the stage DAG in config order, then the frame list."""
    dag = " -> ".join(stage.stage for stage in plan.config.stages)
    lines = [
        f"arm {plan.config.arm} ({plan.config.name}) "
        f"seed {plan.config.seed}",
        f"split {plan.split}",
        f"stages: {dag}",
        f"frames ({len(plan.frames)}):",
    ]
    lines.extend(f"  {frame.name}" for frame in plan.frames)
    return lines


def local_date(moment: datetime) -> str:
    """The dashboard host's local date for a UTC moment (``YYYY-MM-DD``).

    The owner reads the experiment pages on this host, so the experiment a
    run joins is keyed by the local date - the same conversion the dashboard's
    ``experiment_view.time_label`` applies to a run's ``started_at``.
    """
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone().date().isoformat()


def make_run_id(arm: str, split: str, *, wall: datetime | None = None,
                suffix: str | None = None) -> str:
    """Plan format: 20261209T140322Z__A3__pilot__ab12cd."""
    moment = datetime.now(timezone.utc) if wall is None else wall
    stamp = moment.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    tail = uuid.uuid4().hex[:6] if suffix is None else suffix
    return f"{stamp}__{arm}__{split}__{tail}"


def _git_sha() -> str:
    """HEAD of this repo; empty when git is unavailable (never fatal)."""
    try:
        done = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True,
            text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout.strip() if done.returncode == 0 else ""


# --- Registry ----------------------------------------------------------------

def _real_registry(config: ArmConfig | None = None,
                   services=None) -> Mapping[str, Stage]:
    """Build the real stage registry for one run.

    The registry is per-run by design - ``track`` keeps one frame of
    state in its stage object - so it is built from the run's arm config
    and service bundle, never shared between runs.
    """
    from experiment.arms.registry import build_registry

    if config is None:
        raise RuntimeError(
            "the real stage registry is built per run and needs the arm "
            "config; pass registry={stage_name: callable}")
    return build_registry(config, services)


REGISTRY_MODULE = "experiment.arms.registry"


def _missing_registry() -> RuntimeError:
    return RuntimeError(
        "no stage registry is available: cannot import "
        "experiment.arms.registry; pass registry={stage_name: callable}")


def load_registry(registry=None, *, config: ArmConfig | None = None,
                  services=None) -> Mapping[str, Stage]:
    """Return the injected registry, or build the real one for this run.

    The real registry is a per-run factory (``experiment.arms.registry
    .build_registry``): it needs the arm config and the service bundle,
    so a call without them is refused with a clear error instead of
    inventing stages. Only a missing registry module itself means "not
    built": an import error raised inside an existing registry is a real
    error and surfaces unchanged.
    """
    if registry is not None:
        return registry
    try:
        if config is None:
            return _real_registry()
        return _real_registry(config, services)
    except ModuleNotFoundError as exc:
        name = exc.name or ""
        if name and (REGISTRY_MODULE == name
                     or REGISTRY_MODULE.startswith(name + ".")):
            raise _missing_registry() from exc
        raise


def _require_stages(config: ArmConfig, registry: Mapping[str, Stage]) -> None:
    """Refuse an arm whose DAG names a stage the registry lacks."""
    missing = [stage.stage for stage in config.stages
               if stage.stage not in registry]
    if missing:
        raise ValueError(
            f"registry: no callable for stage {missing[0]!r}; arm "
            f"{config.arm} needs {', '.join(missing)}")


# --- Execution ---------------------------------------------------------------

class _Events:
    """Append-only events.jsonl writer with its own increasing sequence."""

    def __init__(self, store: RunStore, clock):
        self.store = store
        self.clock = clock
        self.seq = 0

    def emit(self, level: str, stage: str | None, message: str) -> None:
        self.store.append_event({
            "seq": self.seq,
            "ts": iso_z(self.clock.wall()),
            "level": level,
            "stage": stage,
            "message": message,
        })
        self.seq += 1


def _checked_boxes(stage: str, produced) -> list[Box]:
    """Enforce the Stage contract: a list of Box, nothing else."""
    if not isinstance(produced, list):
        raise TypeError(
            f"stage {stage!r}: expected a list of Box, "
            f"got {type(produced).__name__}")
    for box in produced:
        if not isinstance(box, Box):
            raise TypeError(f"stage {stage!r}: expected Box, got {box!r}")
    return produced


def run_frame(ctx: FrameContext, stages: Sequence[StageConfig],
              registry: Mapping[str, Stage], clock,
              on_stage: Callable[[str], None] | None = None,
              on_result: Callable[
                  [str, list[Box], list[Box], dict, float], None] | None = None
              ) -> tuple[list[Box], dict, dict]:
    """Run the arm's stages in config order on one frame.

    Returns (boxes, timing_ms, stage_counts). Stage counts are what the
    runner can observe without inventing stage internals: in/out box
    counts, plus any side counts the stage recorded on
    ``ctx.stage_counts`` (e.g. ``tighten_failed``). ``on_stage`` is told
    each stage name just before it runs, so the sampler reports the stage
    actually executing. ``on_result`` is told each stage's name, input
    boxes, output boxes, merged counts and elapsed milliseconds just after
    it ran - the single-image runner records its per-stage trace through
    it; run_arm passes nothing. A stage exception is re-raised as
    ``StageFailed`` with the stage name, so the run can attribute it in
    events.jsonl.
    """
    boxes: list[Box] = []
    timing: dict[str, float] = {}
    counts: dict[str, dict] = {}
    for stage_config in stages:
        name = stage_config.stage
        if on_stage is not None:
            on_stage(name)
        function = registry[name]
        incoming = list(boxes)
        count_in = len(boxes)
        started = clock.monotonic()
        try:
            produced = function(ctx, boxes)
            boxes = _checked_boxes(name, produced)
        except Exception as exc:
            raise StageFailed(name, ctx.frame_path.name, exc) from exc
        elapsed = clock.monotonic() - started
        timing[name] = round(max(elapsed, 0.0) * 1000.0, 3)
        # A stage's side counts merge with the runner-observed in/out; the
        # runner's keys win when a stage reuses them.
        counts[name] = {
            **ctx.stage_counts.get(name, {}),
            "in": count_in,
            "out": len(boxes),
        }
        if on_result is not None:
            on_result(name, incoming, list(boxes), counts[name], timing[name])
    timing["total"] = round(sum(timing.values()), 3)
    return boxes, timing, counts


def _stage_notifier(sampler, index: int, frames_total: int):
    """Callback that keeps the sampler's stage in sync with the DAG."""
    if sampler is None:
        return None
    return lambda stage: sampler.set_frame(index, frames_total, stage)


def _drain(sampler: SamplerThread, store: RunStore) -> float:
    """Write queued stats rows; return the peak VRAM seen in them."""
    peak = 0.0
    while True:
        try:
            row = sampler.queue.get_nowait()
        except Empty:
            return peak
        store.append_stats(row)
        if row["gpu"] is not None:
            peak = max(peak, row["gpu"]["mem_used_mb"])


def _interrupt_code(exc: BaseException) -> int:
    """Process code for an interrupt: 130 for Ctrl-C, else SystemExit's."""
    if isinstance(exc, KeyboardInterrupt):
        return 130
    code = getattr(exc, "code", 1)
    if isinstance(code, int) and not isinstance(code, bool) and code >= 0:
        return code
    return 1


def run_arm(
        arm_path, *, split="pilot", frames_file=None,
        out_root=DEFAULT_OUT_ROOT, dry_run=False, run_id=None,
        registry=None, services=None, service_labels=None, clock=None,
        probe=None, background_sampler=False, size_probe=None, git_sha=None,
        lock_path=DEFAULT_LOCK, gold_dir=DEFAULT_GOLD_DIR,
        frame_index_path=DEFAULT_FRAME_INDEX,
        manifest_path=DEFAULT_MANIFEST,
        experiment: str | None = None, experiment_label: str | None = None,
        new_experiment: bool = False, experiment_date: str | None = None,
        allow_split_mix: bool = False) -> RunResult | Plan:
    """Plan one arm and either return the plan (dry run) or execute it.

    Dry runs create nothing and touch no registry or service: the caller
    formats the returned ``Plan``. A real run creates one immutable run
    directory and always finishes it with a summary, even when a stage
    raises. Stats are sampled once per frame inline (deterministic with an
    injected clock and probe); ``background_sampler=True`` additionally
    runs the real ``SamplerThread`` at its 2 s cadence.

    A real run also attaches to an explicit experiment record (design 4.4):
    ``experiment`` names an existing id, ``experiment_label`` or
    ``new_experiment`` creates one, and with none of them the newest record
    for (local date, split) is used or created. ``experiment_date`` overrides
    that local date for creation/auto-attach; ``allow_split_mix`` is the
    explicit override for attaching to an experiment of another split.
    """
    plan = build_plan(
        arm_path=arm_path, split=split, frames_file=frames_file,
        lock_path=lock_path, gold_dir=gold_dir,
        frame_index_path=frame_index_path, manifest_path=manifest_path)
    if dry_run:
        return plan

    clock = SystemClock() if clock is None else clock
    registry = load_registry(
        registry, config=plan.config, services=services)
    _require_stages(plan.config, registry)
    if run_id is None:
        run_id = make_run_id(
            plan.config.arm, plan.split, wall=clock.wall())

    # The experiment record is written before the run directory, so run.json
    # can carry its id. A run that then fails to start leaves an empty
    # experiment behind - harmless and visible (0 runs).
    experiment_record = resolve_experiment(
        out_root, date=experiment_date or local_date(clock.wall()),
        split=plan.split, experiment_id=experiment, label=experiment_label,
        new=new_experiment, allow_split_mix=allow_split_mix,
        created_by="scripts/annotation/run_arm.py")

    store = RunStore.create(out_root, run_id, {
        "experiment_id": experiment_record["experiment_id"],
        "arm": plan.config.arm,
        "config_sha256": plan.config_sha256,
        "git_sha": _git_sha() if git_sha is None else git_sha,
        "split": plan.split,
        "frames": [frame.name for frame in plan.frames],
        "benchmark_lock_sha256": hashlib.sha256(
            Path(lock_path).read_bytes()).hexdigest(),
        "services": dict(service_labels or {}),
        "started_at": iso_z(clock.wall()),
        "host": platform.node() or "unknown",
    })

    # Optional sidecars (verify_boxes.jsonl, tiles.jsonl): the stages record
    # through the frame context, the loop below flushes each frame in a
    # finally so a crash keeps everything already recorded.
    provenance = ProvenanceRecorder(store.run_dir)
    events = _Events(store, clock)
    events.emit(
        "info", None,
        f"run {run_id}: {len(plan.frames)} frame(s), arm {plan.config.arm}, "
        f"split {plan.split}")
    sampler = (None if probe is None
               else SamplerThread(probe, clock=clock,
                                  frames_total=len(plan.frames)))
    stage_ms = {stage.stage: 0.0 for stage in plan.config.stages}
    frames_done = 0
    peak_vram = 0.0
    sampler_errors = 0
    status = "ok"
    exit_code = 0
    pending: BaseException | None = None
    started = clock.monotonic()
    thread_started = False
    try:
        if sampler is not None and background_sampler:
            sampler.start()
            thread_started = True
        for index, frame in enumerate(plan.frames):
            image_size = (size_probe or _image_size)(frame.path)
            context = FrameContext(
                frame.path, image_size, plan.config.arm, plan.config.seed,
                services, provenance=provenance)
            frame_started = clock.monotonic()
            if sampler is not None:
                sampler.set_frame(
                    index, len(plan.frames), plan.config.stages[0].stage)
                if not background_sampler:
                    # stats.py designates the per-tick path as the seam; it
                    # runs without a thread here, so the row is deterministic.
                    sampler._tick()
                    peak_vram = max(peak_vram, _drain(sampler, store))
            provenance.begin_frame(frame.name)
            try:
                boxes, timing, counts = run_frame(
                    context, plan.config.stages, registry, clock,
                    on_stage=_stage_notifier(
                        sampler, index, len(plan.frames)))
            finally:
                provenance.flush_frame()
            store.append_prediction({
                "frame": frame.name,
                "arm": plan.config.arm,
                "seed": plan.config.seed,
                "boxes": [box_to_record(box) for box in boxes],
                "timing_ms": timing,
                "stages": counts,
            })
            if sampler is not None:
                sampler.record_frame(clock.monotonic() - frame_started)
                if background_sampler:
                    peak_vram = max(peak_vram, _drain(sampler, store))
            frames_done += 1
            for name, milliseconds in timing.items():
                if name in stage_ms:
                    stage_ms[name] += milliseconds
    except StageFailed as exc:
        status = "failed"
        exit_code = 1
        events.emit("error", exc.stage, traceback.format_exc())
    except (KeyboardInterrupt, SystemExit) as exc:
        # The finally below still records the failure, then the interrupt
        # is re-raised: an interrupted run never claims success.
        status = "failed"
        exit_code = _interrupt_code(exc)
        pending = exc
        events.emit("error", None, traceback.format_exc())
    except Exception:
        status = "failed"
        exit_code = 1
        events.emit("error", None, traceback.format_exc())
    finally:
        if sampler is not None:
            sampler.stop()
            if thread_started:
                sampler.join(timeout=sampler.interval + 1.0)
            peak_vram = max(peak_vram, _drain(sampler, store))
            sampler_errors = sampler.errors
            if sampler_errors:
                events.emit(
                    "warning", None,
                    f"stats sampler swallowed {sampler_errors} "
                    "probe error(s)")
        summary = {
            "schema": SUMMARY_SCHEMA_VERSION,
            "run_id": run_id,
            "frames_total": len(plan.frames),
            "frames_done": frames_done,
            # GPU-seconds are not measurable before the services exist
            # (Phase 2); the field stays 0.0 rather than a guess.
            "gpu_s_total": 0.0,
            "wall_s_total": max(clock.monotonic() - started, 0.0),
            "peak_vram_mb": peak_vram,
            "stage_ms": stage_ms,
            # Per-class candidate/accepted counts need stage side outputs;
            # the Stage signature returns boxes only, so Phase 3 may add a
            # channel for them before this map is filled.
            "per_class": {},
            "exit_status": status,
            "exit_code": exit_code,
        }
        events.emit(
            "info", None,
            f"run finished: {status} (exit {summary['exit_code']})")
        store.write_summary(summary)

    if pending is not None:
        raise pending
    return RunResult(
        run_id=run_id, run_dir=store.run_dir, exit_status=status,
        exit_code=exit_code,
        frames_total=len(plan.frames), frames_done=frames_done,
        sampler_errors=sampler_errors, summary=summary)


# --- Services ----------------------------------------------------------------

# Experiment service endpoints (docs/experiments/services.md). The VLM URL
# is not repeated here: vlm.py already owns it through the VLM_SERVER
# environment variable.
DEFAULT_DETECTOR_URL = "http://192.168.55.23:8092"
DEFAULT_SAM3_URL = "http://192.168.55.23:8091"

# Arm config service names that get a real client. A service outside this
# set is refused (A0's vlm_propose has no detector-shaped client yet).
WIRED_SERVICES = ("yolo11l", "sam3", "vlm")


class TileCropper:
    """detect's tile cropper: one tile as a JPEG file the detector can read.

    The detect stage needs a path per tile; the file only has to live for
    the detector call, but the cropper cannot know when that call ends, so
    every tile of one run goes into one run-scoped temp directory that is
    removed at interpreter exit (or by ``close()``).
    """

    def __init__(self):
        self._dir = Path(tempfile.mkdtemp(prefix="autoannot-tiles-"))
        self._seq = 0
        atexit.register(self.close)

    def __call__(self, frame_path: Path, tile) -> Path:
        from PIL import Image

        x1, y1, x2, y2 = tile
        with Image.open(frame_path) as image:
            crop = image.convert("RGB").crop((x1, y1, x2, y2))
        self._seq += 1
        path = self._dir / f"tile_{self._seq:05d}.jpg"
        crop.save(path, format="JPEG", quality=95)
        return path

    def close(self) -> None:
        shutil.rmtree(self._dir, ignore_errors=True)


def build_services(
        config: ArmConfig, *,
        detector_url: str = DEFAULT_DETECTOR_URL,
        sam3_url: str = DEFAULT_SAM3_URL,
        cropper_factory: Callable[[], object] = TileCropper,
) -> tuple[dict[str, object], dict[str, str]]:
    """Build the service bundle one arm needs, and its run.json labels.

    Only the clients the arm's stages actually name are constructed, so an
    arm that never touches SAM3 does not need it reachable. A service name
    with no wired client is refused here, naming the arm and the service -
    never a silent None. The ``cropper`` collaborator is added whenever a
    ``detect`` stage needs tiles; ``cropper_factory`` is the test seam
    (``TileCropper`` for the CLI).
    """
    needed: list[str] = []
    for stage in config.stages:
        if stage.service is not None and stage.service not in needed:
            needed.append(stage.service)

    services: dict[str, object] = {}
    labels: dict[str, str] = {}
    for name in needed:
        if name == "yolo11l":
            from experiment.services.detector import DetectorClient

            services[name] = DetectorClient(detector_url)
            labels[name] = detector_url
        elif name == "sam3":
            from experiment.services.sam3 import Sam3Client

            services[name] = Sam3Client(sam3_url)
            labels[name] = sam3_url
        elif name == "vlm":
            import vlm
            from experiment.services.vlm_client import VlmVerifier

            services[name] = VlmVerifier()
            labels[name] = vlm.SERVER
        else:
            raise ValueError(
                f"arm {config.arm}: stage service {name!r} has no wired "
                f"client (wired: {', '.join(WIRED_SERVICES)})")
    if any(stage.stage == "detect" for stage in config.stages):
        services["cropper"] = cropper_factory()
    return services, labels


# --- CLI ---------------------------------------------------------------------

def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arm", required=True, help="arm config JSON file")
    parser.add_argument("--split", choices=SPLITS, default="pilot")
    parser.add_argument(
        "--frames-file",
        help="explicit frames, one per line (basename or path); "
             "overrides --split")
    parser.add_argument("--out-root", default=str(DEFAULT_OUT_ROOT))
    parser.add_argument(
        "--run-id", help="run directory name (generated when omitted)")
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--experiment", metavar="ID",
        help="attach this run to an existing experiment record")
    group.add_argument(
        "--experiment-label", metavar="TEXT",
        help="create an experiment with this label")
    group.add_argument(
        "--new-experiment", action="store_true",
        help="create an experiment with the next automatic label")
    parser.add_argument(
        "--date", metavar="YYYY-MM-DD",
        help="local date for the experiment (default: today on this host)")
    parser.add_argument(
        "--allow-split-mix", action="store_true",
        help="attach to an experiment of another split anyway")
    parser.add_argument(
        "--dry-run", action="store_true",
        help="print the resolved stage DAG and frames; create nothing")
    parser.add_argument(
        "--detector-url", default=DEFAULT_DETECTOR_URL,
        help="YOLO11l detector base URL (default: %(default)s)")
    parser.add_argument(
        "--sam3-url", default=DEFAULT_SAM3_URL,
        help="SAM3 base URL (default: %(default)s)")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Thin CLI: parse, plan (verifying the lock), then dry-run or execute."""
    args = _parse_args(argv)
    if args.date and args.experiment:
        print("run_arm: --date cannot be combined with --experiment",
              file=sys.stderr)
        return 2
    probe = None if args.dry_run else SystemProbe()
    if probe is not None:
        # NVML's init is reference-counted; release it at interpreter exit.
        atexit.register(probe.close)
    try:
        services = service_labels = None
        if not args.dry_run:
            # The CLI is the one caller that knows the arm file and the
            # endpoints; it builds the bundle the real registry needs.
            config, _sha256 = load_arm_config(args.arm)
            services, service_labels = build_services(
                config, detector_url=args.detector_url,
                sam3_url=args.sam3_url)
        result = run_arm(
            args.arm, split=args.split, frames_file=args.frames_file,
            out_root=args.out_root, dry_run=args.dry_run,
            run_id=args.run_id, registry=None, services=services,
            service_labels=service_labels, clock=None,
            probe=probe,
            background_sampler=True, lock_path=DEFAULT_LOCK,
            gold_dir=DEFAULT_GOLD_DIR,
            frame_index_path=DEFAULT_FRAME_INDEX,
            manifest_path=DEFAULT_MANIFEST,
            experiment=args.experiment,
            experiment_label=args.experiment_label,
            new_experiment=args.new_experiment,
            experiment_date=args.date,
            allow_split_mix=args.allow_split_mix)
    except (RunExistsError, ValueError, RuntimeError, OSError) as exc:
        print(f"run_arm: {exc}", file=sys.stderr)
        return 2
    if isinstance(result, Plan):
        for line in format_plan(result):
            print(line)
        return 0
    print(f"run {result.run_id}: {result.exit_status} "
          f"({result.frames_done}/{result.frames_total} frames)")
    return result.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
