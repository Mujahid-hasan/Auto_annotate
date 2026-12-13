"""Immutable run store: one directory of schema-validated artifacts.

A run directory is append-only. ``run.json`` is written once when the run is
created, the JSONL streams (``predictions.jsonl``, ``stats.jsonl``,
``events.jsonl``) only ever grow, and ``summary.json`` is written exactly once
at the end with an atomic replace. Every artifact is validated against the
schema constants below before it is written and serialized as canonical JSON
(``sort_keys=True``) with ``\\n`` line endings, so a run directory is
byte-deterministic on Windows and safe to hash.

Two OPTIONAL sidecars sit beside those required artifacts:
``verify_boxes.jsonl`` (one row per box the verify stage evaluated) and
``tiles.jsonl`` (one row per frame the detect stage tiled). They are written
by the stages through :class:`ProvenanceRecorder`, buffered per frame and
flushed per frame, so a crash keeps every completed frame. They are additive:
``predictions.jsonl`` still keeps only surviving boxes, an old run simply
lacks them, and a reader must treat a missing sidecar as "not recorded",
never as an empty stage. Their schemas are the constants and validators
below (``VERIFY_ROW_FIELDS`` / ``TILE_ROW_FIELDS``); see
``docs/experiments/run-sidecars.md`` for the contract.
"""
from __future__ import annotations

import json
import math
import os
import re
import shutil
from pathlib import Path

# --- Schema constants (Section 6.1 of the plan) -----------------------------

# Schema 2 adds ``experiment_id`` (the explicit experiment record pointer).
# Schema 1 run.json files stay valid and are never rewritten: run.json is
# immutable and hashed by results.json.
RUN_SCHEMA_VERSION = 2

# Run ids name one directory under out_root. The dashboard accepts the same
# grammar when it takes a run id from a query string, so writer and reader
# must agree on it.
RUN_ID_PATTERN = re.compile(r"^[0-9A-Za-z_-]+$")

# Experiment ids name one registry record: exp-YYYYMMDD-N.
EXPERIMENT_ID_PATTERN = re.compile(r"^exp-[0-9]{8}-[0-9]{1,3}$")

# run.json schema 1: exact top-level fields, no others.
RUN_FIELDS = (
    "schema", "run_id", "arm", "config_sha256", "git_sha", "split", "frames",
    "benchmark_lock_sha256", "services", "started_at", "host",
)
# run.json schema 2: the same fields plus the experiment pointer.
RUN_FIELDS_V2 = RUN_FIELDS + ("experiment_id",)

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

# summary.json: written once, atomically, when the run is over. exit_status
# is the symbolic outcome ("ok" | "failed"), exit_code the process code. It
# has its own schema: the run.json bump to 2 changed no summary field.
SUMMARY_SCHEMA_VERSION = 1
SUMMARY_FIELDS = (
    "schema", "run_id", "frames_total", "frames_done", "gpu_s_total",
    "wall_s_total", "peak_vram_mb", "stage_ms", "per_class", "exit_status",
    "exit_code",
)
EXIT_STATUSES = ("ok", "failed")

# The append-only streams created with the run; summary.json is final.
STREAMS = ("predictions.jsonl", "stats.jsonl", "events.jsonl")

# --- Optional stage-provenance sidecars -------------------------------------
# Additive artifacts written by the stages through ProvenanceRecorder. They
# are not part of STREAMS: an old run lacks them, and a run that never ran a
# recording stage never creates them (a missing file means "not recorded").

VERIFY_SIDECAR = "verify_boxes.jsonl"
TILES_SIDECAR = "tiles.jsonl"
SIDECARS = (VERIFY_SIDECAR, TILES_SIDECAR)

# verify_boxes.jsonl: one row per box the verify stage evaluated. reply is a
# bounded, image-free excerpt (at most REPLY_MAX_CHARS): the parsed VLM
# answers as canonical JSON, the error text for verify_error, or "" when the
# VLM was never asked (score_gate, no_spec).
VERIFY_ROW_FIELDS = (
    "frame", "class", "box_xyxy", "score", "decision", "reason", "reply")
VERIFY_DECISIONS = ("kept", "dropped")
VERIFY_REASONS = (
    "score_gate", "clear_negative", "ambiguous", "verify_error", "no_spec",
    "yes")
REPLY_MAX_CHARS = 200

# tiles.jsonl: one row per frame the detect stage tiled. windows is the
# [x, y, w, h] list in frame pixels, row by row, top-left first.
TILE_ROW_FIELDS = ("frame", "image_size", "tile_size", "overlap", "windows")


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


def _number(where: str, value: object, minimum: float | None = None,
            maximum: float | None = None) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{where}: expected a number, got {value!r}")
    if not math.isfinite(value):
        raise ValueError(f"{where}: expected a finite number, got {value!r}")
    if minimum is not None and value < minimum:
        raise ValueError(
            f"{where}: expected a number >= {minimum}, got {value!r}")
    if maximum is not None and value > maximum:
        raise ValueError(
            f"{where}: expected a number <= {maximum}, got {value!r}")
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
    """Validate a run.json payload: schema 1 (legacy) or schema 2.

    Schema 1 keeps exactly the original 11 fields. Schema 2 adds
    ``experiment_id``, a non-empty pointer to a registry record. Any other
    schema is refused: a reader must never guess what a newer file means.
    """
    if not isinstance(payload, dict):
        raise ValueError(f"run.json: expected an object, got {payload!r}")
    schema = payload.get("schema")
    if (isinstance(schema, bool) or not isinstance(schema, int)
            or schema not in (1, 2)):
        raise ValueError(
            f"run.json.schema: unsupported schema {schema!r}; expected 1 or 2")
    _object("run.json", payload, RUN_FIELDS if schema == 1 else RUN_FIELDS_V2)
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
    if schema == 2:
        experiment_id = _text(
            "run.json.experiment_id", payload["experiment_id"])
        if not EXPERIMENT_ID_PATTERN.fullmatch(experiment_id):
            raise ValueError(
                "run.json.experiment_id: expected to match "
                f"{EXPERIMENT_ID_PATTERN.pattern!r}, got {experiment_id!r}")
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
        _number(f"{where}.score", box["score"], minimum=0.0, maximum=1.0)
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
    frames_total = _integer(
        "summary.json.frames_total", summary["frames_total"])
    frames_done = _integer("summary.json.frames_done", summary["frames_done"])
    if frames_done > frames_total:
        raise ValueError(
            "summary.json.frames_done: expected <= frames_total "
            f"({frames_total}), got {frames_done}")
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
    exit_status = _text(
        "summary.json.exit_status", summary["exit_status"])
    if exit_status not in EXIT_STATUSES:
        raise ValueError(
            f"summary.json.exit_status: unknown status {exit_status!r}; "
            "expected one of " + ", ".join(EXIT_STATUSES))
    _integer("summary.json.exit_code", summary["exit_code"])
    return summary


def validate_verify_row(row: dict) -> dict:
    """Validate one optional verify_boxes.jsonl provenance row."""
    _object("verify_boxes", row, VERIFY_ROW_FIELDS)
    _text("verify_boxes.frame", row["frame"])
    _text("verify_boxes.class", row["class"])
    xyxy = _list("verify_boxes.box_xyxy", row["box_xyxy"])
    if len(xyxy) != 4:
        raise ValueError(
            f"verify_boxes.box_xyxy: expected 4 numbers, got {len(xyxy)}")
    for axis, value in enumerate(xyxy):
        _number(f"verify_boxes.box_xyxy[{axis}]", value)
    _number("verify_boxes.score", row["score"], minimum=0.0, maximum=1.0)
    decision = _text("verify_boxes.decision", row["decision"])
    if decision not in VERIFY_DECISIONS:
        raise ValueError(
            f"verify_boxes.decision: unknown decision {decision!r}; "
            "expected one of " + ", ".join(VERIFY_DECISIONS))
    reason = _text("verify_boxes.reason", row["reason"])
    if reason not in VERIFY_REASONS:
        raise ValueError(
            f"verify_boxes.reason: unknown reason {reason!r}; "
            "expected one of " + ", ".join(VERIFY_REASONS))
    reply = _text("verify_boxes.reply", row["reply"])
    if len(reply) > REPLY_MAX_CHARS:
        raise ValueError(
            f"verify_boxes.reply: expected at most {REPLY_MAX_CHARS} chars, "
            f"got {len(reply)}")
    return row


def validate_tile_row(row: dict) -> dict:
    """Validate one optional tiles.jsonl provenance row."""
    _object("tiles", row, TILE_ROW_FIELDS)
    _text("tiles.frame", row["frame"])
    size = _list("tiles.image_size", row["image_size"])
    if len(size) != 2:
        raise ValueError(
            f"tiles.image_size: expected (width, height), got {size!r}")
    for axis, value in enumerate(size):
        _integer(f"tiles.image_size[{axis}]", value, minimum=1)
    _integer("tiles.tile_size", row["tile_size"], minimum=1)
    overlap = _number("tiles.overlap", row["overlap"], minimum=0.0)
    if overlap >= 1.0:
        raise ValueError(
            f"tiles.overlap: expected a fraction in [0, 1), got {overlap!r}")
    for index, window in enumerate(_list("tiles.windows", row["windows"])):
        where = f"tiles.windows[{index}]"
        if not isinstance(window, list) or len(window) != 4:
            raise ValueError(
                f"{where}: expected [x, y, w, h], got {window!r}")
        for axis, value in enumerate(window):
            _integer(f"{where}[{axis}]", value,
                     minimum=1 if axis >= 2 else 0)
    return row


# --- Writing ----------------------------------------------------------------

def _canonical(payload: dict) -> str:
    """Canonical JSON exactly as the plan fixes it: sorted keys, strict.

    ``allow_nan=False``: NaN/Infinity are not JSON, and a dashboard reader
    would choke on them - a non-finite number is an error, never an artifact.
    """
    return json.dumps(payload, sort_keys=True, allow_nan=False)


def _write_json(path: Path, payload: dict) -> None:
    """Write one JSON document, LF-terminated, never CRLF."""
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(_canonical(payload) + "\n")


def _write_json_atomic(path: Path, payload: dict) -> None:
    """Write JSON through a same-directory tmp file and ``os.replace``.

    The handle is closed before the replace: on Windows a file cannot be
    renamed while it is open.
    """
    tmp = path.with_name(path.name + ".tmp")
    _write_json(tmp, payload)
    os.replace(tmp, path)


def write_canonical_json(path: Path | str, payload: dict) -> None:
    """Write one canonical JSON artifact atomically (the run store's format).

    The run store owns the canonical serialization contract - sorted keys,
    ``\\n`` line ending, tmp file + ``os.replace`` - so scorers and other
    artifact writers reuse it instead of re-deriving it.
    """
    _write_json_atomic(Path(path), payload)


def _ends_with_lf(path: Path) -> bool:
    with open(path, "rb") as handle:
        handle.seek(-1, os.SEEK_END)
        return handle.read(1) == b"\n"


def _repair_tail(path: Path) -> bool:
    """Handle a final line that has no newline; True means it was kept.

    A tail that parses as JSON is a complete record missing only its
    newline: keep it and let the caller write a separator. A tail that does
    not parse is a torn write - it was never a complete record - so drop it.
    """
    data = path.read_bytes()
    tail = data[data.rfind(b"\n") + 1:]
    try:
        json.loads(tail.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        with open(path, "r+b") as handle:
            handle.truncate(len(data) - len(tail))
        return False
    return True


def _append_line(path: Path, payload: dict) -> None:
    """Append one canonical JSON line to a JSONL stream."""
    separator = False
    if path.exists() and path.stat().st_size and not _ends_with_lf(path):
        separator = _repair_tail(path)
    with open(path, "a", encoding="utf-8", newline="\n") as handle:
        if separator:
            handle.write("\n")
        handle.write(_canonical(payload) + "\n")


def _last_seq(path: Path) -> int:
    """Last complete ``seq`` in a JSONL stream, or -1 when there is none.

    Only a final line WITHOUT its newline is tolerated: that is a torn write
    from a crash mid-append. A newline-terminated line is complete, so a
    corrupt one is an error, reported with its line number - it is never
    silently dropped.
    """
    if not path.exists():
        return -1
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = text.split("\n")
    torn_index = len(lines) - 1 if text and not text.endswith("\n") else -1
    last = -1
    for index, line in enumerate(lines):
        if not line.strip():
            continue
        where = f"{path}:{index + 1}"
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            if index == torn_index:
                continue
            raise ValueError(f"{where}: invalid JSON: {exc}") from exc
        if not isinstance(row, dict):
            raise ValueError(f"{where}: expected an object, got {row!r}")
        seq = row.get("seq")
        if isinstance(seq, bool) or not isinstance(seq, int):
            raise ValueError(
                f"{where}: expected an integer 'seq', got {seq!r}")
        if seq > last:
            last = seq
    return last


class RunStore:
    """One run directory: metadata, append-only streams, one summary.

    The store assumes a single writer thread or process per run; it is not
    built for concurrent appenders.
    """

    def __init__(self, run_dir: Path | str):
        self.run_dir = Path(run_dir)
        run_json = self.run_dir / "run.json"
        if not run_json.is_file():
            raise FileNotFoundError(f"{run_json}: not a run directory")
        try:
            run_meta = json.loads(run_json.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"{run_json}: invalid JSON: {exc}") from exc
        validate_run_meta(run_meta)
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
        if not isinstance(run_id, str) or not RUN_ID_PATTERN.fullmatch(run_id):
            raise ValueError(
                f"run_id: expected to match {RUN_ID_PATTERN.pattern!r}, "
                f"got {run_id!r}")
        if not isinstance(run_meta, dict):
            raise ValueError(
                f"run_meta: expected an object, got {run_meta!r}")
        reserved = sorted({"schema", "run_id"} & set(run_meta))
        if reserved:
            raise ValueError(
                f"run_meta: {reserved[0]!r} is set by RunStore.create")
        payload = {"schema": RUN_SCHEMA_VERSION, "run_id": run_id, **run_meta}
        validate_run_meta(payload)

        out_root = Path(out_root).resolve()
        run_dir = (out_root / run_id).resolve()
        # The allowlist already forbids separators and dot segments; this is
        # the belt-and-braces check that the run really lands under out_root.
        try:
            run_dir.relative_to(out_root)
        except ValueError:
            raise ValueError(
                f"run_id: {run_id!r} escapes out_root {out_root}") from None
        out_root.mkdir(parents=True, exist_ok=True)
        try:
            run_dir.mkdir()
        except FileExistsError as exc:
            raise RunExistsError(
                f"{run_dir}: run directory already exists") from exc

        try:
            _write_json_atomic(run_dir / "run.json", payload)
            for name in STREAMS:
                (run_dir / name).touch()
        except Exception:
            # Never leave a half-created run behind: a retry would hit
            # RunExistsError on a directory that is not a usable run.
            shutil.rmtree(run_dir, ignore_errors=True)
            raise
        return cls(run_dir)

    @classmethod
    def open(cls, run_dir: Path | str) -> "RunStore":
        """Reopen an existing run directory, e.g. to keep appending."""
        return cls(run_dir)

    def append_prediction(self, record: dict) -> None:
        """Append one frame's predictions (no seq).

        ``run_arm.py`` owns the "one line per frame, in manifest order"
        invariant; the store does not check it.
        """
        self._require_writable()
        validate_prediction(record)
        _append_line(self.run_dir / "predictions.jsonl", record)

    def append_stats(self, row: dict) -> None:
        """Append one sampler row; its ``seq`` must strictly increase."""
        self._require_writable()
        validate_stats(row)
        self._require_seq("stats.jsonl", row["seq"])
        _append_line(self.run_dir / "stats.jsonl", row)
        self._last_seq["stats.jsonl"] = row["seq"]

    def append_event(self, event: dict) -> None:
        """Append one log event; its ``seq`` must strictly increase."""
        self._require_writable()
        validate_event(event)
        self._require_seq("events.jsonl", event["seq"])
        _append_line(self.run_dir / "events.jsonl", event)
        self._last_seq["events.jsonl"] = event["seq"]

    def _require_writable(self) -> None:
        """A run is final once summary.json exists: nothing may be appended."""
        if self._summary_written or (self.run_dir / "summary.json").exists():
            raise RuntimeError(
                f"{self.run_dir}: run is finalized (summary.json exists)")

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
        _write_json_atomic(final, summary)
        self._summary_written = True


class ProvenanceRecorder:
    """Optional per-stage provenance sidecars, buffered per frame.

    A stage records through the frame context (``record_verify`` /
    ``record_tiles``); the runner opens a frame with :meth:`begin_frame` and
    flushes it with :meth:`flush_frame` in a ``finally`` block. Rows are
    buffered until the flush, so a crash keeps every completed frame and the
    rows of the frame that failed - at most the current frame is lost.

    Each sidecar is created on its first row: a run that never ran a
    recording stage has no such file, and a reader treats a missing file as
    "not recorded". Like :class:`RunStore`, the recorder assumes one writer
    thread or process per run.
    """

    def __init__(self, run_dir: Path | str):
        self.run_dir = Path(run_dir)
        self._frame: str | None = None
        self._rows: dict[str, list[dict]] = {name: [] for name in SIDECARS}

    @property
    def frame(self) -> str | None:
        """The frame currently open for recording, or None."""
        return self._frame

    def begin_frame(self, frame: str) -> None:
        """Open one frame; its rows are buffered until ``flush_frame``."""
        _text("provenance.frame", frame)
        if self._frame is not None:
            raise RuntimeError(
                f"provenance: frame {self._frame!r} was never flushed")
        self._frame = frame

    def _current_frame(self) -> str:
        if self._frame is None:
            raise RuntimeError(
                "provenance: no frame is open; call begin_frame first")
        return self._frame

    def record_verify(self, *, cls: str, xyxy, score: float,
                      decision: str, reason: str, reply: str = "") -> None:
        """Buffer one verify_boxes.jsonl row for the open frame.

        ``reply`` is bounded here, not by the caller: at most
        ``REPLY_MAX_CHARS`` characters are kept.
        """
        row = {
            "frame": self._current_frame(),
            "class": cls,
            "box_xyxy": list(xyxy),
            "score": score,
            "decision": decision,
            "reason": reason,
            "reply": reply[:REPLY_MAX_CHARS] if isinstance(reply, str)
            else reply,
        }
        validate_verify_row(row)
        self._rows[VERIFY_SIDECAR].append(row)

    def record_tiles(self, *, image_size, tile_size: int, overlap: float,
                     windows) -> None:
        """Buffer one tiles.jsonl row for the open frame."""
        row = {
            "frame": self._current_frame(),
            "image_size": list(image_size),
            "tile_size": tile_size,
            "overlap": overlap,
            "windows": [list(window) for window in windows],
        }
        validate_tile_row(row)
        self._rows[TILES_SIDECAR].append(row)

    def flush_frame(self) -> None:
        """Append the open frame's buffered rows to the sidecars, then clear.

        A no-op when no frame is open. Files are created lazily, so a frame
        that recorded nothing writes nothing.
        """
        if self._frame is None:
            return
        for name, rows in self._rows.items():
            for row in rows:
                _append_line(self.run_dir / name, row)
            rows.clear()
        self._frame = None
