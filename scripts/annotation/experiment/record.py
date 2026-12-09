"""Immutable run store: one directory of schema-validated artifacts.

A run directory is append-only. ``run.json`` is written once when the run is
created, the JSONL streams (``predictions.jsonl``, ``stats.jsonl``,
``events.jsonl``) only ever grow, and ``summary.json`` is written exactly once
at the end with an atomic replace. Every artifact is validated against the
schema constants below before it is written and serialized as canonical JSON
(``sort_keys=True``) with ``\\n`` line endings, so a run directory is
byte-deterministic on Windows and safe to hash.
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path

# --- Schema constants (Section 6.1 of the plan) -----------------------------

RUN_SCHEMA_VERSION = 1

# run.json: exact top-level fields, no others.
RUN_FIELDS = (
    "schema", "run_id", "arm", "config_sha256", "git_sha", "split", "frames",
    "benchmark_lock_sha256", "services", "started_at", "host",
)

# predictions.jsonl: one record per frame, in manifest order. The Box
# serialization mapping is fixed: cls -> "class", xyxy -> "box_xyxy",
# sources -> "sources"; any other field name is rejected.
PREDICTION_FIELDS = ("frame", "arm", "seed", "boxes", "timing_ms", "stages")
BOX_FIELDS = ("class", "box_xyxy", "score", "sources")

# stats.jsonl: one sampler row every 2 s, seq strictly increasing. gpu is
# null when NVML is unavailable (plan 7.4: never a fake 0) and eta_s is null
# until two frames have finished.
STATS_FIELDS = (
    "seq", "ts", "mono_s", "frame_idx", "frames_total", "stage", "gpu",
    "cpu_pct", "ram_used_mb", "ram_total_mb", "elapsed_s", "eta_s",
)
GPU_FIELDS = ("util_pct", "mem_used_mb", "mem_total_mb", "temp_c", "power_w")

# events.jsonl: minimal log stream, seq strictly increasing; stage is null
# for run-level events.
EVENT_FIELDS = ("seq", "ts", "level", "stage", "message")
EVENT_LEVELS = ("debug", "info", "warning", "error")

# summary.json: written once, atomically, when the run is over.
SUMMARY_FIELDS = (
    "schema", "run_id", "frames_total", "frames_done", "gpu_s_total",
    "wall_s_total", "peak_vram_mb", "stage_ms", "per_class", "exit_status",
)

# The append-only streams created with the run; summary.json is final.
STREAMS = ("predictions.jsonl", "stats.jsonl", "events.jsonl")


class RunExistsError(Exception):
    """Raised when a run directory already exists."""


# --- Validation helpers -----------------------------------------------------

def _object(where: str, value: object, fields: tuple[str, ...]) -> dict:
    """Require exactly ``fields``; reject unknown and missing keys."""
    if not isinstance(value, dict):
        raise ValueError(f"{where}: expected an object, got {value!r}")
    unknown = sorted(set(value) - set(fields))
    if unknown:
        raise ValueError(
            f"{where}: unknown field {unknown[0]!r}; "
            + f"allowed: {', '.join(fields)}")
    missing = [name for name in fields if name not in value]
    if missing:
        raise ValueError(f"{where}: missing required field {missing[0]!r}")
    return value


def _map(where: str, value: object) -> dict:
    """Require an open-ended JSON object (string keys, any field names)."""
    if not isinstance(value, dict):
        raise ValueError(f"{where}: expected an object, got {value!r}")
    for key in value:
        if not isinstance(key, str):
            raise ValueError(
                f"{where}: expected string keys, got {key!r}")
    return value


def _integer(where: str, value: object, minimum: int | None = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{where}: expected an integer, got {value!r}")
    if minimum is not None and value < minimum:
        raise ValueError(
            f"{where}: expected an integer >= {minimum}, got {value!r}")
    return value


def _number(where: str, value: object,
            minimum: float | None = None) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{where}: expected a number, got {value!r}")
    if not math.isfinite(value):
        raise ValueError(f"{where}: expected a finite number, got {value!r}")
    if minimum is not None and value < minimum:
        raise ValueError(
            f"{where}: expected a number >= {minimum}, got {value!r}")
    return value


def _text(where: str, value: object) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{where}: expected a string, got {value!r}")
    return value


def _list(where: str, value: object) -> list:
    if not isinstance(value, list):
        raise ValueError(f"{where}: expected a list, got {value!r}")
    return value


def _number_map(where: str, value: object) -> dict:
    _map(where, value)
    for key, item in value.items():
        _number(f"{where}.{key}", item)
    return value


def _text_map(where: str, value: object) -> dict:
    _map(where, value)
    for key, item in value.items():
        _text(f"{where}.{key}", item)
    return value


# --- Artifact validators ----------------------------------------------------

def validate_run_meta(payload: dict) -> dict:
    """Validate the run.json payload written by ``RunStore.create``."""
    _object("run.json", payload, RUN_FIELDS)
    _integer("run.json.schema", payload["schema"], minimum=1)
    _text("run.json.run_id", payload["run_id"])
    _text("run.json.arm", payload["arm"])
    _text("run.json.config_sha256", payload["config_sha256"])
    _text("run.json.git_sha", payload["git_sha"])
    _text("run.json.split", payload["split"])
    for index, frame in enumerate(_list("run.json.frames", payload["frames"])):
        _text(f"run.json.frames[{index}]", frame)
    _text_map("run.json.services", payload["services"])
    _text("run.json.started_at", payload["started_at"])
    _text("run.json.host", payload["host"])
    return payload


def validate_prediction(record: dict) -> dict:
    """Validate one predictions.jsonl record against the fixed mapping."""
    _object("prediction", record, PREDICTION_FIELDS)
    _text("prediction.frame", record["frame"])
    _text("prediction.arm", record["arm"])
    _integer("prediction.seed", record["seed"])
    for index, box in enumerate(_list("prediction.boxes", record["boxes"])):
        where = f"prediction.boxes[{index}]"
        _object(where, box, BOX_FIELDS)
        _text(f"{where}.class", box["class"])
        xyxy = _list(f"{where}.box_xyxy", box["box_xyxy"])
        if len(xyxy) != 4:
            raise ValueError(
                f"{where}.box_xyxy: expected 4 numbers, got {len(xyxy)}")
        for axis, value in enumerate(xyxy):
            _number(f"{where}.box_xyxy[{axis}]", value)
        _number(f"{where}.score", box["score"], minimum=0.0)
        for src_index, source in enumerate(
                _list(f"{where}.sources", box["sources"])):
            _text(f"{where}.sources[{src_index}]", source)
    _number_map("prediction.timing_ms", record["timing_ms"])
    for stage, counts in _map("prediction.stages",
                              record["stages"]).items():
        _number_map(f"prediction.stages.{stage}", counts)
    return record


def validate_stats(row: dict) -> dict:
    """Validate one stats.jsonl sampler row."""
    _object("stats", row, STATS_FIELDS)
    _integer("stats.seq", row["seq"])
    _text("stats.ts", row["ts"])
    _number("stats.mono_s", row["mono_s"])
    _integer("stats.frame_idx", row["frame_idx"])
    _integer("stats.frames_total", row["frames_total"])
    _text("stats.stage", row["stage"])
    gpu = row["gpu"]
    if gpu is not None:  # null when NVML is unavailable (plan 7.4)
        _object("stats.gpu", gpu, GPU_FIELDS)
        _number("stats.gpu.util_pct", gpu["util_pct"], minimum=0.0)
        _number("stats.gpu.mem_used_mb", gpu["mem_used_mb"])
        _number("stats.gpu.mem_total_mb", gpu["mem_total_mb"])
        _number("stats.gpu.temp_c", gpu["temp_c"])
        _number("stats.gpu.power_w", gpu["power_w"], minimum=0.0)
    _number("stats.cpu_pct", row["cpu_pct"], minimum=0.0)
    _number("stats.ram_used_mb", row["ram_used_mb"])
    _number("stats.ram_total_mb", row["ram_total_mb"])
    _number("stats.elapsed_s", row["elapsed_s"])
    if row["eta_s"] is not None:  # null until two frames finished (7.4)
        _number("stats.eta_s", row["eta_s"])
    return row


def validate_event(event: dict) -> dict:
    """Validate one events.jsonl log event."""
    _object("event", event, EVENT_FIELDS)
    _integer("event.seq", event["seq"])
    _text("event.ts", event["ts"])
    level = _text("event.level", event["level"])
    if level not in EVENT_LEVELS:
        raise ValueError(
            f"event.level: unknown level {level!r}; expected one of "
            + ", ".join(EVENT_LEVELS))
    if event["stage"] is not None:
        _text("event.stage", event["stage"])
    _text("event.message", event["message"])
    return event


def validate_summary(summary: dict) -> dict:
    """Validate the final summary.json payload."""
    _object("summary.json", summary, SUMMARY_FIELDS)
    _integer("summary.json.schema", summary["schema"], minimum=1)
    _text("summary.json.run_id", summary["run_id"])
    _integer("summary.json.frames_total", summary["frames_total"])
    _integer("summary.json.frames_done", summary["frames_done"])
    _number("summary.json.gpu_s_total", summary["gpu_s_total"], minimum=0.0)
    _number("summary.json.wall_s_total", summary["wall_s_total"], minimum=0.0)
    _number("summary.json.peak_vram_mb", summary["peak_vram_mb"], minimum=0.0)
    _number_map("summary.json.stage_ms", summary["stage_ms"])
    for name, counts in _map("summary.json.per_class",
                             summary["per_class"]).items():
        where = f"summary.json.per_class.{name}"
        _object(where, counts, ("candidates", "accepted"))
        _integer(f"{where}.candidates", counts["candidates"])
        _integer(f"{where}.accepted", counts["accepted"])
    _integer("summary.json.exit_status", summary["exit_status"], minimum=None)
    return summary


# --- Writing ----------------------------------------------------------------

def _canonical(payload: dict) -> str:
    """Canonical JSON exactly as the plan fixes it: sorted keys."""
    return json.dumps(payload, sort_keys=True)


def _write_json(path: Path, payload: dict) -> None:
    """Write one JSON document, LF-terminated, never CRLF."""
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(_canonical(payload) + "\n")


def _ends_with_lf(path: Path) -> bool:
    with open(path, "rb") as handle:
        handle.seek(-1, os.SEEK_END)
        return handle.read(1) == b"\n"


def _append_line(path: Path, payload: dict) -> None:
    """Append one canonical JSON line to a JSONL stream."""
    with open(path, "a", encoding="utf-8", newline="\n") as handle:
        if path.stat().st_size and not _ends_with_lf(path):
            # A crash left a torn final line without its newline: separate it
            # instead of gluing the next record onto it.
            handle.write("\n")
        handle.write(_canonical(payload) + "\n")


def _last_seq(path: Path) -> int:
    """Last complete ``seq`` in a JSONL stream, or -1 when there is none.

    A half-written final line (a crash during append) is skipped, not fatal.
    """
    if not path.exists():
        return -1
    last = -1
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            seq = row.get("seq") if isinstance(row, dict) else None
            if (isinstance(seq, int) and not isinstance(seq, bool)
                    and seq > last):
                last = seq
    return last


class RunStore:
    """One run directory: metadata, append-only streams, one summary."""

    def __init__(self, run_dir: Path):
        self.run_dir = Path(run_dir)
        self._last_seq = {
            "stats.jsonl": _last_seq(self.run_dir / "stats.jsonl"),
            "events.jsonl": _last_seq(self.run_dir / "events.jsonl"),
        }
        self._summary_written = (self.run_dir / "summary.json").exists()

    @classmethod
    def create(cls, out_root: Path | str, run_id: str,
               run_meta: dict) -> "RunStore":
        """Create ``out_root/run_id`` and write its run.json.

        ``run_meta`` carries every run.json field except ``schema`` and
        ``run_id``, which are set here. An existing run directory is refused
        with ``RunExistsError``: a run is never reopened for creation.
        """
        if not isinstance(run_id, str) or not run_id:
            raise ValueError(
                f"run_id: expected a non-empty string, got {run_id!r}")
        if not isinstance(run_meta, dict):
            raise ValueError(
                f"run_meta: expected an object, got {run_meta!r}")
        reserved = sorted({"schema", "run_id"} & set(run_meta))
        if reserved:
            raise ValueError(
                f"run_meta: {reserved[0]!r} is set by RunStore.create")
        payload = {"schema": RUN_SCHEMA_VERSION, "run_id": run_id, **run_meta}
        validate_run_meta(payload)

        out_root = Path(out_root)
        out_root.mkdir(parents=True, exist_ok=True)
        run_dir = out_root / run_id
        try:
            run_dir.mkdir()
        except FileExistsError as exc:
            raise RunExistsError(
                f"{run_dir}: run directory already exists") from exc

        _write_json(run_dir / "run.json", payload)
        for name in STREAMS:
            (run_dir / name).touch()
        return cls(run_dir)

    @classmethod
    def open(cls, run_dir: Path | str) -> "RunStore":
        """Reopen an existing run directory, e.g. to keep appending."""
        run_dir = Path(run_dir)
        if not (run_dir / "run.json").is_file():
            raise FileNotFoundError(
                f"{run_dir / 'run.json'}: not a run directory")
        return cls(run_dir)

    def append_prediction(self, record: dict) -> None:
        """Append one frame's predictions (manifest order, no seq)."""
        validate_prediction(record)
        _append_line(self.run_dir / "predictions.jsonl", record)

    def append_stats(self, row: dict) -> None:
        """Append one sampler row; its ``seq`` must strictly increase."""
        validate_stats(row)
        self._require_seq("stats.jsonl", row["seq"])
        _append_line(self.run_dir / "stats.jsonl", row)
        self._last_seq["stats.jsonl"] = row["seq"]

    def append_event(self, event: dict) -> None:
        """Append one log event; its ``seq`` must strictly increase."""
        validate_event(event)
        self._require_seq("events.jsonl", event["seq"])
        _append_line(self.run_dir / "events.jsonl", event)
        self._last_seq["events.jsonl"] = event["seq"]

    def _require_seq(self, name: str, seq: int) -> None:
        last = self._last_seq[name]
        if seq <= last:
            raise ValueError(
                f"{name}.seq: expected a value greater than {last}, got {seq}")

    def write_summary(self, summary: dict) -> None:
        """Write summary.json once, atomically (tmp file + ``os.replace``)."""
        validate_summary(summary)
        final = self.run_dir / "summary.json"
        if self._summary_written or final.exists():
            raise RuntimeError(f"{final}: summary was already written")
        tmp = self.run_dir / "summary.json.tmp"
        _write_json(tmp, summary)
        os.replace(tmp, final)
        self._summary_written = True
